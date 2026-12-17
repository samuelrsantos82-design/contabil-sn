"""v0.13.0: menu Trabalhista - pró-labore dos sócios, rubricas, lotações tributárias e
eventos do e-Social (geração do XML e importação de cadastros que já estão no e-Social)."""
import io
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import (ConfigIntegra, Empresa, EmpresaSocio, EsocialEvento, EsocialLotacao, EsocialRubrica, ProLabore,
                      na_competencia, utc)
from ..security import decifra, usuario_atual
from ..services import esocial_eventos as ev
from ..services.certificados import contexto_ssl, pem_chave_e_cert
from ..services.esocial import ClienteEsocial, ErroEsocial, LIMITE_DIARIO, assinar, bloqueio_calendario
from ..services.prolabore import calcular, parametros
from ..services.trabalhista import PAPEIS, arquivos_xml, importar_eventos
from .esocial import _registrar_uso, _usadas

router = APIRouter(prefix="/api/trabalhista", tags=["trabalhista"], dependencies=[Depends(usuario_atual)])


def _comp(competencia: str) -> date:
    try:
        return date.fromisoformat(competencia[:7] + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")


def _empresa(db: Session, eid: int) -> Empresa:
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return e


def _amb() -> int:
    return 2 if get_settings().ambiente == "homologacao" else 1


# ======================= Pró-labore =======================
@router.get("/pro-labore")
def listar_pro_labore(competencia: str, db: Session = Depends(get_db)):
    """Sócios com pró-labore das empresas ativas na competência, com o último pró-labore gerado."""
    comp = _comp(competencia)
    ultimos = dict(((r[0], r[1]), r[2]) for r in db.execute(
        select(ProLabore.empresa_id, ProLabore.cpf, func.max(ProLabore.competencia)).group_by(ProLabore.empresa_id, ProLabore.cpf)))
    do_mes = {(p.empresa_id, p.cpf): p for p in db.scalars(select(ProLabore).where(ProLabore.competencia == comp))}
    linhas = []
    q = (select(EmpresaSocio, Empresa).join(Empresa, Empresa.id == EmpresaSocio.empresa_id)
         .where(EmpresaSocio.tem_pro_labore.is_(True), Empresa.ativa.is_(True), na_competencia(comp))
         .order_by(Empresa.razao_social, EmpresaSocio.ordem))
    for s, e in db.execute(q):
        ult = ultimos.get((e.id, s.cpf))
        p = do_mes.get((e.id, s.cpf))
        linhas.append({
            "empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
            "socio_id": s.id, "socio": s.nome, "cpf": s.cpf, "valor": str(s.valor_pro_labore or 0),
            "dependentes": s.dependentes_irrf or 0,
            "ultima_competencia": ult.strftime("%Y-%m") if ult else None,
            "gerado": _pl_json(p) if p else None,
            "pendencias": ev.pendencias_socio(e, s),
        })
    p = parametros(comp)
    return {"competencia": competencia, "linhas": linhas,
            "parametros": {"salario_minimo": str(p.salario_minimo), "teto_inss": str(p.teto_inss)}}


def _pl_json(p: ProLabore) -> dict:
    return {"id": p.id, "competencia": p.competencia.strftime("%Y-%m"), "valor": str(p.valor), "inss": str(p.inss),
            "irrf": str(p.irrf), "liquido": str(p.liquido),
            "data_pagamento": p.data_pagamento.isoformat() if p.data_pagamento else None, "gerado_em": utc(p.gerado_em)}


class PedidoGerar(BaseModel):
    competencia: str
    socio_ids: list[int]
    data_pagamento: date | None = None


def _ultimo_dia(comp: date) -> date:
    prox = date(comp.year + comp.month // 12, comp.month % 12 + 1, 1)
    return date.fromordinal(prox.toordinal() - 1)


@router.post("/pro-labore/gerar")
def gerar_pro_labore(dados: PedidoGerar, db: Session = Depends(get_db)):
    """Calcula INSS e IRRF e grava o pró-labore da competência dos sócios escolhidos."""
    comp = _comp(dados.competencia)
    gerados, erros = [], []
    for sid in dados.socio_ids:
        s = db.get(EmpresaSocio, sid)
        if not s or not s.tem_pro_labore:
            erros.append(f"Sócio {sid}: não tem pró-labore marcado no Quadro Societário")
            continue
        if not s.cpf or not s.valor_pro_labore:
            erros.append(f"{s.nome}: informe CPF e valor do pró-labore no Quadro Societário")
            continue
        c = calcular(s.valor_pro_labore, comp, s.dependentes_irrf or 0)
        p = db.scalar(select(ProLabore).where(ProLabore.empresa_id == s.empresa_id, ProLabore.cpf == s.cpf,
                                              ProLabore.competencia == comp))
        if p is None:
            p = ProLabore(empresa_id=s.empresa_id, cpf=s.cpf, competencia=comp)
            db.add(p)
        p.socio_id, p.nome = s.id, s.nome
        p.valor, p.inss, p.irrf, p.liquido = c.valor, c.inss, c.irrf, c.liquido
        p.data_pagamento = dados.data_pagamento or _ultimo_dia(comp)
        p.gerado_em = datetime.now(timezone.utc)
        db.flush()
        gerados.append({**_pl_json(p), "socio": s.nome, "avisos": c.avisos, "deducao": c.deducao,
                        "reducao": str(c.reducao), "base_irrf": str(c.base_irrf)})
    db.commit()
    return {"gerados": gerados, "erros": erros}


@router.delete("/pro-labore/{pid}")
def excluir_pro_labore(pid: int, db: Session = Depends(get_db)):
    p = db.get(ProLabore, pid)
    if not p:
        raise HTTPException(404, "Pró-labore não encontrado")
    db.delete(p)
    db.commit()
    return {"ok": True}


@router.get("/pro-labore/simular")
def simular(valor: Decimal, competencia: str, dependentes: int = 0):
    c = calcular(valor, _comp(competencia), dependentes)
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in c.__dict__.items()}


# ======================= Rubricas (S-1010) =======================
class DadosRubrica(BaseModel):
    codigo: str
    tabela: str = "CONTSN"
    descricao: str
    natureza: str
    tipo: int = 1
    inc_cp: str = "00"
    inc_irrf: str = "9"
    inc_fgts: str = "00"
    papel: str | None = None
    inicio_validade: date
    observacao: str | None = None
    ativa: bool = True

    @field_validator("codigo", "tabela", "descricao", mode="before")
    @classmethod
    def _txt(cls, v):
        v = " ".join(str(v or "").split())
        if not v:
            raise ValueError("Preencha código, tabela e descrição")
        return v

    @field_validator("inicio_validade", mode="before")
    @classmethod
    def _ini(cls, v):
        return f"{str(v)[:7]}-01" if v else v

    @field_validator("natureza")
    @classmethod
    def _nat(cls, v):
        if not (v.isdigit() and len(v) == 4):
            raise ValueError("Natureza da rubrica (Tabela 03) deve ter 4 dígitos")
        return v

    @field_validator("tipo")
    @classmethod
    def _tp(cls, v):
        if v not in (1, 2, 3, 4):
            raise ValueError("Tipo da rubrica deve ser 1, 2, 3 ou 4")
        return v

    @field_validator("papel")
    @classmethod
    def _papel(cls, v):
        if v and v not in PAPEIS:
            raise ValueError("Função inválida")
        return v or None


def _rub_json(r: EsocialRubrica) -> dict:
    return {c: getattr(r, c) for c in ("id", "codigo", "tabela", "descricao", "natureza", "tipo", "inc_cp", "inc_irrf",
                                       "inc_fgts", "papel", "observacao", "ativa")} | {
        "inicio_validade": r.inicio_validade.strftime("%Y-%m")}


@router.get("/rubricas")
def listar_rubricas(db: Session = Depends(get_db)):
    return [_rub_json(r) for r in db.scalars(select(EsocialRubrica).order_by(EsocialRubrica.tabela, EsocialRubrica.codigo))]


def _gravar_rubrica(db: Session, r: EsocialRubrica, d: DadosRubrica):
    dup = db.scalar(select(EsocialRubrica).where(EsocialRubrica.codigo == d.codigo, EsocialRubrica.tabela == d.tabela,
                                                 EsocialRubrica.id != (r.id or 0)))
    if dup:
        raise HTTPException(400, f"Já existe a rubrica {d.codigo} na tabela {d.tabela}")
    if d.papel:
        for outra in db.scalars(select(EsocialRubrica).where(EsocialRubrica.papel == d.papel, EsocialRubrica.id != (r.id or 0))):
            outra.papel = None  # cada função do pró-labore usa uma rubrica só
    for k, v in d.model_dump().items():
        setattr(r, k, v)


@router.post("/rubricas")
def criar_rubrica(d: DadosRubrica, db: Session = Depends(get_db)):
    r = EsocialRubrica()
    _gravar_rubrica(db, r, d)
    db.add(r)
    db.commit()
    return _rub_json(r)


@router.put("/rubricas/{rid}")
def alterar_rubrica(rid: int, d: DadosRubrica, db: Session = Depends(get_db)):
    r = db.get(EsocialRubrica, rid)
    if not r:
        raise HTTPException(404, "Rubrica não encontrada")
    _gravar_rubrica(db, r, d)
    db.commit()
    return _rub_json(r)


@router.delete("/rubricas/{rid}")
def excluir_rubrica(rid: int, db: Session = Depends(get_db)):
    r = db.get(EsocialRubrica, rid)
    if not r:
        raise HTTPException(404, "Rubrica não encontrada")
    db.delete(r)
    db.commit()
    return {"ok": True}


# ======================= Lotações (S-1020) =======================
class DadosLotacao(BaseModel):
    empresa_id: int
    codigo: str
    descricao: str | None = None
    tipo: str = "01"
    fpas: str = "515"
    cod_terceiros: str = "0115"
    inicio_validade: date
    ativa: bool = True

    @field_validator("inicio_validade", mode="before")
    @classmethod
    def _ini(cls, v):
        return f"{str(v)[:7]}-01" if v else v

    @field_validator("codigo")
    @classmethod
    def _cod(cls, v):
        v = v.strip()
        if not v:
            raise ValueError("Informe o código da lotação")
        return v

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v):
        if not (v.isdigit() and len(v) == 2):
            raise ValueError("Tipo de lotação (Tabela 10) deve ter 2 dígitos")
        return v

    @field_validator("fpas")
    @classmethod
    def _fpas(cls, v):
        if not (v.isdigit() and len(v) == 3):
            raise ValueError("FPAS deve ter 3 dígitos")
        return v

    @field_validator("cod_terceiros")
    @classmethod
    def _terc(cls, v):
        if not (v.isdigit() and len(v) == 4):
            raise ValueError("Código de terceiros deve ter 4 dígitos")
        return v


