"""v0.20.0 - Apuração automática agendada.

O robô faz, empresa por empresa, o que o usuário faria nos cards da esteira da Apuração Simples,
chamando as mesmas funções dos botões:

    Buscar notas > Calcular e salvar > [Auditoria 1] > Fechar > Conferir PGDAS / Importar Folha
    > [Auditoria 2] > Transmitir > Gerar DAS

Nos dois portões ele lê o Painel de auditoria (a mesma função que monta o painel na tela):
item vermelho sempre para a empresa; item amarelo segue a regra do agendamento ("parar" ou "seguir").
Até onde ele vai depende do modo da rotina:

- conferir   (padrão): para depois da Auditoria 2. Nada é entregue à Receita.
- aprovar  : deixa a empresa pronta e só transmite depois que o usuário aprova.
- automatico: transmite e gera o DAS sozinho.

Erro de regra (auditoria, folha, retificadora...) para a empresa até o usuário resolver.
Erro técnico (SERPRO ou Portal fora do ar) tenta de novo em 30 minutos, até 3 vezes.
"""
import json
import logging
import re
import threading
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (AgendamentoApuracao, Empresa, ExecucaoApuracao, ExecucaoEmpresa, NotaFiscal, na_competencia,
                      utc)

log = logging.getLogger("contabil.apuracao_automatica")
BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019

ETAPAS = [("notas", "Buscar notas"), ("calcular", "Calcular e salvar"), ("auditoria1", "Auditoria 1"),
          ("fechar", "Fechar apuração"), ("conferir", "Conferir PGDAS / Importar Folha"),
          ("auditoria2", "Auditoria 2"), ("transmitir", "Transmitir declaração"), ("das", "Gerar DAS")]
TITULO_ETAPA = dict(ETAPAS)

MODOS = {
    "conferir": ("Só conferir", "Vai até Conferir PGDAS e para. Nada é entregue à Receita: você transmite pela Apuração."),
    "aprovar": ("Transmitir com minha aprovação", "Deixa as empresas prontas e só transmite e gera o DAS depois que você aprovar."),
    "automatico": ("Sozinha até o DAS", "Transmite e gera o DAS das empresas que passaram nas duas auditorias."),
}
MODO_PADRAO = "conferir"

# Itens do Painel de auditoria que podem ficar amarelos (atenção): o que a rotina faz com cada um.
# Vermelho (erro) sempre para. Item novo que não esteja aqui também para (mais seguro).
ITENS_ATENCAO = {
    "certificado": ("Certificado vence em até 30 dias", "seguir"),
    "faturamento": ("Faturamento acima de 80% do sublimite", "seguir"),
    "notas": ("Inconsistências de notas (sem tomador ou valor zero)", "parar"),
    "quebra": ("Quebra de sequência com ciência registrada", "seguir"),
    "vencimento": ("Guia DAS vence em até 5 dias", "seguir"),
    "aliquota": ("Distorção de alíquota (0,5 ponto ou mais)", "parar"),
    "fator_r": ("Fator R abaixo de 28% ou perto do limite", "parar"),
    "exterior": ("Serviço prestado ao exterior", "parar"),
    "folha": ("Avisos de Importar Folha (S-1200 não aceito, pró-labore não calculado)", "parar"),
}
# Nome de cada item do Painel de auditoria (para as telas)
TITULOS_ITENS = {"certificado": "Certificado", "faturamento": "Faturamento", "anexo_v": "Anexo V",
                 "notas": "Inconsistências de notas", "quebra": "Quebra de sequência", "vencimento": "Guia DAS",
                 "aliquota": "Distorção de alíquota", "fator_r": "Fator R", "iss_retido": "ISS retido",
                 "exterior": "Serviço prestado ao exterior", "pgdas": "PGDAS x Sistema", "folha": "Importar Folha"}
# Itens que o usuário não pode liberar na rotina: têm tratamento próprio na Apuração
NAO_LIBERAVEIS = {"certificado": "renove ou cadastre o certificado",
                  "quebra": "importe as notas que faltam ou dê ciência no Painel de auditoria da Apuração",
                  "pgdas": "confira receitas, anexos e ISS retido; se o sistema estiver certo, transmita pela Apuração"}

