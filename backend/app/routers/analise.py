"""Análises do escritório: central de alertas, relatório analítico por empresa
e projeção do Fator R."""
import json
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Apuracao, Cnae, ConfigIntegra, Empresa, NotaFiscal, na_competencia, utc
from ..security import usuario_atual
from ..services import simples
from .apuracao import _meses_anteriores, dados_apuracao, meses_rbt12
from .esteira import vencimento_das

router = APIRouter(prefix="/api/analise", tags=["analise"], dependencies=[Depends(usuario_atual)])
D = Decimal
FATOR_R_MINIMO = D("0.28")
SUBLIMITE = simples.LIMITES[4]  # R$ 3,6 milhões
LIMITE = simples.LIMITES[5]  # R$ 4,8 milhões
FUSO_BR = timedelta(hours=-3)  # horário de Brasília (sem horário de verão desde 2019)
TOLERANCIA_PGDAS = D("0.10")  # diferença de arredondamento aceita entre o PGDAS-D e o sistema


def _comp(competencia: str) -> date:
    try:
        return date.fromisoformat(competencia + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")


def _proximo(m: date) -> date:
    return date(m.year + (m.month == 12), m.month % 12 + 1, 1)


def _anterior(m: date) -> date:
    return next(_meses_anteriores(m, 1))


def _brl(v) -> str:
    s = f"{D(v):,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def _pct(v) -> str:
    return f"{D(v):.2f}".replace(".", ",") + "%"


def _aliquota(valor_das: D, receita: D) -> D | None:
    return (valor_das / receita * 100) if receita else None


def _numero(n: NotaFiscal) -> int | None:
    try:
        return int(n.numero) if n.numero else None
    except ValueError:
        return None


def _quebras(notas: list[NotaFiscal], ini: date, fim: date) -> list[tuple[int, int]]:
    """Faixas de números de NFS-e que faltam entre as notas emitidas no mês
    (contando a partir da última nota anterior ao mês)."""
    antes = [x for n in notas if n.competencia and n.competencia < ini and (x := _numero(n)) is not None]
    no_mes = sorted({x for n in notas if n.competencia and ini <= n.competencia < fim and (x := _numero(n)) is not None})
    if not no_mes:
        return []
    seq = ([max(antes)] if antes and max(antes) < no_mes[0] else []) + no_mes
    faltam = []
    for a, b in zip(seq, seq[1:]):
        if b - a > 1:
            faltam.append((a + 1, b - 1))
    return faltam


def alertas_empresa(db: Session, e: Empresa, comp: date, cert_escritorio, agora: datetime) -> list[dict]:
    fim = _proximo(comp)
    out = []

    def add(gravidade, categoria, titulo, detalhe, destino):
        out.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                    "gravidade": gravidade, "categoria": categoria, "titulo": titulo, "detalhe": detalhe,
                    "destino": destino})

    # Certificado digital
    cert = e.certificado or cert_escritorio
    if not cert:
        add("media", "certificado", "Sem certificado digital",
            "Cadastre o certificado da empresa ou o do escritório com procuração.", "/certificados")
    else:
        dias = (utc(cert.validade) - agora).days
        if dias < 0:
            add("alta", "certificado", "Certificado vencido",
                f"O certificado de {cert.titular} venceu há {-dias} dia(s).", "/certificados")
        elif dias <= 30:
            add("media", "certificado", "Certificado vence em breve",
                f"O certificado de {cert.titular} vence em {dias} dia(s).", "/certificados")

    # CNAE
    if not e.cnaes:
        add("media", "cnae", "Empresa sem CNAE", "Atualize os dados pelo CNPJ para trazer os CNAEs.", "/empresas")
    for c in e.cnaes:
        cl = db.get(Cnae, c.codigo)
        papel = "principal" if c.principal else "secundário"
        if cl and cl.situacao == "vedado":
            add("alta", "cnae", f"CNAE {papel} impeditivo",
                f"{c.codigo} é vedado no Simples Nacional: risco de exclusão.", "/cnae")
        elif cl and cl.situacao == "ambiguo":
            add("baixa", "cnae", f"CNAE {papel} ambíguo",
                f"{c.codigo} abrange atividade permitida e vedada: confirme a atividade exercida.", "/cnae")

    # Busca de notas
    if e.importacao_status == "erro":
        add("alta", "notas", "Erro na busca de notas", e.importacao_erro or "A última busca no Portal Nacional falhou.",
            "/notas")

    notas = list(db.scalars(select(NotaFiscal).where(
        NotaFiscal.empresa_id == e.id, NotaFiscal.tipo == "emitida", NotaFiscal.cancelada.is_(False))))

    # Quebra de sequência de notas
    faltam = _quebras(notas, comp, fim)
    if faltam:
        faixas = ", ".join(str(a) if a == b else f"{a} a {b}" for a, b in faltam[:5])
        total = sum(b - a + 1 for a, b in faltam)
        add("media", "notas", "Quebra de sequência de notas",
            f"{total} número(s) de NFS-e sem nota importada: {faixas}{'…' if len(faltam) > 5 else ''}. "
            "Confira se foram canceladas ou se faltam importar.", "/notas")

    # Mês sem notas depois de um mês com notas
    n_mes = sum(1 for n in notas if n.competencia and comp <= n.competencia < fim)
    ant = _anterior(comp)
    n_ant = sum(1 for n in notas if n.competencia and ant <= n.competencia < comp)
    if not n_mes and n_ant and agora.date() >= fim:
        add("baixa", "notas", "Nenhuma nota no mês", f"O mês anterior teve {n_ant} nota(s) emitida(s).", "/notas")

    # Limites, Fator R e alíquota (só com notas, para não pesar no cálculo de quem não tem dados)
    if notas:
        res, _, folha12 = dados_apuracao(db, e, comp)
        rbt12 = res.rbt12
        if rbt12 > LIMITE:
            add("alta", "limite", "Acima do limite do Simples",
                f"RBT12 de {_brl(rbt12)} passa de R$ 4,8 milhões: a empresa deve ser excluída.", "/apuracao")
        elif rbt12 > SUBLIMITE:
            add("alta", "limite", "Acima do sublimite",
                f"RBT12 de {_brl(rbt12)}: ISS e ICMS passam a ser recolhidos fora do DAS.", "/apuracao")
        elif rbt12 > SUBLIMITE * D("0.8"):
            add("media", "limite", "Perto do sublimite",
                f"RBT12 de {_brl(rbt12)} já é {_pct(rbt12 / SUBLIMITE * 100)} do sublimite de R$ 3,6 milhões.",
                "/apuracao")

        if e.fator_r and rbt12 > 0:
            meses = meses_rbt12(db, e, comp, notas)
            sem_folha = sum(1 for m in meses if m["folha"] is None and m["receita"])
            razao = folha12 / rbt12
            if sem_folha:
                add("media", "fator_r", "Folha não informada",
                    f"Faltam {sem_folha} mês(es) de folha: o Fator R pode estar subestimado.", "/esocial")
            if razao < FATOR_R_MINIMO and razao >= D("0.22"):
                falta = FATOR_R_MINIMO * rbt12 - folha12
                add("media", "fator_r", "Fator R abaixo de 28%",
                    f"Fator R em {_pct(razao * 100)} (Anexo V). Faltam {_brl(falta)} de folha em 12 meses "
                    "para ir ao Anexo III.", "/fator-r")
            elif FATOR_R_MINIMO <= razao < D("0.31"):
                add("baixa", "fator_r", "Fator R perto do limite",
                    f"Fator R em {_pct(razao * 100)}: uma queda na folha leva a empresa ao Anexo V.", "/fator-r")

        # Variação da alíquota efetiva frente ao mês anterior
        if res.receita_mes:
            res_ant, qtd_ant, _ = dados_apuracao(db, e, ant)
            a1, a0 = _aliquota(res.valor_das, res.receita_mes), _aliquota(res_ant.valor_das, res_ant.receita_mes)
            if a0 is not None and qtd_ant and abs(a1 - a0) >= D("0.5"):
                verbo = "subiu" if a1 > a0 else "caiu"
                add("baixa", "aliquota", f"Alíquota efetiva {verbo}",
                    f"De {_pct(a0)} para {_pct(a1)} em relação ao mês anterior.", "/apuracao")

    # Prazo do DAS
    venc = vencimento_das(comp)
    dias = (venc - agora.date()).days
    a = db.scalar(select(Apuracao).where(Apuracao.empresa_id == e.id, Apuracao.competencia == comp))
    from .apuracao import sem_das_a_pagar
    if n_mes and not (a and (a.das_gerado_em or sem_das_a_pagar(a))) and dias <= 5:
        quando = f"venceu há {-dias} dia(s)" if dias < 0 else "vence hoje" if dias == 0 else f"vence em {dias} dia(s)"
        add("alta", "prazo", "DAS ainda não gerado", f"O DAS da competência {quando} ({venc:%d/%m/%Y}).", "/apuracao")

    # v0.19.0: a Apuração automática parou esta empresa (auditoria ou regra): espera o usuário
    from ..models import ExecucaoApuracao, ExecucaoEmpresa
    parada = db.scalar(select(ExecucaoEmpresa).join(ExecucaoApuracao).where(
        ExecucaoEmpresa.empresa_id == e.id, ExecucaoApuracao.competencia == comp,
        ExecucaoEmpresa.situacao == "parada").limit(1))
    if parada:
        add("alta", "automacao", "Apuração automática parou", parada.motivo or "A rotina parou nesta empresa.",
            "/apuracao")
    return out


