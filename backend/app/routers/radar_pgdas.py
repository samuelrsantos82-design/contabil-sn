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
from ..services.integra_contador import ErroIntegra
from .esteira import vencimento_das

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


@router.get("")
def listar(ano: int, mes: int | None = None, db: Session = Depends(get_db)):
    """Linhas do Radar: uma por empresa (mensal) ou por empresa e mês (anual)."""
    meses = _meses(ano, mes)
    if not meses:
        return {"linhas": []}
    ini, fim = meses[0], meses[-1]
    radar = {(r.empresa_id, r.competencia): r for r in db.scalars(
        select(RadarPgdas).where(RadarPgdas.competencia >= ini, RadarPgdas.competencia <= fim))}
    apur = {(a.empresa_id, a.competencia): a for a in db.scalars(
        select(Apuracao).where(Apuracao.competencia >= ini, Apuracao.competencia <= fim))}
    docs: dict[tuple, dict] = {}
    for eid, comp, tipo, obtido in db.execute(
            select(DocumentoPgdas.empresa_id, DocumentoPgdas.competencia, DocumentoPgdas.tipo, DocumentoPgdas.obtido_em)
            .where(DocumentoPgdas.competencia >= ini, DocumentoPgdas.competencia <= fim)):
        docs.setdefault((eid, comp), {})[tipo] = utc(obtido)
    linhas = []
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True)).order_by(Empresa.razao_social)):
        for m in reversed(meses):
            if not cliente_na_competencia(e, m):
                continue  # ainda não era cliente nesta competência
            r, a = radar.get((e.id, m)), apur.get((e.id, m))
            transmitida = (r and utc(r.transmitida_em)) or (a and utc(a.transmitida_em)) or None
            linhas.append({
                "empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                "competencia": m.strftime("%Y-%m"),
                "transmitida_em": transmitida,
                # transmitida pelo sistema antes da v0.10.0 (sem data guardada)
                "transmitida_sistema": bool(a and a.situacao == "transmitida"),
                "numero_declaracao": (r and r.numero_declaracao) or (a and a.numero_declaracao) or None,
                "numero_das": r and r.numero_das,
                "das_pago": r and r.das_pago,
                "consultado_em": r and utc(r.consultado_em),
                "documentos": {t: docs.get((e.id, m), {}).get(t) for t in rp.TIPOS},
            })
    return {"linhas": linhas}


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


def _das_desatualizado(doc: DocumentoPgdas, comp: date) -> bool:
    """O DAS guardado foi gerado antes do vencimento, que já passou: os valores mudaram
    (multa e juros), então é preciso gerar de novo."""
    venc = vencimento_das(comp)
    return utc(doc.obtido_em).astimezone(rp.BRASILIA).date() <= venc < date.today()


def obter(db: Session, e: Empresa, comp: date, tipo: str, cli_ref: list, atualizar: bool = False) -> DocumentoPgdas:
    """O PDF guardado ou, se ainda não houver, o que o PGDAS-D devolver agora.
    cli_ref: lista com o cliente do Integra Contador (criado só se precisar)."""
    if tipo not in rp.TIPOS:
        raise HTTPException(400, "Documento inválido")
    doc = rp.documento(db, e.id, comp, tipo)
    if doc and not atualizar and not (tipo == "das" and _das_desatualizado(doc, comp)):
        return doc
    if not cli_ref:
        cli_ref.append(_cliente(db))
    cli = cli_ref[0]
    pa = int(comp.strftime("%Y%m"))
    quando = f"{comp:%m/%Y}"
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
        else:  # das
            doc = rp.registrar_das(db, e.id, comp, cli.gerar_das(e.cnpj, pa))
            if not doc:
                raise ErroRadar(f"O PGDAS-D não devolveu o PDF do DAS de {quando}.")
            a = db.scalar(select(Apuracao).where(Apuracao.empresa_id == e.id, Apuracao.competencia == comp))
            if a:
                a.das_gerado_em = datetime.now(timezone.utc)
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
                doc = obter(db, e, mes, t, cli_ref)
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