FINAIS = {"pronta", "aguardando_aprovacao", "concluida", "sem_das", "manual"}
TENTATIVAS = 3
ESPERA = timedelta(minutes=30)


class Parada(Exception):
    """Algo não passou: a empresa espera o usuário. `itens` = ids dos itens da auditoria que pararam."""

    def __init__(self, msg: str, itens: list[str] | None = None):
        super().__init__(msg)
        self.itens = itens or []


class ErroTecnico(Exception):
    """Falha de comunicação: tenta de novo mais tarde."""


# ---------- regras ----------
def regras(ag: AgendamentoApuracao) -> dict[str, str]:
    r = {k: v[1] for k, v in ITENS_ATENCAO.items()}
    try:
        salvas = json.loads(ag.regras_json or "{}")
    except ValueError:
        salvas = {}
    r.update({k: v for k, v in salvas.items() if k in r and v in ("parar", "seguir")})
    return r


def portao(itens: list[dict], regra: dict[str, str], liberados: set[str], final: bool) -> list[dict]:
    """Motivos para parar a empresa: [{"item", "texto"}] (lista vazia = passou). `final` = Auditoria 2 (antes de transmitir):
    o PGDAS x Sistema só é olhado nela, porque antes de Conferir ainda não há valor do PGDAS-D."""
    motivos = []
    for it in itens:
        iid, st = it.get("id"), it.get("status")
        if iid == "pgdas" and not final:
            continue
        if iid in liberados and iid not in NAO_LIBERAVEIS:
            continue
        if st == "erro":
            motivos.append({"item": iid, "texto": f"{it.get('titulo')}: {it.get('detalhe')}"})
        elif st == "atencao" and (iid == "pgdas" or regra.get(iid, "parar") == "parar"):
            motivos.append({"item": iid, "texto": f"{it.get('titulo')} (amarelo, regra Parar): {it.get('detalhe')}"})
    return motivos


def tecnico(ex: HTTPException) -> bool:
    """Erro que vale tentar de novo: sem resposta, 5xx do SERPRO/Portal, pedido em andamento."""
    from .integra_contador import pede_retificadora
    msg = str(ex.detail)
    if pede_retificadora(msg) or re.search(r"\(4\d\d\)", msg):
        return False
    return ex.status_code in (429, 502, 503, 504)


# ---------- datas ----------
def agora_br() -> datetime:
    return datetime.now(BRASILIA)


def mes_anterior(d: date) -> date:
    return date(d.year - 1, 12, 1) if d.month == 1 else date(d.year, d.month - 1, 1)


def competencia_de(ag: AgendamentoApuracao, hoje: date) -> date:
    return ag.competencia_fixa or mes_anterior(hoje)


def _hora(ag: AgendamentoApuracao) -> time:
    try:
        h, m = (int(x) for x in (ag.hora or "07:00").split(":"))
        return time(h, m)
    except ValueError:
        return time(7, 0)


def proxima_execucao(ag: AgendamentoApuracao, agora: datetime | None = None) -> datetime | None:
    """Data e hora (Brasília) da próxima execução principal da rotina."""
    if not ag.ativo:
        return None
    agora = agora or agora_br()
    dia = min(ag.dia, 28)
    hoje = agora.date()
    if (ag.agendada_em != date(hoje.year, hoje.month, dia) and dia <= hoje.day <= max(ag.dia_limite or dia, dia)
            and agora >= datetime.combine(date(hoje.year, hoje.month, dia), _hora(ag), BRASILIA)
            and (ag.executar_ao_abrir or hoje.day == dia)):
        return agora  # a execução deste mês está atrasada: sai na próxima conferência do agendador
    ano, mes = agora.year, agora.month
    for _ in range(3):
        quando = datetime.combine(date(ano, mes, min(ag.dia, 28)), _hora(ag), BRASILIA)
        if quando >= agora:
            return quando
        ano, mes = (ano + 1, 1) if mes == 12 else (ano, mes + 1)
    return None


# ---------- registro ----------
def _log(ee: ExecucaoEmpresa, etapa: str | None, status: str, texto: str):
    itens = json.loads(ee.log_json or "[]")
    itens.append({"em": datetime.now(timezone.utc).isoformat(), "etapa": etapa, "status": status, "texto": texto[:2000]})
    ee.log_json = json.dumps(itens[-80:], ensure_ascii=False)


