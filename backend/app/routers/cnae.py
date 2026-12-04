import os
import threading
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import db as dbmod
from ..db import get_db
from ..models import Cnae, Empresa, EmpresaCnae
from ..security import somente_admin, usuario_atual
from ..services import analista, configuracoes, ibge_cnae, planilhas
from ..services.classificacao import aplicar_em_todas

router = APIRouter(prefix="/api/cnaes", tags=["cnae"], dependencies=[Depends(usuario_atual)])


def publico(c: Cnae, empresas: int = 0):
    return {"codigo": c.codigo, "formatado": ibge_cnae.formatar(c.codigo), "descricao": c.descricao,
            "secao": c.secao, "situacao": c.situacao, "anexo": c.anexo, "fator_r": c.fator_r,
            "observacao": c.observacao, "origem": c.origem, "empresas": empresas}


@router.get("")
def listar(busca: str = "", filtro: str = "todos", limite: int = 200, pagina: int = 1, db: Session = Depends(get_db)):
    uso = (select(EmpresaCnae.codigo, func.count(EmpresaCnae.empresa_id.distinct()).label("n"))
           .group_by(EmpresaCnae.codigo).subquery())
    q = select(Cnae, func.coalesce(uso.c.n, 0)).outerjoin(uso, uso.c.codigo == Cnae.codigo)
    if busca:
        dig = "".join(ch for ch in busca if ch.isdigit())
        conds = [Cnae.descricao.ilike(f"%{busca}%")]
        if dig:
            conds.append(Cnae.codigo.like(f"{dig}%"))
        q = q.where(or_(*conds))
    filtros = {
        "pendentes": Cnae.situacao.is_(None),
        "vedados": Cnae.situacao.in_(["vedado", "ambiguo"]),
        "fator_r": Cnae.fator_r.is_(True),
        "minhas": func.coalesce(uso.c.n, 0) > 0,
        "manuais": Cnae.origem == "manual",
    }
    if filtro in filtros:
        q = q.where(filtros[filtro])
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    linhas = db.execute(q.order_by(func.coalesce(uso.c.n, 0).desc(), Cnae.codigo)
                        .limit(min(limite, 500)).offset((max(pagina, 1) - 1) * limite)).all()
    resumo = dict(db.execute(select(func.coalesce(Cnae.situacao, "pendente"), func.count()).group_by(Cnae.situacao)).all())
    return {"total": total, "itens": [publico(c, n) for c, n in linhas], "resumo": resumo,
            "base_total": db.scalar(select(func.count(Cnae.codigo)))}


@router.post("/atualizar-ibge", dependencies=[Depends(somente_admin)])
def atualizar_ibge(db: Session = Depends(get_db)):
    """Baixa a lista oficial de subclasses do IBGE. Mantém as classificações já feitas."""
    try:
        lista = ibge_cnae.baixar()
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Não foi possível consultar o IBGE: {ex}")
    novos = 0
    for cod, desc, secao in lista:
        c = db.get(Cnae, cod)
        if c is None:
            db.add(Cnae(codigo=cod, descricao=desc, secao=secao))
            novos += 1
        else:
            c.descricao, c.secao = desc, secao
    db.commit()
    return {"total": len(lista), "novos": novos}


class Edicao(BaseModel):
    situacao: str | None = None
    anexo: str | None = None
    fator_r: bool = False
    observacao: str | None = None


@router.patch("/{codigo}")
def editar(codigo: str, dados: Edicao, db: Session = Depends(get_db)):
    c = db.get(Cnae, codigo)
    if not c:
        raise HTTPException(404, "CNAE não encontrado")
    if dados.situacao not in (None, "permitido", "vedado", "ambiguo"):
        raise HTTPException(400, "Situação inválida")
    if dados.anexo not in (None, "I", "II", "III", "IV", "V"):
        raise HTTPException(400, "Anexo inválido")
    c.situacao = dados.situacao
    c.anexo = None if dados.situacao == "vedado" else dados.anexo
    c.fator_r = dados.fator_r and dados.situacao != "vedado"
    if c.fator_r:
        c.anexo = "V"
    if dados.observacao is not None:
        c.observacao = dados.observacao
    c.origem = "manual"
    c.atualizado_em = datetime.now(timezone.utc)
    aplicar_em_todas(db, {codigo})
    db.commit()
    return publico(c)


