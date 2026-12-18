"""v0.20.0 - Tributário > Apuração automática: rotinas agendadas, execuções e decisões do usuário."""
import json
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AgendamentoApuracao, ExecucaoApuracao, ExecucaoEmpresa, Usuario
from ..security import somente_admin, usuario_atual
from ..services import apuracao_automatica as robo

router = APIRouter(prefix="/api/apuracao-automatica", tags=["apuracao-automatica"],
                   dependencies=[Depends(usuario_atual)])


def _comp(txt: str | None) -> date | None:
    if not txt:
        return None
    try:
        return date.fromisoformat(txt[:7] + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")


def disparar(fn, *args) -> bool:
    """Roda em segundo plano (os testes trocam por uma chamada direta)."""
    return robo.em_segundo_plano(fn, *args)


def _ocupado():
    raise HTTPException(409, "Já há uma execução da Apuração automática em andamento. Aguarde ela terminar.")


# ---------- configuração ----------
@router.get("/opcoes")
def opcoes():
    """Modos, etapas e itens amarelos do Painel de auditoria (com a regra padrão)."""
    return {"modos": [{"id": k, "titulo": t, "descricao": d} for k, (t, d) in robo.MODOS.items()],
            "modo_padrao": robo.MODO_PADRAO,
            "etapas": [{"id": k, "titulo": t} for k, t in robo.ETAPAS],
            "itens": [{"id": k, "titulo": t, "padrao": p} for k, (t, p) in robo.ITENS_ATENCAO.items()],
            "nao_liberaveis": robo.NAO_LIBERAVEIS, "titulos": robo.TITULOS_ITENS}


@router.get("/agendador")
def agendador():
    """v0.20.2: o agendador está rodando? Quando conferiu as rotinas por último?"""
    return {"ligado": robo.ESTADO["ligado"], "ultima_verificacao": robo.ESTADO["ultima_verificacao"],
            "ultimo_erro": robo.ESTADO["ultimo_erro"], "em_execucao": robo.TRAVA.locked(),
            "agora": robo.agora_br().isoformat()}


class DadosAgendamento(BaseModel):
    nome: str = Field(min_length=1, max_length=120)
    ativo: bool = False
    modo: str = robo.MODO_PADRAO
    todas_empresas: bool = True
    empresas: list[int] = []
    competencia_fixa: str | None = None
    dia: int = Field(5, ge=1, le=28)
    hora: str = Field("07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    dia_limite: int = Field(18, ge=1, le=28)
    executar_ao_abrir: bool = True
    buscar_notas: bool = True
    regras: dict[str, str] = {}


def _resumo(ex: ExecucaoApuracao | None) -> dict | None:
    if not ex:
        return None
    cont: dict[str, int] = {}
    for ee in ex.empresas:
        cont[ee.situacao] = cont.get(ee.situacao, 0) + 1
    return {"id": ex.id, "competencia": ex.competencia.strftime("%Y-%m"), "situacao": ex.situacao,
            "iniciada_em": ex.iniciada_em, "terminada_em": ex.terminada_em, "rodada_em": ex.rodada_em,
            "total": len(ex.empresas), "contagem": cont}


def _publica(db: Session, ag: AgendamentoApuracao) -> dict:
    ult = db.scalar(select(ExecucaoApuracao).where(ExecucaoApuracao.agendamento_id == ag.id)
                    .order_by(ExecucaoApuracao.competencia.desc(), ExecucaoApuracao.id.desc()).limit(1))
    prox = robo.proxima_execucao(ag)
    return {"id": ag.id, "nome": ag.nome, "ativo": ag.ativo, "modo": ag.modo,
            "todas_empresas": ag.todas_empresas, "empresas": json.loads(ag.empresas_json or "[]"),
            "competencia_fixa": ag.competencia_fixa.strftime("%Y-%m") if ag.competencia_fixa else None,
            "dia": ag.dia, "hora": ag.hora, "dia_limite": ag.dia_limite,
            "executar_ao_abrir": ag.executar_ao_abrir, "buscar_notas": ag.buscar_notas,
            "regras": robo.regras(ag),
            "agendada_em": ag.agendada_em.isoformat() if ag.agendada_em else None,
            "proxima_execucao": prox.isoformat() if prox else None,
            "proxima_competencia": robo.competencia_de(ag, prox.date()).strftime("%Y-%m") if prox else None,
            "ultima_execucao": _resumo(ult)}


def _aplicar(ag: AgendamentoApuracao, d: DadosAgendamento):
    if d.modo not in robo.MODOS:
        raise HTTPException(400, "Modo inválido")
    if d.dia_limite < d.dia:
        raise HTTPException(400, "O dia limite não pode ser antes do dia da execução")
    if not d.todas_empresas and not d.empresas:
        raise HTTPException(400, "Escolha ao menos uma empresa ou marque Todas as empresas")
    ag.nome, ag.ativo, ag.modo = d.nome.strip(), d.ativo, d.modo
    ag.todas_empresas = d.todas_empresas
    ag.empresas_json = json.dumps(sorted(set(d.empresas))) if not d.todas_empresas else None
    ag.competencia_fixa = _comp(d.competencia_fixa)
    ag.dia, ag.hora, ag.dia_limite = d.dia, d.hora, d.dia_limite
    ag.executar_ao_abrir, ag.buscar_notas = d.executar_ao_abrir, d.buscar_notas
    ag.regras_json = json.dumps({k: v for k, v in d.regras.items()
                                 if k in robo.ITENS_ATENCAO and v in ("parar", "seguir")})


@router.get("/agendamentos")
def listar(db: Session = Depends(get_db)):
    return [_publica(db, ag) for ag in db.scalars(select(AgendamentoApuracao).order_by(AgendamentoApuracao.id))]


@router.get("/agendamentos/{aid}")
def ver(aid: int, db: Session = Depends(get_db)):
    return _publica(db, _agendamento(db, aid))


def _agendamento(db: Session, aid: int) -> AgendamentoApuracao:
    ag = db.get(AgendamentoApuracao, aid)
    if not ag:
        raise HTTPException(404, "Agendamento não encontrado")
    return ag


@router.post("/agendamentos", dependencies=[Depends(somente_admin)])
def criar(d: DadosAgendamento, db: Session = Depends(get_db)):
    ag = AgendamentoApuracao()
    _aplicar(ag, d)
    db.add(ag)
    db.commit()
    return _publica(db, ag)


@router.put("/agendamentos/{aid}", dependencies=[Depends(somente_admin)])
def alterar(aid: int, d: DadosAgendamento, db: Session = Depends(get_db)):
    ag = _agendamento(db, aid)
    _aplicar(ag, d)
    db.commit()
    return _publica(db, ag)


@router.delete("/agendamentos/{aid}", dependencies=[Depends(somente_admin)])
def excluir(aid: int, db: Session = Depends(get_db)):
    ag = _agendamento(db, aid)
    if robo.TRAVA.locked():
        _ocupado()
    db.delete(ag)
    db.commit()
    return {"ok": True}


class PedidoExecutar(BaseModel):
    competencia: str | None = None


def _rodar_agora(db: Session, ex_id: int):
    ex = db.get(ExecucaoApuracao, ex_id)
    robo.rodar(db, ex, situacoes={"pendente", "erro_tecnico", "parada", "pronta", "aguardando_aprovacao"}, forcar=True)


@router.post("/agendamentos/{aid}/executar")
def executar_agora(aid: int, pedido: PedidoExecutar | None = None, db: Session = Depends(get_db)):
    """Executa já (sem esperar o horário). Reexecuta também as empresas paradas: use depois de resolver."""
    ag = _agendamento(db, aid)
    comp = _comp(pedido and pedido.competencia) or robo.competencia_de(ag, robo.agora_br().date())
    if robo.TRAVA.locked():
        _ocupado()
    ex = robo.preparar(db, ag, comp)
    if not disparar(_rodar_agora, ex.id):
        _ocupado()
    return _resumo(ex)


@router.post("/agendamentos/{aid}/simular")
def simular(aid: int, pedido: PedidoExecutar | None = None, db: Session = Depends(get_db)):
    """Testar agora: roda a Auditoria 1 na prévia de cada empresa, sem gravar, fechar ou transmitir nada."""
    from .apuracao import previa
    ag = _agendamento(db, aid)
    comp = _comp(pedido and pedido.competencia) or robo.competencia_de(ag, robo.agora_br().date())
    regra = robo.regras(ag)
    out = []
    for e in robo.empresas_da_rotina(db, ag, comp):
        try:
            motivos = [m["texto"] for m in
                       robo.portao(previa(e.id, comp.strftime("%Y-%m"), db)["auditoria"], regra, set(), final=False)]
        except HTTPException as ex:
            motivos = [str(ex.detail)]
        out.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social,
                    "passa": not motivos, "motivos": motivos})
    db.rollback()
    return {"competencia": comp.strftime("%Y-%m"), "empresas": out,
            "passam": sum(1 for x in out if x["passa"]), "param": sum(1 for x in out if not x["passa"])}