def notas_da_competencia(db: Session, eid: int, comp: date) -> int:
    """Quantas notas não canceladas a empresa já tem lançadas na competência."""
    fim = date(comp.year + comp.month // 12, comp.month % 12 + 1, 1)
    return db.scalar(select(func.count(NotaFiscal.id)).where(
        NotaFiscal.empresa_id == eid, NotaFiscal.competencia >= date(comp.year, comp.month, 1),
        NotaFiscal.competencia < fim, NotaFiscal.cancelada.is_(False))) or 0


def _etapa(db: Session, ee: ExecucaoEmpresa, etapa: str):
    ee.etapa = etapa
    db.commit()


def _fim(db: Session, ee: ExecucaoEmpresa, situacao: str, texto: str):
    ee.situacao, ee.motivo = situacao, texto
    ee.tentativas, ee.proxima_tentativa = 0, None
    _log(ee, ee.etapa, "ok", texto)
    db.commit()


def _brl(v) -> str:
    return f"R$ {float(v or 0):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


# ---------- o robô ----------
def processar(db: Session, ee: ExecucaoEmpresa):
    """Leva uma empresa o mais longe que a rotina deixa. Pode ser chamada de novo quantas vezes for
    preciso: cada etapa olha o estado da apuração e pula o que já foi feito."""
    from ..routers import apuracao as ap
    from ..routers import notas

    ag = ee.execucao.agendamento
    comp = ee.execucao.competencia
    c = comp.strftime("%Y-%m")
    eid = ee.empresa_id
    modo = ag.modo if ag.modo in MODOS else MODO_PADRAO
    regra = regras(ag)
    liberados = {x.get("item") for x in json.loads(ee.liberados_json or "[]")}
    pode_transmitir = modo == "automatico" or (modo == "aprovar" and ee.aprovada_em is not None)

    ee.situacao, ee.motivo, ee.itens_parada_json = "executando", None, None
    _log(ee, None, "info", f"{ag.nome}: início da competência {comp:%m/%Y} (modo {MODOS[modo][0]})")
    db.commit()
    try:
        a = ap._salva(db, eid, comp)
        if a and a.situacao != "transmitida" and a.erro_etapa == "transmitir":
            # A última transmissão deu erro sem certeza: confere na Receita antes de transmitir de novo
            try:
                ap.confirmar_transmissao(eid, c, db)
                _log(ee, "transmitir", "ok", "Transmissão anterior confirmada na Receita")
            except HTTPException:
                pass
            a = ap._salva(db, eid, comp)

        if not (a and a.situacao == "transmitida"):
            if ag.buscar_notas and not (a and a.fechada):
                _etapa(db, ee, "notas")
                try:
                    r = notas.importar_portal(eid, db)
                    _log(ee, "notas", "ok", f"{r.get('nova', 0)} nota(s) nova(s) no Portal Nacional")
                except HTTPException as ex:
                    # Se a empresa já tem notas da competência no sistema, segue com elas
                    qtd = notas_da_competencia(db, eid, comp)
                    if not qtd:
                        raise
                    _log(ee, "notas", "atencao",
                         f"Não foi possível buscar notas no Portal Nacional ({ex.detail}). "
                         f"Seguindo com as {qtd} nota(s) de {comp:%m/%Y} já lançadas em Notas fiscais.")

            _etapa(db, ee, "calcular")
            if a and a.fechada:
                _log(ee, "calcular", "ok", "Apuração já fechada: valores congelados mantidos")
            else:
                s = ap.salvar(eid, c, db)
                _log(ee, "calcular", "ok", f"Receita {_brl(s['receita_mes'])} · DAS calculado {_brl(s['valor_das'])}")

            _etapa(db, ee, "auditoria1")
            motivos = portao(ap.previa(eid, c, db)["auditoria"], regra, liberados, final=False)
            if motivos:
                raise Parada("Auditoria 1: " + " | ".join(m["texto"] for m in motivos), [m["item"] for m in motivos])
            _log(ee, "auditoria1", "ok", "Painel de auditoria liberado")

            _etapa(db, ee, "fechar")
            a = ap._salva(db, eid, comp)
            if not a.fechada:
                ap.fechar(eid, c, db)
                _log(ee, "fechar", "ok", "Apuração fechada: valores e notas congelados")

            _etapa(db, ee, "conferir")
            a = ap._salva(db, eid, comp)
            if not (a.situacao == "calculada_serpro" and a.pgdas_valor is not None):
                r = ap.importar_folha(eid, c, db)
                if r.get("avisos"):
                    texto = " ".join(r["avisos"])
                    if regra.get("folha") == "parar" and "folha" not in liberados:
                        raise Parada(f"Importar Folha: {texto}", ["folha"])
                    _log(ee, "conferir", "atencao", f"Importar Folha (regra Seguir): {texto}")
                ap.enviar_serpro(eid, c, ap.PedidoSerpro(transmitir=False), db)
            a = ap._salva(db, eid, comp)
            _log(ee, "conferir", "ok", f"PGDAS-D calculou {_brl(a.pgdas_valor)}")

            _etapa(db, ee, "auditoria2")
            motivos = portao(ap.previa(eid, c, db)["auditoria"], regra, liberados, final=True)
            a = ap._salva(db, eid, comp)
            if a.pgdas_valor is None:
                motivos.append({"item": "pgdas", "texto": "PGDAS x Sistema: o PGDAS-D não devolveu o valor da "
                                                         "declaração para comparar"})
            if motivos:
                raise Parada("Auditoria 2: " + " | ".join(m["texto"] for m in motivos), [m["item"] for m in motivos])
            _log(ee, "auditoria2", "ok", "Painel de auditoria liberado e PGDAS-D igual ao sistema")

            if modo == "conferir":
                _fim(db, ee, "pronta", "Pronta para transmitir: passou nas duas auditorias (modo Só conferir: "
                                       "a transmissão é feita por você na Apuração).")
                return
            if not pode_transmitir:
                _fim(db, ee, "aguardando_aprovacao", "Passou nas duas auditorias. Aguardando sua aprovação para transmitir.")
                return

            _etapa(db, ee, "transmitir")
            if a.exige_retificadora:
                raise Parada("O PGDAS-D informa que esta competência já tem declaração. A rotina nunca transmite "
                             "retificadora: faça pela Apuração.")
            ap.enviar_serpro(eid, c, ap.PedidoSerpro(transmitir=True, confirmo=True), db)
            _log(ee, "transmitir", "ok", "Declaração transmitida")
        else:
            _log(ee, "transmitir", "ok", "Declaração já transmitida")

        a = ap._salva(db, eid, comp)
        if ap.sem_das_a_pagar(a):
            _fim(db, ee, "sem_das", "Sem DAS a pagar: declaração com valor 0,00")
            return
        if a.das_gerado_em:
            ee.etapa = "das"
            _fim(db, ee, "concluida", "Concluída: DAS já estava gerado")
            return
        if not pode_transmitir:
            _fim(db, ee, "pronta" if modo == "conferir" else "aguardando_aprovacao",
                 "Declaração já transmitida; falta gerar o DAS"
                 + (" (modo Só conferir: gere pela Apuração)." if modo == "conferir" else ". Aguardando sua aprovação."))
            return
        _etapa(db, ee, "das")
        try:
            ap.gerar_das(eid, c, None, db)
        except HTTPException as ex:
            if ex.status_code == 422:
                _fim(db, ee, "sem_das", str(ex.detail))
                return
            if ex.status_code == 409:
                raise Parada(str(ex.detail)) from ex
            raise
        a = ap._salva(db, eid, comp)
        _fim(db, ee, "concluida", f"Concluída: DAS gerado ({_brl(a.pgdas_valor if a.pgdas_valor is not None else a.valor_das)})")
    except Parada as p:
        _parar(db, ee, str(p), p.itens)
    except HTTPException as ex:
        db.rollback()
        if tecnico(ex):
            _erro_tecnico(db, ee, str(ex.detail))
        else:
            _parar(db, ee, f"{TITULO_ETAPA.get(ee.etapa or '', 'Etapa')}: {ex.detail}")
    except Exception as ex:  # noqa: BLE001 - uma empresa com problema não derruba as outras
        db.rollback()
        log.exception("Apuração automática: erro na empresa %s", eid)
        _erro_tecnico(db, ee, f"Erro inesperado: {ex}")


def _parar(db: Session, ee: ExecucaoEmpresa, motivo: str, itens: list[str] | None = None):
    ee.situacao, ee.motivo = "parada", motivo
    ee.itens_parada_json = json.dumps(itens or [])
    ee.tentativas, ee.proxima_tentativa = 0, None
    _log(ee, ee.etapa, "erro", "Parou: " + motivo)
    db.commit()


def _erro_tecnico(db: Session, ee: ExecucaoEmpresa, msg: str):
    ee.tentativas = (ee.tentativas or 0) + 1
    if ee.tentativas >= TENTATIVAS:
        ee.situacao, ee.proxima_tentativa = "parada", None
        ee.motivo = f"Erro técnico {ee.tentativas} vezes seguidas: {msg}"
        _log(ee, ee.etapa, "erro", ee.motivo)
    else:
        ee.situacao = "erro_tecnico"
        ee.proxima_tentativa = datetime.now(timezone.utc) + ESPERA
        ee.motivo = f"{msg} · nova tentativa às {ee.proxima_tentativa.astimezone(BRASILIA):%H:%M}"
        _log(ee, ee.etapa, "atencao", f"Erro técnico (tentativa {ee.tentativas} de {TENTATIVAS}): {msg}")
    db.commit()


# ---------- execuções ----------
def empresas_da_rotina(db: Session, ag: AgendamentoApuracao, comp: date) -> list[Empresa]:
    q = select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp)).order_by(Empresa.razao_social)
    if not ag.todas_empresas:
        ids = json.loads(ag.empresas_json or "[]")
        q = q.where(Empresa.id.in_(ids or [-1]))
    return list(db.scalars(q))


