"""v0.18.0: cadastro de serviços (Tributário > Serviço)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Empresa, NotaFiscal, Servico
from ..security import usuario_atual
from ..services.servicos import ANEXOS, formatar_codigo, importar_das_notas, normalizar_codigo, proximo_codigo

router = APIRouter(prefix="/api/servicos", tags=["servicos"], dependencies=[Depends(usuario_atual)])


class DadosServico(BaseModel):
    codigo_tributacao: str
    descricao: str
    anexo: str | None = None
    fator_r: bool = False
    observacao: str | None = None

    @field_validator("codigo_tributacao")
    @classmethod
    def _cod(cls, v):
        v = normalizar_codigo(v) or ""
        if len(v) != 6:
            raise ValueError("Informe o código de tributação nacional com 6 dígitos (ex.: 01.07.01)")
        return v

    @field_validator("descricao")
    @classmethod
    def _desc(cls, v):
        v = " ".join((v or "").split())
        if len(v) < 3:
            raise ValueError("Informe a descrição do serviço")
        return v[:400]

    @field_validator("anexo")
    @classmethod
    def _anexo(cls, v):
        v = (v or "").strip().upper() or None
        if v and v not in ANEXOS:
            raise ValueError("Anexo inválido: use de I a V")
        return v

    @field_validator("observacao")
    @classmethod
    def _obs(cls, v):
        v = " ".join((v or "").split())
        return v[:400] or None


def publico(s: Servico, notas: int = 0, empresas: int = 0) -> dict:
    return {"id": s.id, "codigo": s.codigo, "codigo_tributacao": s.codigo_tributacao,
            "codigo_formatado": formatar_codigo(s.codigo_tributacao), "descricao": s.descricao,
            "anexo": s.anexo, "fator_r": bool(s.fator_r), "observacao": s.observacao, "origem": s.origem,
            "notas": notas, "empresas": empresas, "atualizado_em": s.atualizado_em}


def _aplicar(db: Session, s: Servico, d: DadosServico):
    if d.fator_r and d.anexo not in ("III", "V"):
        raise HTTPException(400, "Fator R só vale para serviços do Anexo III ou V")
    outro = db.scalar(select(Servico).where(Servico.codigo_tributacao == d.codigo_tributacao, Servico.id != (s.id or 0)))
    if outro:
        raise HTTPException(400, f"Este código de tributação já está cadastrado no serviço código {outro.codigo}")
    for k, v in d.model_dump().items():
        setattr(s, k, v)


@router.get("")
def listar(db: Session = Depends(get_db)):
    uso: dict[str, list[int]] = {}
    for cod, n, emp in db.execute(select(NotaFiscal.codigo_servico, func.count(NotaFiscal.id),
                                         func.count(func.distinct(NotaFiscal.empresa_id)))
                                  .where(NotaFiscal.tipo == "emitida", NotaFiscal.codigo_servico.is_not(None))
                                  .group_by(NotaFiscal.codigo_servico)):
        c = normalizar_codigo(cod)
        if c:
            u = uso.setdefault(c, [0, 0])
            u[0] += n
            u[1] = max(u[1], emp)
    por_servico = db.scalar(select(func.count(Empresa.id)).where(Empresa.tributacao_anexo == "servico", Empresa.ativa.is_(True))) or 0
    return {"servicos": [publico(s, *uso.get(s.codigo_tributacao, [0, 0]))
                         for s in db.scalars(select(Servico).order_by(Servico.codigo))],
            "empresas_por_servico": por_servico}


@router.post("")
def criar(dados: DadosServico, db: Session = Depends(get_db)):
    s = Servico(codigo=proximo_codigo(db), origem="manual")
    _aplicar(db, s, dados)
    db.add(s)
    db.commit()
    return publico(s)


@router.put("/{sid}")
def alterar(sid: int, dados: DadosServico, db: Session = Depends(get_db)):
    s = db.get(Servico, sid)
    if not s:
        raise HTTPException(404, "Serviço não encontrado")
    _aplicar(db, s, dados)
    db.commit()
    return publico(s)


@router.delete("/{sid}")
def remover(sid: int, db: Session = Depends(get_db)):
    s = db.get(Servico, sid)
    if not s:
        raise HTTPException(404, "Serviço não encontrado")
    codigos = [c for c in db.scalars(select(func.distinct(NotaFiscal.codigo_servico))
                                     .where(NotaFiscal.tipo == "emitida")) if normalizar_codigo(c) == s.codigo_tributacao]
    if codigos:
        raise HTTPException(400, "Este serviço tem notas fiscais importadas e não pode ser excluído")
    db.delete(s)
    db.commit()
    return {"ok": True}


@router.post("/importar-das-notas")
def importar(db: Session = Depends(get_db)):
    """Cadastra os serviços das notas já importadas que ainda não estão no cadastro."""
    novos = importar_das_notas(db)
    db.commit()
    return {"novos": novos}
