"""Cadastro de tomadores de serviços (Tributário > Tomador)."""
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import NotaFiscal, Tomador
from ..security import usuario_atual
from ..services.municipios import UF_POR_CODIGO, codigo_por_nome
from ..services.tomadores import importar_das_notas, proximo_codigo

router = APIRouter(prefix="/api/tomadores", tags=["tomadores"], dependencies=[Depends(usuario_atual)])
UFS = set(UF_POR_CODIGO.values())


def _doc_valido(doc: str) -> bool:
    from .contadores import cpf_valido
    from .empresas import cnpj_valido
    return cnpj_valido(doc) if len(doc) == 14 else cpf_valido(doc) if len(doc) == 11 else False


def _limpo(v: str | None) -> str | None:
    v = " ".join((v or "").split())
    return v or None


class DadosTomador(BaseModel):
    documento: str
    nome: str
    cep: str | None = None
    logradouro: str | None = None
    municipio: str | None = None
    uf: str | None = None
    pais: str | None = "Brasil"

    @field_validator("documento")
    @classmethod
    def _doc(cls, v):
        v = re.sub(r"\D", "", v or "")
        if len(v) not in (11, 14):
            raise ValueError("Informe um CNPJ (14 dígitos) ou CPF (11 dígitos)")
        return v

    @field_validator("nome")
    @classmethod
    def _nome(cls, v):
        v = _limpo(v)
        if not v or len(v) < 2:
            raise ValueError("Informe a razão social ou o nome")
        return v[:200]

    @field_validator("cep")
    @classmethod
    def _cep(cls, v):
        v = re.sub(r"\D", "", v or "")
        if v and len(v) != 8:
            raise ValueError("CEP deve ter 8 dígitos")
        return v or None

    @field_validator("uf")
    @classmethod
    def _uf(cls, v):
        v = (v or "").strip().upper()
        if v and v not in UFS and v != "EX":
            raise ValueError("UF inválida")
        return v or None

    @field_validator("logradouro", "municipio", "pais")
    @classmethod
    def _texto(cls, v):
        return _limpo(v)


def publico(t: Tomador, notas: int = 0) -> dict:
    return {"id": t.id, "codigo": t.codigo, "documento": t.documento, "nome": t.nome, "cep": t.cep,
            "logradouro": t.logradouro, "municipio": t.municipio, "uf": t.uf, "pais": t.pais,
            "origem": t.origem, "padrao": t.codigo == 1, "notas": notas}


def _aplicar(db: Session, t: Tomador, d: DadosTomador):
    if t.codigo != 1 and not _doc_valido(d.documento):
        raise HTTPException(400, "CNPJ/CPF inválido")
    outro = db.scalar(select(Tomador).where(Tomador.documento == d.documento, Tomador.id != (t.id or 0)))
    if outro:
        raise HTTPException(400, f"Este CNPJ/CPF já está cadastrado no tomador código {outro.codigo}")
    for k, v in d.model_dump().items():
        setattr(t, k, v)
    t.cod_municipio = codigo_por_nome(d.municipio, d.uf)


@router.get("")
def listar(db: Session = Depends(get_db)):
    uso = dict(db.execute(select(NotaFiscal.tomador_doc, func.count(NotaFiscal.id))
                          .where(NotaFiscal.tipo == "emitida").group_by(NotaFiscal.tomador_doc)).all())
    return [publico(t, uso.get(t.documento, 0)) for t in db.scalars(select(Tomador).order_by(Tomador.codigo))]


@router.post("")
def criar(dados: DadosTomador, db: Session = Depends(get_db)):
    t = Tomador(codigo=proximo_codigo(db), origem="manual")
    _aplicar(db, t, dados)
    db.add(t)
    db.commit()
    return publico(t)


@router.put("/{tid}")
def alterar(tid: int, dados: DadosTomador, db: Session = Depends(get_db)):
    t = db.get(Tomador, tid)
    if not t:
        raise HTTPException(404, "Tomador não encontrado")
    _aplicar(db, t, dados)
    db.commit()
    return publico(t)


@router.delete("/{tid}")
def remover(tid: int, db: Session = Depends(get_db)):
    t = db.get(Tomador, tid)
    if not t:
        raise HTTPException(404, "Tomador não encontrado")
    if t.codigo == 1:
        raise HTTPException(400, "O Tomador Padrão (código 1) não pode ser excluído")
    if db.scalar(select(func.count(NotaFiscal.id)).where(NotaFiscal.tomador_doc == t.documento)):
        raise HTTPException(400, "Este tomador tem notas fiscais importadas e não pode ser excluído")
    db.delete(t)
    db.commit()
    return {"ok": True}


@router.post("/importar-das-notas")
def importar(db: Session = Depends(get_db)):
    """Cadastra os tomadores das notas já importadas que ainda não estão no cadastro."""
    novos = importar_das_notas(db)
    db.commit()
    return {"novos": novos}
