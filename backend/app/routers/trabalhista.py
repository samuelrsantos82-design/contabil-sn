"""v0.13.0: menu Trabalhista - pró-labore dos sócios, rubricas, lotações tributárias e
eventos do e-Social (geração do XML e importação de cadastros que já estão no e-Social)."""
import io
import zipfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (Certificado, Empresa, EmpresaSocio, EsocialEvento, EsocialLotacao, EsocialLote, EsocialRubrica,
                      ProLabore, na_competencia, utc)
from ..security import decifra, somente_admin, usuario_atual
from ..services.datas_pagamento import data_pagamento, prazo_dctfweb
from ..services import esocial_config
from ..services import esocial_envio as envio
from ..services import esocial_eventos as ev
from ..services.certificados import contexto_ssl, pem_chave_e_cert
from ..services.esocial import ClienteEsocial, ErroEsocial, LIMITE_DIARIO, assinar, bloqueio_calendario
from ..services.prolabore import calcular
from ..services.tabelas_calculo import parametros as parametros_tabela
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


def _amb(db: Session) -> int:
    """tpAmb dos eventos: 1 Produção | 2 Produção restrita (Configurações > e-Social)."""
    return esocial_config.ambiente(db)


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
    p = parametros_tabela(db, comp)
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
    params = parametros_tabela(db, comp)  # v0.16.0: Tabelas de Cálculo vigentes na competência
    gerados, erros = [], []
    for sid in dados.socio_ids:
        s = db.get(EmpresaSocio, sid)
        if not s or not s.tem_pro_labore:
            erros.append(f"Sócio {sid}: não tem pró-labore marcado no Quadro Societário")
            continue
        if not s.cpf or not s.valor_pro_labore:
            erros.append(f"{s.nome}: informe CPF e valor do pró-labore no Quadro Societário")
            continue
        from .folha import valor_vigente  # v0.17.3: valor vigente na competência (Alteração Pró-labore)
        c = calcular(valor_vigente(db, s, comp) or s.valor_pro_labore, comp, s.dependentes_irrf or 0, params)
        p = db.scalar(select(ProLabore).where(ProLabore.empresa_id == s.empresa_id, ProLabore.cpf == s.cpf,
                                              ProLabore.competencia == comp))
        if p is None:
            p = ProLabore(empresa_id=s.empresa_id, cpf=s.cpf, competencia=comp)
            db.add(p)
        p.socio_id, p.nome = s.id, s.nome
        p.valor, p.inss, p.irrf, p.liquido = c.valor, c.inss, c.irrf, c.liquido
        # v0.17.2: sem data informada, usa a regra do Cadastro Pró-labore (último dia ou 5º dia útil)
        p.data_pagamento = dados.data_pagamento or data_pagamento(s.pagamento_pro_labore, comp)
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
def simular(valor: Decimal, competencia: str, dependentes: int = 0, db: Session = Depends(get_db)):
    comp = _comp(competencia)
    c = calcular(valor, comp, dependentes, parametros_tabela(db, comp))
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


def _eventos_por_ref(db: Session, tipo: str) -> dict[tuple[int, str], list[EsocialEvento]]:
    """Eventos de um tipo agrupados por (empresa, referência), na ordem de criação."""
    grupos: dict[tuple[int, str], list[EsocialEvento]] = {}
    for x in db.scalars(select(EsocialEvento).where(EsocialEvento.tipo == tipo).order_by(EsocialEvento.id)):
        grupos.setdefault((x.empresa_id, x.referencia), []).append(x)
    return grupos


def _status_resumo(st: dict) -> dict:
    return {k: st.get(k) for k in ("situacao", "recibo", "erro", "cd_resposta", "enviado_em", "importado")}


@router.get("/rubricas")
def listar_rubricas(db: Session = Depends(get_db)):
    """v0.17.3: cada rubrica traz o status do S-1010 em cada empresa ativa (a tabela é enviada a todas)."""
    grupos = _eventos_por_ref(db, "S-1010")
    empresas = list(db.scalars(select(Empresa).where(Empresa.ativa.is_(True)).order_by(Empresa.codigo, Empresa.razao_social)))
    saida = []
    for r in db.scalars(select(EsocialRubrica).order_by(EsocialRubrica.tabela, EsocialRubrica.codigo)):
        ref = f"{r.tabela}/{r.codigo}"[:60]
        por = []
        for e in empresas:
            st = _estado_item({"tipo": "S-1010", "referencia": ref, "descricao": "", "pendencias": []}, grupos.get((e.id, ref), []))
            por.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, **_status_resumo(st)})
        saida.append({**_rub_json(r), "status": por})
    return saida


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
    grupos = _eventos_por_ref(db, "S-1020")  # v0.17.3: status do S-1020 de cada lotação
    saida = []
    for l in db.scalars(q):
        st = _estado_item({"tipo": "S-1020", "referencia": l.codigo, "descricao": "", "pendencias": []},
                          grupos.get((l.empresa_id, l.codigo[:60]), []))
        saida.append({**_lot_json(l), "status": _status_resumo(st)})
    return saida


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
    """Cria a lotação 001 (FPAS 515; terceiros 0000 no Simples/MEI, 0115 nos demais) nas empresas sem lotação."""
    criadas = 0
    for eid in d.empresa_ids:
        e = _empresa(db, eid)
        if db.scalar(select(EsocialLotacao.id).where(EsocialLotacao.empresa_id == eid)):
            continue
        ini = e.esocial_ini_valid or (date(e.data_abertura.year, e.data_abertura.month, 1) if e.data_abertura else date(2021, 5, 1))
        tercs = "0000" if e.esocial_class_trib in ev.SIMPLES_SUBSTITUIDA else "0115"
        db.add(EsocialLotacao(empresa_id=eid, codigo="001", descricao="Lotação padrão", tipo="01", fpas="515",
                              cod_terceiros=tercs, inicio_validade=ini))
        criadas += 1
    db.commit()
    return {"criadas": criadas}


