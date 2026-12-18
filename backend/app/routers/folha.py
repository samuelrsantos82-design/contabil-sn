"""v0.17.0: Trabalhista > Cadastro Pró-labore (dados do pró-labore de cada sócio e status do S-2300)
e Cálculo Folha (cálculo do mês, envio de S-1200/S-1210/S-1299 com a opção da DCTFWeb, holerite em PDF,
recibo e DARF da DCTFWeb e download em lote)."""
import base64
import io
import re
import zipfile
from datetime import date
from decimal import Decimal
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (DocumentoDctfweb, Empresa, EmpresaSocio, EsocialEvento, EsocialRubrica, ProLabore,
                      na_competencia, utc)
from ..security import usuario_atual
from ..services.datas_pagamento import PADRAO, REGRAS, data_pagamento
from ..services import esocial_eventos as ev
from ..services.holerite import DadosHolerite, holerite
from ..services.integra_contador import ErroIntegra
from ..services.prolabore import calcular
from ..services.tabelas_calculo import parametros as parametros_tabela
from . import trabalhista as tb

router = APIRouter(prefix="/api/trabalhista", tags=["folha"], dependencies=[Depends(usuario_atual)])

TIPOS_DOC = {"holerite": "Holerite", "recibo": "Recibo DCTFWeb", "darf": "DARF DCTFWeb"}


def _mes(d: date | None) -> date | None:
    return date(d.year, d.month, 1) if d else None


def inicio_ok(s: EmpresaSocio, comp: date) -> bool:
    """O sócio entra no cálculo a partir do mês do Início do pró-labore."""
    return bool(s.esocial_inicio) and _mes(s.esocial_inicio) <= comp


def _status_s2300(db: Session, e: Empresa, s: EmpresaSocio) -> dict:
    ref = s.cpf or s.nome
    evts = list(db.scalars(select(EsocialEvento).where(EsocialEvento.empresa_id == e.id, EsocialEvento.tipo == "S-2300",
                                                       EsocialEvento.referencia == ref[:60]).order_by(EsocialEvento.id)))
    it = {"tipo": "S-2300", "referencia": ref, "descricao": f"Início TSVE - {s.nome}", "pendencias": ev.pendencias_socio(e, s)}
    st = tb._estado_item(it, evts)
    # v0.17.3: qual XML foi enviado por último (para conferir a versão do sistema que o gerou e o conteúdo)
    ultimo = next((x for x in reversed(evts) if x.situacao in ("enviado", "aceito", "rejeitado")), None)
    st["xml_id"] = ultimo.id if ultimo else None
    m = re.search(r"<verProc>([^<]*)</verProc>", ultimo.xml or "") if ultimo else None
    st["versao"] = m.group(1) if m else None
    st["com_local_trabalho"] = bool(ultimo and "<localTrabGeral>" in (ultimo.xml or ""))
    return st


# ======================= Cadastro Pró-labore =======================
@router.get("/pro-labore/cadastro")
def cadastro(db: Session = Depends(get_db)):
    """Sócios com "Tem pró-labore?" = Sim nas empresas ativas, com os dados do pró-labore e o status do S-2300."""
    q = (select(EmpresaSocio, Empresa).join(Empresa, Empresa.id == EmpresaSocio.empresa_id)
         .where(EmpresaSocio.tem_pro_labore.is_(True), Empresa.ativa.is_(True))
         .order_by(Empresa.codigo, Empresa.razao_social, EmpresaSocio.ordem))
    linhas = []
    for s, e in db.execute(q):
        ult = db.scalar(select(ProLabore.competencia).where(ProLabore.empresa_id == e.id, ProLabore.cpf == s.cpf)
                        .order_by(ProLabore.competencia.desc()).limit(1)) if s.cpf else None
        linhas.append({
            "empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
            "socio_id": s.id, "socio": s.nome, "cpf": s.cpf,
            "valor": str(s.valor_pro_labore) if s.valor_pro_labore else None,
            "inicio": s.esocial_inicio.isoformat() if s.esocial_inicio else None,
            "categoria": s.esocial_categoria or "723", "dependentes": s.dependentes_irrf or 0,
            "matricula": s.esocial_matricula, "cbo": s.cbo, "cargo": s.cargo,
            "pagamento_pro_labore": s.pagamento_pro_labore or PADRAO, "pagamento_lucros": s.pagamento_lucros or PADRAO,
            "ultima_competencia": ult.strftime("%Y-%m") if ult else None,
            "s2300": _status_s2300(db, e, s),
        })
    return {"linhas": linhas, "categorias": ev.CATEGORIAS, "regras_pagamento": REGRAS}