def _lot_json(l: EsocialLotacao) -> dict:
    return {c: getattr(l, c) for c in ("id", "empresa_id", "codigo", "descricao", "tipo", "fpas", "cod_terceiros", "ativa")} | {
        "inicio_validade": l.inicio_validade.strftime("%Y-%m"), "razao_social": l.empresa.razao_social,
        "empresa_codigo": l.empresa.codigo, "cnpj": l.empresa.cnpj}


@router.get("/lotacoes")
def listar_lotacoes(empresa_id: int | None = None, db: Session = Depends(get_db)):
    q = select(EsocialLotacao).join(Empresa).order_by(Empresa.razao_social, EsocialLotacao.codigo)
    if empresa_id:
        q = q.where(EsocialLotacao.empresa_id == empresa_id)
    return [_lot_json(l) for l in db.scalars(q)]


def _gravar_lotacao(db: Session, l: EsocialLotacao, d: DadosLotacao):
    _empresa(db, d.empresa_id)
    dup = db.scalar(select(EsocialLotacao).where(EsocialLotacao.empresa_id == d.empresa_id,
                                                 EsocialLotacao.codigo == d.codigo, EsocialLotacao.id != (l.id or 0)))
    if dup:
        raise HTTPException(400, f"A empresa já tem a lotação {d.codigo}")
    for k, v in d.model_dump().items():
        setattr(l, k, v)