# ======================= Eventos do e-Social =======================
def _certificado(db: Session, e: Empresa):
    return esocial_config.certificado(db, e)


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
    amb = _amb(db)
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
            "certificado": cert.descricao if cert else None, "ambiente": esocial_config.ambiente_nome(_amb(db)),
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
    cli = ClienteEsocial(contexto_ssl(pfx, senha), chave, cert_pem, "homologacao" if _amb(db) == 2 else "producao")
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


# ======================= Envio pelo webservice (v0.15.0) =======================
class DadosConfigEsocial(BaseModel):
    ambiente: int = 1
    certificado_id: int | None = None
    usar_cert_empresa: bool = True


@router.get("/esocial-config")
def ver_config_esocial(db: Session = Depends(get_db)):
    return esocial_config.ler(db)


@router.put("/esocial-config", dependencies=[Depends(somente_admin)])
def salvar_config_esocial(d: DadosConfigEsocial, db: Session = Depends(get_db)):
    if d.ambiente not in (1, 2):
        raise HTTPException(400, "Ambiente inválido: 1 Produção ou 2 Produção restrita")
    if d.certificado_id and not db.get(Certificado, d.certificado_id):
        raise HTTPException(400, "Certificado não encontrado")
    esocial_config.gravar(db, d.ambiente, d.certificado_id, d.usar_cert_empresa)
    db.commit()
    return esocial_config.ler(db)


ACEITOS = ("aceito", "importado")


def _ocorr(texto: str | None) -> list[dict]:
    import json
    try:
        return json.loads(texto) if texto else []
    except ValueError:
        return []


def _estado_item(it: dict, evts: list[EsocialEvento]) -> dict:
    """Situação de um evento da empresa no envio: aceito | enviado | rejeitado | pendente | pronto."""
    aceito = next((x for x in reversed(evts) if x.situacao in ACEITOS), None)
    envio = next((x for x in reversed(evts) if x.situacao in ("enviado", "aceito", "rejeitado")), None)
    base = {"tipo": it["tipo"], "referencia": it["referencia"], "descricao": it["descricao"],
            "pendencias": it["pendencias"], "recibo": None, "erro": None, "ocorrencias": [], "enviado_em": None}
    if aceito:
        return {**base, "situacao": "aceito", "recibo": aceito.recibo,
                "importado": aceito.situacao == "importado", "enviado_em": utc(aceito.enviado_em) if aceito.enviado_em else None}
    if envio and envio.situacao == "enviado":
        return {**base, "situacao": "enviado", "enviado_em": utc(envio.enviado_em) if envio.enviado_em else None}
    if envio and envio.situacao == "rejeitado":
        return {**base, "situacao": "rejeitado", "erro": envio.desc_resposta, "cd_resposta": envio.cd_resposta,
                "ocorrencias": _ocorr(envio.ocorrencias), "enviado_em": utc(envio.enviado_em) if envio.enviado_em else None}
    return {**base, "situacao": "pendente" if it["pendencias"] else "pronto"}


def _itens_com_pendencias(db: Session, e: Empresa, comp: date) -> list[dict]:
    itens = _itens(db, e, comp)
    for it in itens:
        try:
            it["montar"]()
            it["pendencias"] = []
        except ev.Pendencias as p:
            it["pendencias"] = p.itens
    return itens


def _liberados(estados: list[dict]) -> list[dict]:
    """Eventos que podem ir no próximo lote: prontos (ou rejeitados já corrigidos) cujos eventos
    de que dependem (ex.: S-1005 depende do S-1000) já foram aceitos."""
    aceitos = {x["tipo"] for x in estados if x["situacao"] == "aceito"}
    por_tipo: dict[str, list[dict]] = {}
    for x in estados:
        por_tipo.setdefault(x["tipo"], []).append(x)
    saida = []
    for x in estados:
        if x["situacao"] not in ("pronto", "rejeitado") or x["pendencias"]:
            continue
        deps = [t for t in envio.DEPENDE.get(x["tipo"], []) if t in por_tipo]
        if all(all(y["situacao"] == "aceito" for y in por_tipo[t]) for t in deps) and \
                all(t in aceitos for t in deps if t == "S-1000"):
            saida.append(x)
    return saida


