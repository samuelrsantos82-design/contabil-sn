"""Radar PGDAS (v0.10.0): recibo, declaração, extrato e DAS de cada empresa por
competência, com a data da transmissão, e download em lote (um ZIP com uma pasta)."""
import io
import zipfile
from datetime import date, datetime, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Apuracao, DocumentoPgdas, Empresa, RadarPgdas, cliente_na_competencia, utc
from ..security import usuario_atual
from ..services import radar_pgdas as rp
from ..services.datas_pagamento import prazo_pgdas
from ..services.integra_contador import ErroIntegra

router = APIRouter(prefix="/api/radar-pgdas", tags=["radar-pgdas"], dependencies=[Depends(usuario_atual)])


class ErroRadar(RuntimeError):
    pass


def _mes(comp: str) -> date:
    try:
        return date.fromisoformat(comp + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")


def _cliente(db: Session):
    from .apuracao import cliente_integra
    return cliente_integra(db)


def _meses(ano: int, mes: int | None) -> list[date]:
    if mes:
        if not 1 <= mes <= 12:
            raise HTTPException(400, "Mês inválido")
        return [date(ano, mes, 1)]
    hoje = date.today()
    # anual: os meses do ano até o mês atual (os futuros não têm declaração)
    return [date(ano, m, 1) for m in range(1, 13) if date(ano, m, 1) <= hoje]


def _dados_periodo(db: Session, ini: date, fim: date):
    radar = {(r.empresa_id, r.competencia): r for r in db.scalars(
        select(RadarPgdas).where(RadarPgdas.competencia >= ini, RadarPgdas.competencia <= fim))}
    apur = {(a.empresa_id, a.competencia): a for a in db.scalars(
        select(Apuracao).where(Apuracao.competencia >= ini, Apuracao.competencia <= fim))}
    docs: dict[tuple, dict] = {}
    for eid, comp, tipo, obtido in db.execute(
            select(DocumentoPgdas.empresa_id, DocumentoPgdas.competencia, DocumentoPgdas.tipo, DocumentoPgdas.obtido_em)
            .where(DocumentoPgdas.competencia >= ini, DocumentoPgdas.competencia <= fim)):
        docs.setdefault((eid, comp), {})[tipo] = utc(obtido)
    return radar, apur, docs


def _celula(e: Empresa, m: date, radar: dict, apur: dict, docs: dict) -> dict:
    r, a = radar.get((e.id, m)), apur.get((e.id, m))
    transmitida = (r and utc(r.transmitida_em)) or (a and utc(a.transmitida_em)) or None
    documentos = {t: docs.get((e.id, m), {}).get(t) for t in rp.TIPOS}
    transmitida_sistema = bool(a and a.situacao == "transmitida")
    return {
        "transmitida_em": transmitida,
        # transmitida pelo sistema antes da v0.10.0 (sem data guardada)
        "transmitida_sistema": transmitida_sistema,
        "numero_declaracao": (r and r.numero_declaracao) or (a and a.numero_declaracao) or None,
        "numero_das": r and r.numero_das,
        "das_pago": r and r.das_pago,
        "das_pendente_em": r and utc(r.das_pendente_em),
        "consultado_em": r and utc(r.consultado_em),
        "documentos": documentos,
        # v0.14.0: bolinha verde = declaração transmitida (há documentos para baixar)
        "transmitida": bool(transmitida or transmitida_sistema or any(documentos.values())),
        **_alertas(m, (r and utc(r.original_em)) or transmitida, r and r.malha),
    }


MAED_DESDE = date(2026, 1, 1)  # novas regras da multa por atraso do PGDAS-D (entregas a partir de 2026)
MALHA_ALERTA = ("retida", "intimada", "rejeitada")


def _alertas(m: date, entregue_em, malha: str | None) -> dict:
    """v0.17.5: multa por atraso (declaração entregue depois do prazo, a partir de 2026) e malha."""
    prazo = prazo_pgdas(m)
    entregue = entregue_em.astimezone(rp.BRASILIA).date() if entregue_em else None
    multa = bool(entregue and entregue >= MAED_DESDE and entregue > prazo)
    return {"prazo": prazo.isoformat(), "multa_atraso": multa,
            "entregue_em": entregue.isoformat() if entregue else None,
            "malha": malha, "em_malha": bool(malha and any(x in malha.lower() for x in MALHA_ALERTA))}


@router.get("")
def listar(ano: int, mes: int | None = None, db: Session = Depends(get_db)):
    """Linhas do Radar: uma por empresa (mensal) ou por empresa e mês (anual)."""
    meses = _meses(ano, mes)
    if not meses:
        return {"linhas": []}
    radar, apur, docs = _dados_periodo(db, meses[0], meses[-1])
    linhas = []
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True)).order_by(Empresa.razao_social)):
        for m in reversed(meses):
            if not cliente_na_competencia(e, m):
                continue  # ainda não era cliente nesta competência
            linhas.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                           "competencia": m.strftime("%Y-%m"), **_celula(e, m, radar, apur, docs)})
    return {"linhas": linhas}


