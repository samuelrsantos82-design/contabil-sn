"""Esteira de entregas: em que etapa está cada empresa numa competência."""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Apuracao, ConfigIntegra, Empresa, NotaFiscal, cliente_na_competencia, na_competencia, utc
from ..security import usuario_atual

router = APIRouter(prefix="/api/esteira", tags=["esteira"], dependencies=[Depends(usuario_atual)])

ETAPAS = [
    ("aguardando", "Aguardando notas"),
    ("importado", "Notas importadas"),
    ("apurado", "Apurado"),
    ("transmitido", "Transmitido"),
    ("concluido", "DAS gerado"),
]


def vencimento_das(comp: date) -> date:
    """DAS vence no dia 20 do mês seguinte ao período de apuração."""
    ano, mes = (comp.year + 1, 1) if comp.month == 12 else (comp.year, comp.month + 1)
    return date(ano, mes, 20)


ETAPAS_FLUXO = [("notas", "Notas"), ("apuracao", "Apuração"), ("transmissao", "Transmissão"), ("das", "DAS")]


def _status_etapas(e: Empresa, a: Apuracao | None, n_notas: int, etapa: str, comp: date, fim: date,
                   agora: datetime) -> dict:
    """Status de cada parte do processo: aguardando | execucao | erro | concluido (+ detalhe)."""
    from datetime import timedelta
    st = {}
    # Notas
    tentou_no_periodo = e.importacao_em and utc(e.importacao_em).date() >= comp
    if e.importacao_status == "executando" and e.importacao_em and agora - utc(e.importacao_em) < timedelta(minutes=10):
        st["notas"] = ("execucao", "Buscando notas no Portal Nacional")
    elif e.importacao_status == "erro" and tentou_no_periodo:
        st["notas"] = ("erro", e.importacao_erro or "Erro na busca de notas")
    elif n_notas or etapa != "aguardando":
        mes_aberto = agora.date() < fim
        st["notas"] = ("execucao", f"{n_notas} nota(s) até agora; a competência ainda não terminou") if mes_aberto \
            else ("concluido", f"{n_notas} nota(s) importada(s)" if n_notas else "Consultado: sem NF no período")
    else:
        st["notas"] = ("aguardando", "Notas ainda não buscadas")
    # Apuração, transmissão e DAS
    erro = (a.erro_etapa, a.erro_msg) if a and a.erro_etapa else (None, None)
    if erro[0] == "serpro":
        st["apuracao"] = ("erro", erro[1])
    elif not a:
        st["apuracao"] = ("aguardando", "Apuração não salva")
    elif a.situacao == "rascunho":
        st["apuracao"] = ("execucao", "Prévia salva; falta conferir no SERPRO")
    else:
        st["apuracao"] = ("concluido", "Calculada no PGDAS-D")
    if erro[0] == "transmitir":
        st["transmissao"] = ("erro", erro[1])
    elif a and a.situacao == "transmitida":
        st["transmissao"] = ("concluido", "Declaração transmitida")
    elif a and a.situacao == "calculada_serpro":
        st["transmissao"] = ("execucao", "Pronta para transmitir")
    else:
        st["transmissao"] = ("aguardando", "Não transmitida")
    from .apuracao import sem_das_a_pagar
    if a and sem_das_a_pagar(a):
        st["das"] = ("concluido", "Sem DAS a pagar")
    elif erro[0] == "das":
        st["das"] = ("erro", erro[1])
    elif a and a.das_gerado_em:
        st["das"] = ("concluido", "DAS gerado")
    elif a and a.situacao == "transmitida":
        st["das"] = ("execucao", "Falta gerar o DAS")
    else:
        st["das"] = ("aguardando", "DAS não gerado")
    return {k: {"status": v[0], "detalhe": v[1]} for k, v in st.items()}