class DadosCadastro(BaseModel):
    valor: Decimal
    inicio: date
    categoria: str = "723"
    dependentes: int = 0
    matricula: str | None = None
    cbo: str | None = None
    cargo: str | None = None
    pagamento_pro_labore: str = PADRAO
    pagamento_lucros: str = PADRAO


def validar_cadastro(d: DadosCadastro) -> dict:
    if d.valor is None or d.valor <= 0:
        raise HTTPException(400, "Informe o valor do pró-labore (maior que zero)")
    if d.valor.as_tuple().exponent < -2:
        raise HTTPException(400, "Valor do pró-labore com no máximo 2 casas decimais")
    if d.categoria not in ev.CATEGORIAS:
        raise HTTPException(400, "Categoria inválida (721, 722 ou 723)")
    if not 0 <= d.dependentes <= 99:
        raise HTTPException(400, "Dependentes de IR: de 0 a 99")
    cbo = re.sub(r"\D", "", d.cbo or "")
    if cbo and len(cbo) != 6:
        raise HTTPException(400, "CBO deve ter 6 dígitos")
    if d.inicio > date.today().replace(year=date.today().year + 1):
        raise HTTPException(400, "Início do pró-labore muito no futuro")
    if d.pagamento_pro_labore not in REGRAS or d.pagamento_lucros not in REGRAS:
        raise HTTPException(400, "Data de pagamento inválida: último dia da competência ou 5º dia útil do mês seguinte")
    mat = (d.matricula or "").strip()
    if len(mat) > 30:
        raise HTTPException(400, "Matrícula com no máximo 30 caracteres")
    return {"valor_pro_labore": d.valor, "esocial_inicio": d.inicio, "esocial_categoria": d.categoria,
            "dependentes_irrf": d.dependentes, "esocial_matricula": mat or None, "cbo": cbo or None,
            "cargo": (d.cargo or "").strip()[:100] or None,
            "pagamento_pro_labore": d.pagamento_pro_labore, "pagamento_lucros": d.pagamento_lucros}


@router.put("/pro-labore/socio/{sid}")
def salvar_cadastro(sid: int, d: DadosCadastro, db: Session = Depends(get_db)):
    s = db.get(EmpresaSocio, sid)
    if not s or not s.tem_pro_labore:
        raise HTTPException(404, 'Sócio não encontrado ou sem "Tem pró-labore?" = Sim no Quadro Societário')
    campos = validar_cadastro(d)
    e = db.get(Empresa, s.empresa_id)
    st = _status_s2300(db, e, s)
    if st["situacao"] in ("aceito", "enviado") and s.esocial_inicio and s.esocial_inicio != d.inicio:
        raise HTTPException(400, f"O S-2300 deste sócio já foi {'aceito' if st['situacao'] == 'aceito' else 'enviado'} "
                                 f"com início em {s.esocial_inicio:%d/%m/%Y}: a data de início não pode mudar aqui")
    for k, v in campos.items():
        setattr(s, k, v)
    db.commit()
    return {"ok": True, "s2300": _status_s2300(db, e, s)}


class PedidoEmpresas(BaseModel):
    empresas: list[int]


@router.post("/pro-labore/s2300/enviar")
def enviar_s2300(d: PedidoEmpresas, db: Session = Depends(get_db)):
    """Envia o S-2300 (Fase 2) dos sócios das empresas escolhidas."""
    comp = date.today().replace(day=1)
    res = []
    for eid in d.empresas:
        e = db.get(Empresa, eid)
        if not e:
            continue
        try:
            r = tb._enviar_fase(db, e, comp, 2)
        except HTTPException as ex:
            db.rollback()
            r = {"ok": False, "mensagem": str(ex.detail)}
        res.append({"empresa_id": e.id, "razao_social": e.razao_social, **r})
    return {"enviados": sum(1 for r in res if r["ok"]), "erros": sum(1 for r in res if not r["ok"]), "resultados": res}


# ======================= Cálculo Folha =======================
def _docs_dctf(db: Session, eid: int, comp: date) -> dict:
    return {t: utc(o) for t, o in db.execute(select(DocumentoDctfweb.tipo, DocumentoDctfweb.obtido_em).where(
        DocumentoDctfweb.empresa_id == eid, DocumentoDctfweb.competencia == comp))}


