"""DEFIS (v0.14.0): Tributário > Defis.

Uma DEFIS por empresa e ano-calendário. A tela começa com a sugestão do sistema
(sócios, pró-labore, ISS retido, inatividade), o contador confere/completa, salva e
transmite pelo Integra Contador (TRANSDECLARACAO141). Recibo e declaração ficam guardados;
as consultas (CONSDECLARACAO142/143/144) trazem o que já foi entregue na Receita.
"""
import json
from datetime import date, datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Defis, Empresa, cliente_na_competencia, utc
from ..security import usuario_atual
from ..services import defis as sd
from ..services.integra_contador import ErroIntegra
from ..services.radar_pgdas import data_hora, pdf_de

router = APIRouter(prefix="/api/defis", tags=["defis"], dependencies=[Depends(usuario_atual)])


def _cliente(db: Session):
    from .apuracao import cliente_integra
    return cliente_integra(db)


def _ano(ano: int) -> int:
    if not 2007 <= ano <= date.today().year:
        raise HTTPException(400, "Ano-calendário inválido")
    return ano


def _empresa(db: Session, eid: int) -> Empresa:
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return e


def _registro(db: Session, eid: int, ano: int) -> Defis | None:
    return db.scalar(select(Defis).where(Defis.empresa_id == eid, Defis.ano == ano))


def _resumo(d: Defis | None) -> dict:
    if not d:
        return {"situacao": None, "id_defis": None, "tipo": None, "transmitida_em": None, "recibo": False,
                "declaracao": False, "erro_msg": None, "pendente_em": None, "atualizado_em": None}
    return {"situacao": d.situacao, "id_defis": d.id_defis, "tipo": d.tipo,
            "tipo_nome": sd.TIPOS_DECLARACAO.get(d.tipo or ""), "transmitida_em": utc(d.transmitida_em),
            "recibo": bool(d.recibo), "declaracao": bool(d.declaracao), "erro_msg": d.erro_msg,
            "pendente_em": utc(d.pendente_em), "atualizado_em": utc(d.atualizado_em)}


@router.get("")
def listar(ano: int, db: Session = Depends(get_db)):
    """Empresas que eram clientes no ano (Competência início até dezembro) e a situação da DEFIS."""
    _ano(ano)
    regs = {d.empresa_id: d for d in db.scalars(select(Defis).where(Defis.ano == ano))}
    linhas = []
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True)).order_by(Empresa.razao_social)):
        if not cliente_na_competencia(e, date(ano, 12, 1)):
            continue
        linhas.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                       **_resumo(regs.get(e.id))})
    return {"ano": ano, "linhas": linhas}


@router.get("/dominios")
def dominios():
    """Listas da documentação (tipos de evento, inatividade, doação, operação, administração)."""
    return {k: [{"codigo": c, "descricao": d} for c, d in v.items()] for k, v in {
        "tipos_evento": sd.TIPOS_EVENTO, "inatividade": sd.INATIVIDADE, "tipos_beneficiario": sd.TIPOS_BENEFICIARIO,
        "formas_doacao": sd.FORMAS_DOACAO, "tipos_operacao": sd.TIPOS_OPERACAO,
        "administracoes": sd.ADMINISTRACOES}.items()} | {"ufs": sorted(sd.UFS)}