def preparar(db: Session, ag: AgendamentoApuracao, comp: date) -> ExecucaoApuracao:
    """Execução da competência (cria na primeira vez) com as empresas da rotina (inclui as novas)."""
    ex = db.scalar(select(ExecucaoApuracao).where(ExecucaoApuracao.agendamento_id == ag.id,
                                                  ExecucaoApuracao.competencia == comp))
    if ex is None:
        ex = ExecucaoApuracao(agendamento_id=ag.id, competencia=comp)
        db.add(ex)
        db.flush()
    ja = {ee.empresa_id for ee in ex.empresas}
    for e in empresas_da_rotina(db, ag, comp):
        if e.id not in ja:
            ex.empresas.append(ExecucaoEmpresa(empresa_id=e.id))
    db.commit()
    return ex


def rodar(db: Session, ex: ExecucaoApuracao, situacoes: set[str] | None = None, empresas: set[int] | None = None,
          forcar: bool = False, agora: datetime | None = None):
    """Passa pelas empresas da execução, uma de cada vez. Por padrão: pendentes e com erro técnico
    cuja hora da nova tentativa chegou (`forcar` = pedido do usuário: tenta já)."""
    situacoes = situacoes or {"pendente", "erro_tecnico"}
    agora = agora or datetime.now(timezone.utc)
    ex.situacao, ex.terminada_em = "executando", None
    db.commit()
    fila = sorted(ex.empresas, key=lambda x: (x.empresa.razao_social or ""))
    for ee in fila:
        if empresas is not None and ee.empresa_id not in empresas:
            continue
        if ee.situacao not in situacoes:
            continue
        if (ee.situacao == "erro_tecnico" and not forcar and empresas is None and ee.proxima_tentativa
                and utc(ee.proxima_tentativa) > agora):
            continue
        processar(db, ee)
    ex.rodada_em = agora.astimezone(timezone.utc)
    abertas = any(x.situacao in ("pendente", "executando", "erro_tecnico") for x in ex.empresas)
    ex.situacao = "executando" if abertas else "concluida"
    ex.terminada_em = None if abertas else datetime.now(timezone.utc)
    db.commit()