def _evt(estados: list[dict], ref: str) -> dict | None:
    return next((x for x in estados if x["referencia"] == ref), None)


@router.get("/folha")
def folha(competencia: str, db: Session = Depends(get_db)):
    """Folha do pró-labore da competência: um sócio por linha (só a partir do Início do pró-labore), com o
    cálculo, o status dos eventos do e-Social e os documentos."""
    comp = tb._comp(competencia)
    hoje = date.today()
    prazo = tb._prazo_fechamento(comp)
    params = parametros_tabela(db, comp)
    q = select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp)).order_by(Empresa.codigo, Empresa.razao_social)
    linhas, sem_inicio, futuros = [], [], 0
    for e in db.scalars(q):
        socios = [s for s in e.socios if s.tem_pro_labore]
        if not socios:
            continue
        validos = []
        for s in socios:
            if not s.esocial_inicio:
                sem_inicio.append(f"{e.razao_social} - {s.nome}")
            elif inicio_ok(s, comp):
                validos.append(s)
            else:
                futuros += 1
        if not validos:
            continue
        sit = tb._situacao_fechamento(db, e, comp)
        radar = tb.linha_radar(db, e, comp, hoje, prazo, sit)
        pls = {p.cpf: p for p in db.scalars(select(ProLabore).where(ProLabore.empresa_id == e.id, ProLabore.competencia == comp))}
        docs = _docs_dctf(db, e.id, comp)
        for s in validos:
            p = pls.get(s.cpf)
            if p:
                calc = {"valor": str(p.valor), "inss": str(p.inss), "irrf": str(p.irrf), "liquido": str(p.liquido),
                        "data_pagamento": p.data_pagamento.isoformat() if p.data_pagamento else None, "avisos": []}
            elif s.valor_pro_labore:
                c = calcular(s.valor_pro_labore, comp, s.dependentes_irrf or 0, params)
                calc = {"valor": str(c.valor), "inss": str(c.inss), "irrf": str(c.irrf), "liquido": str(c.liquido),
                        "data_pagamento": data_pagamento(s.pagamento_pro_labore, comp).isoformat(), "avisos": c.avisos}
            else:
                calc = {"valor": None, "inss": None, "irrf": None, "liquido": None, "data_pagamento": None,
                        "avisos": ["Informe o valor no Cadastro Pró-labore"]}
            pag_ref = f"{s.cpf}/{comp:%Y-%m}"
            s1200 = _evt(sit["estados"]["S-1200"], pag_ref)
            s1210 = _evt(sit["estados"]["S-1210"], pag_ref)
            linhas.append({
                "empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                "socio_id": s.id, "socio": s.nome, "cpf": s.cpf, "dependentes": s.dependentes_irrf or 0,
                "calculado": bool(p), "pro_labore_id": p.id if p else None, **calc,
                "s1200": s1200, "s1210": s1210,
                "s1299": radar["colunas"]["S-1299"], "dctfweb": radar["colunas"]["DCTFWEB"],
                "pode_fechar": radar["pode_fechar"], "motivo": radar["motivo"],
                "dctfweb_obrigatoria": radar["dctfweb_obrigatoria"],
                "docs": {"holerite": bool(p), "recibo": docs.get("recibo"), "darf": docs.get("darf")},
            })
    return {"competencia": competencia, "prazo": prazo.isoformat(), "linhas": linhas, "sem_inicio": sem_inicio,
            "inicio_depois": futuros,
            "parametros": {"salario_minimo": str(params.salario_minimo), "teto_inss": str(params.teto_inss)}}


class PedidoCalculo(BaseModel):
    competencia: str
    socio_ids: list[int]
    data_pagamento: date | None = None