@router.get("")
def esteira(competencia: str, db: Session = Depends(get_db)):
    try:
        comp = date.fromisoformat(competencia + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")
    fim = date(comp.year + (comp.month == 12), comp.month % 12 + 1, 1)

    notas = dict(db.execute(
        select(NotaFiscal.empresa_id, func.count(NotaFiscal.id))
        .where(NotaFiscal.tipo == "emitida", NotaFiscal.cancelada.is_(False),
               NotaFiscal.competencia >= comp, NotaFiscal.competencia < fim)
        .group_by(NotaFiscal.empresa_id)).all())
    apuracoes = {a.empresa_id: a for a in db.scalars(select(Apuracao).where(Apuracao.competencia == comp))}

    cartoes = []
    agora = datetime.now(timezone.utc)
    cfg = db.scalar(select(ConfigIntegra))
    cert_escritorio = cfg.certificado if cfg else None
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp)).order_by(Empresa.razao_social)):
        a = apuracoes.get(e.id)
        from .apuracao import sem_das_a_pagar
        if a and (a.das_gerado_em or sem_das_a_pagar(a)):
            etapa = "concluido"
        elif a and a.situacao == "transmitida":
            etapa = "transmitido"
        elif a:
            etapa = "apurado"
        elif notas.get(e.id) or (e.ultima_importacao and utc(e.ultima_importacao).date() >= comp):
            # Já buscou no portal depois do início da competência: mesmo sem nota, está importado
            etapa = "importado"
        else:
            etapa = "aguardando"
        alertas = []
        cert = e.certificado or cert_escritorio
        if not cert:
            alertas.append("Sem certificado")
        elif utc(cert.validade) < agora:
            alertas.append("Certificado vencido")
        if not e.cnaes:
            alertas.append("Sem CNAE")
        status = _status_etapas(e, a, notas.get(e.id, 0), etapa, comp, fim, agora)
        cartoes.append({
            "status": status,
            "empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj, "etapa": etapa,
            "notas": notas.get(e.id, 0),
            "receita": str(a.receita_mes) if a else None,
            "valor_das": str(a.valor_das) if a else None,
            "ultima_importacao": e.ultima_importacao,
            "sem_notas": etapa == "importado" and not notas.get(e.id),
            "alertas": alertas,
        })
    venc = vencimento_das(comp)
    return {
        "competencia": competencia,
        "vencimento": venc.isoformat(),
        "dias_para_vencer": (venc - date.today()).days,
        "etapas": [{"id": i, "titulo": t} for i, t in ETAPAS],
        "fluxo": [{"id": i, "titulo": t} for i, t in ETAPAS_FLUXO],
        "cartoes": cartoes,
    }


@router.get("/apuracoes")
def apuracoes(competencia: str, db: Session = Depends(get_db)):
    """Prévia da apuração de todas as empresas ativas numa competência."""
    from .apuracao import dados_apuracao, sem_das_a_pagar
    try:
        comp = date.fromisoformat(competencia + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")
    salvas = {a.empresa_id: a for a in db.scalars(select(Apuracao).where(Apuracao.competencia == comp))}
    linhas = []
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp)).order_by(Empresa.razao_social)):
        a = salvas.get(e.id)
        try:
            res, qtd, _ = dados_apuracao(db, e, comp)
            calc = {"receita_mes": str(res.receita_mes), "rbt12": str(res.rbt12), "valor_das": str(res.valor_das),
                    "quantidade_notas": qtd, "erro": None}
        except Exception as ex:  # noqa: BLE001 - uma empresa com problema não derruba a lista
            calc = {"receita_mes": None, "rbt12": None, "valor_das": None, "quantidade_notas": 0, "erro": str(ex)}
        linhas.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                       **calc, "situacao": a.situacao if a else None,
                       "das_gerado": bool(a and a.das_gerado_em), "sem_das": bool(a and sem_das_a_pagar(a)), "fechada": bool(a and a.fechada),
                       "valor_salvo": str(a.valor_das) if a else None})
    return linhas


class Lote(BaseModel):
    competencia: str
    empresas: list[int]
    operacao: str  # salvar | fechar | reabrir


@router.post("/apuracoes/lote")
def apuracoes_lote(pedido: Lote, db: Session = Depends(get_db)):
    """Executa a mesma operação na apuração de várias empresas."""
    from .apuracao import fechar, reabrir, salvar
    acoes = {"salvar": salvar, "fechar": fechar, "reabrir": reabrir}
    if pedido.operacao not in acoes:
        raise HTTPException(400, "Operação inválida")
    try:
        comp = date.fromisoformat(pedido.competencia + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")
    resultados = []
    for eid in pedido.empresas:
        e = db.get(Empresa, eid)
        if e and not cliente_na_competencia(e, comp):
            resultados.append({"empresa_id": eid, "ok": False, "razao_social": e.razao_social,
                               "mensagem": "A Competência início da empresa é posterior a esta competência"})
            continue
        try:
            acoes[pedido.operacao](eid, pedido.competencia, db)
            resultados.append({"empresa_id": eid, "ok": True, "mensagem": "OK"})
        except HTTPException as ex:
            db.rollback()
            resultados.append({"empresa_id": eid, "ok": False, "mensagem": ex.detail})
        except Exception as ex:  # noqa: BLE001
            db.rollback()
            resultados.append({"empresa_id": eid, "ok": False, "mensagem": str(ex)})
        resultados[-1]["razao_social"] = e.razao_social if e else "?"
    return {"ok": sum(r["ok"] for r in resultados), "erro": sum(not r["ok"] for r in resultados), "resultados": resultados}
