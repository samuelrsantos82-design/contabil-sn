"""v0.22.0: contabilização automática e balancete.

Cada movimento do cliente vira lançamento (partida dobrada) por uma regra da Configuração
Contábil (evento -> conta de débito e conta de crédito), em regime de competência:

- Notas emitidas: Clientes x Receita; ISS retido pelo tomador; recebimento (baixa automática na
  data da nota).
- Notas tomadas: Despesa (por fornecedor, serviço ou padrão) x Fornecedores; ISS retido pela
  empresa; pagamento (baixa automática na data da nota).
- Apuração do PGDAS-D transmitida: Tributos sobre Vendas x DAS a Recolher (o DAS inteiro, com a
  CPP dentro, decisão do Samuel em 19/12/2026).
- Cálculo Folha: pró-labore, INSS 11% e IRRF do sócio, pagamento do líquido e, no Anexo IV, a
  CPP de 20% paga fora do DAS.
- Pagamentos e-CAC (PAGAMENTOS71): o principal baixa o passivo (DAS a Recolher ou a conta do
  código de receita do DARF) e multa e juros vão para despesa, na data de arrecadação.
- Lançamento Despesa: lançado na hora pela tela (não é refeito pelo Contabilizar).

Contabilizar competência apaga e refaz só os lançamentos automáticos da empresa naquela
competência; competência fechada não muda.
"""
import calendar
import io
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from ..models import (Apuracao, ContaContabil, Despesa, Empresa, FechamentoContabil, LancamentoContabil,
                      NotaFiscal, PagamentoEcac, PlanoContas, ProLabore, RegraContabil, RegraDespesa,
                      RegraReceitaFederal)
from . import configuracoes
from .plano_contas import PADRAO_CODIGO, _chave, nivel, pai_de, proximo_codigo

D = Decimal
ZERO = D("0")
CENT = D("0.01")

# Contas que a contabilização usa e que o Plano de Contas Padrão da v0.21.0 não tinha.
# (classificação, código reduzido sugerido, descrição, natureza)
CONTAS_NOVAS = [
    ("2.1.1.04", 50, "Pró-labore a Pagar", "C"),
    ("2.1.3.03", 51, "IRRF a Recolher", "C"),
    ("2.1.3.04", 52, "ISS Retido a Recolher", "C"),
    ("3.2.3.02", 53, "Multas e Juros sobre Tributos", "D"),
]

BANCO, CLIENTES, FORNEC, A_PAGAR = "1.1.1.02", "1.1.2.01", "2.1.2.01", "2.1.2.02"
INSS_REC, PRO_PAGAR, DAS_REC, IRRF_REC, ISS_REC = "2.1.1.02", "2.1.1.04", "2.1.3.01", "2.1.3.03", "2.1.3.04"
RECEITA, TRIB_VENDAS, PESSOAL, SERV_CONTRAT, ACRESC = "3.1.1.02", "3.1.2.02", "3.2.2.01", "3.2.2.05", "3.2.3.02"


@dataclass(frozen=True)
class Evento:
    chave: str
    rotulo: str
    grupo: str
    debito: str | None  # classificação padrão; None = vem de outra tabela
    credito: str | None
    historico: str
    nota: str = ""