@router.post("/lotacoes")
def criar_lotacao(d: DadosLotacao, db: Session = Depends(get_db)):
    l = EsocialLotacao()
    _gravar_lotacao(db, l, d)
    db.add(l)
    db.commit()
    db.refresh(l)
    return _lot_json(l)


@router.put("/lotacoes/{lid}")
def alterar_lotacao(lid: int, d: DadosLotacao, db: Session = Depends(get_db)):
    l = db.get(EsocialLotacao, lid)
    if not l:
        raise HTTPException(404, "Lotação não encontrada")
    _gravar_lotacao(db, l, d)
    db.commit()
    db.refresh(l)
    return _lot_json(l)


@router.delete("/lotacoes/{lid}")
def excluir_lotacao(lid: int, db: Session = Depends(get_db)):
    l = db.get(EsocialLotacao, lid)
    if not l:
        raise HTTPException(404, "Lotação não encontrada")
    db.delete(l)
    db.commit()
    return {"ok": True}


class PedidoPadrao(BaseModel):
    empresa_ids: list[int]


@router.post("/lotacoes/padrao")
def lotacao_padrao(d: PedidoPadrao, db: Session = Depends(get_db)):
    """Cria a lotação 001 (FPAS 515, terceiros 0115) nas empresas que ainda não têm lotação."""
    criadas = 0
    for eid in d.empresa_ids:
        e = _empresa(db, eid)
        if db.scalar(select(EsocialLotacao.id).where(EsocialLotacao.empresa_id == eid)):
            continue
        ini = e.esocial_ini_valid or (date(e.data_abertura.year, e.data_abertura.month, 1) if e.data_abertura else date(2021, 5, 1))
        db.add(EsocialLotacao(empresa_id=eid, codigo="001", descricao="Lotação padrão", tipo="01", fpas="515",
                              cod_terceiros="0115", inicio_validade=ini))
        criadas += 1
    db.commit()
    return {"criadas": criadas}