@router.get("/exportar")
def exportar(db: Session = Depends(get_db)):
    cnaes = list(db.scalars(select(Cnae).order_by(Cnae.codigo)))
    return Response(planilhas.exportar_cnaes(cnaes),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": 'attachment; filename="cnaes_simples.xlsx"'})


# ---- Analista (IA) ----
_trabalho = {"rodando": False, "total": 0, "feitos": 0, "erros": [], "inicio": None, "fim": None}
_trava = threading.Lock()


class PedidoAnalista(BaseModel):
    # minhas = CNAEs das empresas cadastradas ainda não classificados
    # pendentes = todos os não classificados | codigos = os informados
    escopo: str = "minhas"
    codigos: list[str] = []
    refazer_manuais: bool = False


def _executar(codigos: list[str], api_key: str | None, modelo: str | None = None):
    Sessao = dbmod._Session
    for i in range(0, len(codigos), analista.TAMANHO_LOTE):
        lote = codigos[i:i + analista.TAMANHO_LOTE]
        if i:
            time.sleep(analista.INTERVALO_ENTRE_LOTES)
        with Sessao() as db:
            pares = [(c.codigo, c.descricao) for c in db.scalars(select(Cnae).where(Cnae.codigo.in_(lote)))]
            try:
                res = analista.classificar(pares, api_key=api_key, modelo=modelo)
            except analista.ErroAnalista as ex:
                _trabalho["erros"].append(str(ex))
                if "inválida" in str(ex) or "esgotada" in str(ex) or "não encontrado" in str(ex):
                    break
                continue
            except Exception as ex:  # noqa: BLE001
                _trabalho["erros"].append(f"Erro inesperado: {ex}")
                continue
            agora = datetime.now(timezone.utc)
            for r in res:
                c = db.get(Cnae, r.codigo)
                if c is None:
                    continue
                c.situacao = r.situacao
                c.anexo = None if r.situacao == "vedado" else r.anexo
                c.fator_r = r.fator_r and r.situacao != "vedado"
                if c.fator_r:
                    c.anexo = "V"
                c.observacao = r.justificativa
                c.origem = "analista"
                c.atualizado_em = agora
            aplicar_em_todas(db, {r.codigo for r in res})
            db.commit()
            _trabalho["feitos"] += len(lote)
    _trabalho["rodando"] = False
    _trabalho["fim"] = datetime.now(timezone.utc).isoformat()


@router.post("/analista")
def iniciar_analista(pedido: PedidoAnalista, db: Session = Depends(get_db)):
    api_key = configuracoes.ler(db, "gemini_api_key")
    modelo = configuracoes.ler(db, "gemini_modelo")
    if not api_key and not os.environ.get("GEMINI_API_KEY") and not os.environ.get("GOOGLE_API_KEY"):
        raise HTTPException(400, "Configure a chave gratuita do Google Gemini em Configurações > Analista (IA)")
    q = select(Cnae.codigo)
    if pedido.escopo == "codigos":
        q = q.where(Cnae.codigo.in_(pedido.codigos))
    else:
        if pedido.escopo == "minhas":
            q = q.where(Cnae.codigo.in_(select(EmpresaCnae.codigo)))
        q = q.where(Cnae.situacao.is_(None))
    if not pedido.refazer_manuais:
        q = q.where(or_(Cnae.origem.is_(None), Cnae.origem != "manual"))
    codigos = list(db.scalars(q.order_by(Cnae.codigo)))
    if not codigos:
        raise HTTPException(400, "Nenhum CNAE para classificar neste filtro")
    with _trava:
        if _trabalho["rodando"]:
            raise HTTPException(409, "O Analista já está trabalhando. Aguarde terminar.")
        _trabalho.update(rodando=True, total=len(codigos), feitos=0, erros=[],
                         inicio=datetime.now(timezone.utc).isoformat(), fim=None)
    threading.Thread(target=_executar, args=(codigos, api_key, modelo), daemon=True).start()
    return status_analista()


@router.get("/analista/status")
def status_analista():
    return dict(_trabalho)