@router.post("/folha/calcular")
def calcular_folha(d: PedidoCalculo, db: Session = Depends(get_db)):
    """Calcula (grava) o pró-labore do mês dos sócios escolhidos. Regras: só a partir do Início do pró-labore
    e não recalcula quem já tem a remuneração (S-1200) enviada ou aceita no e-Social."""
    comp = tb._comp(d.competencia)
    ok_ids, erros = [], []
    for sid in d.socio_ids:
        s = db.get(EmpresaSocio, sid)
        if not s or not s.tem_pro_labore:
            erros.append(f"Sócio {sid}: sem pró-labore no Quadro Societário")
            continue
        if not inicio_ok(s, comp):
            erros.append(f"{s.nome}: o pró-labore começa em {s.esocial_inicio:%m/%Y}" if s.esocial_inicio
                         else f"{s.nome}: informe o Início do pró-labore no Cadastro Pró-labore")
            continue
        x = tb._ultimo_evento(db, s.empresa_id, "S-1200", f"{s.cpf}/{comp:%Y-%m}")
        envios = list(db.scalars(select(EsocialEvento.situacao).where(
            EsocialEvento.empresa_id == s.empresa_id, EsocialEvento.tipo == "S-1200",
            EsocialEvento.referencia == f"{s.cpf}/{comp:%Y-%m}", EsocialEvento.situacao.in_(("enviado", "aceito")))))
        if x is not None and envios:
            erros.append(f"{s.nome}: a remuneração de {comp:%m/%Y} já foi {'aceita' if 'aceito' in envios else 'enviada'} "
                         "no e-Social; o cálculo não pode mudar")
            continue
        ok_ids.append(sid)
    r = tb.gerar_pro_labore(tb.PedidoGerar(competencia=d.competencia, socio_ids=ok_ids, data_pagamento=d.data_pagamento), db) \
        if ok_ids else {"gerados": [], "erros": []}
    return {"gerados": r["gerados"], "erros": erros + r["erros"]}


class PedidoEnviar(BaseModel):
    competencia: str
    empresas: list[int]
    remuneracao: bool = True  # S-1200 e S-1210
    fechamento: bool = False  # S-1299
    dctfweb: bool = False  # transDCTFWeb no S-1299


@router.post("/folha/enviar")
def enviar_eventos(d: PedidoEnviar, db: Session = Depends(get_db)):
    """Envia os eventos periódicos das empresas escolhidas: remuneração e pagamento (S-1200/S-1210) e o
    fechamento (S-1299), com a opção de transmitir a DCTFWeb. Se o fechamento depende do retorno da
    remuneração e do pagamento, ele fica agendado e vai sozinho no Consultar retornos."""
    if not (d.remuneracao or d.fechamento):
        raise HTTPException(400, "Escolha ao menos um evento para enviar")
    comp = tb._comp(d.competencia)
    res = []
    for eid in d.empresas:
        e = db.get(Empresa, eid)
        if not e:
            continue
        etapas = []
        if d.remuneracao:
            st = tb._fases_empresa(db, e, comp)[3]
            if st["status"] == "concluido":
                etapas.append({"etapa": "Remuneração e pagamento", "ok": True, "mensagem": "Já aceitos pelo e-Social"})
            else:
                try:
                    r = tb._enviar_fase(db, e, comp, 3)
                    etapas.append({"etapa": "Remuneração e pagamento", "ok": r["ok"], "mensagem": r["mensagem"]})
                except HTTPException as ex:
                    db.rollback()
                    etapas.append({"etapa": "Remuneração e pagamento", "ok": False, "mensagem": str(ex.detail)})
        if d.fechamento:
            sit = tb._situacao_fechamento(db, e, comp)
            motivo = tb.regra_fechamento(e, comp, sit)
            pend = [x["situacao"] for t in ("S-1200", "S-1210") for x in sit["estados"][t] if x["situacao"] != "aceito"]
            if motivo is None:
                try:
                    r = tb._fechar(db, e, comp, d.dctfweb)
                    etapas.append({"etapa": "Fechamento", "ok": r["ok"], "mensagem": r["mensagem"]})
                except HTTPException as ex:
                    db.rollback()
                    etapas.append({"etapa": "Fechamento", "ok": False, "mensagem": str(ex.detail)})
            elif pend and all(x == "enviado" for x in pend) and sit["ultimo"] is None:
                tb.agendar_fechamento(db, e.id, comp, d.dctfweb)
                db.commit()
                etapas.append({"etapa": "Fechamento", "ok": True, "mensagem": (
                    "Agendado: o S-1299" + (" (com a DCTFWeb)" if d.dctfweb else "") + " vai sozinho quando o e-Social "
                    "aceitar a remuneração e o pagamento. Use Consultar retornos em alguns segundos.")})
            else:
                etapas.append({"etapa": "Fechamento", "ok": False, "mensagem": motivo})
        res.append({"empresa_id": e.id, "razao_social": e.razao_social, "codigo": e.codigo,
                    "ok": all(x["ok"] for x in etapas), "etapas": etapas})
    return {"resultados": res, "ok": sum(1 for r in res if r["ok"]), "erros": sum(1 for r in res if not r["ok"])}