# ======================= Eventos do e-Social =======================
def _certificado(db: Session, e: Empresa):
    cert = e.certificado
    if cert is None:
        cfg = db.scalar(select(ConfigIntegra))
        cert = cfg.certificado if cfg else None
    return cert


def _assinador(db: Session, e: Empresa):
    """(chave, cert) em PEM para assinar, ou None se não há certificado válido."""
    cert = _certificado(db, e)
    if cert is None or utc(cert.validade) < datetime.now(timezone.utc):
        return None
    return pem_chave_e_cert(decifra(cert.pfx_cripto), decifra(cert.senha_cripto).decode())


def _fmt_cnpj(c: str) -> str:
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if len(c) == 14 else c


def _falta_lotacao(seq=1):
    raise ev.Pendencias(["Cadastre a lotação tributária em Trabalhista > Lotação Tributária"])


def _itens(db: Session, e: Empresa, comp: date) -> list[dict]:
    """Eventos que a empresa precisa no e-Social, com o que falta preencher."""
    amb = _amb()
    rubricas = list(db.scalars(select(EsocialRubrica).where(EsocialRubrica.ativa.is_(True)).order_by(EsocialRubrica.codigo)))
    lotacoes = list(db.scalars(select(EsocialLotacao).where(EsocialLotacao.empresa_id == e.id).order_by(EsocialLotacao.codigo)))
    socios = [s for s in e.socios if s.tem_pro_labore]
    pls = list(db.scalars(select(ProLabore).where(ProLabore.empresa_id == e.id, ProLabore.competencia == comp)))
    pagos = list(db.scalars(select(ProLabore).where(ProLabore.empresa_id == e.id)))
    pag_mes = [p for p in pagos if (p.data_pagamento or p.competencia).strftime("%Y-%m") == comp.strftime("%Y-%m")]
    por_cpf = {s.cpf: s for s in e.socios if s.cpf}
    itens = [("S-1000", e.cnpj, "Informações do empregador", lambda seq=1: ev.s1000(e, amb, seq)),
             ("S-1005", e.cnpj, f"Estabelecimento {_fmt_cnpj(e.cnpj)}", lambda seq=1: ev.s1005(e, amb, seq))]
    itens += [("S-1010", f"{r.tabela}/{r.codigo}", f"Rubrica {r.codigo} - {r.descricao}",
               lambda seq=1, r=r: ev.s1010(e, r, amb, seq)) for r in rubricas]
    itens += [("S-1020", l.codigo, f"Lotação {l.codigo}", lambda seq=1, l=l: ev.s1020(e, l, amb, seq))
              for l in lotacoes if l.ativa]
    if not any(l.ativa for l in lotacoes):
        itens.append(("S-1020", "-", "Lotação tributária", _falta_lotacao))
    itens += [("S-2300", s.cpf or s.nome, f"Início TSVE - {s.nome}", lambda seq=1, s=s: ev.s2300(e, s, amb, seq))
              for s in socios]
    itens += [("S-1200", f"{p.cpf}/{comp:%Y-%m}", f"Remuneração {comp:%m/%Y} - {p.nome}",
               lambda seq=1, p=p: ev.s1200(e, p, por_cpf.get(p.cpf), rubricas, lotacoes, amb, seq)) for p in pls]
    itens += [("S-1210", f"{p.cpf}/{comp:%Y-%m}", f"Pagamento - {p.nome}", lambda seq=1, p=p: ev.s1210(e, p, amb, seq))
              for p in pag_mes]
    if pls or pag_mes:
        itens.append(("S-1299", f"{comp:%Y-%m}", f"Fechamento {comp:%m/%Y}",
                      lambda seq=1: ev.s1299(e, comp, bool(pls), bool(pag_mes), amb, seq)))
    return [{"tipo": t, "referencia": ref, "descricao": desc, "montar": f} for t, ref, desc, f in itens]