SEM_EVENTOS = {2: 'Nenhum sócio com "Tem pró-labore?" = Sim', 3: "Nenhum pró-labore gerado nesta competência"}


def _fases_empresa(db: Session, e: Empresa, comp: date) -> dict:
    itens = _itens_com_pendencias(db, e, comp)
    todos = list(db.scalars(select(EsocialEvento).where(EsocialEvento.empresa_id == e.id).order_by(EsocialEvento.id)))
    por_chave: dict[tuple, list[EsocialEvento]] = {}
    for x in todos:
        por_chave.setdefault((x.tipo, x.referencia), []).append(x)
    lotes = list(db.scalars(select(EsocialLote).where(EsocialLote.empresa_id == e.id).order_by(EsocialLote.id.desc())))
    fases = {}
    for f in (1, 2, 3):
        estados = [_estado_item(it, por_chave.get((it["tipo"], it["referencia"][:60]), []))
                   for it in itens if envio.FASE_DO_TIPO.get(it["tipo"]) == f]
        n = {k: sum(1 for x in estados if x["situacao"] == k) for k in ("aceito", "enviado", "rejeitado", "pendente", "pronto")}
        lote = next((l for l in lotes if l.fase == f and (f != 3 or l.competencia == comp)), None)
        anterior = [fases[g]["status"] for g in range(1, f)]
        if not estados:
            st, txt = "sem_eventos", SEM_EVENTOS.get(f, "Nada a enviar")
        elif n["rejeitado"]:
            st, txt = "erro", f"{n['rejeitado']} evento(s) com erro no e-Social. Corrija e envie de novo."
        elif n["enviado"]:
            st, txt = "processando", f"{n['enviado']} evento(s) aguardando o processamento do e-Social"
            pendente = next((l for l in lotes if l.fase == f and l.situacao == "enviado" and l.erro_consulta), None)
            if pendente:
                st, txt = "erro", f"Falha ao consultar o retorno do lote {pendente.protocolo}: {pendente.erro_consulta}"
        elif n["aceito"] == len(estados):
            st, txt = "concluido", f"{n['aceito']} evento(s) aceito(s)"
        elif any(a not in ("concluido", "sem_eventos") for a in anterior):
            g = next(i + 1 for i, a in enumerate(anterior) if a not in ("concluido", "sem_eventos"))
            st, txt = "bloqueado", f"Aguardando a Fase {g} ser concluída"
        elif n["pendente"]:
            lib = _liberados(estados)
            st, txt = "pendente", f"{n['pendente']} evento(s) com cadastro incompleto"
            if lib:
                txt += "; já pode enviar: " + ", ".join(sorted({x['tipo'] for x in lib}))
        else:
            lib = _liberados(estados)
            if lib:
                st, txt = "pronto", f"{len(lib)} evento(s) pronto(s) para enviar: " + ", ".join(sorted({x['tipo'] for x in lib}))
            else:
                st, txt = "aguardando", "Aguardando o e-Social aceitar os eventos anteriores"
        pode = st in ("pronto", "erro", "pendente") and bool(_liberados(estados))
        fases[f] = {"status": st, "texto": txt, "contagem": n, "eventos": estados, "pode_enviar": pode,
                    "lote": None if not lote else {
                        "id": lote.id, "protocolo": lote.protocolo, "situacao": lote.situacao,
                        "cd_resposta": lote.cd_resposta, "desc_resposta": lote.desc_resposta,
                        "ocorrencias": _ocorr(lote.ocorrencias), "eventos": lote.eventos,
                        "enviado_em": utc(lote.enviado_em), "erro_consulta": lote.erro_consulta,
                        "consultado_em": utc(lote.consultado_em) if lote.consultado_em else None}}
    return fases


@router.get("/fases")
def acompanhamento_fases(competencia: str, empresa_id: int | None = None, db: Session = Depends(get_db)):
    """Quadros do envio ao e-Social: status das 3 fases de cada empresa na competência."""
    comp = _comp(competencia)
    q = select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp)).order_by(Empresa.codigo, Empresa.razao_social)
    if empresa_id:
        q = q.where(Empresa.id == empresa_id)
    empresas = []
    for e in db.scalars(q):
        cert = _certificado(db, e)
        empresas.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                         "certificado": cert.descricao if cert else None,
                         "certificado_ok": esocial_config.certificado_valido(cert),
                         "fases": _fases_empresa(db, e, comp)})
    return {"competencia": competencia, "config": esocial_config.ler(db),
            "fases": [{"fase": f, "titulo": t, "subtitulo": s, "eventos": tipos} for f, (t, s, tipos) in envio.FASES.items()],
            "empresas": empresas}


