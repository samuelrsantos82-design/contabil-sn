"""Esteira de entregas: em que etapa está cada empresa numa competência."""
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Apuracao, ConfigIntegra, Empresa, NotaFiscal, utc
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
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True)).order_by(Empresa.razao_social)):
        a = apuracoes.get(e.id)
        if a and a.das_gerado_em:
            etapa = "concluido"
        elif a and a.situacao == "transmitida":
            etapa = "transmitido"
        elif a:
            etapa = "apurado"
        elif notas.get(e.id):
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
        cartoes.append({
            "empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj, "etapa": etapa,
            "notas": notas.get(e.id, 0),
            "receita": str(a.receita_mes) if a else None,
            "valor_das": str(a.valor_das) if a else None,
            "ultima_importacao": e.ultima_importacao,
            "alertas": alertas,
        })
    venc = vencimento_das(comp)
    return {
        "competencia": competencia,
        "vencimento": venc.isoformat(),
        "dias_para_vencer": (venc - date.today()).days,
        "etapas": [{"id": i, "titulo": t} for i, t in ETAPAS],
        "cartoes": cartoes,
    }
