"""Radar PGDAS (v0.10.0): leitura dos retornos do PGDAS-D e guarda dos PDFs.

Serviços do Integra Contador usados:
- CONSDECLARACAO13: declarações e DAS de um ano (data da transmissão e número do DAS);
- CONSULTIMADECREC14: PDFs do recibo e da declaração da última declaração do período;
- CONSEXTRATO16: PDF do extrato da apuração, a partir do número do DAS;
- GERARDAS12: PDF do DAS para pagamento.

v0.14.0: todo DAS passa por emitir_das(). Cada GERARDAS12 cria um DAS novo na Receita
(uma linha a mais no PGDAS-D/e-CAC), então o sistema reaproveita o PDF guardado enquanto
ele vale, não deixa dois pedidos da mesma empresa e competência rodarem juntos e, se a
Receita não responder (504), só pede de novo com confirmação.
"""
import base64
import re
import threading
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Apuracao, DocumentoPgdas, RadarPgdas, utc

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
                                     "numero_das": None, "das_pago": None, "das_em": None,
                                     "original_em": None, "malha": None})
        for op in p.get("operacoes") or []:
            if not isinstance(op, dict):
                continue
            d = op.get("indiceDeclaracao")
            if isinstance(d, dict):
                quando = data_hora(d.get("dataHoraTransmissao"))
                if info["transmitida_em"] is None or (quando and quando >= info["transmitida_em"]):
                    info["transmitida_em"] = quando or info["transmitida_em"]
                    info["numero_declaracao"] = d.get("numeroDeclaracao") or info["numero_declaracao"]
                    # v0.17.5: malha da última declaração (null = fora da malha)
                    info["malha"] = (str(d.get("malha")).strip() or None) if d.get("malha") else None
                # v0.17.5: a multa por atraso (MAED) conta pela entrega da primeira declaração do período
                if quando and (info["original_em"] is None or quando < info["original_em"]):
                    info["original_em"] = quando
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
    """Depois de transmitir pelo sistema: guarda data/hora, número, recibo e declaração.
    O DAS e o extrato guardados eram da declaração anterior (retificadora muda os valores):
    saem, para o próximo Gerar DAS trazer a guia certa."""
    d = _primeiro(dados_resposta(resp))
    for tipo in ("das", "extrato"):
        velho = documento(db, eid, comp, tipo)
        if velho:
            db.delete(velho)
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


# ---- emissão do DAS sem duplicar (v0.14.0) ---------------------------------
class ErroDas(RuntimeError):
    """Erro ao emitir o DAS. pendente=True: pedido bloqueado porque a última tentativa
    ficou sem resposta da Receita (precisa de confirmação para gerar outro)."""
    def __init__(self, msg: str, pendente: bool = False, em_andamento: bool = False):
        super().__init__(msg)
        self.pendente = pendente
        self.em_andamento = em_andamento


_travas: dict[tuple[int, date], threading.Lock] = {}
_travas_lock = threading.Lock()


@contextmanager
def trava_das(eid: int, comp: date):
    """Um Gerar DAS por empresa e competência de cada vez (duplo clique, duas abas,
    Apuração e Radar ao mesmo tempo). O segundo pedido recebe erro em vez de emitir outro DAS."""
    with _travas_lock:
        t = _travas.setdefault((eid, comp), threading.Lock())
    if not t.acquire(blocking=False):
        raise ErroDas(f"Já há um Gerar DAS de {comp:%m/%Y} em andamento para esta empresa. "
                      "Aguarde terminar: pedir de novo geraria outro DAS na Receita.", em_andamento=True)
    try:
        yield
    finally:
        t.release()


def das_desatualizado(doc: DocumentoPgdas, comp: date, hoje: date | None = None) -> bool:
    """O DAS guardado foi gerado até o vencimento, que já passou: os valores mudaram
    (multa e juros), então é preciso gerar de novo."""
    from ..routers.esteira import vencimento_das
    hoje = hoje or date.today()
    venc = vencimento_das(comp)
    return utc(doc.obtido_em).astimezone(BRASILIA).date() <= venc < hoje


def das_guardado_valido(db: Session, eid: int, comp: date) -> DocumentoPgdas | None:
    doc = documento(db, eid, comp, "das")
    return doc if doc and not das_desatualizado(doc, comp) else None


def emitir_das(db: Session, cliente, cnpj: str, eid: int, comp: date, novo: bool = False,
               confirmar_pendente: bool = False) -> tuple[DocumentoPgdas, bool]:
    """O DAS da competência: o guardado (se ainda vale) ou um novo pelo GERARDAS12.

    cliente: o ClienteIntegra ou uma função que o cria (só chamada se precisar emitir).
    novo: força um DAS novo mesmo havendo um guardado válido.
    confirmar_pendente: o usuário confirmou gerar outro DAS depois de uma tentativa sem resposta.
    Devolve (documento, reaproveitado). Faz commit."""
    from .integra_contador import ErroIntegra
    with trava_das(eid, comp):
        db.expire_all()  # o que outro pedido gravou enquanto este esperava
        if not novo:
            doc = das_guardado_valido(db, eid, comp)
            if doc:
                return doc, True
        r = radar(db, eid, comp, criar=False)
        if r and r.das_pendente_em and not confirmar_pendente:
            quando = utc(r.das_pendente_em).astimezone(BRASILIA)
            raise ErroDas(f"A última tentativa de gerar o DAS de {comp:%m/%Y} ({quando:%d/%m/%Y %H:%M}) ficou sem "
                          "resposta da Receita e o DAS PODE ter sido gerado lá. Confira no PGDAS-D (ou em Radar "
                          "PGDAS > Consultar na Receita) antes de gerar outro, para não ficar com dois.", pendente=True)
        cli = cliente() if callable(cliente) else cliente
        pa = int(comp.strftime("%Y%m"))
        try:
            resp = cli.gerar_das(cnpj, pa)
        except ErroIntegra as ex:
            db.rollback()
            if ex.indeterminado:
                radar(db, eid, comp).das_pendente_em = datetime.now(timezone.utc)
                db.commit()
            raise
        doc = registrar_das(db, eid, comp, resp)
        if not doc:
            db.rollback()
            raise ErroDas(f"O PGDAS-D não devolveu o PDF do DAS de {comp:%m/%Y}.")
        radar(db, eid, comp).das_pendente_em = None
        a = db.scalar(select(Apuracao).where(Apuracao.empresa_id == eid, Apuracao.competencia == comp))
        if a:
            a.das_gerado_em = datetime.now(timezone.utc)
            a.erro_etapa = a.erro_msg = a.erro_em = None
        db.commit()
        return doc, False