EVENTOS = [
    Evento("nota_emitida", "Nota emitida (faturamento)", "Notas emitidas", CLIENTES, RECEITA, "NF {numero} - {nome}"),
    Evento("iss_retido_emitida", "ISS retido pelo tomador", "Notas emitidas", TRIB_VENDAS, CLIENTES, "ISS retido NF {numero} - {nome}"),
    Evento("recebimento", "Recebimento do cliente (baixa automática)", "Notas emitidas", BANCO, CLIENTES, "Recebimento NF {numero} - {nome}"),
    Evento("nota_tomada", "Nota tomada (despesa)", "Notas tomadas", SERV_CONTRAT, FORNEC, "NF {numero} - {nome}",
           "A conta de débito é a da aba Despesas por fornecedor; sem regra, usa esta."),
    Evento("iss_retido_tomada", "ISS retido pela empresa", "Notas tomadas", FORNEC, ISS_REC, "ISS retido NF {numero} - {nome}"),
    Evento("pagamento_fornecedor", "Pagamento ao fornecedor (baixa automática)", "Notas tomadas", FORNEC, BANCO, "Pagamento NF {numero} - {nome}"),
    Evento("das", "DAS apurado (PGDAS-D transmitido)", "Impostos", TRIB_VENDAS, DAS_REC, "Simples Nacional {competencia}"),
    Evento("prolabore", "Pró-labore (bruto)", "Pró-labore", PESSOAL, PRO_PAGAR, "Pró-labore {nome} {competencia}"),
    Evento("inss_socio", "INSS 11% do sócio", "Pró-labore", PRO_PAGAR, INSS_REC, "INSS pró-labore {nome} {competencia}"),
    Evento("irrf_socio", "IRRF do sócio", "Pró-labore", PRO_PAGAR, IRRF_REC, "IRRF pró-labore {nome} {competencia}"),
    Evento("pagamento_prolabore", "Pagamento do líquido", "Pró-labore", PRO_PAGAR, BANCO, "Pagamento pró-labore {nome} {competencia}"),
    Evento("cpp_anexo_iv", "CPP 20% (só Anexo IV)", "Pró-labore", PESSOAL, INSS_REC, "CPP pró-labore {nome} {competencia}"),
    Evento("pagamento_das", "Pagamento do DAS (principal)", "Pagamentos e-CAC", DAS_REC, BANCO, "Pagamento DAS {competencia} doc {numero}"),
    Evento("pagamento_darf", "Pagamento de DARF (principal)", "Pagamentos e-CAC", None, BANCO, "Pagamento DARF {codigo} {competencia} doc {numero}",
           "A conta de débito é a da aba Códigos de receita."),
    Evento("acrescimos", "Multa e juros do pagamento", "Pagamentos e-CAC", ACRESC, BANCO, "Multa e juros {tipo} {competencia} doc {numero}"),
    Evento("despesa_paga", "Despesa paga", "Lançamento Despesa", None, BANCO, "{historico}",
           "A conta de débito é a escolhida na despesa."),
    Evento("despesa_a_pagar", "Despesa a pagar", "Lançamento Despesa", None, A_PAGAR, "{historico}",
           "A conta de débito é a escolhida na despesa."),
    Evento("baixa_despesa", "Pagamento de despesa a pagar", "Lançamento Despesa", A_PAGAR, BANCO, "Pagamento: {historico}"),
]
EVENTO = {e.chave: e for e in EVENTOS}

# Códigos de receita do DARF da DCTFWeb e a conta que o pagamento baixa. CONFIRA com as guias
# reais dos clientes (pendência anotada pelo Samuel em 19/12/2026).
RECEITAS_PADRAO = [
    ("1082", "Contribuição previdenciária descontada do segurado", INSS_REC),
    ("1099", "Contribuição previdenciária do contribuinte individual", INSS_REC),
    ("1138", "Contribuição previdenciária patronal (CPP)", INSS_REC),
    ("0561", "IRRF sobre rendimentos do trabalho", IRRF_REC),
    ("0588", "IRRF sobre trabalho sem vínculo empregatício", IRRF_REC),
]

# Modelos da tela Lançamento Despesa: rótulo e classificação da conta de débito no plano padrão.
MODELOS_DESPESA = [
    ("Aluguel", "3.2.2.02"), ("Energia elétrica", "3.2.2.02"), ("Água", "3.2.2.02"),
    ("Telefone e internet", "3.2.2.02"), ("Honorários contábeis", "3.2.2.02"), ("Material de escritório", "3.2.2.02"),
    ("Tarifa bancária", "3.2.3.01"), ("Juros bancários", "3.2.3.01"), ("Propaganda e publicidade", "3.2.2.03"),
    ("Serviços de terceiros", "3.2.2.05"), ("Outras despesas", "3.2.2.02"),
]

CHAVE_BAIXA = "contabil_baixa_automatica"