def cliente_envio(ssl_ctx, ambiente: int) -> envio.ClienteEnvio:
    """Ponto único de criação do cliente (os testes trocam por um transporte simulado)."""
    return envio.ClienteEnvio(ssl_ctx, ambiente)


def _conexao(db: Session, e: Empresa):
    cert = _certificado(db, e)
    if cert is None:
        raise HTTPException(400, "Sem certificado para transmitir: escolha o certificado do escritório em "
                                 "Configurações > e-Social ou cadastre o da empresa")
    if not esocial_config.certificado_valido(cert):
        raise HTTPException(400, f"O certificado {cert.descricao} está vencido")
    pfx, senha = decifra(cert.pfx_cripto), decifra(cert.senha_cripto).decode()
    doc = "".join(ch for ch in (cert.documento or "") if ch.isdigit())
    if len(doc) not in (11, 14):
        raise HTTPException(400, f"O certificado {cert.descricao} não tem CNPJ/CPF do titular (transmissor)")
    return contexto_ssl(pfx, senha), pem_chave_e_cert(pfx, senha), doc


def _enviar_fase(db: Session, e: Empresa, comp: date, fase: int) -> dict:
    import json
    estado = _fases_empresa(db, e, comp)
    st = estado[fase]
    if st["status"] in ("bloqueado", "sem_eventos", "concluido", "processando"):
        raise HTTPException(400, st["texto"])
    liberados = {(x["tipo"], x["referencia"]) for x in _liberados(st["eventos"])}
    if not liberados:
        raise HTTPException(400, "Nenhum evento liberado para enviar: complete o cadastro (pendências) ou aguarde "
                                 "o e-Social aceitar os eventos anteriores")
    ssl_ctx, (chave, cert_pem), transmissor = _conexao(db, e)
    amb = _amb(db)
    novos: list[tuple[EsocialEvento, bytes]] = []
    for seq, it in enumerate(_itens(db, e, comp), start=1):
        if (it["tipo"], it["referencia"]) not in liberados:
            continue
        evt: ev.Evento = it["montar"](seq)
        xml = assinar(evt.xml, chave, cert_pem)
        x = EsocialEvento(empresa_id=e.id, tipo=evt.tipo, referencia=it["referencia"][:60], descricao=it["descricao"][:200],
                          competencia=evt.competencia, id_evento=evt.id_evento, xml=xml.decode(), assinado=True)
        db.add(x)
        novos.append((x, xml))
    return _transmitir(db, e, comp, fase, novos, ssl_ctx, transmissor, amb)


def _transmitir(db: Session, e: Empresa, comp: date, fase: int, novos: list[tuple[EsocialEvento, bytes]],
                ssl_ctx, transmissor: str, amb: int) -> dict:
    """Envia os eventos já assinados (lotes de até 50) e registra o lote e a situação de cada evento."""
    import json
    grupo = envio.GRUPO[novos[0][0].tipo]
    cli = cliente_envio(ssl_ctx, amb)
    agora = datetime.now(timezone.utc)
    protocolos, erros = [], []
    try:
        for i in range(0, len(novos), envio.MAX_EVENTOS):
            parte = novos[i:i + envio.MAX_EVENTOS]
            lote = EsocialLote(empresa_id=e.id, fase=fase, grupo=grupo, competencia=comp if fase >= 3 else None,
                               ambiente=amb, eventos=len(parte), enviado_em=agora)
            db.add(lote)
            db.flush()
            try:
                r = cli.enviar(grupo, ev.raiz(e.cnpj), transmissor, [(x.id_evento, xml) for x, xml in parte])
                cd, desc, oc, prot = r.cd_resposta, r.desc_resposta, r.ocorrencias, r.protocolo
            except envio.ErroEnvio as ex:
                cd, desc, oc, prot = None, str(ex), [], None
            lote.cd_resposta, lote.desc_resposta, lote.ocorrencias = cd, desc, envio.ocorrencias_json(oc)
            lote.protocolo = prot
            ok = cd == "201" and prot
            lote.situacao = "enviado" if ok else "erro"
            for x, _ in parte:
                x.lote_id, x.enviado_em = lote.id, agora
                if ok:
                    x.situacao = "enviado"
                else:
                    x.situacao, x.cd_resposta = "rejeitado", cd
                    x.desc_resposta = f"Lote recusado pelo e-Social: {desc}" if cd else desc
                    x.ocorrencias = json.dumps(oc, ensure_ascii=False) if oc else None
            if ok:
                protocolos.append(prot)
            else:
                erros.append(f"{cd} - {desc}" if cd else desc)
    finally:
        cli.close()
    db.commit()
    if erros:
        return {"ok": False, "mensagem": "Lote recusado: " + "; ".join(erros), "protocolos": protocolos, "eventos": len(novos)}
    return {"ok": True, "mensagem": f"{len(novos)} evento(s) enviado(s). Protocolo {', '.join(protocolos)}. "
                                    "Consulte o retorno em alguns segundos.", "protocolos": protocolos, "eventos": len(novos)}