@router.get("/grade")
def grade(ano: int, db: Session = Depends(get_db)):
    """v0.14.0: uma linha por empresa com os 12 meses do ano (JAN a DEZ).
    Cada mês: null = ainda não era cliente (Competência início); futuro = mês que não chegou;
    senão os dados do mês, com "transmitida" (bolinha verde) ou não (cinza)."""
    if not 2000 <= ano <= 2100:
        raise HTTPException(400, "Ano inválido")
    meses = [date(ano, m, 1) for m in range(1, 13)]
    radar, apur, docs = _dados_periodo(db, meses[0], meses[-1])
    hoje = date.today()
    empresas = []
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True)).order_by(Empresa.razao_social)):
        if not cliente_na_competencia(e, meses[-1]):
            continue  # só passa a ser cliente depois deste ano
        celulas = {}
        for m in meses:
            chave = f"{m.month:02d}"
            if not cliente_na_competencia(e, m):
                celulas[chave] = None
            elif m > date(hoje.year, hoje.month, 1):
                celulas[chave] = {"futuro": True}
            else:
                celulas[chave] = _celula(e, m, radar, apur, docs)
        empresas.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                         "meses": celulas})
    return {"ano": ano, "empresas": empresas}


class PedidoConsulta(BaseModel):
    empresas: list[int]
    ano: int


def consultar_ano(db: Session, cli, e: Empresa, ano: int) -> dict[date, dict]:
    """CONSDECLARACAO13: grava data da transmissão e número do DAS de cada mês do ano."""
    try:
        resp = cli.consultar_declaracoes(e.cnpj, ano)
    except ErroIntegra as ex:
        raise ErroRadar(str(ex))
    periodos = rp.periodos_do_ano(resp)
    agora = datetime.now(timezone.utc)
    for comp, info in periodos.items():
        r = rp.radar(db, e.id, comp)
        r.consultado_em = agora
        if info["transmitida_em"]:
            r.transmitida_em = info["transmitida_em"]
        if info["numero_declaracao"]:
            r.numero_declaracao = str(info["numero_declaracao"])
        if info["numero_das"]:
            r.numero_das, r.das_pago = info["numero_das"], info["das_pago"]
        if info.get("transmitida_em"):
            r.malha = info.get("malha")
        if info.get("original_em"):
            r.original_em = info["original_em"]
    db.commit()
    return periodos


@router.post("/consultar")
def consultar(pedido: PedidoConsulta, db: Session = Depends(get_db)):
    """Consulta na Receita as declarações do ano das empresas escolhidas (uma chamada por empresa)."""
    if not pedido.empresas:
        raise HTTPException(400, "Selecione ao menos uma empresa")
    cli = _cliente(db)
    ok, erros = 0, []
    for eid in pedido.empresas:
        e = db.get(Empresa, eid)
        if not e:
            continue
        try:
            consultar_ano(db, cli, e, pedido.ano)
            ok += 1
        except ErroRadar as ex:
            erros.append({"empresa_id": e.id, "razao_social": e.razao_social, "erro": str(ex)})
    return {"consultadas": ok, "erros": erros}


def obter(db: Session, e: Empresa, comp: date, tipo: str, cli_ref: list, atualizar: bool = False,
          pular_das_pago: bool = False) -> DocumentoPgdas:
    """O PDF guardado ou, se ainda não houver, o que o PGDAS-D devolver agora.
    cli_ref: lista com o cliente do Integra Contador (criado só se precisar).
    O DAS nunca é emitido de novo enquanto o guardado vale (cada emissão é uma linha a
    mais no PGDAS-D): "atualizar" não vale para ele."""
    if tipo not in rp.TIPOS:
        raise HTTPException(400, "Documento inválido")
    quando = f"{comp:%m/%Y}"

    def cliente():
        if not cli_ref:
            cli_ref.append(_cliente(db))
        return cli_ref[0]

    if tipo == "das":
        if pular_das_pago and not rp.das_guardado_valido(db, e.id, comp):
            r = rp.radar(db, e.id, comp, criar=False)
            if r and r.das_pago:
                raise ErroRadar(f"DAS de {quando}: já consta como pago na Receita, não foi gerado outro.")
        try:
            return rp.emitir_das(db, cliente, e.cnpj, e.id, comp)[0]
        except (ErroIntegra, rp.ErroDas) as ex:
            raise ErroRadar(f"DAS de {quando}: {ex}")
    doc = rp.documento(db, e.id, comp, tipo)
    if doc and not atualizar:
        return doc
    cli = cliente()
    pa = int(comp.strftime("%Y%m"))
    try:
        if tipo in ("recibo", "declaracao"):
            d = rp._primeiro(rp.dados_resposta(cli.ultima_declaracao(e.cnpj, pa)))
            rec = rp.guardar(db, e.id, comp, "recibo", rp.pdf_de(d.get("recibo")))
            dec = rp.guardar(db, e.id, comp, "declaracao", rp.pdf_de(d.get("declaracao")))
            if d.get("numeroDeclaracao"):
                rp.radar(db, e.id, comp).numero_declaracao = str(d["numeroDeclaracao"])
            doc = rec if tipo == "recibo" else dec
            if not doc:
                raise ErroRadar(f"O PGDAS-D não devolveu {rp.TIPOS[tipo].lower()} de {quando} "
                                "(a competência ainda não foi declarada?).")
        elif tipo == "extrato":
            r = rp.radar(db, e.id, comp, criar=False)
            numero = r.numero_das if r else None
            if not numero:
                numero = consultar_ano(db, cli, e, comp.year).get(comp, {}).get("numero_das")
            if not numero:
                raise ErroRadar(f"Não há DAS emitido para {quando} no PGDAS-D. Gere o DAS antes de pedir o extrato.")
            d = rp._primeiro(rp.dados_resposta(cli.extrato_das(e.cnpj, numero)))
            doc = rp.guardar(db, e.id, comp, "extrato", rp.pdf_de(d.get("extrato")))
            if not doc:
                raise ErroRadar(f"O PGDAS-D não devolveu o extrato do DAS de {quando}.")
    except ErroIntegra as ex:
        db.rollback()
        raise ErroRadar(f"{rp.TIPOS[tipo]} de {quando}: {ex}")
    db.commit()
    return doc


