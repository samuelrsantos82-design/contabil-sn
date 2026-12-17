"""Radar PGDAS (v0.10.0): leitura dos retornos do PGDAS-D e guarda dos PDFs.

Serviços do Integra Contador usados:
- CONSDECLARACAO13: declarações e DAS de um ano (data da transmissão e número do DAS);
- CONSULTIMADECREC14: PDFs do recibo e da declaração da última declaração do período;
- CONSEXTRATO16: PDF do extrato da apuração, a partir do número do DAS;
- GERARDAS12: PDF do DAS para pagamento.
"""
import base64
import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import DocumentoPgdas, RadarPgdas

TIPOS = {"recibo": "Recibo", "declaracao": "Declaração", "extrato": "Extrato", "das": "DAS"}
BRASILIA = timezone(timedelta(hours=-3))


def dados_resposta(resp: dict | None):
    """O 'dados' do retorno do SERPRO (já convertido de JSON pelo cliente)."""
    return (resp or {}).get("dados")


def _primeiro(dados):
    if isinstance(dados, list):
        return dados[0] if dados and isinstance(dados[0], dict) else {}
    return dados if isinstance(dados, dict) else {}


def pdf_de(valor) -> tuple[bytes, str | None] | None:
    """Um arquivo do retorno: {"nomeArquivo": ..., "pdf": base64} ou só o base64."""
    nome = None
    if isinstance(valor, dict):
        nome = valor.get("nomeArquivo") or valor.get("nome")
        valor = valor.get("pdf") or valor.get("arquivo")
    if not isinstance(valor, str) or not valor.strip():
        return None
    try:
        return base64.b64decode(valor), nome
    except ValueError:
        return None


def data_hora(txt) -> datetime | None:
    """Data/hora do PGDAS-D ('20190211162536', '2019-02-11T16:25:36' ou '11/02/2019 16:25:36'),
    no horário de Brasília, convertida para UTC."""
    if not txt:
        return None
    s = str(txt).strip()
    for fmt in ("%Y%m%d%H%M%S", "%Y%m%d%H%M", "%Y%m%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
                "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y"):
        try:
            # corta o que sobra (milissegundos, fuso) pelo tamanho do formato
            dt = datetime.strptime(s[:len(datetime(2000, 1, 1).strftime(fmt))], fmt)
            return dt.replace(tzinfo=BRASILIA).astimezone(timezone.utc)
        except ValueError:
            continue
    try:
        dt = datetime.fromisoformat(s)
        return (dt if dt.tzinfo else dt.replace(tzinfo=BRASILIA)).astimezone(timezone.utc)
    except ValueError:
        return None


def _competencia(pa) -> date | None:
    m = re.fullmatch(r"(\d{4})(\d{2})", re.sub(r"\D", "", str(pa or ""))[:6])
    if not m or not 1 <= int(m.group(2)) <= 12:
        return None
    return date(int(m.group(1)), int(m.group(2)), 1)


def periodos_do_ano(resp: dict) -> dict[date, dict]:
    """Lê o CONSDECLARACAO13: para cada período, a última declaração transmitida
    (número e data/hora) e o último DAS emitido (número e se foi pago)."""
    dados = _primeiro(dados_resposta(resp))
    res: dict[date, dict] = {}
    for p in dados.get("periodos") or dados.get("listaPeriodos") or []:
        if not isinstance(p, dict):
            continue
        comp = _competencia(p.get("periodoApuracao") or p.get("pa"))
        if not comp:
            continue
        info = res.setdefault(comp, {"numero_declaracao": None, "transmitida_em": None,
                                     "numero_das": None, "das_pago": None, "das_em": None})
        for op in p.get("operacoes") or []:
            if not isinstance(op, dict):
                continue
            d = op.get("indiceDeclaracao")
            if isinstance(d, dict):
                quando = data_hora(d.get("dataHoraTransmissao"))
                if info["transmitida_em"] is None or (quando and quando >= info["transmitida_em"]):
                    info["transmitida_em"] = quando or info["transmitida_em"]
                    info["numero_declaracao"] = d.get("numeroDeclaracao") or info["numero_declaracao"]
            das = op.get("indiceDas")
            if isinstance(das, dict) and das.get("numeroDas"):
                quando = data_hora(das.get("datahoraEmissaoDas") or das.get("dataHoraEmissaoDas"))
                if info["das_em"] is None or (quando and quando >= info["das_em"]):
                    info["das_em"] = quando or info["das_em"]
                    info["numero_das"] = str(das["numeroDas"])
                    info["das_pago"] = das.get("dasPago")
    return res