# ======================= Documentos =======================
def _pdf_base64(dados) -> bytes | None:
    """O PDF do retorno do Integra Contador (PDFByteArrayBase64 ou outro campo com o base64)."""
    if isinstance(dados, list):
        dados = dados[0] if dados else None
    if isinstance(dados, str) and dados.strip():
        try:
            b = base64.b64decode(dados)
            return b if b[:4] == b"%PDF" else None
        except ValueError:
            return None
    if isinstance(dados, dict):
        for k, v in dados.items():
            if "pdf" in k.lower() and isinstance(v, str):
                b = _pdf_base64(v)
                if b:
                    return b
        for v in dados.values():
            if isinstance(v, (dict, list)):
                b = _pdf_base64(v)
                if b:
                    return b
    return None


def cliente_integra(db: Session):
    from .apuracao import cliente_integra as cli
    return cli(db)


def obter_dctfweb(db: Session, e: Empresa, comp: date, tipo: str, cli_ref: list, atualizar: bool = False) -> bytes:
    """Recibo (CONSRECIBO32) ou DARF (GERARGUIA31) da DCTFWeb: o guardado ou o que a Receita devolver agora.
    O DARF não é emitido de novo enquanto houver um guardado (cada GERARGUIA31 emite um DARF)."""
    doc = db.scalar(select(DocumentoDctfweb).where(DocumentoDctfweb.empresa_id == e.id, DocumentoDctfweb.competencia == comp,
                                                   DocumentoDctfweb.tipo == tipo))
    if doc and (not atualizar or tipo == "darf"):
        return doc.conteudo
    if not cli_ref:
        cli_ref.append(cliente_integra(db))
    cli = cli_ref[0]
    try:
        resp = (cli.dctfweb_recibo if tipo == "recibo" else cli.dctfweb_darf)(e.cnpj, comp.year, comp.month)
    except ErroIntegra as ex:
        db.commit()  # guarda o registro do consumo
        raise HTTPException(502, f"{TIPOS_DOC[tipo]} de {comp:%m/%Y}: {ex}")
    pdf = _pdf_base64((resp or {}).get("dados"))
    if not pdf:
        db.commit()
        raise HTTPException(502, f"A Receita não devolveu o {TIPOS_DOC[tipo]} de {comp:%m/%Y} "
                                 "(a DCTFWeb já foi transmitida?)")
    if doc is None:
        doc = DocumentoDctfweb(empresa_id=e.id, competencia=comp, tipo=tipo, conteudo=pdf)
        db.add(doc)
    else:
        doc.conteudo = pdf
    db.commit()
    return pdf


def dados_holerite(db: Session, e: Empresa, p: ProLabore) -> DadosHolerite:
    s = db.get(EmpresaSocio, p.socio_id) if p.socio_id else None
    params = parametros_tabela(db, p.competencia)
    c = calcular(p.valor, p.competencia, (s.dependentes_irrf if s else 0) or 0, params)
    rub = {r.papel: r.codigo for r in db.scalars(select(EsocialRubrica).where(EsocialRubrica.papel.is_not(None)))}
    end = ", ".join(filter(None, [e.logradouro, e.numero, e.bairro, f"{e.municipio}/{e.uf}" if e.municipio else None]))
    return DadosHolerite(
        empresa=e.razao_social, cnpj=e.cnpj, endereco=end, socio=p.nome, cpf=p.cpf, cargo=s.cargo if s else None,
        cbo=s.cbo if s else None, categoria=(s.esocial_categoria if s else None) or "723", competencia=p.competencia,
        pagamento=p.data_pagamento, valor=p.valor, inss=p.inss, irrf=p.irrf, liquido=p.liquido,
        aliquota_inss=params.aliquota_inss * 100, base_inss=c.base_inss, base_irrf=c.base_irrf, deducao=c.deducao,
        reducao=c.reducao, dependentes=(s.dependentes_irrf if s else 0) or 0, rubricas=rub)