# ---------- execuções ----------
def _linha(ee: ExecucaoEmpresa) -> dict:
    e = ee.empresa
    return {"empresa_id": ee.empresa_id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
            "etapa": ee.etapa, "situacao": ee.situacao, "motivo": ee.motivo, "tentativas": ee.tentativas,
            "itens_parada": json.loads(ee.itens_parada_json or "[]"),
            "proxima_tentativa": ee.proxima_tentativa, "aprovada_por": ee.aprovada_por, "aprovada_em": ee.aprovada_em,
            "liberados": json.loads(ee.liberados_json or "[]"), "log": json.loads(ee.log_json or "[]"),
            "atualizado_em": ee.atualizado_em}


def _execucao(db: Session, xid: int) -> ExecucaoApuracao:
    ex = db.get(ExecucaoApuracao, xid)
    if not ex:
        raise HTTPException(404, "Execução não encontrada")
    return ex


@router.get("/execucoes")
def execucoes(agendamento_id: int | None = None, db: Session = Depends(get_db)):
    q = select(ExecucaoApuracao).order_by(ExecucaoApuracao.competencia.desc(), ExecucaoApuracao.id.desc()).limit(24)
    if agendamento_id:
        q = q.where(ExecucaoApuracao.agendamento_id == agendamento_id)
    return [{**_resumo(ex), "agendamento_id": ex.agendamento_id, "agendamento": ex.agendamento.nome,
             "modo": ex.agendamento.modo} for ex in db.scalars(q)]