class PedidoEnvio(BaseModel):
    competencia: str
    empresas: list[int]


@router.post("/fases/{fase}/enviar")
def enviar_fase(fase: int, d: PedidoEnvio, db: Session = Depends(get_db)):
    """Gera, assina e envia ao e-Social os eventos liberados da fase, empresa por empresa."""
    if fase not in envio.FASES:
        raise HTTPException(404, "Fase inexistente")
    comp = _comp(d.competencia)
    resultados = []
    for eid in d.empresas:
        e = db.get(Empresa, eid)
        if not e:
            continue
        try:
            r = _enviar_fase(db, e, comp, fase)
        except HTTPException as ex:
            db.rollback()
            r = {"ok": False, "mensagem": str(ex.detail)}
        resultados.append({"empresa_id": e.id, "razao_social": e.razao_social, **r})
    return {"enviados": sum(1 for r in resultados if r["ok"]), "erros": sum(1 for r in resultados if not r["ok"]),
            "resultados": resultados}


def _consultar_lote(db: Session, lote: EsocialLote, cli: envio.ClienteEnvio) -> str:
    import json
    agora = datetime.now(timezone.utc)
    lote.consultado_em = agora
    try:
        r = cli.consultar(lote.protocolo)
    except envio.ErroEnvio as ex:
        lote.erro_consulta = str(ex)[:2000]
        raise
    lote.erro_consulta = None
    if r.aguardando:
        return "aguardando"
    lote.cd_resposta, lote.desc_resposta = r.cd_resposta, r.desc_resposta
    lote.ocorrencias = envio.ocorrencias_json(r.ocorrencias)
    evts = list(db.scalars(select(EsocialEvento).where(EsocialEvento.lote_id == lote.id)))
    if r.cd_resposta not in envio.LOTE_OK:
        lote.situacao = "erro"
        for x in evts:
            x.situacao, x.cd_resposta, x.processado_em = "rejeitado", r.cd_resposta, agora
            x.desc_resposta = f"Lote com erro no e-Social: {r.cd_resposta} - {r.desc_resposta}"
            x.ocorrencias = envio.ocorrencias_json(r.ocorrencias)
        return "erro"
    lote.situacao = "processado"
    por_id = {x.id_evento: x for x in evts}
    for rv in r.eventos:
        x = por_id.pop(rv.id_evento, None)
        if not x:
            continue
        x.processado_em, x.cd_resposta, x.desc_resposta = agora, rv.cd_resposta, rv.desc_resposta
        x.ocorrencias = json.dumps(rv.ocorrencias, ensure_ascii=False) if rv.ocorrencias else None
        if rv.aceito:
            x.situacao, x.recibo = "aceito", rv.recibo
        else:
            x.situacao = "rejeitado"
    for x in por_id.values():  # o e-Social não devolveu o retorno deste evento
        x.situacao, x.processado_em = "rejeitado", agora
        x.desc_resposta = "O e-Social processou o lote, mas não devolveu o retorno deste evento. Envie de novo."
    return "processado"


class PedidoConsulta(BaseModel):
    empresas: list[int] | None = None


@router.post("/fases/consultar")
def consultar_retornos(d: PedidoConsulta, db: Session = Depends(get_db)):
    """Consulta no e-Social o retorno dos lotes enviados que ainda aguardam processamento."""
    q = select(EsocialLote).where(EsocialLote.situacao == "enviado", EsocialLote.protocolo.is_not(None))
    if d.empresas:
        q = q.where(EsocialLote.empresa_id.in_(d.empresas))
    lotes = list(db.scalars(q.order_by(EsocialLote.id)))
    cont = {"processado": 0, "aguardando": 0, "erro": 0}
    mensagens = []
    clientes: dict[tuple, envio.ClienteEnvio] = {}
    try:
        for lote in lotes:
            e = db.get(Empresa, lote.empresa_id)
            try:
                chave = (e.id if e.certificado is not None else 0, lote.ambiente)
                if chave not in clientes:
                    ssl_ctx, _, _ = _conexao(db, e)
                    clientes[chave] = cliente_envio(ssl_ctx, lote.ambiente)
                cont[_consultar_lote(db, lote, clientes[chave])] += 1
            except (HTTPException, envio.ErroEnvio) as ex:
                cont["erro"] += 1
                mensagens.append(f"{e.razao_social}: {getattr(ex, 'detail', None) or ex}")
            db.commit()
    finally:
        for c in clientes.values():
            c.close()
    fechados = processar_fechamentos_agendados(db)  # v0.17.0
    return {"lotes": len(lotes), **cont, "mensagens": mensagens, "fechamentos": fechados}