def _nome_limpo(t: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', " ", t).strip()


def nome_arquivo(e: Empresa, tipo: str, comp: date, socio: str | None = None) -> str:
    base = f"{e.codigo + ' - ' if e.codigo else ''}{e.razao_social}"
    extra = f" - {socio}" if socio else ""
    return _nome_limpo(f"{base} - {TIPOS_DOC[tipo]}{extra} {comp:%m-%Y}") + ".pdf"


def _holerites(db: Session, e: Empresa, comp: date, socio_id: int | None = None) -> list[tuple[str, bytes]]:
    q = select(ProLabore).where(ProLabore.empresa_id == e.id, ProLabore.competencia == comp)
    if socio_id:
        q = q.where(ProLabore.socio_id == socio_id)
    return [(nome_arquivo(e, "holerite", comp, p.nome), holerite(dados_holerite(db, e, p))) for p in db.scalars(q)]


@router.get("/folha/{eid}/{competencia}/{tipo}")
def abrir_documento(eid: int, competencia: str, tipo: str, socio_id: int | None = None, atualizar: bool = False,
                    db: Session = Depends(get_db)):
    if tipo not in TIPOS_DOC:
        raise HTTPException(404, "Documento inválido")
    e = tb._empresa(db, eid)
    comp = tb._comp(competencia)
    if tipo == "holerite":
        arqs = _holerites(db, e, comp, socio_id)
        if not arqs:
            raise HTTPException(400, f"Calcule a folha de {comp:%m/%Y} antes de gerar o holerite")
        nome, pdf = arqs[0]
    else:
        pdf = obter_dctfweb(db, e, comp, tipo, [], atualizar)
        nome = nome_arquivo(e, tipo, comp)
    return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(nome)}"})


class ItemBaixar(BaseModel):
    empresa_id: int
    competencia: str


class PedidoBaixar(BaseModel):
    itens: list[ItemBaixar]
    tipos: list[str]


@router.post("/folha/baixar")
def baixar(d: PedidoBaixar, db: Session = Depends(get_db)):
    """Holerites, recibos e DARF da DCTFWeb das empresas escolhidas, todos na mesma pasta (ZIP).
    Um arquivo só vem em PDF."""
    tipos = [t for t in TIPOS_DOC if t in set(d.tipos)]
    if not d.itens:
        raise HTTPException(400, "Selecione ao menos uma empresa")
    if not tipos:
        raise HTTPException(400, "Escolha ao menos um documento")
    arquivos, erros, cli_ref = [], [], []
    vistos = set()
    comps = sorted({i.competencia for i in d.itens})
    for it in d.itens:
        if (it.empresa_id, it.competencia) in vistos:
            continue
        vistos.add((it.empresa_id, it.competencia))
        e = tb._empresa(db, it.empresa_id)
        comp = tb._comp(it.competencia)
        for t in tipos:
            if t == "holerite":
                arqs = _holerites(db, e, comp)
                if not arqs:
                    erros.append(f"{e.codigo or '-'} - {e.razao_social}: folha de {comp:%m/%Y} não calculada (sem holerite)")
                arquivos += arqs
                continue
            try:
                arquivos.append((nome_arquivo(e, t, comp), obter_dctfweb(db, e, comp, t, cli_ref)))
            except HTTPException as ex:
                erros.append(f"{e.codigo or '-'} - {e.razao_social}: {ex.detail}")
    if not arquivos:
        raise HTTPException(502, "Nenhum documento foi baixado. " + " | ".join(erros[:5]))
    if len(arquivos) == 1 and not erros:
        nome, pdf = arquivos[0]
        return Response(pdf, media_type="application/pdf", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nome)}"})
    periodo = f"{tb._comp(comps[0]):%m-%Y}" if len(comps) == 1 else f"{comps[0]} a {comps[-1]}"
    pasta = f"Folha pró-labore {periodo}"
    buf = io.BytesIO()
    nomes = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, pdf in arquivos:
            base, n = nome, 2
            while nome in nomes:
                nome = base.replace(".pdf", f" ({n}).pdf")
                n += 1
            nomes.add(nome)
            z.writestr(f"{pasta}/{nome}", pdf)
        if erros:
            z.writestr(f"{pasta}/ERROS.txt", "Documentos que não foram baixados:\r\n\r\n" + "\r\n".join(erros))
    return Response(buf.getvalue(), media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(pasta)}.zip",
        "X-Folha-Arquivos": str(len(arquivos)), "X-Folha-Erros": str(len(erros)),
        "Access-Control-Expose-Headers": "Content-Disposition, X-Folha-Arquivos, X-Folha-Erros"})