def _ultimo_evento(db: Session, eid: int, tipo: str, ref: str) -> EsocialEvento | None:
    return db.scalar(select(EsocialEvento).where(EsocialEvento.empresa_id == eid, EsocialEvento.tipo == tipo,
                                                 EsocialEvento.referencia == ref).order_by(EsocialEvento.id.desc()).limit(1))


def _evt_json(x: EsocialEvento | None):
    if not x:
        return None
    return {"id": x.id, "situacao": x.situacao, "assinado": x.assinado, "id_evento": x.id_evento,
            "gerado_em": utc(x.gerado_em)}


@router.get("/eventos/{eid}")
def listar_eventos(eid: int, competencia: str, db: Session = Depends(get_db)):
    e = _empresa(db, eid)
    comp = _comp(competencia)
    saida = []
    for it in _itens(db, e, comp):
        try:
            it["montar"]()
            pend = []
        except ev.Pendencias as p:
            pend = p.itens
        saida.append({"tipo": it["tipo"], "referencia": it["referencia"], "descricao": it["descricao"],
                      "pendencias": pend, "ultimo": _evt_json(_ultimo_evento(db, e.id, it["tipo"], it["referencia"]))})
    cert = _certificado(db, e)
    return {"empresa_id": e.id, "competencia": competencia, "eventos": saida,
            "certificado": cert.descricao if cert else None, "ambiente": "Produção restrita" if _amb() == 2 else "Produção",
            "consultas_hoje": _usadas(db, date.today()), "limite_diario": LIMITE_DIARIO}


class PedidoEventos(BaseModel):
    competencia: str
    itens: list[str] | None = None  # "S-1010|CONTSN/100"; vazio = todos os que estão prontos


@router.post("/eventos/{eid}/gerar")
def gerar_eventos(eid: int, d: PedidoEventos, db: Session = Depends(get_db)):
    """Gera (e assina, se houver certificado) o XML dos eventos escolhidos."""
    e = _empresa(db, eid)
    comp = _comp(d.competencia)
    chaves = set(d.itens or [])
    assinador = _assinador(db, e)
    gerados, pendencias = 0, []
    for seq, it in enumerate(_itens(db, e, comp), start=1):
        if chaves and f"{it['tipo']}|{it['referencia']}" not in chaves:
            continue
        try:
            evt: ev.Evento = it["montar"](seq)  # o sequencial deixa o Id único dentro do lote
        except ev.Pendencias as p:
            pendencias += [f"{it['tipo']} {it['descricao']}: {i}" for i in p.itens]
            continue
        xml, id_evt = evt.xml, evt.id_evento
        if assinador:
            xml = assinar(xml, *assinador)
        db.add(EsocialEvento(empresa_id=e.id, tipo=evt.tipo, referencia=it["referencia"][:60], descricao=it["descricao"][:200],
                             competencia=evt.competencia, id_evento=id_evt, xml=xml.decode(), assinado=bool(assinador)))
        gerados += 1
    db.commit()
    return {"gerados": gerados, "pendencias": pendencias, "assinado": bool(assinador)}


