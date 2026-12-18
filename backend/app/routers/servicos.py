"""v0.18.0: cadastro de serviços (Tributário > Serviço)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Empresa, NotaFiscal, Servico
from ..security import usuario_atual
import os
from datetime import datetime, timezone

from ..services import analista, configuracoes, ctribnac
from ..services.servicos import ANEXOS, formatar_codigo, importar_das_notas, normalizar_codigo, proximo_codigo

router = APIRouter(prefix="/api/servicos", tags=["servicos"], dependencies=[Depends(usuario_atual)])


class DadosServico(BaseModel):
    codigo_tributacao: str
    descricao: str | None = None  # v0.19.1: vem da tabela cTribNac; só é usada se o código não estiver nela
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
        return v[:400] or None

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


def publico(s: Servico, notas: int = 0, empresas: int = 0, oficial: bool | None = None) -> dict:
    return {"descricao_oficial": oficial,"id": s.id, "codigo": s.codigo, "codigo_tributacao": s.codigo_tributacao,
            "codigo_formatado": formatar_codigo(s.codigo_tributacao), "descricao": s.descricao,
            "anexo": s.anexo, "fator_r": bool(s.fator_r), "observacao": s.observacao, "origem": s.origem,
            "notas": notas, "empresas": empresas, "atualizado_em": s.atualizado_em,
            "classificado_por": s.classificado_por,
            "ia": {"anexo": s.ia_anexo, "fator_r": bool(s.ia_fator_r), "justificativa": s.ia_justificativa,
                   "confianca": s.ia_confianca, "em": s.ia_em,
                   "igual": s.ia_anexo == s.anexo and bool(s.ia_fator_r) == bool(s.fator_r)} if s.ia_anexo else None}


def _aplicar(db: Session, s: Servico, d: DadosServico):
    if d.fator_r and d.anexo not in ("III", "V"):
        raise HTTPException(400, "Fator R só vale para serviços do Anexo III ou V")
    outro = db.scalar(select(Servico).where(Servico.codigo_tributacao == d.codigo_tributacao, Servico.id != (s.id or 0)))
    if outro:
        raise HTTPException(400, f"Este código de tributação já está cadastrado no serviço código {outro.codigo}")
    oficial = ctribnac.descricao(db, d.codigo_tributacao)
    if oficial:
        d.descricao = oficial[:400]
    elif not d.descricao or len(d.descricao) < 3:
        raise HTTPException(400, f"O código {formatar_codigo(d.codigo_tributacao)} não está na tabela cTribNac da NFS-e. "
                                 "Confira o código ou informe a descrição do serviço")
    mudou = (d.anexo, d.fator_r) != (s.anexo, bool(s.fator_r))
    for k, v in d.model_dump().items():
        setattr(s, k, v)
    if mudou:
        # igual à sugestão do Analista = aceitou a sugestão; diferente = decisão do usuário
        s.classificado_por = ("analista" if d.anexo and (d.anexo, d.fator_r) == (s.ia_anexo, bool(s.ia_fator_r))
                              else "manual" if d.anexo else None)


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
    oficiais = ctribnac.mapa(db)
    return {"servicos": [publico(s, *uso.get(s.codigo_tributacao, [0, 0]), oficial=s.codigo_tributacao in oficiais)
                         for s in db.scalars(select(Servico).order_by(Servico.codigo))],
            "empresas_por_servico": por_servico}


@router.post("")
def criar(dados: DadosServico, db: Session = Depends(get_db)):
    s = Servico(codigo=proximo_codigo(db), origem="manual")
    _aplicar(db, s, dados)
    db.add(s)
    db.commit()
    return publico(s, oficial=bool(ctribnac.descricao(db, s.codigo_tributacao)))


@router.put("/{sid}")
def alterar(sid: int, dados: DadosServico, db: Session = Depends(get_db)):
    s = db.get(Servico, sid)
    if not s:
        raise HTTPException(404, "Serviço não encontrado")
    _aplicar(db, s, dados)
    db.commit()
    return publico(s, oficial=bool(ctribnac.descricao(db, s.codigo_tributacao)))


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


# ---- v0.18.2: Analista de IA ----
MAX_POR_PEDIDO = 150


class PedidoAnalista(BaseModel):
    # sem_anexo = serviços ainda não classificados | ids = os escolhidos
    escopo: str = "sem_anexo"
    ids: list[int] = []


def _chave(db: Session) -> tuple[str | None, str | None]:
    api_key = configuracoes.ler(db, "gemini_api_key")
    if not api_key and not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
        raise HTTPException(400, "Configure a chave gratuita do Google Gemini em Configurações > Analista (IA)")
    return api_key, configuracoes.ler(db, "gemini_modelo")


@router.post("/analista")
def analisar(pedido: PedidoAnalista, db: Session = Depends(get_db)):
    """Pede ao Analista de IA a sugestão de anexo e Fator R. Só grava a sugestão: o anexo do serviço
    muda quando o usuário aceita (Usar sugestão / Aplicar sugestões)."""
    import time
    q = select(Servico).order_by(Servico.codigo)
    if pedido.escopo == "ids":
        q = q.where(Servico.id.in_(pedido.ids or [0]))
    else:
        q = q.where(Servico.anexo.is_(None))
    alvos = list(db.scalars(q))[:MAX_POR_PEDIDO]
    if not alvos:
        raise HTTPException(400, "Nenhum serviço para analisar neste filtro")
    api_key, modelo = _chave(db)
    por_cod = {s.codigo_tributacao: s for s in alvos}
    feitos, erros = 0, []
    for i in range(0, len(alvos), analista.TAMANHO_LOTE):
        if i:
            time.sleep(analista.INTERVALO_ENTRE_LOTES)
        lote = alvos[i:i + analista.TAMANHO_LOTE]
        try:
            res = analista.classificar_servicos([(s.codigo_tributacao, s.descricao) for s in lote], api_key=api_key, modelo=modelo)
        except analista.ErroAnalista as ex:
            erros.append(str(ex))
            break
        agora = datetime.now(timezone.utc)
        for r in res:
            s = por_cod.get(r.codigo)
            if s is None:
                continue
            s.ia_anexo, s.ia_fator_r, s.ia_justificativa = r.anexo, r.fator_r, r.justificativa[:600]
            s.ia_confianca, s.ia_em = r.confianca, agora
            feitos += 1
        db.commit()
    if not feitos and erros:
        raise HTTPException(502, erros[0])
    return {"analisados": feitos, "pedidos": len(alvos), "erros": erros}


class PedidoAplicar(BaseModel):
    ids: list[int]


@router.post("/aplicar-sugestoes")
def aplicar_sugestoes(pedido: PedidoAplicar, db: Session = Depends(get_db)):
    """Usa a sugestão do Analista como anexo e Fator R dos serviços escolhidos."""
    n = 0
    for s in db.scalars(select(Servico).where(Servico.id.in_(pedido.ids or [0]))):
        if not s.ia_anexo:
            continue
        s.anexo, s.fator_r, s.classificado_por = s.ia_anexo, bool(s.ia_fator_r) and s.ia_anexo in ("III", "V"), "analista"
        if not s.observacao and s.ia_justificativa:
            s.observacao = s.ia_justificativa[:400]
        n += 1
    db.commit()
    return {"aplicados": n}