# ---------------------------------------------------------------- datas

def mes(d: date) -> date:
    return d.replace(day=1)


def fim_mes(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def prox_mes(d: date) -> date:
    return date(d.year + d.month // 12, d.month % 12 + 1, 1)


def fmt_comp(d: date | None) -> str:
    return f"{d.month:02d}/{d.year}" if d else ""


def baixa_automatica(db: Session) -> bool:
    return (configuracoes.ler(db, CHAVE_BAIXA) or "1") == "1"


# ---------------------------------------------------------------- configuração

def contas_do_plano(db: Session, plano_id: int) -> dict[str, ContaContabil]:
    return {c.classificacao: c for c in db.scalars(select(ContaContabil).where(ContaContabil.plano_id == plano_id))}


def _analitica(c: ContaContabil | None) -> ContaContabil | None:
    return c if c and c.tipo == "A" and c.ativa else None


def garantir_contas_novas(db: Session, plano: PlanoContas) -> list[str]:
    """No Plano de Contas Padrão, cria as contas que a contabilização usa (se faltarem)."""
    if plano.codigo != PADRAO_CODIGO:
        return []
    contas = contas_do_plano(db, plano.id)
    criadas = []
    for classif, cod, nome, nat in CONTAS_NOVAS:
        pai = contas.get(pai_de(classif))
        if classif in contas or not pai or pai.tipo != "S":
            continue
        usado = db.scalar(select(ContaContabil.id).where(ContaContabil.plano_id == plano.id, ContaContabil.codigo == cod))
        c = ContaContabil(plano_id=plano.id, classificacao=classif, nome=nome, tipo="A", natureza=nat,
                          codigo=proximo_codigo(db, plano.id) if usado else cod)
        db.add(c)
        db.flush()
        contas[classif] = c
        criadas.append(f"{c.codigo} {nome}")
    return criadas


def garantir_config(db: Session, plano: PlanoContas):
    """Cria as regras do plano que faltam, ligando cada evento às contas do padrão (pela classificação)."""
    garantir_contas_novas(db, plano)
    contas = contas_do_plano(db, plano.id)
    existentes = set(db.scalars(select(RegraContabil.evento).where(RegraContabil.plano_id == plano.id,
                                                                   RegraContabil.empresa_id.is_(None))))
    for ev in EVENTOS:
        if ev.chave in existentes:
            continue
        d = _analitica(contas.get(ev.debito)) if ev.debito else None
        c = _analitica(contas.get(ev.credito)) if ev.credito else None
        db.add(RegraContabil(plano_id=plano.id, evento=ev.chave, conta_debito_id=d and d.id,
                             conta_credito_id=c and c.id, historico=ev.historico))
    if not db.scalar(select(func.count(RegraReceitaFederal.id)).where(RegraReceitaFederal.plano_id == plano.id)):
        for cod, desc, classif in RECEITAS_PADRAO:
            c = _analitica(contas.get(classif))
            if c:
                db.add(RegraReceitaFederal(plano_id=plano.id, codigo=cod, descricao=desc, conta_id=c.id))
    db.flush()


@dataclass
class Regras:
    """Regras resolvidas para uma empresa (exceção da empresa > regra do plano)."""
    plano: PlanoContas
    eventos: dict[str, RegraContabil]
    despesa_doc: dict[str, int]
    despesa_serv: dict[str, int]
    receitas: dict[str, int]
    contas: dict[int, ContaContabil] = field(default_factory=dict)

    def conta_ok(self, cid: int | None) -> int | None:
        c = self.contas.get(cid) if cid else None
        return cid if c and c.tipo == "A" and c.ativa else None


def regras_da_empresa(db: Session, e: Empresa) -> Regras:
    plano = e.plano_contas
    if not plano:
        raise ValueError("Empresa sem plano de contas: escolha o plano no cadastro da empresa (aba Empresa)")
    garantir_config(db, plano)
    eventos: dict[str, RegraContabil] = {}
    for r in db.scalars(select(RegraContabil).where(RegraContabil.plano_id == plano.id,
                                                    or_(RegraContabil.empresa_id.is_(None), RegraContabil.empresa_id == e.id))
                        .order_by(RegraContabil.empresa_id.is_(None).desc())):
        eventos[r.evento] = r  # a da empresa vem depois e sobrescreve
    doc, serv = {}, {}
    for r in db.scalars(select(RegraDespesa).where(RegraDespesa.plano_id == plano.id,
                                                   or_(RegraDespesa.empresa_id.is_(None), RegraDespesa.empresa_id == e.id))
                        .order_by(RegraDespesa.empresa_id.is_(None).desc())):
        if r.documento:
            doc[r.documento] = r.conta_id
        if r.codigo_servico:
            serv[r.codigo_servico] = r.conta_id
    rec = {r.codigo: r.conta_id for r in db.scalars(select(RegraReceitaFederal).where(RegraReceitaFederal.plano_id == plano.id))}
    contas = {c.id: c for c in db.scalars(select(ContaContabil).where(ContaContabil.plano_id == plano.id))}
    return Regras(plano, eventos, doc, serv, rec, contas)


# ---------------------------------------------------------------- contabilizar

class Hist(dict):
    def __missing__(self, k):
        return ""


@dataclass
class Gerador:
    regras: Regras
    empresa_id: int
    comp: date
    lancs: list[LancamentoContabil] = field(default_factory=list)
    pendencias: list[str] = field(default_factory=list)
    _avisados: set = field(default_factory=set)

    def lancar(self, evento: str, data: date, valor: Decimal | None, origem: str, origem_id: int | None,
               debito: int | None = None, credito: int | None = None, **h) -> bool:
        valor = D(valor or 0).quantize(CENT)
        if valor <= 0:
            return False
        r = self.regras.eventos.get(evento)
        ev = EVENTO[evento]
        d = self.regras.conta_ok(debito if debito is not None else (r and r.conta_debito_id))
        c = self.regras.conta_ok(credito if credito is not None else (r and r.conta_credito_id))
        if not d or not c:
            if evento not in self._avisados:
                self._avisados.add(evento)
                falta = " e ".join(x for x, ok in (("débito", d), ("crédito", c)) if not ok)
                self.pendencias.append(f"Regra \"{ev.rotulo}\" sem conta de {falta} analítica (Configuração Contábil)")
            return False
        modelo = (r.historico if r and r.historico else ev.historico)
        self.lancs.append(LancamentoContabil(
            empresa_id=self.empresa_id, data=data, conta_debito_id=d, conta_credito_id=c, valor=valor,
            historico=modelo.format_map(Hist(h))[:500], competencia=self.comp, origem=origem, origem_id=origem_id,
            automatico=True))
        return True


def competencia_fechada(db: Session, eid: int, comp: date) -> bool:
    return bool(db.scalar(select(FechamentoContabil.id).where(FechamentoContabil.empresa_id == eid,
                                                              FechamentoContabil.competencia == mes(comp))))


def _data_nota(n: NotaFiscal, comp: date) -> date:
    for d in (n.data_emissao and n.data_emissao.date(), n.competencia):
        if d and mes(d) == comp:
            return d
    return comp


def _iss_ret(n: NotaFiscal) -> Decimal:
    return D(n.valor_iss or 0) if n.iss_retido else ZERO


def contabilizar(db: Session, e: Empresa, comp: date) -> dict:
    comp = mes(comp)
    if competencia_fechada(db, e.id, comp):
        raise ValueError(f"Competência {fmt_comp(comp)} fechada na contabilidade: abra o período para contabilizar de novo")
    regras = regras_da_empresa(db, e)
    g = Gerador(regras, e.id, comp)
    baixa = baixa_automatica(db)
    ultimo = fim_mes(comp)
    cf = fmt_comp(comp)

    # Notas da competência
    notas = list(db.scalars(select(NotaFiscal).where(
        NotaFiscal.empresa_id == e.id, NotaFiscal.cancelada.is_(False),
        NotaFiscal.competencia >= comp, NotaFiscal.competencia < prox_mes(comp)).order_by(NotaFiscal.competencia, NotaFiscal.numero)))
    emitidas = [n for n in notas if n.tipo == "emitida"]
    for n in emitidas:
        d, iss, h = _data_nota(n, comp), _iss_ret(n), {"numero": n.numero or "", "nome": n.tomador_nome or "", "competencia": cf}
        g.lancar("nota_emitida", d, n.valor_servico, "nota_emitida", n.id, **h)
        g.lancar("iss_retido_emitida", d, iss, "nota_emitida", n.id, **h)
        if baixa:
            g.lancar("recebimento", d, D(n.valor_servico or 0) - iss, "nota_emitida", n.id, **h)
    for n in (n for n in notas if n.tipo == "recebida"):
        d, iss, h = _data_nota(n, comp), _iss_ret(n), {"numero": n.numero or "", "nome": n.prestador_nome or "", "competencia": cf}
        conta = regras.despesa_doc.get(n.prestador_doc or "") or regras.despesa_serv.get(n.codigo_servico or "")
        g.lancar("nota_tomada", d, n.valor_servico, "nota_tomada", n.id, debito=conta, **h)
        g.lancar("iss_retido_tomada", d, iss, "nota_tomada", n.id, **h)
        if baixa:
            g.lancar("pagamento_fornecedor", d, D(n.valor_servico or 0) - iss, "nota_tomada", n.id, **h)

    # DAS da competência
    a = db.scalar(select(Apuracao).where(Apuracao.empresa_id == e.id, Apuracao.competencia == comp))
    if a and a.situacao == "transmitida":
        valor = a.pgdas_valor if a.pgdas_valor is not None else a.valor_das
        g.lancar("das", ultimo, valor, "das", a.id, competencia=cf)
    elif a:
        g.pendencias.append(f"Apuração de {cf} ainda não transmitida: o DAS não foi lançado")
    elif emitidas:
        g.pendencias.append(f"Sem apuração do Simples em {cf}: o DAS não foi lançado")

    # Pró-labore da competência
    for p in db.scalars(select(ProLabore).where(ProLabore.empresa_id == e.id, ProLabore.competencia == comp)):
        h = {"nome": p.nome, "competencia": cf}
        g.lancar("prolabore", ultimo, p.valor, "prolabore", p.id, **h)
        g.lancar("inss_socio", ultimo, p.inss, "prolabore", p.id, **h)
        g.lancar("irrf_socio", ultimo, p.irrf, "prolabore", p.id, **h)
        g.lancar("pagamento_prolabore", p.data_pagamento or ultimo, p.liquido, "prolabore", p.id, **h)
        if e.anexo_padrao == "IV":
            g.lancar("cpp_anexo_iv", ultimo, D(p.valor or 0) * D("0.20"), "prolabore", p.id, **h)

    # Guias pagas no mês (data de arrecadação)
    for pg in db.scalars(select(PagamentoEcac).where(
            PagamentoEcac.empresa_id == e.id, PagamentoEcac.data_arrecadacao >= comp,
            PagamentoEcac.data_arrecadacao < prox_mes(comp)).order_by(PagamentoEcac.data_arrecadacao)):
        contabilizar_pagamento(g, pg)

    db.execute(delete(LancamentoContabil).where(LancamentoContabil.empresa_id == e.id,
                                                LancamentoContabil.competencia == comp,
                                                LancamentoContabil.automatico.is_(True)))
    db.add_all(g.lancs)
    db.flush()
    por = defaultdict(int)
    for l in g.lancs:
        por[l.origem] += 1
    return {"competencia": comp.isoformat(), "lancamentos": len(g.lancs), "por_origem": dict(por),
            "total": str(sum((l.valor for l in g.lancs), ZERO)), "pendencias": g.pendencias}


def eh_das(pg: PagamentoEcac) -> bool:
    return "DAS" in (pg.tipo or "").upper()


def contabilizar_pagamento(g: Gerador, pg: PagamentoEcac):
    cf = fmt_comp(pg.periodo_apuracao)
    h = {"numero": pg.numero_documento, "competencia": cf, "tipo": pg.tipo or "", "codigo": pg.codigo_receita or ""}
    d = pg.data_arrecadacao
    if eh_das(pg):
        g.lancar("pagamento_das", d, pg.valor_principal, "pagamento_ecac", pg.id, **h)
    else:
        partes = pg.partes or []
        itens = [(p.codigo_receita, p.valor_principal, fmt_comp(p.periodo_apuracao) or cf) for p in partes] or \
                [(pg.codigo_receita, pg.valor_principal, cf)]
        for cod, principal, pcf in itens:
            base = (cod or "")[:4]
            conta = g.regras.receitas.get(base)
            if not conta:
                if D(principal or 0) > 0:
                    g.pendencias.append(f"Código de receita {base or '?'} do documento {pg.numero_documento} sem conta "
                                        "(Configuração Contábil > Códigos de receita): pagamento não lançado")
                continue
            g.lancar("pagamento_darf", d, principal, "pagamento_ecac", pg.id, debito=conta,
                     **{**h, "codigo": base, "competencia": pcf})
    g.lancar("acrescimos", d, D(pg.valor_multa or 0) + D(pg.valor_juros or 0), "pagamento_ecac", pg.id, **h)


def pagamento_contabilizado(db: Session, pg: PagamentoEcac) -> bool:
    return bool(db.scalar(select(LancamentoContabil.id).where(LancamentoContabil.origem == "pagamento_ecac",
                                                              LancamentoContabil.origem_id == pg.id).limit(1)))


# ---------------------------------------------------------------- despesas

def lancar_despesa(db: Session, e: Empresa, d: Despesa):
    """Refaz os lançamentos de uma despesa (Contábil > Lançamento Despesa)."""
    regras = regras_da_empresa(db, e)
    db.execute(delete(LancamentoContabil).where(LancamentoContabil.origem == "despesa", LancamentoContabil.origem_id == d.id))
    g = Gerador(regras, e.id, mes(d.data))
    h = {"historico": d.historico}
    if d.tipo == "livre":
        g.lancar("despesa_paga", d.data, d.valor, "despesa", d.id, debito=d.conta_id, credito=d.conta_credito_id, **h)
        if not regras.conta_ok(d.conta_credito_id):
            raise ValueError("Escolha uma conta de crédito analítica")
    elif d.data_pagamento and d.data_pagamento == d.data:
        g.lancar("despesa_paga", d.data, d.valor, "despesa", d.id, debito=d.conta_id, **h)
    else:
        g.lancar("despesa_a_pagar", d.data, d.valor, "despesa", d.id, debito=d.conta_id, **h)
        if d.data_pagamento:
            g2 = Gerador(regras, e.id, mes(d.data_pagamento))
            g2.lancar("baixa_despesa", d.data_pagamento, d.valor, "despesa", d.id, **h)
            g.lancs += g2.lancs
            g.pendencias += g2.pendencias
    if g.pendencias:
        raise ValueError("; ".join(g.pendencias))
    for l in g.lancs:
        l.automatico = False
    db.add_all(g.lancs)
    db.flush()


# ---------------------------------------------------------------- balancete

def _somas(db: Session, eid: int, plano_id: int, filtro) -> tuple[dict[int, Decimal], dict[int, Decimal]]:
    deb, cred = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    base = [LancamentoContabil.empresa_id == eid, filtro]
    for col, alvo in ((LancamentoContabil.conta_debito_id, deb), (LancamentoContabil.conta_credito_id, cred)):
        for cid, v in db.execute(select(col, func.sum(LancamentoContabil.valor)).where(*base).group_by(col)):
            alvo[cid] += D(v or 0)
    return deb, cred


def balancete(db: Session, e: Empresa, ini: date, fim: date, nivel_max: int | None = None, zeradas: bool = False) -> dict:
    plano = e.plano_contas
    if not plano:
        raise ValueError("Empresa sem plano de contas: escolha o plano no cadastro da empresa (aba Empresa)")
    contas = sorted(db.scalars(select(ContaContabil).where(ContaContabil.plano_id == plano.id)),
                    key=lambda c: _chave(c.classificacao))
    da, ca = _somas(db, e.id, plano.id, LancamentoContabil.data < ini)
    dp, cp = _somas(db, e.id, plano.id, and_(LancamentoContabil.data >= ini, LancamentoContabil.data <= fim))
    por_class = {c.classificacao: c for c in contas}
    acum: dict[str, list[Decimal]] = {c.classificacao: [ZERO, ZERO, ZERO] for c in contas}
    tot = [ZERO, ZERO, ZERO]
    alertas, resultado = [], ZERO
    for c in contas:
        v = [da[c.id] - ca[c.id], dp[c.id], cp[c.id]]
        if not any(v):
            continue
        tot = [a + b for a, b in zip(tot, v)]
        k = c.classificacao
        while k:
            if k in acum:
                acum[k] = [a + b for a, b in zip(acum[k], v)]
            k = pai_de(k)
        if c.classificacao.startswith("3"):
            resultado += v[2] - v[1]
        saldo = v[0] + v[1] - v[2]
        if c.tipo == "A" and ((c.natureza == "D" and saldo < 0) or (c.natureza == "C" and saldo > 0)):
            alertas.append(f"{c.codigo or ''} {c.nome}: saldo {'credor' if saldo < 0 else 'devedor'} numa conta "
                           f"{'devedora' if c.natureza == 'D' else 'credora'}".strip())
    linhas = []
    for c in contas:
        a, d, k = acum[c.classificacao]
        if nivel_max and nivel(c.classificacao) > nivel_max:
            continue
        if not zeradas and not (a or d or k):
            continue
        linhas.append({"conta_id": c.id, "classificacao": c.classificacao, "codigo": c.codigo, "nome": c.nome,
                       "tipo": c.tipo, "natureza": c.natureza, "nivel": nivel(c.classificacao),
                       "saldo_anterior": str(a), "debito": str(d), "credito": str(k), "saldo_atual": str(a + d - k)})
    dif = tot[1] - tot[2]
    if dif:
        alertas.insert(0, f"Débitos e créditos do período diferem em {dif}")
    ultimo = db.scalar(select(func.max(LancamentoContabil.criado_em)).where(LancamentoContabil.empresa_id == e.id,
                                                                             LancamentoContabil.automatico.is_(True),
                                                                             LancamentoContabil.data >= ini,
                                                                             LancamentoContabil.data <= fim))
    fechadas = [f.competencia.isoformat() for f in db.scalars(select(FechamentoContabil).where(
        FechamentoContabil.empresa_id == e.id, FechamentoContabil.competencia >= mes(ini),
        FechamentoContabil.competencia <= fim))]
    return {"empresa": {"id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj},
            "plano": {"id": plano.id, "codigo": plano.codigo, "nome": plano.nome},
            "inicio": ini.isoformat(), "fim": fim.isoformat(), "linhas": linhas,
            "totais": {"saldo_anterior": str(tot[0]), "debito": str(tot[1]), "credito": str(tot[2]),
                       "saldo_atual": str(tot[0] + tot[1] - tot[2])},
            "resultado": str(resultado), "alertas": alertas, "fechadas": fechadas,
            "contabilizado_em": ultimo.isoformat() if ultimo else None}


ORIGENS = {"nota_emitida": "Nota emitida", "nota_tomada": "Nota tomada", "das": "Apuração", "prolabore": "Cálculo Folha",
           "pagamento_ecac": "Pagamentos e-CAC", "despesa": "Lançamento Despesa"}


def razao(db: Session, e: Empresa, conta: ContaContabil, ini: date, fim: date) -> dict:
    """Lançamentos de uma conta (ou de todas as analíticas abaixo de uma sintética) no período."""
    ids = [c.id for c in db.scalars(select(ContaContabil).where(ContaContabil.plano_id == conta.plano_id))
           if c.classificacao == conta.classificacao or c.classificacao.startswith(conta.classificacao + ".")]
    nomes = {c.id: c for c in db.scalars(select(ContaContabil).where(ContaContabil.plano_id == conta.plano_id))}
    def soma(col, filtro):
        return D(db.scalar(select(func.sum(LancamentoContabil.valor)).where(
            LancamentoContabil.empresa_id == e.id, col.in_(ids), filtro)) or 0)
    ant = soma(LancamentoContabil.conta_debito_id, LancamentoContabil.data < ini) - \
        soma(LancamentoContabil.conta_credito_id, LancamentoContabil.data < ini)
    q = select(LancamentoContabil).where(
        LancamentoContabil.empresa_id == e.id, LancamentoContabil.data >= ini, LancamentoContabil.data <= fim,
        or_(LancamentoContabil.conta_debito_id.in_(ids), LancamentoContabil.conta_credito_id.in_(ids))
    ).order_by(LancamentoContabil.data, LancamentoContabil.id)
    saldo, linhas = ant, []
    for l in db.scalars(q):
        deb = l.valor if l.conta_debito_id in ids else ZERO
        cred = l.valor if l.conta_credito_id in ids else ZERO
        saldo += deb - cred
        contra = nomes.get(l.conta_credito_id if deb else l.conta_debito_id)
        linhas.append({"id": l.id, "data": l.data.isoformat(), "historico": l.historico, "debito": str(deb), "credito": str(cred),
                       "saldo": str(saldo), "contrapartida": contra and f"{contra.codigo or ''} {contra.nome}".strip(),
                       "origem": l.origem, "origem_rotulo": ORIGENS.get(l.origem or "", "Manual"), "origem_id": l.origem_id,
                       "automatico": l.automatico})
    return {"conta": {"id": conta.id, "classificacao": conta.classificacao, "codigo": conta.codigo, "nome": conta.nome},
            "saldo_anterior": str(ant), "saldo_final": str(saldo), "linhas": linhas}


def _sd(v: Decimal) -> str:
    return "0,00" if not v else f"{abs(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".") + (" D" if v > 0 else " C")


def exportar_balancete(b: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Balancete"
    ws.append([f"Balancete de Verificação - {b['empresa']['razao_social']}"])
    ini, fim = (date.fromisoformat(b[k]).strftime("%d/%m/%Y") for k in ("inicio", "fim"))
    ws.append([f"Período {ini} a {fim} · Plano {b['plano']['codigo']} - {b['plano']['nome']}"])
    ws["A1"].font = Font(bold=True, size=12)
    cab = ["Classificação", "Código", "Conta", "Saldo anterior", "Débito", "Crédito", "Saldo atual"]
    ws.append(cab)
    for i, larg in enumerate([16, 9, 52, 18, 16, 16, 18], 1):
        cel = ws.cell(row=3, column=i)
        cel.fill, cel.font = PatternFill("solid", fgColor="7330D9"), Font(bold=True, color="FFFFFF")
        ws.column_dimensions[get_column_letter(i)].width = larg
    for l in b["linhas"]:
        ws.append([l["classificacao"], l["codigo"], ("   " * (l["nivel"] - 1)) + l["nome"], _sd(D(l["saldo_anterior"])),
                   float(D(l["debito"])), float(D(l["credito"])), _sd(D(l["saldo_atual"]))])
        for cel in ws[ws.max_row]:
            if l["tipo"] == "S":
                cel.font = Font(bold=True)
        for col in (4, 5, 6, 7):
            ws.cell(row=ws.max_row, column=col).alignment = Alignment(horizontal="right")
            if col in (5, 6):
                ws.cell(row=ws.max_row, column=col).number_format = "#,##0.00"
    t = b["totais"]
    ws.append(["", "", "Total", _sd(D(t["saldo_anterior"])), float(D(t["debito"])), float(D(t["credito"])), _sd(D(t["saldo_atual"]))])
    for cel in ws[ws.max_row]:
        cel.font = Font(bold=True)
    ws.append([])
    ws.append(["", "", "Resultado do período", "", "", "", float(D(b["resultado"]))])
    ws.freeze_panes = "A4"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
