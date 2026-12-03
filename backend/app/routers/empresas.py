import re
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Empresa, NotaFiscal, ReceitaHistorica, utc
from ..security import usuario_atual

router = APIRouter(prefix="/api/empresas", tags=["empresas"], dependencies=[Depends(usuario_atual)])

ANEXOS = {"I", "II", "III", "IV", "V"}


def cnpj_valido(cnpj: str) -> bool:
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False
    def dv(base, pesos):
        s = sum(int(a) * b for a, b in zip(base, pesos)) % 11
        return "0" if s < 2 else str(11 - s)
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    d1 = dv(cnpj[:12], p1)
    d2 = dv(cnpj[:12] + d1, [6] + p1)
    return cnpj[12:] == d1 + d2


class DadosEmpresa(BaseModel):
    cnpj: str
    razao_social: str
    nome_fantasia: str | None = None
    municipio: str | None = None
    uf: str | None = None
    data_abertura: date | None = None
    anexo_padrao: str = "III"
    fator_r: bool = False
    certificado_id: int | None = None
    ativa: bool = True

    @field_validator("cnpj")
    @classmethod
    def _cnpj(cls, v):
        v = re.sub(r"\D", "", v)
        if not cnpj_valido(v):
            raise ValueError("CNPJ inválido")
        return v

    @field_validator("anexo_padrao")
    @classmethod
    def _anexo(cls, v):
        if v not in ANEXOS:
            raise ValueError("Anexo deve ser I, II, III, IV ou V")
        return v


def publico(e: Empresa, db: Session | None = None):
    d = {c: getattr(e, c) for c in ("id", "cnpj", "razao_social", "nome_fantasia", "municipio", "uf",
                                    "data_abertura", "anexo_padrao", "fator_r", "certificado_id",
                                    "ultimo_nsu", "ultima_importacao", "ativa")}
    if e.certificado:
        d["certificado"] = {"titular": e.certificado.titular, "validade": utc(e.certificado.validade).isoformat()}
    if db is not None:
        d["total_notas"] = db.scalar(select(func.count(NotaFiscal.id)).where(NotaFiscal.empresa_id == e.id))
    return d


@router.get("")
def listar(db: Session = Depends(get_db)):
    return [publico(e, db) for e in db.scalars(select(Empresa).order_by(Empresa.razao_social))]


@router.post("")
def criar(dados: DadosEmpresa, db: Session = Depends(get_db)):
    if db.scalar(select(Empresa).where(Empresa.cnpj == dados.cnpj)):
        raise HTTPException(400, "Empresa já cadastrada")
    e = Empresa(**dados.model_dump())
    db.add(e)
    db.commit()
    return publico(e, db)


@router.get("/{eid}")
def obter(eid: int, db: Session = Depends(get_db)):
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return publico(e, db)


@router.put("/{eid}")
def alterar(eid: int, dados: DadosEmpresa, db: Session = Depends(get_db)):
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    for k, v in dados.model_dump().items():
        setattr(e, k, v)
    db.commit()
    return publico(e, db)


@router.delete("/{eid}")
def remover(eid: int, db: Session = Depends(get_db)):
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    db.delete(e)
    db.commit()
    return {"ok": True}


# ---- Receitas de meses anteriores (para RBT12) ----
class Receita(BaseModel):
    competencia: str  # AAAA-MM
    receita: Decimal = Decimal(0)
    folha: Decimal = Decimal(0)


@router.get("/{eid}/receitas-historicas")
def listar_historico(eid: int, db: Session = Depends(get_db)):
    q = select(ReceitaHistorica).where(ReceitaHistorica.empresa_id == eid).order_by(ReceitaHistorica.competencia)
    return [{"competencia": r.competencia.strftime("%Y-%m"), "receita": str(r.receita), "folha": str(r.folha)}
            for r in db.scalars(q)]


@router.put("/{eid}/receitas-historicas")
def salvar_historico(eid: int, itens: list[Receita], db: Session = Depends(get_db)):
    if not db.get(Empresa, eid):
        raise HTTPException(404, "Empresa não encontrada")
    for it in itens:
        comp = date.fromisoformat(it.competencia + "-01")
        r = db.scalar(select(ReceitaHistorica).where(ReceitaHistorica.empresa_id == eid,
                                                     ReceitaHistorica.competencia == comp))
        if r is None:
            r = ReceitaHistorica(empresa_id=eid, competencia=comp)
            db.add(r)
        r.receita = it.receita
        r.folha = it.folha
    db.commit()
    return listar_historico(eid, db)