def numero_das_gerado(resp: dict) -> str | None:
    """Número do DAS no retorno do GERARDAS12 (detalhamento.numeroDocumento)."""
    d = _primeiro(dados_resposta(resp))
    det = d.get("detalhamento")
    for item in (det if isinstance(det, list) else [det]):
        if isinstance(item, dict) and item.get("numeroDocumento"):
            return str(item["numeroDocumento"])
    return None


# ---- banco -----------------------------------------------------------------
def radar(db: Session, eid: int, comp: date, criar: bool = True) -> RadarPgdas | None:
    r = db.scalar(select(RadarPgdas).where(RadarPgdas.empresa_id == eid, RadarPgdas.competencia == comp))
    if not r and criar:
        r = RadarPgdas(empresa_id=eid, competencia=comp)
        db.add(r)
    return r


def documento(db: Session, eid: int, comp: date, tipo: str) -> DocumentoPgdas | None:
    return db.scalar(select(DocumentoPgdas).where(
        DocumentoPgdas.empresa_id == eid, DocumentoPgdas.competencia == comp, DocumentoPgdas.tipo == tipo))


def guardar(db: Session, eid: int, comp: date, tipo: str, arquivo: tuple[bytes, str | None] | None):
    """Grava (ou troca) o PDF guardado. Devolve o documento, ou None se não veio arquivo."""
    if not arquivo:
        return None
    doc = documento(db, eid, comp, tipo)
    if not doc:
        doc = DocumentoPgdas(empresa_id=eid, competencia=comp, tipo=tipo)
        db.add(doc)
    doc.conteudo, doc.nome_arquivo = arquivo[0], arquivo[1]
    doc.obtido_em = datetime.now(timezone.utc)
    return doc


def registrar_transmissao(db: Session, eid: int, comp: date, resp: dict) -> datetime:
    """Depois de transmitir pelo sistema: guarda data/hora, número, recibo e declaração."""
    d = _primeiro(dados_resposta(resp))
    quando = data_hora(d.get("dataHoraTransmissao")) or datetime.now(timezone.utc)
    r = radar(db, eid, comp)
    r.transmitida_em = quando
    if d.get("idDeclaracao") or d.get("numeroDeclaracao"):
        r.numero_declaracao = str(d.get("idDeclaracao") or d.get("numeroDeclaracao"))
    guardar(db, eid, comp, "recibo", pdf_de(d.get("recibo")))
    guardar(db, eid, comp, "declaracao", pdf_de(d.get("declaracao")))
    return quando


def registrar_das(db: Session, eid: int, comp: date, resp: dict):
    """Depois de gerar o DAS (GERARDAS12): guarda o PDF e o número. O extrato guardado
    era do DAS anterior, então sai (será buscado de novo)."""
    doc = guardar(db, eid, comp, "das", pdf_de(_primeiro(dados_resposta(resp)).get("pdf")))
    numero = numero_das_gerado(resp)
    if doc and numero:
        r = radar(db, eid, comp)
        r.numero_das, r.das_pago = numero, False
        velho = documento(db, eid, comp, "extrato")
        if velho:
            db.delete(velho)
    return doc


def nome_arquivo(codigo: str | None, razao: str, tipo: str, comp: date) -> str:
    """'0012 - EMPRESA LTDA - DAS 11-2026.pdf', sem caracteres proibidos no Windows."""
    partes = [p for p in [(codigo or "").strip(), razao.strip(), f"{TIPOS[tipo]} {comp:%m-%Y}"] if p]
    nome = " - ".join(partes)
    nome = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", nome)
    nome = re.sub(r"\s+", " ", nome).strip(" .")
    return nome[:150] + ".pdf"