# ======================= Radar e-Social e fechamento S-1299 (v0.16.0) =======================
def _agrega(estados: list[dict]) -> str:
    """Situação de uma coluna do Radar a partir dos eventos dela (um por sócio)."""
    if not estados:
        return "sem"
    sit = {x["situacao"] for x in estados}
    if "rejeitado" in sit:
        return "rejeitado"
    if "enviado" in sit:
        return "enviado"
    if sit == {"aceito"}:
        return "aceito"
    return "nao_enviado"


def _prazo_fechamento(comp: date) -> date:
    """S-1299 e DCTFWeb: até o dia 15 do mês seguinte ao da competência."""
    return date(comp.year + comp.month // 12, comp.month % 12 + 1, 15)


def _situacao_fechamento(db: Session, e: Empresa, comp: date) -> dict:
    """Tudo o que o Radar e o fechamento precisam saber da empresa na competência."""
    itens = _itens_com_pendencias(db, e, comp)
    todos = list(db.scalars(select(EsocialEvento).where(EsocialEvento.empresa_id == e.id).order_by(EsocialEvento.id)))
    por_chave: dict[tuple, list[EsocialEvento]] = {}
    for x in todos:
        por_chave.setdefault((x.tipo, x.referencia), []).append(x)
    est = {t: [_estado_item(it, por_chave.get((it["tipo"], it["referencia"][:60]), []))
               for it in itens if it["tipo"] == t] for t in ("S-1200", "S-1210")}
    # v0.16.1: o S-1000 enviado por outro sistema conta como feito quando o empregador já tem eventos
    # importados do e-Social (Importar XML ou Buscar no e-Social trazem S-1005/S-1010/S-1020 que só
    # existem lá com o S-1000 aceito)
    s1000_ok = any(x.tipo == "S-1000" and x.situacao in ACEITOS for x in todos) or \
        any(x.situacao == "importado" for x in todos)
    fech = [x for x in por_chave.get(("S-1299", f"{comp:%Y-%m}"), []) if x.situacao in ("enviado", "aceito", "rejeitado")]
    ultimo = fech[-1] if fech else None
    socios_pl = [s for s in e.socios if s.tem_pro_labore]
    tem_pl = bool(db.scalar(select(ProLabore.id).where(ProLabore.empresa_id == e.id, ProLabore.competencia == comp).limit(1)))
    return {"estados": est, "s1000_ok": s1000_ok, "ultimo": ultimo, "socios_pl": socios_pl, "tem_pl": tem_pl,
            "tem_remun": bool(est["S-1200"]), "tem_pgtos": bool(est["S-1210"])}


def regra_fechamento(e: Empresa, comp: date, sit: dict, hoje: date | None = None) -> str | None:
    """Motivo que impede o S-1299 da competência, ou None se pode fechar.

    Regras (MOS S-1.3, S-1299):
    1. não se fecha período futuro;
    2. o empregador precisa estar no e-Social (S-1000 aceito);
    3. sócio com pró-labore e nenhum pró-labore gerado no mês: gerar antes (senão o fechamento
       iria "sem movimento" com remuneração devida);
    4. todo S-1200 da competência e todo S-1210 com pagamento no mês aceitos pelo e-Social
       (evtRemun/evtPgtos = S exigem os eventos no período);
    5. não fechar de novo um período já fechado ou com fechamento aguardando o retorno.
    """
    hoje = hoje or date.today()
    if comp > date(hoje.year, hoje.month, 1):
        return "Competência futura: só dá para fechar a partir do próprio mês"
    if not sit["s1000_ok"]:
        return ("Empresa sem o S-1000 aceito no sistema. Envie na Fase 1 (Eventos e-Social) ou, se ele já foi "
                "enviado por outro sistema, use Buscar no e-Social / Importar XML em Eventos e-Social")
    u = sit["ultimo"]
    if u is not None and u.situacao == "aceito":
        return "Competência já fechada no e-Social"
    if u is not None and u.situacao == "enviado":
        return "Fechamento enviado, aguardando o retorno do e-Social (Consultar retornos)"
    if sit["socios_pl"] and not sit["tem_pl"]:
        return f"Calcule o pró-labore de {comp:%m/%Y} antes de fechar (Cálculo Folha)"
    faltam = [f"{x['tipo']} {x['descricao']}" for t in ("S-1200", "S-1210") for x in sit["estados"][t]
              if x["situacao"] != "aceito"]
    if faltam:
        return "Envie e aguarde o e-Social aceitar antes de fechar: " + "; ".join(faltam)
    return None


def _celula(status: str, texto: str, eventos: list[dict] | None = None) -> dict:
    return {"status": status, "texto": texto, "eventos": eventos or []}


TEXTO_COLUNA = {"sem": "Sem evento nesta competência", "aceito": "Aceito pelo e-Social", "enviado": "Enviado, aguardando o retorno",
                "rejeitado": "Rejeitado pelo e-Social: corrija e envie de novo", "nao_enviado": "Ainda não enviado"}


def linha_radar(db: Session, e: Empresa, comp: date, hoje: date, prazo: date, sit: dict | None = None) -> dict:
    """Colunas do Radar e-Social de uma empresa (S-1200, S-1210, S-1299 e DCTFWeb) e se pode fechar."""
    sit = sit or _situacao_fechamento(db, e, comp)
    cols = {}
    for t in ("S-1200", "S-1210"):
        st = _agrega(sit["estados"][t])
        cols[t] = _celula(st, TEXTO_COLUNA[st], sit["estados"][t])
    u = sit["ultimo"]
    motivo = regra_fechamento(e, comp, sit, hoje)
    u_json = None
    if u is not None:
        u_json = {"situacao": u.situacao, "recibo": u.recibo, "erro": u.desc_resposta if u.situacao == "rejeitado" else None,
                  "cd_resposta": u.cd_resposta, "ocorrencias": _ocorr(u.ocorrencias), "trans_dctfweb": bool(u.trans_dctfweb),
                  "enviado_em": utc(u.enviado_em) if u.enviado_em else None,
                  "descricao": f"Fechamento {comp:%m/%Y}", "tipo": "S-1299", "referencia": f"{comp:%Y-%m}"}
    if u is None:
        st1299 = "aberto"
        txt = "Aberto: pronto para fechar" if not motivo else f"Aberto. {motivo}"
        if hoje > prazo:
            st1299, txt = "atrasado", f"Prazo vencido em {prazo:%d/%m/%Y}. " + (motivo or "Pronto para fechar")
    else:
        st1299 = {"aceito": "aceito", "enviado": "enviado", "rejeitado": "rejeitado"}[u.situacao]
        txt = {"aceito": "Competência fechada" + (f" · recibo {u.recibo}" if u.recibo else ""),
               "enviado": "Fechamento enviado, aguardando o retorno",
               "rejeitado": f"Fechamento rejeitado: {u.desc_resposta or ''}"}[u.situacao]
    if u is None and fechamento_agendado(db, e.id, comp) is not None:
        txt = "Fechamento automático agendado: vai quando o e-Social aceitar a remuneração e o pagamento"
    cols["S-1299"] = _celula(st1299, txt, [u_json] if u_json else [])
    if u is not None and u.situacao == "aceito":
        dctf = _celula("transmitida", "Transmissão pedida no fechamento (transDCTFWeb): a Receita transmite a DCTFWeb") \
            if u.trans_dctfweb else _celula("em_andamento", "DCTFWeb em andamento: o fechamento foi sem a transmissão; "
                                                            "transmita no sistema DCTFWeb (e-CAC)")
    elif u is not None and u.situacao == "enviado" and u.trans_dctfweb:
        dctf = _celula("enviado", "Será transmitida quando o e-Social aceitar o fechamento")
    else:
        dctf = _celula("sem", "Ainda não transmitida: vai junto com o fechamento se marcar \"Transmitir a DCTFWeb\"")
    # v0.17.5: multa por atraso (MAED) da DCTFWeb: transmitida (no fechamento) depois do prazo
    prazo_d = prazo_dctfweb(comp)
    dctf["prazo"] = prazo_d.isoformat()
    dctf["multa_atraso"] = False
    if dctf["status"] == "transmitida":
        quando = utc(u.processado_em or u.enviado_em) if (u.processado_em or u.enviado_em) else None
        if quando:
            dia = quando.astimezone(timezone(timedelta(hours=-3))).date()
            dctf["transmitida_em"] = dia.isoformat()
            if dia > prazo_d:
                dctf["multa_atraso"] = True
                dctf["texto"] += f". Transmitida em {dia:%d/%m/%Y}, depois do prazo ({prazo_d:%d/%m/%Y}): gera multa por atraso (MAED)"
    cols["DCTFWEB"] = dctf
    return {"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
            "colunas": cols, "pode_fechar": motivo is None, "motivo": motivo,
            "dctfweb_obrigatoria": ev.trans_dctfweb_obrigatorio(e, comp),
            "sem_movimento": not sit["tem_remun"] and not sit["tem_pgtos"]}


@router.get("/radar")
def radar_esocial(competencia: str, db: Session = Depends(get_db)):
    """Radar e-Social: uma linha por empresa com S-1200, S-1210, S-1299 e DCTFWeb da competência."""
    comp = _comp(competencia)
    hoje = date.today()
    prazo = _prazo_fechamento(comp)
    q = select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp)).order_by(Empresa.codigo, Empresa.razao_social)
    linhas = [linha_radar(db, e, comp, hoje, prazo) for e in db.scalars(q)]
    return {"competencia": competencia, "prazo": prazo.isoformat(), "config": esocial_config.ler(db), "empresas": linhas}


