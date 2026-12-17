"""Cadastro de contadores (assinam as declarações das empresas)."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Contador, Empresa
from ..security import usuario_atual

router = APIRouter(prefix="/api/contadores", tags=["contadores"], dependencies=[Depends(usuario_atual)])


def cpf_valido(cpf: str) -> bool:
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for n in (9, 10):
        soma = sum(int(cpf[i]) * (n + 1 - i) for i in range(n))
        if (soma * 10 % 11) % 10 != int(cpf[n]):
            return False
    return True


class DadosContador(BaseModel):
    codigo: str | None = None
    nome: str
    cpf: str | None = None
    crc: str | None = None

    @field_validator("nome")
    @classmethod
    def _nome(cls, v):
        v = " ".join(v.split())
        if len(v) < 3:
            raise ValueError("Informe o nome do contador")
        return v

    @field_validator("cpf")
    @classmethod
    def _cpf(cls, v):
        if not v:
            return None
        v = re.sub(r"\D", "", v)
        if not cpf_valido(v):
            raise ValueError("CPF inválido")
        return v

    @field_validator("crc", "codigo")
    @classmethod
    def _limpo(cls, v):
        return " ".join(v.split()).upper() if v and v.strip() else None


def publico(c: Contador, empresas: int = 0):
    return {"id": c.id, "codigo": c.codigo, "nome": c.nome, "cpf": c.cpf, "crc": c.crc, "empresas": empresas}


@router.get("")
def listar(db: Session = Depends(get_db)):
    uso = dict(db.execute(select(Empresa.contador_id, func.count(Empresa.id)).group_by(Empresa.contador_id)).all())
    return [publico(c, uso.get(c.id, 0)) for c in db.scalars(select(Contador).order_by(Contador.nome))]


@router.post("")
def criar(dados: DadosContador, db: Session = Depends(get_db)):
    if dados.cpf and db.scalar(select(Contador).where(Contador.cpf == dados.cpf)):
        raise HTTPException(400, "Já existe um contador com este CPF")
    c = Contador(**dados.model_dump())
    db.add(c)
    db.flush()
    # O primeiro contador vira o responsável das empresas que ainda não têm um
    if db.scalar(select(func.count(Contador.id))) == 1:
        for e in db.scalars(select(Empresa).where(Empresa.contador_id.is_(None))):
            e.contador_id = c.id
    db.commit()
    return publico(c)


@router.put("/{cid}")
def alterar(cid: int, dados: DadosContador, db: Session = Depends(get_db)):
    c = db.get(Contador, cid)
    if not c:
        raise HTTPException(404, "Contador não encontrado")
    if dados.cpf and db.scalar(select(Contador).where(Contador.cpf == dados.cpf, Contador.id != cid)):
        raise HTTPException(400, "Já existe um contador com este CPF")
    for k, v in dados.model_dump().items():
        setattr(c, k, v)
    db.commit()
    return publico(c)


@router.delete("/{cid}")
def remover(cid: int, db: Session = Depends(get_db)):
    c = db.get(Contador, cid)
    if not c:
        raise HTTPException(404, "Contador não encontrado")
    for e in db.scalars(select(Empresa).where(Empresa.contador_id == cid)):
        e.contador_id = None
    db.delete(c)
    db.commit()
    return {"ok": True}
