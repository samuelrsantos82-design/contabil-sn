"""v0.16.0: Trabalhista > Tabelas de Cálculo: INSS e Imposto de Renda Pessoa Física por vigência,
usadas no cálculo do pró-labore."""
import json
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import TabelaInss, TabelaIrrf, utc
from ..security import usuario_atual
from ..services import tabelas_calculo as tc
from ..services.prolabore import calcular

router = APIRouter(prefix="/api/tabelas-calculo", tags=["tabelas-calculo"], dependencies=[Depends(usuario_atual)])


def _mes(v: str) -> date:
    try:
        return date.fromisoformat(str(v)[:7] + "-01")
    except ValueError:
        raise HTTPException(400, "Vigência deve estar no formato AAAA-MM")


def _s(v: Decimal | None) -> str | None:
    return None if v is None else str(v)


def _inss_json(t: TabelaInss) -> dict:
    return {"id": t.id, "vigencia": t.vigencia.strftime("%Y-%m"), "salario_minimo": _s(t.salario_minimo),
            "teto": _s(t.teto), "aliquota_ci": str(Decimal(t.aliquota_ci).normalize()), "faixas": json.loads(t.faixas_json),
            "observacao": t.observacao, "atualizado_em": utc(t.atualizado_em)}


def _irrf_json(t: TabelaIrrf) -> dict:
    return {"id": t.id, "vigencia": t.vigencia.strftime("%Y-%m"), "faixas": json.loads(t.faixas_json),
            "deducao_dependente": _s(t.deducao_dependente), "desconto_simplificado": _s(t.desconto_simplificado),
            "isencao_ate": _s(t.isencao_ate), "reducao_ate": _s(t.reducao_ate), "reducao_a": _s(t.reducao_a),
            "reducao_b": _s(t.reducao_b), "observacao": t.observacao, "atualizado_em": utc(t.atualizado_em)}


@router.get("")
def listar(competencia: str | None = None, db: Session = Depends(get_db)):
    """As duas tabelas, da vigência mais nova para a mais antiga, e as vigentes na competência."""
    comp = _mes(competencia) if competencia else date.today().replace(day=1)
    inss, irrf = tc.tabelas_vigentes(db, comp)
    return {
        "competencia": comp.strftime("%Y-%m"),
        "inss": [_inss_json(t) for t in db.scalars(select(TabelaInss).order_by(TabelaInss.vigencia.desc()))],
        "irrf": [_irrf_json(t) for t in db.scalars(select(TabelaIrrf).order_by(TabelaIrrf.vigencia.desc()))],
        "vigente": {"inss": inss.id if inss else None, "irrf": irrf.id if irrf else None},
    }


class DadosInss(BaseModel):
    vigencia: str
    salario_minimo: str
    teto: str
    aliquota_ci: str = "11"
    faixas: list[dict]
    observacao: str | None = None


class DadosIrrf(BaseModel):
    vigencia: str
    faixas: list[dict]
    deducao_dependente: str
    desconto_simplificado: str | None = "0"
    isencao_ate: str | None = None
    reducao_ate: str | None = None
    reducao_a: str | None = None
    reducao_b: str | None = None
    observacao: str | None = None


def _vigencia_livre(db: Session, modelo, vig: date, tid: int | None):
    outra = db.scalar(select(modelo).where(modelo.vigencia == vig, modelo.id != (tid or 0)))
    if outra:
        raise HTTPException(400, f"Já existe uma tabela com vigência {vig:%m/%Y}. Altere a existente.")


def _gravar_inss(db: Session, t: TabelaInss, d: DadosInss):
    vig = _mes(d.vigencia)
    _vigencia_livre(db, TabelaInss, vig, t.id)
    try:
        sm, teto, ci, faixas = tc.validar_inss(d.salario_minimo, d.teto, d.aliquota_ci, d.faixas)
    except tc.ErroTabela as ex:
        raise HTTPException(400, str(ex))
    t.vigencia, t.salario_minimo, t.teto, t.aliquota_ci = vig, sm, teto, ci
    t.faixas_json = json.dumps(faixas)
    t.observacao = (d.observacao or "").strip()[:255] or None


def _gravar_irrf(db: Session, t: TabelaIrrf, d: DadosIrrf):
    vig = _mes(d.vigencia)
    _vigencia_livre(db, TabelaIrrf, vig, t.id)
    try:
        v = tc.validar_irrf(d.faixas, d.deducao_dependente, d.desconto_simplificado, d.isencao_ate, d.reducao_ate,
                            d.reducao_a, d.reducao_b)
    except tc.ErroTabela as ex:
        raise HTTPException(400, str(ex))
    t.vigencia = vig
    t.faixas_json = json.dumps(v.pop("faixas"))
    for k, x in v.items():
        setattr(t, k, x)
    t.observacao = (d.observacao or "").strip()[:255] or None


@router.post("/inss")
def criar_inss(d: DadosInss, db: Session = Depends(get_db)):
    t = TabelaInss()
    _gravar_inss(db, t, d)
    db.add(t)
    db.commit()
    return _inss_json(t)


@router.put("/inss/{tid}")
def alterar_inss(tid: int, d: DadosInss, db: Session = Depends(get_db)):
    t = db.get(TabelaInss, tid)
    if not t:
        raise HTTPException(404, "Tabela não encontrada")
    _gravar_inss(db, t, d)
    db.commit()
    return _inss_json(t)


@router.post("/irrf")
def criar_irrf(d: DadosIrrf, db: Session = Depends(get_db)):
    t = TabelaIrrf()
    _gravar_irrf(db, t, d)
    db.add(t)
    db.commit()
    return _irrf_json(t)


@router.put("/irrf/{tid}")
def alterar_irrf(tid: int, d: DadosIrrf, db: Session = Depends(get_db)):
    t = db.get(TabelaIrrf, tid)
    if not t:
        raise HTTPException(404, "Tabela não encontrada")
    _gravar_irrf(db, t, d)
    db.commit()
    return _irrf_json(t)


def _excluir(db: Session, modelo, tid: int):
    t = db.get(modelo, tid)
    if not t:
        raise HTTPException(404, "Tabela não encontrada")
    if db.scalar(select(func.count(modelo.id))) <= 1:
        raise HTTPException(400, "Esta é a única tabela cadastrada: o pró-labore precisa dela para o cálculo")
    db.delete(t)
    db.commit()
    return {"ok": True}


@router.delete("/inss/{tid}")
def excluir_inss(tid: int, db: Session = Depends(get_db)):
    return _excluir(db, TabelaInss, tid)


@router.delete("/irrf/{tid}")
def excluir_irrf(tid: int, db: Session = Depends(get_db)):
    return _excluir(db, TabelaIrrf, tid)


@router.get("/simular")
def simular(valor: Decimal, competencia: str, dependentes: int = 0, db: Session = Depends(get_db)):
    """Pró-labore calculado com as tabelas vigentes na competência."""
    comp = _mes(competencia)
    c = calcular(valor, comp, dependentes, tc.parametros(db, comp))
    return {k: (str(v) if isinstance(v, Decimal) else v) for k, v in c.__dict__.items()}