# ---- v0.17.0: fechamento automático (Cálculo Folha > Enviar eventos) ----
CHAVE_FECHAMENTO_AUTO = "fechamento_automatico"


def _agenda(db: Session) -> dict:
    import json
    from ..services import configuracoes
    try:
        return json.loads(configuracoes.ler(db, CHAVE_FECHAMENTO_AUTO) or "{}")
    except ValueError:
        return {}


def _gravar_agenda(db: Session, ag: dict):
    import json
    from ..services import configuracoes
    configuracoes.gravar(db, CHAVE_FECHAMENTO_AUTO, json.dumps(ag))


def fechamento_agendado(db: Session, eid: int, comp: date) -> bool | None:
    """None = sem agendamento; True/False = agendado, com ou sem a DCTFWeb."""
    return _agenda(db).get(f"{eid}|{comp:%Y-%m}")


def agendar_fechamento(db: Session, eid: int, comp: date, dctfweb: bool | None):
    ag = _agenda(db)
    chave = f"{eid}|{comp:%Y-%m}"
    if dctfweb is None:
        ag.pop(chave, None)
    else:
        ag[chave] = bool(dctfweb)
    _gravar_agenda(db, ag)


def processar_fechamentos_agendados(db: Session) -> list[str]:
    """Depois de consultar os retornos: fecha (S-1299) as competências agendadas cujos S-1200 e S-1210
    já foram aceitos. Se algum foi rejeitado, desfaz o agendamento e avisa."""
    msgs = []
    for chave, dctf in list(_agenda(db).items()):
        eid, mes = chave.split("|")
        e = db.get(Empresa, int(eid))
        comp = _comp(mes)
        if not e:
            agendar_fechamento(db, int(eid), comp, None)
            continue
        sit = _situacao_fechamento(db, e, comp)
        estados = [x["situacao"] for t in ("S-1200", "S-1210") for x in sit["estados"][t]]
        if "enviado" in estados:
            continue  # ainda processando
        agendar_fechamento(db, e.id, comp, None)
        db.commit()
        if "rejeitado" in estados:
            msgs.append(f"{e.razao_social}: fechamento de {comp:%m/%Y} cancelado, há remuneração ou pagamento rejeitado")
            continue
        try:
            r = _fechar(db, e, comp, dctf)
            msgs.append(f"{e.razao_social}: {r['mensagem']}")
        except HTTPException as ex:
            db.rollback()
            msgs.append(f"{e.razao_social}: fechamento de {comp:%m/%Y} não enviado: {ex.detail}")
    db.commit()
    return msgs