def tick(db: Session, agora: datetime | None = None) -> list[int]:
    """Chamado a cada minuto pelo agendador. Devolve os ids das execuções que rodaram.

    - Execução principal: uma vez por mês, no dia e horário da rotina (ou ao abrir o sistema, se perdeu o
      horário e a rotina permite, até o dia limite). Passa por todas as empresas, inclusive as paradas e as
      que já foram feitas à mão com "Executar agora" (essas não contam como a execução agendada).
    - Repescagem: nos dias seguintes, no mesmo horário, empresas novas, pendentes e com erro técnico.
    - Nova tentativa de erro técnico quando a hora dela chega.
    """
    agora = agora or agora_br()
    hoje = agora.date()
    rodou = []
    for ag in db.scalars(select(AgendamentoApuracao).where(AgendamentoApuracao.ativo.is_(True))):
        comp = competencia_de(ag, hoje)
        dia = min(ag.dia, 28)
        limite = max(ag.dia_limite or dia, dia)
        if not (dia <= hoje.day <= limite):
            continue
        horario = datetime.combine(hoje, _hora(ag), BRASILIA)
        dia_agendado = date(hoje.year, hoje.month, dia)
        if ag.agendada_em != dia_agendado:
            if hoje.day == dia and agora < horario:
                continue
            if not ag.executar_ao_abrir and (hoje.day != dia or agora > horario + timedelta(hours=1)):
                continue  # perdeu o horário e a rotina não executa ao abrir
            ag.agendada_em = dia_agendado
            ex = preparar(db, ag, comp)  # grava agendada_em junto
            log.info("Apuração automática: %s executando a competência %s", ag.nome, comp)
            rodar(db, ex, situacoes={"pendente", "erro_tecnico", "parada", "pronta", "aguardando_aprovacao"},
                  forcar=True, agora=agora)
            rodou.append(ex.id)
            continue
        ex = db.scalar(select(ExecucaoApuracao).where(ExecucaoApuracao.agendamento_id == ag.id,
                                                      ExecucaoApuracao.competencia == comp))
        if ex is None:
            continue
        rodada = utc(ex.rodada_em).astimezone(BRASILIA).date() if ex.rodada_em else None
        if (rodada is None or rodada < hoje) and agora >= horario:
            # Repescagem do dia: empresas novas, pendentes e com erro técnico
            ex = preparar(db, ag, comp)
            rodar(db, ex, situacoes={"pendente", "erro_tecnico"}, agora=agora)
            rodou.append(ex.id)
        elif any(x.situacao == "erro_tecnico" and x.proxima_tentativa and utc(x.proxima_tentativa) <= agora
                 for x in ex.empresas):
            rodar(db, ex, situacoes={"erro_tecnico"}, agora=agora)
            rodou.append(ex.id)
    return rodou


