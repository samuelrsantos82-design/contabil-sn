"""v0.22.0: Pagamentos e-CAC > Consulta Pagamentos.

Integra Contador, sistema PAGTOWEB:
- PAGAMENTOS71 (Consultar): documentos de arrecadação pagos (DAS, DARF...) com data de
  arrecadação, vencimento, período de apuração, principal, multa, juros e desmembramentos.
  Filtro por intervaloDataArrecadacao; página de até 100 (primeiroDaPagina começa em 0).
- COMPARRECADACAO72 (Emitir): comprovante de arrecadação em PDF de um documento.
Documentação: apicenter.estaleiro.serpro.gov.br/documentacao/api-integra-contador
(Soluções > Integra-Pagamento > PGTOWEB).
"""
import json
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Apuracao, DocumentoDctfweb, Empresa, PagamentoEcac, PagamentoEcacParte, RadarPgdas, agora

POR_PAGINA = 100
MAX_PAGINAS = 20


def _data(v) -> date | None:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _dec(v) -> Decimal:
    try:
        return Decimal(str(v)).quantize(Decimal("0.01")) if v not in (None, "") else Decimal("0.00")
    except InvalidOperation:
        return Decimal("0.00")


def _cod(obj) -> tuple[str | None, str | None]:
    if not isinstance(obj, dict):
        return None, None
    return (str(obj["codigo"]) if obj.get("codigo") is not None else None), obj.get("descricao")


def documentos(resp: dict) -> list[dict]:
    """Lista de DocumentoArrecadacaoIC da resposta (dados pode vir como lista ou objeto com lista)."""
    d = resp.get("dados") if isinstance(resp, dict) else None
    if isinstance(d, str):
        try:
            d = json.loads(d)
        except ValueError:
            return []
    if isinstance(d, dict):
        for v in d.values():
            if isinstance(v, list):
                return [x for x in v if isinstance(x, dict)]
        return [d] if d.get("numeroDocumento") else []
    return [x for x in d if isinstance(x, dict)] if isinstance(d, list) else []


def consultar(cli, e: Empresa, ini: date, fim: date) -> list[dict]:
    """Chama o PAGAMENTOS71 página a página até vir menos que uma página cheia."""
    todos, primeiro = [], 0
    for _ in range(MAX_PAGINAS):
        resp = cli.chamar(e.cnpj, "PAGTOWEB", "PAGAMENTOS71", {
            "intervaloDataArrecadacao": {"dataInicial": ini.isoformat(), "dataFinal": fim.isoformat()},
            "primeiroDaPagina": primeiro, "tamanhoDaPagina": POR_PAGINA})
        docs = documentos(resp)
        todos += docs
        if len(docs) < POR_PAGINA:
            break
        primeiro += POR_PAGINA
    return todos


def gravar(db: Session, e: Empresa, docs: list[dict]) -> dict:
    novos = atualizados = 0
    for doc in docs:
        num = str(doc.get("numeroDocumento") or "").strip()
        if not num:
            continue
        pg = db.scalar(select(PagamentoEcac).where(PagamentoEcac.empresa_id == e.id, PagamentoEcac.numero_documento == num))
        if pg:
            atualizados += 1
        else:
            pg = PagamentoEcac(empresa_id=e.id, numero_documento=num)
            db.add(pg)
            novos += 1
        tipo = doc.get("tipo") or {}
        pg.tipo = (tipo.get("descricaoAbreviada") or tipo.get("descricao") or tipo.get("codigo") or "") if isinstance(tipo, dict) else str(tipo)
        pg.tipo_descricao = tipo.get("descricao") if isinstance(tipo, dict) else None
        pg.periodo_apuracao = _data(doc.get("periodoApuracao"))
        pg.data_arrecadacao = _data(doc.get("dataArrecadacao"))
        pg.data_vencimento = _data(doc.get("dataVencimento"))
        pg.codigo_receita, pg.descricao_receita = _cod(doc.get("receitaPrincipal"))
        pg.referencia = doc.get("referencia")
        pg.valor_total, pg.valor_principal = _dec(doc.get("valorTotal")), _dec(doc.get("valorPrincipal"))
        pg.valor_multa, pg.valor_juros = _dec(doc.get("valorMulta")), _dec(doc.get("valorJuros"))
        pg.valor_saldo = _dec(doc.get("valorSaldoTotal"))
        pg.resposta_json = json.dumps(doc, ensure_ascii=False)
        pg.consultado_em = agora()
        pg.partes = []
        for i, p in enumerate(doc.get("desmembramentos") or []):
            if not isinstance(p, dict):
                continue
            cod, desc = _cod(p.get("receitaPrincipal"))
            pg.partes.append(PagamentoEcacParte(
                sequencial=int(p.get("sequencial") or i + 1) if str(p.get("sequencial") or "").isdigit() else i + 1,
                codigo_receita=cod, descricao_receita=desc, periodo_apuracao=_data(p.get("periodoApuracao")),
                valor_total=_dec(p.get("valorTotal")), valor_principal=_dec(p.get("valorPrincipal")),
                valor_multa=_dec(p.get("valorMulta")), valor_juros=_dec(p.get("valorJuros"))))
        db.flush()
        marcar_das_pago(db, pg)
    return {"novos": novos, "atualizados": atualizados}


def marcar_das_pago(db: Session, pg: PagamentoEcac):
    """DAS pago segundo a Receita: atualiza o Radar PGDAS da competência."""
    if "DAS" not in (pg.tipo or "").upper() or not pg.periodo_apuracao:
        return
    r = db.scalar(select(RadarPgdas).where(RadarPgdas.empresa_id == pg.empresa_id,
                                           RadarPgdas.competencia == pg.periodo_apuracao.replace(day=1)))
    if r and not r.das_pago:
        r.das_pago = True


def vinculo(db: Session, pg: PagamentoEcac) -> str | None:
    """Com o que o pagamento casa no sistema: a apuração (DAS) ou o DARF guardado da DCTFWeb."""
    if not pg.periodo_apuracao:
        return None
    comp = pg.periodo_apuracao.replace(day=1)
    rot = f"{comp.month:02d}/{comp.year}"
    if "DAS" in (pg.tipo or "").upper():
        a = db.scalar(select(Apuracao.id).where(Apuracao.empresa_id == pg.empresa_id, Apuracao.competencia == comp))
        return f"Apuração {rot}" if a else None
    d = db.scalar(select(DocumentoDctfweb.id).where(DocumentoDctfweb.empresa_id == pg.empresa_id,
                                                     DocumentoDctfweb.competencia == comp, DocumentoDctfweb.tipo == "darf"))
    return f"DCTFWeb {rot}" if d else None