class PedidoFechamento(BaseModel):
    competencia: str
    empresas: list[int]
    transmitir_dctfweb: bool = False


def _fechar(db: Session, e: Empresa, comp: date, dctfweb: bool) -> dict:
    sit = _situacao_fechamento(db, e, comp)
    motivo = regra_fechamento(e, comp, sit)
    if motivo:
        raise HTTPException(400, motivo)
    ssl_ctx, (chave, cert_pem), transmissor = _conexao(db, e)
    amb = _amb(db)
    trans = dctfweb or ev.trans_dctfweb_obrigatorio(e, comp)
    evt = ev.s1299(e, comp, sit["tem_remun"], sit["tem_pgtos"], amb, 1, trans_dctfweb=trans)
    xml = assinar(evt.xml, chave, cert_pem)
    x = EsocialEvento(empresa_id=e.id, tipo="S-1299", referencia=f"{comp:%Y-%m}", descricao=f"Fechamento {comp:%m/%Y}",
                      competencia=comp, id_evento=evt.id_evento, xml=xml.decode(), assinado=True,
                      trans_dctfweb=trans and comp >= ev.INICIO_TRANS_DCTFWEB)
    db.add(x)
    r = _transmitir(db, e, comp, envio.FASE_FECHAMENTO, [(x, xml)], ssl_ctx, transmissor, amb)
    if r["ok"]:
        r["mensagem"] = ("Fechamento enviado" + (" com a transmissão da DCTFWeb" if x.trans_dctfweb else "")
                         + f". Protocolo {', '.join(r['protocolos'])}. Consulte o retorno em alguns segundos.")
    return r


@router.post("/fechamento")
def fechar_esocial(d: PedidoFechamento, db: Session = Depends(get_db)):
    """Fecha os eventos periódicos (S-1299) das empresas escolhidas; opcionalmente já pede a
    transmissão da DCTFWeb (transDCTFWeb = S)."""
    comp = _comp(d.competencia)
    resultados = []
    for eid in d.empresas:
        e = db.get(Empresa, eid)
        if not e:
            continue
        try:
            r = _fechar(db, e, comp, d.transmitir_dctfweb)
        except HTTPException as ex:
            db.rollback()
            r = {"ok": False, "mensagem": str(ex.detail)}
        resultados.append({"empresa_id": e.id, "razao_social": e.razao_social, **r})
    return {"enviados": sum(1 for r in resultados if r["ok"]), "erros": sum(1 for r in resultados if not r["ok"]),
            "resultados": resultados}