ORDEM = {"parada": 0, "erro_tecnico": 1, "aguardando_aprovacao": 2, "executando": 3, "pendente": 4,
         "pronta": 5, "manual": 6, "sem_das": 7, "concluida": 8}


@router.get("/execucoes/{xid}")
def execucao(xid: int, db: Session = Depends(get_db)):
    ex = _execucao(db, xid)
    linhas = sorted((_linha(ee) for ee in ex.empresas), key=lambda x: (ORDEM.get(x["situacao"], 9), x["razao_social"]))
    return {**_resumo(ex), "agendamento_id": ex.agendamento_id, "agendamento": ex.agendamento.nome,
            "modo": ex.agendamento.modo, "em_andamento": robo.TRAVA.locked(), "empresas": linhas}


class PedidoAprovar(BaseModel):
    empresas: list[int] | None = None  # None = todas as que aguardam aprovação


def _rodar_empresas(db: Session, ex_id: int, ids: list[int]):
    ex = db.get(ExecucaoApuracao, ex_id)
    robo.rodar(db, ex, situacoes={"pendente", "erro_tecnico", "parada", "pronta", "aguardando_aprovacao"},
               empresas=set(ids))


@router.post("/execucoes/{xid}/aprovar")
def aprovar(xid: int, pedido: PedidoAprovar, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """Modo Transmitir com minha aprovação: libera a transmissão e o DAS das empresas que passaram."""
    ex = _execucao(db, xid)
    if ex.agendamento.modo != "aprovar":
        raise HTTPException(400, "A aprovação só existe no modo Transmitir com minha aprovação")
    if robo.TRAVA.locked():
        _ocupado()
    alvo = [ee for ee in ex.empresas if ee.situacao == "aguardando_aprovacao"
            and (pedido.empresas is None or ee.empresa_id in pedido.empresas)]
    if not alvo:
        raise HTTPException(400, "Nenhuma empresa aguardando aprovação")
    agora = datetime.now(timezone.utc)
    for ee in alvo:
        ee.aprovada_por, ee.aprovada_em, ee.situacao = u.nome, agora, "pendente"
        robo._log(ee, ee.etapa, "info", f"Transmissão aprovada por {u.nome}")
    db.commit()
    if not disparar(_rodar_empresas, ex.id, [ee.empresa_id for ee in alvo]):
        _ocupado()
    return {"aprovadas": len(alvo)}


def _da_execucao(db: Session, xid: int, eid: int) -> ExecucaoEmpresa:
    ee = db.scalar(select(ExecucaoEmpresa).where(ExecucaoEmpresa.execucao_id == xid, ExecucaoEmpresa.empresa_id == eid))
    if not ee:
        raise HTTPException(404, "Empresa não está nesta execução")
    return ee


@router.post("/execucoes/{xid}/empresas/{eid}/reexecutar")
def reexecutar(xid: int, eid: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """Depois de corrigir: roda de novo a partir de onde a empresa está."""
    ee = _da_execucao(db, xid, eid)
    if robo.TRAVA.locked():
        _ocupado()
    ee.situacao, ee.tentativas, ee.proxima_tentativa = "pendente", 0, None
    robo._log(ee, ee.etapa, "info", f"Reexecução pedida por {u.nome}")
    db.commit()
    if not disparar(_rodar_empresas, xid, [eid]):
        _ocupado()
    return _linha(ee)


@router.post("/execucoes/{xid}/empresas/{eid}/manual")
def assumir_manual(xid: int, eid: int, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    """Tira a empresa da rotina nesta competência: o usuário faz pela Apuração."""
    ee = _da_execucao(db, xid, eid)
    ee.situacao, ee.motivo, ee.proxima_tentativa = "manual", f"Assumida manualmente por {u.nome}", None
    robo._log(ee, ee.etapa, "info", ee.motivo)
    db.commit()
    return _linha(ee)


class PedidoLiberar(BaseModel):
    item: str


@router.post("/execucoes/{xid}/empresas/{eid}/liberar")
def liberar(xid: int, eid: int, pedido: PedidoLiberar, db: Session = Depends(get_db),
            u: Usuario = Depends(usuario_atual)):
    """O usuário conferiu um item do Painel de auditoria (ex.: Anexo V) e libera a rotina para seguir
    nesta competência. Fica registrado quem liberou e quando. Depois a empresa roda de novo."""
    if pedido.item in robo.NAO_LIBERAVEIS:
        raise HTTPException(400, f"Este item não pode ser liberado na rotina: {robo.NAO_LIBERAVEIS[pedido.item]}.")
    ee = _da_execucao(db, xid, eid)
    if robo.TRAVA.locked():
        _ocupado()
    lib = json.loads(ee.liberados_json or "[]")
    if not any(x.get("item") == pedido.item for x in lib):
        lib.append({"item": pedido.item, "por": u.nome, "em": datetime.now(timezone.utc).isoformat()})
    ee.liberados_json = json.dumps(lib, ensure_ascii=False)
    ee.situacao, ee.tentativas, ee.proxima_tentativa = "pendente", 0, None
    robo._log(ee, ee.etapa, "info", f"Item {pedido.item} liberado por {u.nome} nesta competência")
    db.commit()
    if not disparar(_rodar_empresas, xid, [eid]):
        _ocupado()
    return _linha(ee)


@router.get("/empresa/{eid}/{comp}")
def da_empresa(eid: int, comp: str, db: Session = Depends(get_db)):
    """Situação da empresa na rotina desta competência (aviso na tela da Apuração)."""
    mes = _comp(comp)
    ee = db.scalar(select(ExecucaoEmpresa).join(ExecucaoApuracao)
                   .where(ExecucaoEmpresa.empresa_id == eid, ExecucaoApuracao.competencia == mes)
                   .order_by(ExecucaoEmpresa.atualizado_em.desc()).limit(1))
    if not ee:
        return None
    return {**_linha(ee), "execucao_id": ee.execucao_id, "agendamento": ee.execucao.agendamento.nome,
            "modo": ee.execucao.agendamento.modo}