@router.get("/eventos/xml/{xid}")
def baixar_xml(xid: int, db: Session = Depends(get_db)):
    x = db.get(EsocialEvento, xid)
    if not x:
        raise HTTPException(404, "Evento não encontrado")
    nome = f"{x.tipo}_{x.referencia.replace('/', '-')}_{x.id_evento}.xml"
    return Response(x.xml.encode(), media_type="application/xml", headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/eventos/{eid}/zip")
def baixar_zip(eid: int, competencia: str, db: Session = Depends(get_db)):
    """Último XML gerado de cada evento da empresa (na ordem de envio ao e-Social)."""
    e = _empresa(db, eid)
    comp = _comp(competencia)
    buf = io.BytesIO()
    n = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for i, it in enumerate(_itens(db, e, comp), start=1):
            x = _ultimo_evento(db, e.id, it["tipo"], it["referencia"])
            if x and x.situacao != "importado":
                z.writestr(f"{i:03d}_{x.tipo}_{x.referencia.replace('/', '-')}.xml", x.xml)
                n += 1
    if not n:
        raise HTTPException(400, "Nenhum XML gerado ainda para esta empresa. Use Gerar XML primeiro.")
    nome = f"esocial_{e.codigo or e.cnpj}_{competencia}.zip"
    return Response(buf.getvalue(), media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{nome}"'})


# ======================= Importação do e-Social =======================
@router.post("/importar-xml")
async def importar_xml(arquivo: UploadFile = File(...), empresa_id: int | None = None, db: Session = Depends(get_db)):
    """Importa XML (ou ZIP) de eventos baixados do e-Social: S-1000, S-1005, S-1010, S-1020 e S-2300."""
    conteudo = await arquivo.read()
    try:
        arquivos = arquivos_xml(arquivo.filename or "arquivo.xml", conteudo)
    except zipfile.BadZipFile:
        raise HTTPException(400, "Arquivo ZIP inválido")
    r = importar_eventos(db, arquivos, empresa_id)
    db.commit()
    return r


@router.post("/eventos/{eid}/buscar-esocial")
def buscar_esocial(eid: int, db: Session = Depends(get_db)):
    """Busca no e-Social (download cirúrgico) os eventos de tabela S-1005, S-1010 e S-1020 da empresa
    e copia os cadastros para o sistema."""
    e = _empresa(db, eid)
    hoje = date.today()
    bloqueio = bloqueio_calendario(hoje)
    if bloqueio:
        raise HTTPException(400, bloqueio)
    if _usadas(db, hoje) + 4 > LIMITE_DIARIO:
        raise HTTPException(400, f"O e-Social permite {LIMITE_DIARIO} consultas por dia e já foram feitas "
                                 f"{_usadas(db, hoje)}. A busca usa ao menos 4. Tente amanhã ou importe os XML.")
    cert = _certificado(db, e)
    if cert is None:
        raise HTTPException(400, "Cadastre o certificado do escritório em Configurações > Escritório")
    if utc(cert.validade) < datetime.now(timezone.utc):
        raise HTTPException(400, f"O certificado {cert.descricao} está vencido")
    pfx, senha = decifra(cert.pfx_cripto), decifra(cert.senha_cripto).decode()
    chave, cert_pem = pem_chave_e_cert(pfx, senha)
    cli = ClienteEsocial(contexto_ssl(pfx, senha), chave, cert_pem, get_settings().ambiente)
    usadas, respostas = 0, []
    try:
        ids = []
        for tp in ("S-1005", "S-1010", "S-1020"):
            ids += cli.identificadores_tabela(e.cnpj, tp)
            usadas += 1
        for i in range(0, len(ids), 10):
            if _usadas(db, hoje) + usadas >= LIMITE_DIARIO:
                break
            respostas.append(("e-Social", cli.download(e.cnpj, ids[i:i + 10])))
            usadas += 1
    except ErroEsocial as ex:
        _registrar_uso(db, hoje, max(usadas, 1))
        db.commit()
        raise HTTPException(502, str(ex))
    finally:
        cli.close()
    _registrar_uso(db, hoje, usadas)
    r = importar_eventos(db, respostas, e.id)
    r["encontrados"] = len(ids)
    r["consultas"] = usadas
    db.commit()
    return r