@router.get("/{eid}/{ano}")
def abrir(eid: int, ano: int, sugestao: bool = False, db: Session = Depends(get_db)):
    """Os dados salvos ou, se ainda não houver (ou sugestao=true), a sugestão do sistema."""
    e = _empresa(db, eid)
    _ano(ano)
    d = _registro(db, eid, ano)
    sug = sd.sugestao(db, e, ano)
    dados = sug if (sugestao or not d) else json.loads(d.dados_json)
    dados["_receita_ano"] = sug["_receita_ano"]
    return {"empresa": {"id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj},
            "dados": dados, "salvo": bool(d), "pendencias": sd.validar(dados, e), **_resumo(d)}


class PedidoSalvar(BaseModel):
    dados: dict


@router.put("/{eid}/{ano}")
def salvar(eid: int, ano: int, pedido: PedidoSalvar, db: Session = Depends(get_db)):
    e = _empresa(db, eid)
    _ano(ano)
    dados = dict(pedido.dados)
    dados["ano"] = ano
    d = _registro(db, eid, ano)
    if not d:
        d = Defis(empresa_id=eid, ano=ano, situacao="rascunho")
        db.add(d)
    d.dados_json = json.dumps(dados, ensure_ascii=False)
    db.commit()
    return {"dados": dados, "salvo": True, "pendencias": sd.validar(dados, e), **_resumo(d)}


class PedidoTransmitir(BaseModel):
    confirmo: bool = False
    confirmar_pendente: bool = False


@router.post("/{eid}/{ano}/transmitir")
def transmitir(eid: int, ano: int, pedido: PedidoTransmitir, db: Session = Depends(get_db)):
    """Transmite a DEFIS salva (TRANSDECLARACAO141). Uma nova transmissão do mesmo ano
    substitui a anterior (retificadora)."""
    if not pedido.confirmo:
        raise HTTPException(400, "Confirme a transmissão")
    e = _empresa(db, eid)
    _ano(ano)
    d = _registro(db, eid, ano)
    if not d:
        raise HTTPException(400, "Salve a DEFIS antes de transmitir")
    dados = json.loads(d.dados_json)
    erros = [p for p in sd.validar(dados, e) if p["nivel"] == "erro"]
    if erros:
        raise HTTPException(400, "Corrija antes de transmitir: " + "; ".join(p["msg"] for p in erros[:5]))
    if d.pendente_em and not pedido.confirmar_pendente:
        raise HTTPException(409, f"A última transmissão ({utc(d.pendente_em):%d/%m/%Y %H:%M} UTC) ficou sem resposta "
                                 "da Receita e PODE ter sido entregue. Use Consultar na Receita antes de transmitir de novo.")
    try:
        resp = _cliente(db).defis_transmitir(e.cnpj, sd.montar(dados))
    except ErroIntegra as ex:
        db.rollback()
        d = _registro(db, eid, ano)
        d.erro_msg = str(ex)
        if ex.indeterminado:
            d.pendente_em = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(502, str(ex))
    r = resp.get("dados")
    r = (r[0] if r else {}) if isinstance(r, list) else (r or {})
    retificadora = d.situacao == "transmitida"  # o mesmo ano de novo substitui a anterior
    especial = bool(dados.get("situacaoEspecial"))
    d.situacao = "transmitida"
    d.id_defis = str(r.get("idDefis") or "") or d.id_defis
    d.transmitida_em = datetime.now(timezone.utc)
    d.tipo = {(False, False): "1", (True, False): "2", (False, True): "3", (True, True): "4"}[(retificadora, especial)]
    rec, dec = pdf_de(r.get("reciboPdf")), pdf_de(r.get("declaracaoPdf"))
    d.recibo = rec[0] if rec else None
    d.declaracao = dec[0] if dec else None
    d.erro_msg, d.pendente_em = None, None
    db.commit()
    return {"dados": dados, "salvo": True, "pendencias": [], **_resumo(d)}


@router.post("/{eid}/consultar")
def consultar(eid: int, db: Session = Depends(get_db)):
    """CONSDECLARACAO142: todas as DEFIS transmitidas da empresa (período não decadente).
    Atualiza a situação dos anos que já estão no sistema e cria os que faltam."""
    e = _empresa(db, eid)
    try:
        resp = _cliente(db).defis_declaracoes(e.cnpj)
    except ErroIntegra as ex:
        msg = str(ex)
        if "MSG_0044" in msg or "Não foram encontradas declarações" in msg:
            return {"declaracoes": []}
        raise HTTPException(502, msg)
    lista = resp.get("dados") or []
    if isinstance(lista, dict):
        lista = [lista]
    agora = datetime.now(timezone.utc)
    ultimas: dict[int, dict] = {}
    saida = []
    for x in lista:
        if not isinstance(x, dict):
            continue
        quando = data_hora(x.get("dataHora"))
        item = {"ano": int(x.get("anoCalendario") or 0), "id_defis": str(x.get("idDefis") or ""),
                "tipo": str(x.get("tipo") or ""), "tipo_nome": sd.TIPOS_DECLARACAO.get(str(x.get("tipo") or "")),
                "transmitida_em": quando}
        saida.append(item)
        u = ultimas.get(item["ano"])
        if not u or (quando and (not u["transmitida_em"] or quando > u["transmitida_em"])):
            ultimas[item["ano"]] = item
    for ano, u in ultimas.items():
        if not ano:
            continue
        d = _registro(db, eid, ano)
        if not d:
            d = Defis(empresa_id=eid, ano=ano, dados_json=json.dumps(sd.sugestao(db, e, ano), ensure_ascii=False))
            db.add(d)
        if d.id_defis != u["id_defis"]:
            d.recibo = d.declaracao = None  # os PDFs guardados eram de outra declaração
        d.situacao, d.id_defis, d.tipo = "transmitida", u["id_defis"], u["tipo"]
        d.transmitida_em = u["transmitida_em"] or d.transmitida_em
        d.pendente_em, d.consultado_em = None, agora
    db.commit()
    saida.sort(key=lambda x: (x["ano"], x["transmitida_em"] or datetime.min.replace(tzinfo=timezone.utc)), reverse=True)
    return {"declaracoes": saida}


@router.get("/{eid}/{ano}/{tipo}")
def documento(eid: int, ano: int, tipo: str, id_defis: str | None = None, db: Session = Depends(get_db)):
    """PDF do recibo ou da declaração: o guardado, a última do ano (CONSULTIMADECREC143) ou,
    com id_defis, uma declaração específica (CONSDECREC144)."""
    if tipo not in ("recibo", "declaracao"):
        raise HTTPException(400, "Documento inválido")
    e = _empresa(db, eid)
    d = _registro(db, eid, ano)
    conteudo = None
    if d and not id_defis:
        conteudo = d.recibo if tipo == "recibo" else d.declaracao
    if not conteudo:
        try:
            cli = _cliente(db)
            resp = cli.defis_declaracao(e.cnpj, id_defis) if id_defis else cli.defis_ultima(e.cnpj, ano)
        except ErroIntegra as ex:
            raise HTTPException(502, str(ex))
        r = resp.get("dados")
        r = (r[0] if r else {}) if isinstance(r, list) else (r or {})
        rec, dec = pdf_de(r.get("recibo")), pdf_de(r.get("declaracao"))
        if not id_defis:
            if not d:
                d = Defis(empresa_id=eid, ano=ano, dados_json=json.dumps(sd.sugestao(db, e, ano), ensure_ascii=False))
                db.add(d)
            d.situacao = "transmitida"
            d.id_defis = str(r.get("idDefis") or d.id_defis or "") or None
            d.recibo, d.declaracao = (rec[0] if rec else d.recibo), (dec[0] if dec else d.declaracao)
            db.commit()
        arq = rec if tipo == "recibo" else dec
        conteudo = arq[0] if arq else None
    if not conteudo:
        raise HTTPException(502, f"A Receita não devolveu o {'recibo' if tipo == 'recibo' else 'PDF da declaração'} da DEFIS {ano}.")
    nome = f"{(e.codigo or '').strip() + ' - ' if e.codigo else ''}{e.razao_social} - DEFIS {ano} - {'Recibo' if tipo == 'recibo' else 'Declaração'}.pdf"
    return Response(conteudo, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(nome)}"})