def _empresa(db: Session, eid: int) -> Empresa:
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return e


@router.get("/{eid}/{comp}/{tipo}")
def abrir(eid: int, comp: str, tipo: str, atualizar: bool = False, db: Session = Depends(get_db)):
    """PDF de um documento (abre no navegador)."""
    e = _empresa(db, eid)
    mes = _mes(comp)
    try:
        doc = obter(db, e, mes, tipo, [], atualizar)
    except ErroRadar as ex:
        raise HTTPException(502, str(ex))
    nome = rp.nome_arquivo(e.codigo, e.razao_social, tipo, mes)
    return Response(doc.conteudo, media_type="application/pdf",
                    headers={"Content-Disposition": f"inline; filename*=UTF-8''{quote(nome)}"})


class Item(BaseModel):
    empresa_id: int
    competencia: str


class PedidoBaixar(BaseModel):
    itens: list[Item]
    tipos: list[str]


@router.post("/baixar")
def baixar(pedido: PedidoBaixar, db: Session = Depends(get_db)):
    """Baixa os documentos escolhidos das empresas selecionadas. Um só arquivo vem em PDF;
    mais de um vem num ZIP com uma pasta, todos os documentos e empresas na mesma pasta."""
    tipos = [t for t in rp.TIPOS if t in set(pedido.tipos)]
    if not pedido.itens:
        raise HTTPException(400, "Selecione ao menos uma empresa")
    if not tipos:
        raise HTTPException(400, "Escolha ao menos um documento para baixar")
    arquivos: list[tuple[str, bytes]] = []
    erros: list[str] = []
    cli_ref: list = []
    comps = sorted({i.competencia for i in pedido.itens})
    for it in pedido.itens:
        e = _empresa(db, it.empresa_id)
        mes = _mes(it.competencia)
        for t in tipos:
            try:
                doc = obter(db, e, mes, t, cli_ref, pular_das_pago=len(pedido.itens) > 1)
                arquivos.append((rp.nome_arquivo(e.codigo, e.razao_social, t, mes), doc.conteudo))
            except (ErroRadar, HTTPException) as ex:
                msg = ex.detail if isinstance(ex, HTTPException) else str(ex)
                erros.append(f"{e.codigo or '-'} - {e.razao_social}: {msg}")
    if not arquivos:
        raise HTTPException(502, "Nenhum documento foi baixado. " + " | ".join(erros[:5]))
    if len(arquivos) == 1 and not erros:
        nome, conteudo = arquivos[0]
        return Response(conteudo, media_type="application/pdf",
                        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nome)}"})
    periodo = f"{_mes(comps[0]):%m-%Y}" if len(comps) == 1 else (
        comps[0][:4] if comps[0][:4] == comps[-1][:4] else f"{comps[0][:4]} a {comps[-1][:4]}")
    pasta = f"Radar PGDAS {periodo}"
    buf = io.BytesIO()
    vistos: set[str] = set()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, conteudo in arquivos:
            base, n = nome, 2
            while nome in vistos:  # duas empresas com o mesmo código e nome
                nome = base.replace(".pdf", f" ({n}).pdf")
                n += 1
            vistos.add(nome)
            z.writestr(f"{pasta}/{nome}", conteudo)
        if erros:
            z.writestr(f"{pasta}/ERROS.txt", "Documentos que não foram baixados:\r\n\r\n" + "\r\n".join(erros))
    return Response(buf.getvalue(), media_type="application/zip", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(pasta)}.zip",
        "X-Radar-Arquivos": str(len(arquivos)), "X-Radar-Erros": str(len(erros)),
        "Access-Control-Expose-Headers": "Content-Disposition, X-Radar-Arquivos, X-Radar-Erros"})