ORDEM = {"alta": 0, "media": 1, "baixa": 2}


@router.get("/alertas")
def alertas(competencia: str, db: Session = Depends(get_db)):
    """Alertas antecipados de todas as empresas ativas numa competência."""
    comp = _comp(competencia)
    agora = datetime.now(timezone.utc)
    cfg = db.scalar(select(ConfigIntegra))
    cert_escritorio = cfg.certificado if cfg else None
    lista = []
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp))):
        lista += alertas_empresa(db, e, comp, cert_escritorio, agora)
    lista.sort(key=lambda x: (ORDEM[x["gravidade"]], x["codigo"] or "~", x["razao_social"]))
    resumo = {g: sum(1 for x in lista if x["gravidade"] == g) for g in ORDEM}
    return {"competencia": competencia, "resumo": resumo, "empresas": len({x["empresa_id"] for x in lista}),
            "alertas": lista}


@router.get("/empresas/{eid}/relatorio")
def relatorio(eid: int, fim: str, db: Session = Depends(get_db)):
    """Relatório analítico dos 12 meses até `fim`: receita, DAS, alíquota efetiva,
    tributos, entradas x saídas, principais tomadores e horários de emissão."""
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    ultimo = _comp(fim)
    meses = list(reversed([ultimo] + list(_meses_anteriores(ultimo, 11))))
    ini, depois = meses[0], _proximo(ultimo)

    todas = list(db.scalars(select(NotaFiscal).where(NotaFiscal.empresa_id == eid, NotaFiscal.cancelada.is_(False))))
    emitidas = [n for n in todas if n.tipo == "emitida"]
    periodo = [n for n in emitidas if n.competencia and ini <= n.competencia < depois]
    salvas = {a.competencia: a for a in db.scalars(select(Apuracao).where(Apuracao.empresa_id == eid))}

    linhas, tributos = [], defaultdict(D)
    for m in meses:
        prox = _proximo(m)
        a = salvas.get(m)
        if a:
            receita, das, rbt12 = a.receita_mes, a.valor_das, a.rbt12
            parcelas = json.loads(a.detalhes_json).get("parcelas", [])
        else:
            res, _, _ = dados_apuracao(db, e, m)
            receita, das, rbt12 = res.receita_mes, res.valor_das, res.rbt12
            parcelas = res.como_dict()["parcelas"]
        for p in parcelas:
            for t, v in p.get("tributos", {}).items():
                tributos[t] += D(str(v))
        entradas = sum((n.valor_servico for n in todas if n.tipo == "recebida" and n.competencia
                        and m <= n.competencia < prox), D(0))
        qtd = sum(1 for n in periodo if m <= n.competencia < prox)
        aliq = _aliquota(das, receita)
        linhas.append({"competencia": m.strftime("%Y-%m"), "receita": str(receita), "das": str(das),
                       "rbt12": str(rbt12), "aliquota": None if aliq is None else f"{aliq:.2f}",
                       "entradas": str(entradas), "notas": qtd, "apuracao_salva": bool(a)})

    # Principais tomadores
    por_tomador: dict[str, list] = {}
    for n in periodo:
        chave = n.tomador_doc or n.tomador_nome or "—"
        item = por_tomador.setdefault(chave, [n.tomador_nome or "Tomador não identificado", n.tomador_doc, D(0), 0])
        item[2] += n.valor_servico
        item[3] += 1
    total_rec = sum((n.valor_servico for n in periodo), D(0))
    ranking = sorted(por_tomador.values(), key=lambda x: -x[2])
    tomadores = [{"nome": r[0], "documento": r[1], "valor": str(r[2]), "notas": r[3],
                  "participacao": f"{(r[2] / total_rec * 100) if total_rec else 0:.1f}"} for r in ranking[:8]]

    # Mapa de calor: dia da semana (0 = segunda) x hora, no horário de Brasília
    calor = [[0] * 24 for _ in range(7)]
    for n in periodo:
        if n.data_emissao:
            dt = utc(n.data_emissao) + FUSO_BR
            calor[dt.weekday()][dt.hour] += 1

    total_das = sum((D(x["das"]) for x in linhas), D(0))
    com_receita = [x for x in linhas if D(x["receita"]) > 0]
    maior = max(linhas, key=lambda x: D(x["receita"])) if com_receita else None
    ult3 = sum((D(x["receita"]) for x in linhas[-3:]), D(0))
    ant3 = sum((D(x["receita"]) for x in linhas[-6:-3]), D(0))
    return {
        "empresa": {"id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                    "municipio": e.municipio, "uf": e.uf, "anexo_padrao": e.anexo_padrao, "fator_r": e.fator_r},
        "inicio": ini.strftime("%Y-%m"), "fim": fim,
        "meses": linhas,
        "tributos": {t: str(v.quantize(D("0.01"))) for t, v in sorted(tributos.items(), key=lambda x: -x[1]) if v > 0},
        "tomadores": {"total_tomadores": len(por_tomador), "lista": tomadores},
        "calor": calor,
        "resumo": {
            "receita": str(total_rec), "das": str(total_das), "notas": len(periodo),
            "carga": None if not total_rec else f"{total_das / total_rec * 100:.2f}",
            "ticket_medio": str((total_rec / len(periodo)).quantize(D("0.01"))) if periodo else "0",
            "maior_mes": maior and {"competencia": maior["competencia"], "receita": maior["receita"]},
            "variacao_trimestre": None if not ant3 else f"{(ult3 - ant3) / ant3 * 100:.1f}",
            "rbt12_atual": linhas[-1]["rbt12"],
        },
    }


def _das(anexo: str, rbt12: D, receita: D) -> tuple[D, D]:
    efetiva, _ = simples.aliquota_efetiva(anexo, rbt12)
    return efetiva, (receita * efetiva / 100).quantize(D("0.01"))


@router.get("/empresas/{eid}/fator-r")
def fator_r(eid: int, competencia: str, folha_extra: float = 0, receita_mes: float | None = None,
            meses_projecao: int = 6, db: Session = Depends(get_db)):
    """Fator R atual, comparação Anexo III x V e projeção dos próximos meses.

    folha_extra: aumento mensal da folha (pró-labore/salários) na simulação.
    receita_mes: receita mensal projetada (padrão: média dos últimos 3 meses)."""
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    comp = _comp(competencia)
    meses = meses_rbt12(db, e, comp)
    rbt12 = sum((m["receita"] for m in meses), D(0))
    folha12 = sum((m["folha"] or D(0) for m in meses), D(0))
    razao = folha12 / rbt12 if rbt12 else D(0)
    res, _, _ = dados_apuracao(db, e, comp)
    receita_pa = res.receita_mes

    media_rec = sum((m["receita"] for m in meses[-3:]), D(0)) / 3
    media_folha = sum((m["folha"] or D(0) for m in meses[-3:]), D(0)) / 3
    rec_proj = D(str(receita_mes)) if receita_mes is not None else media_rec
    extra = D(str(folha_extra))

    base = receita_pa if receita_pa else rec_proj
    ef3, das3 = _das("III", rbt12, base)
    ef5, das5 = _das("V", rbt12, base)
    anexo = simples.anexo_por_fator_r(folha12, rbt12)
    falta = max(D(0), FATOR_R_MINIMO * rbt12 - folha12)

    # Projeção: a janela de 12 meses anda e entram meses com a receita e a folha projetadas
    janela = [(m["receita"], m["folha"] or D(0)) for m in meses]
    projecao = []
    mes = comp
    for _ in range(max(1, min(12, meses_projecao))):
        janela = janela[1:] + [(rec_proj, media_folha + extra)]
        mes = _proximo(mes)
        r12 = sum((x[0] for x in janela), D(0))
        f12 = sum((x[1] for x in janela), D(0))
        rz = f12 / r12 if r12 else D(0)
        projecao.append({"competencia": mes.strftime("%Y-%m"), "fator_r": f"{rz * 100:.2f}",
                         "anexo": "III" if rz >= FATOR_R_MINIMO else "V", "rbt12": str(r12.quantize(D("0.01"))),
                         "folha12": str(f12.quantize(D("0.01")))})

    return {
        "empresa": {"id": e.id, "razao_social": e.razao_social, "fator_r": e.fator_r, "anexo_padrao": e.anexo_padrao},
        "competencia": competencia,
        "rbt12": str(rbt12), "folha12": str(folha12), "fator_r": f"{razao * 100:.2f}", "anexo": anexo,
        "folha_faltante": str(falta.quantize(D("0.01"))),
        "folha_mensal_faltante": str((falta / 12).quantize(D("0.01"))),
        "meses": [{"competencia": m["mes"].strftime("%Y-%m"), "receita": str(m["receita"]),
                   "folha": None if m["folha"] is None else str(m["folha"])} for m in meses],
        "comparacao": {
            "receita_base": str(base),
            "anexo_iii": {"aliquota": f"{ef3:.2f}", "das": str(das3)},
            "anexo_v": {"aliquota": f"{ef5:.2f}", "das": str(das5)},
            "economia_mensal": str(das5 - das3),
        },
        "premissas": {"receita_mensal": str(rec_proj.quantize(D("0.01"))),
                      "folha_mensal": str((media_folha + extra).quantize(D("0.01"))),
                      "folha_extra": str(extra)},
        "projecao": projecao,
    }


# ---- Painel de auditoria da apuração ----
def _item(id_, titulo, status, detalhe, acao=None):
    return {"id": id_, "titulo": titulo, "status": status, "detalhe": detalhe, "acao": acao}


def quebras_da_competencia(db: Session, e: Empresa, comp: date) -> list[tuple[int, int]]:
    notas = list(db.scalars(select(NotaFiscal).where(
        NotaFiscal.empresa_id == e.id, NotaFiscal.tipo == "emitida", NotaFiscal.cancelada.is_(False))))
    return _quebras(notas, comp, _proximo(comp))


def auditoria(db: Session, e: Empresa, comp: date, res, folha12: D, a: Apuracao | None) -> list[dict]:
    """Verificações da competência, cada uma com status ok | atencao | erro."""
    agora = datetime.now(timezone.utc)
    fim = _proximo(comp)
    itens = []

    # 1. Certificado
    cfg = db.scalar(select(ConfigIntegra))
    cert = e.certificado or (cfg.certificado if cfg else None)
    if not cert:
        itens.append(_item("certificado", "Certificado", "erro", "Nenhum certificado da empresa ou do escritório.", "/certificados"))
    else:
        dias = (utc(cert.validade) - agora).days
        st = "erro" if dias < 0 else "atencao" if dias <= 30 else "ok"
        txt = f"venceu há {-dias} dia(s)" if dias < 0 else f"válido até {utc(cert.validade):%d/%m/%Y} ({dias} dia(s))"
        itens.append(_item("certificado", "Certificado", st, f"{cert.titular}: {txt}.", None if st == "ok" else "/certificados"))

    # 2. Faturamento (limites)
    rbt12 = res.rbt12
    if rbt12 > LIMITE:
        itens.append(_item("faturamento", "Faturamento", "erro", f"RBT12 de {_brl(rbt12)} acima do limite de R$ 4,8 milhões."))
    elif rbt12 > SUBLIMITE:
        itens.append(_item("faturamento", "Faturamento", "erro", f"RBT12 de {_brl(rbt12)} acima do sublimite: ISS fora do DAS."))
    elif rbt12 > SUBLIMITE * D("0.8"):
        itens.append(_item("faturamento", "Faturamento", "atencao", f"RBT12 de {_brl(rbt12)} = {_pct(rbt12 / SUBLIMITE * 100)} do sublimite."))
    else:
        itens.append(_item("faturamento", "Faturamento", "ok", f"RBT12 de {_brl(rbt12)} dentro dos limites."))

    # 3. Anexo V (v0.15.0, no lugar da auditoria de CNAE): apuração com receita no Anexo V
    # fica em vermelho para o contador validar (Fator R abaixo de 28% ou atividade do Anexo V)
    anexo_v = [p for p in getattr(res, "parcelas", []) if p.anexo == "V"]
    if anexo_v:
        receita_v = sum((p.receita for p in anexo_v), D(0))
        itens.append(_item("anexo_v", "Anexo V", "erro",
                           f"Apuração no Anexo V ({_brl(receita_v)} de receita). Valide antes de transmitir: "
                           "confira o Fator R e a atividade.", "/fator-r"))
    else:
        itens.append(_item("anexo_v", "Anexo V", "ok", "Apuração fora do Anexo V: validado."))

    # 4. Inconsistências de notas
    do_mes = list(db.scalars(select(NotaFiscal).where(
        NotaFiscal.empresa_id == e.id, NotaFiscal.tipo == "emitida",
        NotaFiscal.competencia >= comp, NotaFiscal.competencia < fim)))
    canceladas = [n for n in do_mes if n.cancelada]
    sem_tomador = [n for n in do_mes if not n.cancelada and not n.tomador_doc]
    zeradas = [n for n in do_mes if not n.cancelada and not n.valor_servico]
    partes = []
    if canceladas:
        partes.append(f"{len(canceladas)} cancelada(s), fora do cálculo")
    if sem_tomador:
        partes.append(f"{len(sem_tomador)} sem CPF/CNPJ do tomador")
    if zeradas:
        partes.append(f"{len(zeradas)} com valor zero")
    itens.append(_item("notas", "Inconsistências de notas", "atencao" if (sem_tomador or zeradas) else "ok",
                       ("; ".join(partes) + ".") if partes else f"{len(do_mes)} nota(s) sem inconsistências.",
                       "/notas" if partes else None))

    # 5. Quebra de sequência
    faltam = quebras_da_competencia(db, e, comp)
    if faltam:
        faixas = ", ".join(str(x) if x == y else f"{x} a {y}" for x, y in faltam[:6])
        ciente = bool(a and a.ciencia_quebra)
        itens.append(_item("quebra", "Quebra de sequência", "atencao" if ciente else "erro",
                           f"Faltam as notas {faixas}." + (" Ciência registrada." if ciente else
                                                           " Dê ciência ou importe as notas antes de transmitir."),
                           "ciencia" if not ciente else None))
    else:
        itens.append(_item("quebra", "Quebra de sequência", "ok", "Numeração das notas em sequência."))

    # 6. Guia DAS vencida
    venc = vencimento_das(comp)
    dias = (venc - agora.date()).days
    from .apuracao import sem_das_a_pagar
    if a and sem_das_a_pagar(a):
        itens.append(_item("vencimento", "Guia DAS", "ok", "Sem DAS a pagar: declaração transmitida com valor 0,00."))
    elif a and a.das_gerado_em:
        itens.append(_item("vencimento", "Guia DAS", "ok", f"DAS gerado. Vencimento {venc:%d/%m/%Y}."))
    elif dias < 0:
        itens.append(_item("vencimento", "Guia DAS vencida", "erro", f"Venceu em {venc:%d/%m/%Y}: a guia terá multa e juros."))
    elif dias <= 5:
        itens.append(_item("vencimento", "Guia DAS", "atencao", f"Vence em {dias} dia(s) ({venc:%d/%m/%Y})."))
    else:
        itens.append(_item("vencimento", "Guia DAS", "ok", f"Vence em {venc:%d/%m/%Y} ({dias} dia(s))."))

    # 7. Distorção de alíquota
    ant = _anterior(comp)
    a1 = _aliquota(res.valor_das, res.receita_mes)
    try:
        res_ant, qtd_ant, _ = dados_apuracao(db, e, ant)
        a0 = _aliquota(res_ant.valor_das, res_ant.receita_mes) if qtd_ant else None
    except Exception:  # noqa: BLE001
        a0 = None
    if a1 is None or a0 is None:
        itens.append(_item("aliquota", "Distorção de alíquota", "ok", "Sem mês anterior para comparar."))
    elif abs(a1 - a0) >= D("0.5"):
        itens.append(_item("aliquota", "Distorção de alíquota", "atencao",
                           f"{_pct(a0)} no mês anterior → {_pct(a1)} agora ({'+' if a1 > a0 else ''}{_pct(a1 - a0)})."))
    else:
        itens.append(_item("aliquota", "Distorção de alíquota", "ok", f"{_pct(a0)} → {_pct(a1)}: variação normal."))

    # 8. Fator R
    if e.fator_r:
        razao = folha12 / rbt12 * 100 if rbt12 else D(0)
        meses = meses_rbt12(db, e, comp)
        sem_folha = sum(1 for m in meses if m["folha"] is None and m["receita"])
        if sem_folha:
            itens.append(_item("fator_r", "Fator R", "erro", f"Faltam {sem_folha} mês(es) de folha: o Fator R ({_pct(razao)}) pode estar errado.", "/esocial"))
        elif razao < 28:
            itens.append(_item("fator_r", "Fator R", "atencao", f"{_pct(razao)}: tributa no Anexo V.", "/fator-r"))
        elif razao < 31:
            itens.append(_item("fator_r", "Fator R", "atencao", f"{_pct(razao)}: Anexo III, mas perto do limite de 28%.", "/fator-r"))
        else:
            itens.append(_item("fator_r", "Fator R", "ok", f"{_pct(razao)}: Anexo III."))

    # 9. ISS retido
    retidas = [n for n in do_mes if not n.cancelada and n.iss_retido]
    if retidas:
        v = sum((n.valor_servico for n in retidas), D(0))
        itens.append(_item("iss_retido", "ISS retido", "ok",
                           f"{len(retidas)} nota(s) com ISS retido ({_brl(v)}): ISS fora do DAS nessa receita."))
    else:
        itens.append(_item("iss_retido", "ISS retido", "ok", "Nenhuma retenção de ISS no mês."))

    # 10. Serviço prestado ao exterior (tomador fora do Brasil)
    exterior = notas_exterior(db, [n for n in do_mes if not n.cancelada])
    if exterior:
        v = sum((n.valor_servico for n, _ in exterior), D(0))
        paises = sorted({p for _, p in exterior if p})
        onde = f" ({', '.join(paises)})" if paises else ""
        itens.append(_item("exterior", "Serviço prestado ao exterior", "atencao",
                           f"{len(exterior)} nota(s) para tomador do exterior{onde}, total {_brl(v)}. "
                           "É receita de exportação de serviços: no PGDAS-D declare como mercado externo "
                           "(sem PIS, COFINS e ISS). Confira antes de transmitir.", "/notas"))
    else:
        itens.append(_item("exterior", "Serviço prestado ao exterior", "ok", "Nenhum tomador do exterior no mês."))

    # 11. PGDAS x Sistema: valor do PGDAS-D (Receita Federal) x valor calculado aqui
    sistema = a.valor_das if a and a.fechada else res.valor_das
    pendente = bool(a and (a.situacao == "transmitida" or a.exige_retificadora))
    if not a or a.pgdas_valor is None:
        itens.append(_item("pgdas", "PGDAS x Sistema", "atencao" if pendente else "ok",
                           ("Ainda sem o valor do PGDAS-D desta competência. "
                            "Consulte a declaração na Receita para comparar."),
                           "consultar_pgdas"))
    else:
        dif = D(a.pgdas_valor) - D(sistema)
        fonte = {"consulta": "declaração na Receita", "transmissao": "transmissão",
                 "calculo": "cálculo no PGDAS-D"}.get(a.pgdas_origem or "", "PGDAS-D")
        quando = f" em {utc(a.pgdas_em) + FUSO_BR:%d/%m/%Y}" if a.pgdas_em else ""
        base_txt = f"PGDAS-D {_brl(a.pgdas_valor)} ({fonte}{quando}) x Sistema {_brl(sistema)}"
        if abs(dif) <= TOLERANCIA_PGDAS:
            itens.append(_item("pgdas", "PGDAS x Sistema", "ok", f"{base_txt}: valores iguais."
                               + (f" Diferença de arredondamento de {_brl(abs(dif))}." if dif else ""),
                               "consultar_pgdas"))
        else:
            itens.append(_item("pgdas", "PGDAS x Sistema", "erro",
                               f"{base_txt}: diferença de {_brl(abs(dif))} "
                               f"({'PGDAS-D maior' if dif > 0 else 'Sistema maior'}). "
                               "Confira receitas, anexos e ISS retido; se o sistema estiver certo, retifique.",
                               "consultar_pgdas"))
    return itens


def notas_exterior(db: Session, notas: list[NotaFiscal]) -> list[tuple[NotaFiscal, str]]:
    """Notas cujo tomador é do exterior: pelo XML (NIF ou endereço no exterior) ou pelo
    País do cadastro de Tomadores. Devolve (nota, país)."""
    from ..models import Tomador
    from ..services.nfse_parser import PAISES_BRASIL, tomador_exterior
    docs = {n.tomador_doc for n in notas if n.tomador_doc}
    paises = {t.documento: (t.pais or "") for t in db.scalars(select(Tomador).where(Tomador.documento.in_(docs)))} if docs else {}
    res = []
    for n in notas:
        pais = tomador_exterior(n.xml) if n.xml else None
        if pais is None:
            cad = paises.get(n.tomador_doc or "", "")
            if cad.strip().upper() not in PAISES_BRASIL:
                pais = cad.strip()
        if pais is not None:
            res.append((n, pais))
    return res
