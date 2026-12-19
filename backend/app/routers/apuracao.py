import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Apuracao, ConfigIntegra, Empresa, NotaFiscal, ReceitaHistorica
from ..security import decifra, usuario_atual
from ..services.servicos import Resolvedor, formatar_codigo
from ..services import simples
from ..services.certificados import contexto_ssl
from ..services.consumo_api import registrador
from ..services.integra_contador import (ClienteIntegra, ErroIntegra, montar_declaracao, pede_retificadora,
                                        valor_devido)

router = APIRouter(prefix="/api/empresas/{eid}/apuracoes", tags=["apuracao"], dependencies=[Depends(usuario_atual)])
D = Decimal


def _mes(comp: str) -> date:
    try:
        return date.fromisoformat(comp + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")


def _soma_mes(m: date, ano: int, mes: int) -> bool:
    return m is not None and m.year == ano and m.month == mes


def _meses_anteriores(comp: date, n=12):
    ano, mes = comp.year, comp.month
    for _ in range(n):
        mes -= 1
        if mes == 0:
            ano, mes = ano - 1, 12
        yield date(ano, mes, 1)


def meses_rbt12(db: Session, e: Empresa, comp: date, notas=None, hist=None) -> list[dict]:
    """Os 12 meses anteriores à competência (do mais antigo ao mais recente), com a
    receita usada no RBT12, a folha e de onde veio o valor."""
    if notas is None:
        notas = list(db.scalars(select(NotaFiscal).where(
            NotaFiscal.empresa_id == e.id, NotaFiscal.tipo == "emitida", NotaFiscal.cancelada.is_(False))))
    if hist is None:
        hist = {r.competencia: r for r in db.scalars(select(ReceitaHistorica)
                                                     .where(ReceitaHistorica.empresa_id == e.id))}
    linhas = []
    for m in reversed(list(_meses_anteriores(comp))):
        do_mes = [n for n in notas if _soma_mes(n.competencia, m.year, m.month)]
        soma_notas = sum((n.valor_servico for n in do_mes), D(0))
        h = hist.get(m)
        informado = bool(h and h.tem_receita)
        linhas.append({
            "mes": m,
            "receita": h.receita if informado else soma_notas,  # valor informado prevalece
            "folha": h.folha if h and h.tem_folha else None,  # None = folha não informada
            "pro_labore": _parte(h, "pro_labore"), "cpp": _parte(h, "cpp"),
            "origem": "informado" if informado else ("notas" if do_mes else "sem dados"),
            "notas": len(do_mes),
        })
    return linhas


def _txt(v) -> str | None:
    return None if v is None else str(v)


def _parte(h, campo: str):
    """v0.17.4: pró-labore ou CPP do mês. Mês antigo, só com a folha total: a folha conta como pró-labore."""
    if not h or not h.tem_folha:
        return None
    if h.pro_labore is None and h.cpp is None:
        return h.folha if campo == "pro_labore" else None
    return getattr(h, campo)


def folhas_13(db: Session, e: Empresa, comp: date) -> dict[date, D | None]:
    """Folha dos 12 meses anteriores + o próprio PA (o PGDAS-D pede os 13 no Fator R)."""
    hist = {r.competencia: r for r in db.scalars(select(ReceitaHistorica).where(ReceitaHistorica.empresa_id == e.id))}
    meses = list(reversed(list(_meses_anteriores(comp)))) + [comp]
    return {m: (hist[m].folha if m in hist and hist[m].tem_folha else None) for m in meses}


# v0.21.1: a partir do PA 11/2026 o PGDAS-D exige a folha de salários dos 12 meses anteriores (FS12)
# de todas as empresas, tenham ou não atividade sujeita ao Fator R ("É necessário informar o valor de
# folhasSalario a partir do PA 11/2026").
FOLHA_OBRIGATORIA_DESDE = date(2026, 11, 1)


def exige_folha(e: Empresa, calculo: dict, comp: date | None = None) -> bool:
    """Se o PGDAS-D exige (e aceita) a lista de folhas de salários.
    - A partir do PA 11/2026: todas as empresas (v0.21.1).
    - Antes: só atividades sujeitas ao Fator R: empresa marcada com Fator R ou receita no Anexo V (que é
      sempre sujeito ao Fator R). v0.17.5: o Anexo III sozinho não conta; nesses meses o PGDAS-D recusa
      a lista de folhas quando nenhuma atividade tem esse requisito."""
    if comp is not None and comp >= FOLHA_OBRIGATORIA_DESDE:
        return True
    tem_v = any(p.get("anexo") == "V" and float(p.get("receita") or 0) > 0 for p in calculo.get("parcelas", []))
    if (e.tributacao_anexo or "padrao") == "servico":
        # v0.18.0: tributação pelo anexo do serviço: vale o que o cálculo usou (serviço com Fator R ou Anexo V)
        return bool(calculo.get("fator_r")) or tem_v
    return bool(e.fator_r) or tem_v


def dados_apuracao(db: Session, e: Empresa, comp: date):
    notas = list(db.scalars(select(NotaFiscal).where(
        NotaFiscal.empresa_id == e.id, NotaFiscal.tipo == "emitida", NotaFiscal.cancelada.is_(False))))
    hist = {r.competencia: r for r in db.scalars(select(ReceitaHistorica).where(ReceitaHistorica.empresa_id == e.id))}
    meses = meses_rbt12(db, e, comp, notas, hist)
    rbt12 = sum((x["receita"] for x in meses), D(0))
    folha12 = sum((x["folha"] or D(0) for x in meses), D(0))

    meses_ativ = 12
    if e.data_abertura:
        meses_ativ = (comp.year - e.data_abertura.year) * 12 + comp.month - e.data_abertura.month
        meses_ativ = max(0, min(12, meses_ativ))

    avisos = []
    do_mes = [n for n in notas if _soma_mes(n.competencia, comp.year, comp.month)]
    # v0.18.0: o anexo de cada nota segue a regra da empresa (padrão automático ou anexo do serviço)
    rv = Resolvedor(db, e, folha12, rbt12)
    resolvidos = [(n, rv.da_nota(n)) for n in do_mes]
    usou_fator_r = any(a.fator_r and a.origem != "nota" for _, a in resolvidos)
    if e.fator_r or usou_fator_r:
        razao = (folha12 / rbt12 * 100) if rbt12 else D(0)
        avisos.append(f"Fator R = {razao:.2f}% → Anexo {rv.anexo_fator_r}")
    if rv.por_servico:
        sem_cad = sorted({formatar_codigo(n.codigo_servico) or "sem código" for n, a in resolvidos if a.origem == "servico_sem_cadastro"})
        sem_anexo = sorted({formatar_codigo(n.codigo_servico) for n, a in resolvidos if a.origem == "servico_sem_anexo"})
        if sem_cad:
            avisos.append(f"Serviço sem cadastro ({', '.join(sem_cad)}): usou o anexo padrão {rv.anexo_base}. Cadastre em Tributário > Serviço.")
        if sem_anexo:
            avisos.append(f"Serviço sem anexo ({', '.join(sem_anexo)}): usou o anexo padrão {rv.anexo_base}. Informe o anexo em Tributário > Serviço.")
    parcelas = [simples.ParcelaReceita(anexo=a.anexo, receita=n.valor_servico, iss_retido=n.iss_retido)
                for n, a in resolvidos]
    res = simples.calcular(parcelas, rbt12, meses_ativ)
    res.avisos = avisos + res.avisos
    if rv.por_servico:
        res.fator_r = usou_fator_r
    if any(p.anexo == "IV" for p in parcelas):
        res.avisos.append("Anexo IV: a CPP (INSS patronal) é recolhida fora do DAS, via GPS/DCTFWeb.")
    return res, len(do_mes), folha12


def sem_das_a_pagar(a: Apuracao | None) -> bool:
    """v0.18.1: declaração transmitida com valor 0,00 não tem DAS (o PGDAS-D não gera guia)."""
    if not a or a.situacao != "transmitida":
        return False
    valor = a.pgdas_valor if a.pgdas_valor is not None else a.valor_das
    return valor is not None and D(valor) <= 0


def _publica(a: Apuracao | None):
    if not a:
        return None
    return {"sem_das": sem_das_a_pagar(a), "id": a.id, "competencia": a.competencia.strftime("%Y-%m"), "receita_mes": str(a.receita_mes),
            "rbt12": str(a.rbt12), "valor_das": str(a.valor_das), "situacao": a.situacao,
            "detalhes": json.loads(a.detalhes_json),
            "resposta_serpro": json.loads(a.resposta_serpro) if a.resposta_serpro else None,
            "numero_declaracao": a.numero_declaracao, "das_gerado_em": a.das_gerado_em,
            "fechada": bool(a.fechada), "fechada_em": a.fechada_em, "ciencia_quebra": bool(a.ciencia_quebra),
            "exige_retificadora": bool(a.exige_retificadora),
            "pgdas_valor": None if a.pgdas_valor is None else str(a.pgdas_valor),
            "pgdas_origem": a.pgdas_origem, "pgdas_em": a.pgdas_em,
            "erro_etapa": a.erro_etapa, "erro_msg": a.erro_msg, "erro_em": a.erro_em,
            "atualizado_em": a.atualizado_em}


@router.get("")
def listar(eid: int, db: Session = Depends(get_db)):
    q = select(Apuracao).where(Apuracao.empresa_id == eid).order_by(Apuracao.competencia.desc())
    return [_publica(a) for a in db.scalars(q)]


def _salva(db: Session, eid: int, mes: date) -> Apuracao | None:
    return db.scalar(select(Apuracao).where(Apuracao.empresa_id == eid, Apuracao.competencia == mes))


def _empresa(db: Session, eid: int) -> Empresa:
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return e


def _notas_mes(db: Session, eid: int, mes: date):
    fim = date(mes.year + (mes.month == 12), mes.month % 12 + 1, 1)
    return list(db.scalars(select(NotaFiscal).where(
        NotaFiscal.empresa_id == eid, NotaFiscal.tipo == "emitida",
        NotaFiscal.competencia >= mes, NotaFiscal.competencia < fim).order_by(NotaFiscal.data_emissao)))


@router.get("/{comp}/previa")
def previa(eid: int, comp: str, db: Session = Depends(get_db)):
    from .analise import auditoria
    e = _empresa(db, eid)
    mes = _mes(comp)
    res, qtd, folha12 = dados_apuracao(db, e, mes)
    salva = _salva(db, eid, mes)
    meses_l = meses_rbt12(db, e, mes)
    meses = [{"competencia": x["mes"].strftime("%Y-%m"), "receita": str(x["receita"]),
              "folha": None if x["folha"] is None else str(x["folha"]),
              "pro_labore": None if x["pro_labore"] is None else str(x["pro_labore"]),
              "cpp": None if x["cpp"] is None else str(x["cpp"]),
              "origem": x["origem"], "notas": x["notas"]} for x in meses_l]
    fpa = folhas_13(db, e, mes)[mes]
    h_pa = db.scalar(select(ReceitaHistorica).where(ReceitaHistorica.empresa_id == eid, ReceitaHistorica.competencia == mes))
    calculo = res.como_dict()
    if salva and salva.fechada:
        # Apuração fechada: mostra os valores congelados no fechamento
        calculo = json.loads(salva.detalhes_json)
    receita = D(calculo["receita_mes"])
    rba = sum((x["receita"] for x in meses_l if x["mes"].year == mes.year), D(0)) + receita
    notas = _notas_mes(db, eid, mes)
    canceladas = [n for n in notas if n.cancelada]
    retido = sum((n.valor_servico for n in notas if not n.cancelada and n.iss_retido), D(0))
    return {"calculo": calculo, "quantidade_notas": qtd, "folha12": str(folha12), "salva": _publica(salva),
            "meses": meses, "folha_pa": None if fpa is None else str(fpa),
            "pro_labore_pa": _txt(_parte(h_pa, "pro_labore")), "cpp_pa": _txt(_parte(h_pa, "cpp")),
            "folha_origem_pa": h_pa.folha_origem if h_pa and h_pa.tem_folha else None,
            "folha_atualizada_pa": h_pa.folha_atualizada_em if h_pa and h_pa.tem_folha else None, "exige_folha": exige_folha(e, calculo, mes),
            "rba": str(rba),
            "receitas": {"servicos": str(receita), "iss_retido": str(retido),
                         "sem_retencao": str(receita - retido),
                         "canceladas": len(canceladas), "canceladas_valor": str(sum((n.valor_servico for n in canceladas), D(0))),
                         "liquida": str(receita)},
            "fator_r": None if not e.fator_r or not res.rbt12 else f"{folha12 / res.rbt12 * 100:.2f}",
            "auditoria": auditoria(db, e, mes, res, folha12, salva)}


def _exige_aberta(a: Apuracao | None):
    if a and a.fechada:
        raise HTTPException(400, "A apuração está fechada. Reabra para recalcular.")


# v0.15.0: o erro fica registrado na etapa em que aconteceu (Etapas da competência)
ETAPAS = ["apurar", "fechar", "serpro", "transmitir", "das"]


def registrar_erro(a: Apuracao | None, etapa: str, msg: str):
    if a is not None:
        a.erro_etapa, a.erro_msg, a.erro_em = etapa, str(msg)[:4000], datetime.now(timezone.utc)


def limpar_erro(a: Apuracao | None, etapa: str):
    """A etapa deu certo: some o erro dela e o das etapas anteriores (o de uma etapa seguinte fica)."""
    if a is not None and a.erro_etapa and (a.erro_etapa not in ETAPAS
                                           or ETAPAS.index(a.erro_etapa) <= ETAPAS.index(etapa)):
        a.erro_etapa = a.erro_msg = a.erro_em = None


@router.post("/{comp}/importar-folha")
def importar_folha(eid: int, comp: str, db: Session = Depends(get_db)):
    """v0.17.4 (botão Importar dados): atualiza só o mês da apuração na tabela do RBT12.
    Pró-labore: soma do Cálculo Folha da competência, só dos sócios com o S-1200 aceito no e-Social.
    CPP: a CPP calculada dentro do DAS da competência (apuração salva ou, sem ela, a prévia).
    A folha do Fator R do mês passa a ser pró-labore + CPP. Meses anteriores não são alterados."""
    from ..models import EsocialEvento, ProLabore
    from .empresas import gravar_historico
    from .trabalhista import ACEITOS
    e = _empresa(db, eid)
    mes = _mes(comp)
    campos, avisos = {}, []

    pls = list(db.scalars(select(ProLabore).where(ProLabore.empresa_id == eid, ProLabore.competencia == mes)))
    socios_pl = [s for s in e.socios if s.tem_pro_labore]
    aceitos, pendentes = [], []
    for p in pls:
        ref = f"{p.cpf}/{mes:%Y-%m}"[:60]
        ok = db.scalar(select(EsocialEvento.id).where(EsocialEvento.empresa_id == eid, EsocialEvento.tipo == "S-1200",
                                                      EsocialEvento.referencia == ref, EsocialEvento.situacao.in_(ACEITOS)).limit(1))
        (aceitos if ok else pendentes).append(p)
    if pendentes:
        avisos.append("S-1200 ainda não aceito no e-Social: " + ", ".join(p.nome for p in pendentes)
                      + ". O pró-labore desses sócios não entrou.")
    if aceitos:
        campos["pro_labore"] = sum((p.valor for p in aceitos), D(0))
    elif not pls and not socios_pl:
        campos["pro_labore"] = D(0)  # empresa sem sócios com pró-labore: não houve pró-labore no mês
    elif not pls:
        avisos.append("O pró-labore do mês ainda não foi calculado no Cálculo Folha.")

    salva = _salva(db, eid, mes)
    if salva:
        calculo, fonte_cpp = json.loads(salva.detalhes_json), "apuração salva"
    else:
        calculo, fonte_cpp = dados_apuracao(db, e, mes)[0].como_dict(), "prévia da apuração"
    cpp = sum((D(str(p.get("tributos", {}).get("CPP") or 0)) for p in calculo.get("parcelas", [])), D(0))
    campos["cpp"] = cpp.quantize(D("0.01"))

    gravar_historico(db, eid, mes, campos, origem_folha="esocial")
    db.commit()
    return {"competencia": comp, "pro_labore": _txt(campos.get("pro_labore")), "cpp": str(campos["cpp"]),
            "fonte_cpp": fonte_cpp, "socios_aceitos": len(aceitos), "avisos": avisos}


@router.post("/{comp}/fechar")
def fechar(eid: int, comp: str, db: Session = Depends(get_db)):
    """Congela valores e notas da competência (salva a prévia se ainda não houver)."""
    mes = _mes(comp)
    a = _salva(db, eid, mes)
    if not a:
        salvar(eid, comp, db)
        a = _salva(db, eid, mes)
    a.fechada, a.fechada_em = True, datetime.now(timezone.utc)
    limpar_erro(a, "fechar")
    db.commit()
    return _publica(a)


@router.post("/{comp}/reabrir")
def reabrir(eid: int, comp: str, db: Session = Depends(get_db)):
    a = _salva(db, eid, _mes(comp))
    if not a:
        raise HTTPException(400, "Não há apuração salva nesta competência")
    if a.situacao == "transmitida":
        raise HTTPException(400, "A declaração já foi transmitida. Para alterar valores, faça uma retificação no PGDAS-D.")
    a.fechada, a.fechada_em = False, None
    db.commit()
    return _publica(a)


@router.post("/{comp}/ciencia-quebra")
def ciencia_quebra(eid: int, comp: str, db: Session = Depends(get_db)):
    """Registra que o usuário conferiu a quebra de sequência de notas."""
    mes = _mes(comp)
    a = _salva(db, eid, mes)
    if not a:
        salvar(eid, comp, db)
        a = _salva(db, eid, mes)
    a.ciencia_quebra = True
    db.commit()
    return _publica(a)


@router.get("/{comp}/conferencia")
def relatorio_conferencia(eid: int, comp: str, db: Session = Depends(get_db)):
    """Planilha de conferência: notas do mês com anexo, alíquota e tributos de cada uma."""
    from fastapi.responses import Response
    from ..services.planilhas import conferencia_apuracao
    e = _empresa(db, eid)
    mes = _mes(comp)
    p = previa(eid, comp, db)
    rbt12_bruto = sum((D(m["receita"]) for m in p["meses"]), D(0))
    rv = Resolvedor(db, e, D(p["folha12"]), rbt12_bruto)
    conteudo = conferencia_apuracao(e, mes, p["calculo"], _notas_mes(db, eid, mes), p["auditoria"], p["rba"],
                                    lambda n: rv.da_nota(n).anexo)
    nome = f"conferencia_{e.cnpj}_{comp}.xlsx"
    return Response(conteudo, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.post("/{comp}")
def salvar(eid: int, comp: str, db: Session = Depends(get_db)):
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    mes = _mes(comp)
    a = db.scalar(select(Apuracao).where(Apuracao.empresa_id == eid, Apuracao.competencia == mes))
    try:
        res, _, _ = dados_apuracao(db, e, mes)
    except HTTPException as ex:
        registrar_erro(a, "apurar", ex.detail)
        db.commit()
        raise
    except Exception as ex:  # noqa: BLE001
        registrar_erro(a, "apurar", f"Erro ao calcular a apuração: {ex}")
        db.commit()
        raise HTTPException(400, f"Erro ao calcular a apuração: {ex}")
    if a and a.situacao == "transmitida":
        raise HTTPException(400, "Esta competência já foi transmitida. Para alterar, faça uma retificação.")
    _exige_aberta(a)
    if not a:
        a = Apuracao(empresa_id=eid, competencia=mes)
        db.add(a)
    a.receita_mes, a.rbt12, a.valor_das = res.receita_mes, res.rbt12, res.valor_das
    a.detalhes_json = json.dumps(res.como_dict(), ensure_ascii=False)
    a.situacao = "rascunho"
    limpar_erro(a, "apurar")
    db.commit()
    return _publica(a)


# ---- Integra Contador ----
def cliente_integra(db: Session) -> ClienteIntegra:
    cfg = db.scalar(select(ConfigIntegra))
    if not cfg:
        raise HTTPException(400, "Configure o Integra Contador em Configurações")
    if cfg.modo_teste:
        return ClienteIntegra(cfg.cnpj_contratante, modo_teste=True, ao_chamar=registrador(db))
    if not cfg.certificado:
        raise HTTPException(400, "Selecione o certificado do escritório nas configurações do Integra Contador")
    ctx = contexto_ssl(decifra(cfg.certificado.pfx_cripto), decifra(cfg.certificado.senha_cripto).decode())
    return ClienteIntegra(cfg.cnpj_contratante, decifra(cfg.consumer_key_cripto).decode(),
                          decifra(cfg.consumer_secret_cripto).decode(), ctx, ao_chamar=registrador(db))


class PedidoSerpro(BaseModel):
    transmitir: bool = False
    confirmo: bool = False
    # Transmite como 2-Retificadora. Só vale depois que o PGDAS-D recusou a original.
    retificadora: bool = False


@router.post("/{comp}/serpro")
def enviar_serpro(eid: int, comp: str, pedido: PedidoSerpro, db: Session = Depends(get_db)):
    """Calcula no PGDAS-D (transmitir=false) ou transmite a declaração (transmitir=true)."""
    if pedido.transmitir and not pedido.confirmo:
        raise HTTPException(400, "Confirme a transmissão")
    if pedido.retificadora and not pedido.transmitir:
        raise HTTPException(400, "A retificadora é uma transmissão: confirme a transmissão")
    e = db.get(Empresa, eid)
    a = db.scalar(select(Apuracao).where(Apuracao.empresa_id == eid, Apuracao.competencia == _mes(comp)))
    if not e or not a:
        raise HTTPException(400, "Salve a apuração antes de enviar ao SERPRO")
    if pedido.retificadora and not a.exige_retificadora:
        raise HTTPException(400, "A retificadora só fica disponível quando o PGDAS-D informa que esta "
                                 "competência já tem declaração (erro \"O correto é 2-Retificadora\").")
    if a.situacao == "transmitida" and pedido.transmitir:
        raise HTTPException(400, "Esta competência já foi transmitida")
    etapa = "transmitir" if pedido.transmitir else "serpro"
    if pedido.transmitir and not a.ciencia_quebra:
        from .analise import quebras_da_competencia
        if quebras_da_competencia(db, e, a.competencia):
            msg = ("Há quebra de sequência nas notas desta competência. "
                   "Importe as notas que faltam ou dê ciência no Painel de auditoria antes de transmitir.")
            registrar_erro(a, etapa, msg)
            db.commit()
            raise HTTPException(400, msg)
    det = json.loads(a.detalhes_json)
    meses = meses_rbt12(db, e, a.competencia)
    anteriores = {x["mes"].strftime("%Y%m"): x["receita"] for x in meses if x["origem"] != "sem dados"}
    f13 = folhas_13(db, e, a.competencia)
    sujeita = exige_folha(e, det, a.competencia)
    if sujeita:
        faltam = [m.strftime("%m/%Y") for m, v in f13.items() if v is None]
        if faltam:
            registrar_erro(a, etapa, "Falta informar a folha de salários de: " + ", ".join(faltam))
            db.commit()
            raise HTTPException(400, "Falta informar a folha de salários (pode ser 0,00) de: " + ", ".join(faltam)
                                + ". Preencha na tabela do RBT12 aqui na Apuração (coluna Folha) ou em Empresas > RBT12.")
    # v0.17.5: até 10/2026 a folha só vai quando há atividade sujeita ao Fator R (senão o PGDAS-D recusa:
    # "Foi informada a lista de Folha de Salários mas não há atividade com este requisito").
    # v0.21.1: a partir de 11/2026 vai sempre.
    folhas = {m.strftime("%Y%m"): v for m, v in f13.items() if v is not None} if sujeita else {}
    decl = montar_declaracao(e.cnpj, det["parcelas"], float(a.receita_mes), anteriores, folhas,
                             tipo=2 if pedido.retificadora else 1,
                             folhas_com_zero=a.competencia >= FOLHA_OBRIGATORIA_DESDE)
    pa = int(a.competencia.strftime("%Y%m"))
    inicio = datetime.now(timezone.utc)
    try:
        resp = cliente_integra(db).declarar(e.cnpj, decl, pa, transmitir=pedido.transmitir)
    except ErroIntegra as ex:
        msg = str(ex)
        if pedido.transmitir and erro_sem_certeza(ex):
            # v0.18.1: o PGDAS-D às vezes responde 500 ("Houve um problema na transmissão") ou não responde,
            # mas entrega a declaração. Antes de dar erro, confere na Receita se ela foi entregue agora.
            conf = _confirmar_entrega(db, e, a, desde=inicio - timedelta(minutes=10))
            if conf is not None:
                _marcar_transmitida(db, e, a, conf, transmitir=True)
                db.commit()
                return _publica(a)
            msg += (" → Conferi na Receita e a declaração desta competência não aparece como entregue agora. "
                    "Se ela aparecer no e-CAC depois, use \"Confirmar entrega na Receita\" no card Transmitir.")
        if ("folha de sal" in msg.lower() or "folhassalario" in msg.lower()) and "não há atividade" not in msg.lower():
            msg += (" → Preencha a folha (pode ser 0,00) desses meses na tabela do RBT12 aqui na Apuração "
                    "ou em Empresas > RBT12.")
        if pede_retificadora(msg):
            # A competência já foi declarada (no portal ou em outro sistema): libera a retificadora
            a.exige_retificadora = True
            msg += " → Esta competência já tem declaração no PGDAS-D. Use Ações > Transmitir retificadora."
        registrar_erro(a, etapa, msg)
        db.commit()
        raise HTTPException(502, msg)
    _marcar_transmitida(db, e, a, resp, pedido.transmitir)
    db.commit()
    return _publica(a)


def erro_sem_certeza(ex: ErroIntegra) -> bool:
    """Erro em que a Receita pode ter concluído a transmissão: sem resposta/504 ou erro interno (5xx)."""
    m = str(ex)
    return bool(getattr(ex, "indeterminado", False)) or bool(re.search(r"SERPRO \(5\d\d\)", m)) \
        or "problema na transmiss" in m.lower() or "sem resposta do SERPRO" in m or "falha de comunicação" in m


def _confirmar_entrega(db: Session, e: Empresa, a: Apuracao, desde: datetime | None) -> dict | None:
    """Confere no PGDAS-D (CONSDECLARACAO13) se a competência tem declaração transmitida a partir de
    `desde` (None = qualquer data). Se tem, devolve a última declaração (CONSULTIMADECREC14) para
    gravar como transmitida; senão, None."""
    from ..services import radar_pgdas as rp
    cli = cliente_integra(db)
    try:
        periodos = rp.periodos_do_ano(cli.consultar_declaracoes(e.cnpj, a.competencia.year))
    except ErroIntegra:
        return None
    info = periodos.get(a.competencia)
    quando = info and info.get("transmitida_em")
    if not quando:
        return None
    if desde is not None:
        d = desde if desde.tzinfo else desde.replace(tzinfo=timezone.utc)
        if quando < d:
            return None
    try:
        resp = cli.ultima_declaracao(e.cnpj, int(a.competencia.strftime("%Y%m")))
    except ErroIntegra:
        resp = {"dados": {}}
    dados = rp._primeiro(rp.dados_resposta(resp))
    dados.setdefault("dataHoraTransmissao", quando.astimezone(rp.BRASILIA).strftime("%Y%m%d%H%M%S"))
    if info.get("numero_declaracao"):
        dados.setdefault("numeroDeclaracao", info["numero_declaracao"])
    resp = dict(resp or {})
    resp["dados"] = dados
    resp["confirmada_na_receita"] = True
    return resp


def _valor_da_declaracao(resp: dict) -> float | None:
    """Total devido lido do PDF da declaração (quando a transmissão foi confirmada pela consulta)."""
    from ..services import radar_pgdas as rp
    from ..services.pgdas_pdf import texto_pdf, total_devido
    arq = rp.pdf_de(rp._primeiro(rp.dados_resposta(resp)).get("declaracao"))
    if not arq:
        return None
    try:
        t = total_devido(texto_pdf(arq[0]))
        return float(t) if t is not None else None
    except Exception:  # noqa: BLE001
        return None


def _marcar_transmitida(db: Session, e: Empresa, a: Apuracao, resp: dict, transmitir: bool):
    etapa = "transmitir" if transmitir else "serpro"
    limpar_erro(a, etapa)
    if transmitir:
        a.exige_retificadora = False
    a.resposta_serpro = json.dumps(resp, ensure_ascii=False, default=str)
    total = valor_devido(resp)
    if total is None and resp.get("confirmada_na_receita"):
        total = _valor_da_declaracao(resp)
    if total is not None:
        a.pgdas_valor, a.pgdas_em = D(f"{total:.2f}"), datetime.now(timezone.utc)
        a.pgdas_origem = "transmissao" if transmitir else "calculo"
    if transmitir:
        # A receita declarada passa a valer no RBT12 dos meses seguintes
        from .empresas import gravar_historico
        gravar_historico(db, e.id, a.competencia, {"receita": a.receita_mes})
        # Radar PGDAS: data da transmissão, recibo e declaração
        from ..services.radar_pgdas import registrar_transmissao
        a.transmitida_em = registrar_transmissao(db, e.id, a.competencia, resp)
    a.situacao = "transmitida" if transmitir else "calculada_serpro"
    if transmitir:
        # Transmitida: valores congelados (a alteração passa a ser por retificação)
        a.fechada, a.fechada_em = True, a.fechada_em or datetime.now(timezone.utc)
    dados = resp.get("dados") if isinstance(resp.get("dados"), dict) else {}
    if dados.get("idDeclaracao") or dados.get("numeroDeclaracao"):
        a.numero_declaracao = str(dados.get("idDeclaracao") or dados.get("numeroDeclaracao"))


@router.post("/{comp}/confirmar-transmissao")
def confirmar_transmissao(eid: int, comp: str, db: Session = Depends(get_db)):
    """v0.18.1: a transmissão deu erro, mas a declaração aparece entregue no e-CAC. Confere no PGDAS-D:
    vale a declaração transmitida a partir de 15 minutos antes do erro registrado."""
    e = _empresa(db, eid)
    a = _salva(db, eid, _mes(comp))
    if not a:
        raise HTTPException(400, "Salve a apuração antes")
    if a.situacao == "transmitida":
        return _publica(a)
    if a.erro_etapa != "transmitir" or not a.erro_em:
        raise HTTPException(400, "Só dá para confirmar depois de uma transmissão que deu erro.")
    desde = (a.erro_em if a.erro_em.tzinfo else a.erro_em.replace(tzinfo=timezone.utc)) - timedelta(minutes=15)
    conf = _confirmar_entrega(db, e, a, desde=desde)
    if conf is None:
        raise HTTPException(404, f"O PGDAS-D não mostra declaração de {a.competencia:%m/%Y} entregue perto da hora do erro. "
                                 "Se ela foi entregue antes por outro sistema, use a retificadora.")
    _marcar_transmitida(db, e, a, conf, transmitir=True)
    db.commit()
    return _publica(a)


@router.post("/{comp}/consultar-pgdas")
def consultar_pgdas(eid: int, comp: str, db: Session = Depends(get_db)):
    """Busca na Receita (CONSULTIMADECREC14) a última declaração da competência e lê
    do PDF o valor total do DAS, para a auditoria PGDAS x Sistema."""
    import base64

    from ..services.pgdas_pdf import texto_pdf, total_devido
    e = _empresa(db, eid)
    mes = _mes(comp)
    a = _salva(db, eid, mes)
    if not a:
        salvar(eid, comp, db)
        a = _salva(db, eid, mes)
    try:
        resp = cliente_integra(db).ultima_declaracao(e.cnpj, int(mes.strftime("%Y%m")))
    except ErroIntegra as ex:
        raise HTTPException(502, f"Não consegui consultar o PGDAS-D de {mes:%m/%Y}: {ex}")
    dados = resp.get("dados")
    if isinstance(dados, list):
        dados = dados[0] if dados else None
    dados = dados if isinstance(dados, dict) else {}
    arq = dados.get("declaracao") or {}
    pdf_b64 = arq.get("pdf") if isinstance(arq, dict) else arq
    if not pdf_b64:
        raise HTTPException(502, f"O PGDAS-D não devolveu declaração de {mes:%m/%Y} (a competência ainda não foi declarada?).")
    try:
        total = total_devido(texto_pdf(base64.b64decode(pdf_b64)))
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Não consegui ler o PDF da declaração de {mes:%m/%Y}: {ex}")
    if total is None:
        raise HTTPException(502, "Encontrei a declaração, mas não achei o valor total do débito no PDF.")
    a.pgdas_valor, a.pgdas_origem, a.pgdas_em = total, "consulta", datetime.now(timezone.utc)
    if dados.get("numeroDeclaracao") and not a.numero_declaracao:
        a.numero_declaracao = str(dados["numeroDeclaracao"])
    db.commit()
    return _publica(a)


class PedidoDas(BaseModel):
    # O usuário confirmou gerar outro DAS depois de uma tentativa sem resposta da Receita
    confirmar_pendente: bool = False


def _emitir_das(db: Session, e: Empresa, mes: date, confirmar_pendente: bool) -> dict:
    """DAS da competência sem duplicar na Receita (ver radar_pgdas.emitir_das)."""
    import base64

    from ..services import radar_pgdas as rp
    a0 = _salva(db, e.id, mes)
    if sem_das_a_pagar(a0):
        # Sem valor a pagar não há DAS: não é erro
        if a0.erro_etapa == "das":
            limpar_erro(a0, "das")
            db.commit()
        raise HTTPException(422, f"Sem DAS a pagar: a declaração de {mes:%m/%Y} foi transmitida com valor 0,00.")
    try:
        doc, reaproveitado = rp.emitir_das(db, lambda: cliente_integra(db), e.cnpj, e.id, mes,
                                           confirmar_pendente=confirmar_pendente)
    except rp.ErroDas as ex:
        if not ex.em_andamento:
            registrar_erro(_salva(db, e.id, mes), "das", str(ex))
            db.commit()
        if ex.pendente:
            raise HTTPException(409, str(ex))
        raise HTTPException(429 if ex.em_andamento else 502, str(ex))
    except ErroIntegra as ex:
        registrar_erro(_salva(db, e.id, mes), "das", str(ex))
        db.commit()
        raise HTTPException(502, str(ex))
    a = _salva(db, e.id, mes)
    if a and a.erro_etapa:
        limpar_erro(a, "das")
        db.commit()
    r = rp.radar(db, e.id, mes, criar=False)
    return {"pdf_base64": base64.b64encode(doc.conteudo).decode(), "reaproveitado": reaproveitado,
            "numero_das": r.numero_das if r else None, "gerado_em": doc.obtido_em}


@router.post("/{comp}/das")
def gerar_das(eid: int, comp: str, pedido: PedidoDas | None = None, db: Session = Depends(get_db)):
    """DAS em PDF. Reaproveita o DAS já gerado enquanto ele vale (cada GERARDAS12 é um DAS
    novo na Receita) e só gera outro se o vencimento passou."""
    e = _empresa(db, eid)
    mes = _mes(comp)
    return _emitir_das(db, e, mes, bool(pedido and pedido.confirmar_pendente))


class PedidoTransmitirDas(BaseModel):
    confirmo: bool = False
    retificadora: bool = False
    confirmar_pendente: bool = False


@router.post("/{comp}/transmitir-das")
def transmitir_gerar_das(eid: int, comp: str, pedido: PedidoTransmitirDas, db: Session = Depends(get_db)):
    """v0.14.0 - Transmitir/Gerar DAS numa ação só: transmite a declaração (se ainda não foi
    transmitida, ou a retificadora pedida) e em seguida traz o DAS. Se a transmissão der
    certo e o DAS não, a declaração continua transmitida e o erro do DAS volta em das_erro."""
    e = _empresa(db, eid)
    mes = _mes(comp)
    a = _salva(db, eid, mes)
    transmitiu = False
    if pedido.retificadora or not (a and a.situacao == "transmitida"):
        if not pedido.confirmo:
            raise HTTPException(400, "Confirme a transmissão")
        enviar_serpro(eid, comp, PedidoSerpro(transmitir=True, confirmo=True, retificadora=pedido.retificadora), db)
        transmitiu = True
    if sem_das_a_pagar(_salva(db, eid, mes)):
        a = _salva(db, eid, mes)
        if a.erro_etapa == "das":
            limpar_erro(a, "das")
            db.commit()
        return {"apuracao": _publica(a), "transmitiu": transmitiu, "das": None, "das_erro": None,
                "das_pendente": False, "sem_das": True}
    try:
        das = _emitir_das(db, e, mes, pedido.confirmar_pendente)
        erro, pendente = None, False
    except HTTPException as ex:
        if not transmitiu:
            raise
        das, erro, pendente = None, ex.detail, ex.status_code == 409
    a = _salva(db, eid, mes)
    return {"apuracao": _publica(a), "transmitiu": transmitiu, "das": das, "das_erro": erro,
            "das_pendente": pendente, "sem_das": False}


@router.get("/{comp}/declaracao-faturamento")
def declaracao_faturamento(eid: int, comp: str, db: Session = Depends(get_db)):
    """PDF da declaração de faturamento dos 12 meses que terminam na competência escolhida."""
    from fastapi.responses import Response
    from ..services.declaracao import declaracao_faturamento as gerar
    from .empresas import contador_padrao, endereco_completo
    e = _empresa(db, eid)
    mes = _mes(comp)
    seguinte = date(mes.year + (mes.month == 12), mes.month % 12 + 1, 1)
    meses = [(x["mes"], x["receita"]) for x in meses_rbt12(db, e, seguinte)]
    c = e.contador or contador_padrao(db)
    local = "/".join(x for x in [(e.municipio or "").title() or None, e.uf] if x)
    # Responsável legal: o sócio marcado no Quadro Societário (nome e CPF)
    resp = next((s for s in e.socios if s.responsavel_legal), None)
    pdf = gerar({"razao_social": e.razao_social, "cnpj": e.cnpj, "endereco": endereco_completo(e),
                 "responsavel_legal": (resp.nome if resp else None) or e.responsavel_legal,
                 "responsavel_cpf": resp.cpf if resp else None},
                meses, local, date.today(), c and {"nome": c.nome, "crc": c.crc, "cpf": c.cpf})
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="declaracao_faturamento_{e.cnpj}_{comp}.pdf"'})


# ---------- v0.20.3: Resetar (Outras ações) ----------
def _origem_transmissao(db: Session, e: Empresa, a: Apuracao) -> dict:
    """Como a apuração ficou marcada como transmitida: pela resposta da transmissão, pela confirmação
    na consulta depois de um erro (v0.18.1) ou em modo de teste. Usa a resposta guardada e o registro
    de chamadas ao SERPRO (Consumo API)."""
    from ..models import ConsumoApi
    try:
        resp = json.loads(a.resposta_serpro or "{}")
    except ValueError:
        resp = {}
    chamadas = db.scalars(select(ConsumoApi).where(ConsumoApi.cnpj_contribuinte == e.cnpj,
                                                   ConsumoApi.servico == "TRANSDECLARACAO11")
                          .order_by(ConsumoApi.data_hora.desc()).limit(5)).all()
    if a.situacao != "transmitida":
        origem = None
    elif any(c.demonstracao for c in chamadas[:1]):
        origem = "modo_teste"
    elif isinstance(resp, dict) and resp.get("confirmada_na_receita"):
        origem = "confirmada"
    else:
        origem = "transmissao"
    return {"origem": origem, "transmitida_em": a.transmitida_em, "numero_declaracao": a.numero_declaracao,
            "chamadas": [{"em": c.data_hora, "ok": c.ok, "status_http": c.status_http, "mensagem": c.mensagem,
                          "demonstracao": c.demonstracao} for c in chamadas]}


def _receita_tem_declaracao(db: Session, e: Empresa, mes: date) -> dict:
    """Consulta o PGDAS-D (CONSDECLARACAO13): a competência tem declaração entregue na Receita?"""
    from ..services import radar_pgdas as rp
    try:
        cfg = db.scalar(select(ConfigIntegra))
        cli = cliente_integra(db)
        periodos = rp.periodos_do_ano(cli.consultar_declaracoes(e.cnpj, mes.year))
    except (ErroIntegra, HTTPException) as ex:
        return {"consultada": False, "erro": str(getattr(ex, "detail", ex))[:300]}
    info = periodos.get(mes) or {}
    return {"consultada": True, "modo_teste": bool(cfg and cfg.modo_teste),
            "tem_declaracao": bool(info.get("transmitida_em") or info.get("numero_declaracao")),
            "numero_declaracao": info.get("numero_declaracao"), "transmitida_em": info.get("transmitida_em"),
            "numero_das": info.get("numero_das")}


@router.get("/{comp}/resetar")
def diagnostico_resetar(eid: int, comp: str, db: Session = Depends(get_db)):
    """O que o Resetar vai desfazer e o que a Receita mostra agora para a competência."""
    e = _empresa(db, eid)
    mes = _mes(comp)
    a = _salva(db, eid, mes)
    if not a:
        raise HTTPException(400, "Não há apuração salva nesta competência")
    return {"situacao": a.situacao, "fechada": bool(a.fechada), **_origem_transmissao(db, e, a),
            "receita": _receita_tem_declaracao(db, e, mes)}


class PedidoResetar(BaseModel):
    confirmo: bool = False


@router.post("/{comp}/resetar")
def resetar(eid: int, comp: str, pedido: PedidoResetar, db: Session = Depends(get_db)):
    """Volta a apuração para o primeiro passo (Calcular e salvar): desfaz fechamento, conferência,
    transmissão e erros guardados no sistema. Não mexe em nada na Receita. Se a Receita mostra
    declaração da competência, a próxima transmissão sai como retificadora."""
    from ..models import DocumentoPgdas, RadarPgdas
    if not pedido.confirmo:
        raise HTTPException(400, "Confirme o reset")
    e = _empresa(db, eid)
    mes = _mes(comp)
    a = _salva(db, eid, mes)
    if not a:
        raise HTTPException(400, "Não há apuração salva nesta competência")
    receita = _receita_tem_declaracao(db, e, mes)
    tem_na_receita = receita.get("tem_declaracao") and not receita.get("modo_teste")
    a.situacao, a.resposta_serpro, a.numero_declaracao = "rascunho", None, None
    a.fechada, a.fechada_em, a.ciencia_quebra = False, None, False
    a.pgdas_valor = a.pgdas_origem = a.pgdas_em = None
    a.transmitida_em = a.das_gerado_em = None
    a.erro_etapa = a.erro_msg = a.erro_em = None
    a.exige_retificadora = bool(tem_na_receita)
    if not tem_na_receita and receita.get("consultada"):
        # A Receita não tem declaração: o que o sistema guardou da "transmissão" não vale
        r = db.scalar(select(RadarPgdas).where(RadarPgdas.empresa_id == eid, RadarPgdas.competencia == mes))
        if r:
            r.transmitida_em = r.numero_declaracao = r.original_em = r.malha = None
            r.numero_das, r.das_pago, r.das_pendente_em = None, None, None
        for doc in db.scalars(select(DocumentoPgdas).where(DocumentoPgdas.empresa_id == eid,
                                                           DocumentoPgdas.competencia == mes)):
            db.delete(doc)
    db.commit()
    return {"apuracao": _publica(a), "receita": receita, "retificadora": bool(tem_na_receita)}