# ---------- agendador (thread) ----------
TRAVA = threading.Lock()
_parar_agendador = threading.Event()


def em_segundo_plano(fn, *args) -> bool:
    """Roda `fn(db, *args)` numa thread, com a trava (uma execução por vez). False se já há outra rodando."""
    if not TRAVA.acquire(blocking=False):
        return False

    def alvo():
        try:
            _com_sessao(fn, *args)
        finally:
            TRAVA.release()
    threading.Thread(target=alvo, daemon=True, name="apuracao-automatica").start()
    return True


def _com_sessao(fn, *args):
    from .. import db as dbmod
    dbmod.get_engine()
    with dbmod._Session() as db:
        try:
            fn(db, *args)
        except Exception:  # noqa: BLE001
            log.exception("Apuração automática: falha na execução")


# Situação do agendador, mostrada na tela (para saber se ele está rodando e quando conferiu por último)
ESTADO = {"ligado": False, "ultima_verificacao": None, "ultimo_erro": None}


def iniciar_agendador(intervalo: float = 60.0):
    """Thread que confere os agendamentos a cada minuto enquanto o sistema está aberto.
    A primeira conferência é logo ao abrir (executa o que ficou para trás)."""
    _parar_agendador.clear()
    ESTADO["ligado"] = True

    def verificar(db):
        try:
            tick(db)
            ESTADO["ultimo_erro"] = None
        except Exception as ex:  # noqa: BLE001
            ESTADO["ultimo_erro"] = str(ex)[:300]
            raise
        finally:
            ESTADO["ultima_verificacao"] = datetime.now(timezone.utc)

    def laco():
        espera = 5.0  # dá tempo de o sistema terminar de abrir
        while not _parar_agendador.wait(espera):
            espera = intervalo
            if TRAVA.acquire(blocking=False):
                try:
                    _com_sessao(verificar)
                finally:
                    TRAVA.release()
    t = threading.Thread(target=laco, daemon=True, name="agendador-apuracao")
    t.start()
    return t


def parar_agendador():
    _parar_agendador.set()
    ESTADO["ligado"] = False
