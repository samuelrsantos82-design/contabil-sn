"""Cálculo do pró-labore dos sócios (contribuinte individual, categoria 723 do e-Social).

- INSS: 11% do pró-labore, limitado ao teto do salário de contribuição
  (Lei 8.212/91, art. 21 e 30; a empresa desconta e recolhe).
- IRRF: tabela progressiva mensal, com as deduções legais (INSS e dependentes)
  ou o desconto simplificado mensal, o que for melhor para o sócio, e a redução
  da Lei 15.270/2025 (a partir de 2026) para rendimentos até R$ 7.350,00.

v0.16.0: os valores vêm de Trabalhista > Tabelas de Cálculo (INSS e IRRF por vigência,
services/tabelas_calculo.py). PARAMETROS abaixo só vale quando não há tabela cadastrada.
"""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
CENTAVO = D("0.01")


@dataclass(frozen=True)
class Parametros:
    salario_minimo: Decimal
    teto_inss: Decimal
    # (limite superior da faixa ou None, alíquota, parcela a deduzir)
    faixas_irrf: tuple
    deducao_dependente: Decimal
    desconto_simplificado: Decimal
    # Redução da Lei 15.270/2025: rendimento até `isencao` zera o imposto (redução de até R$ 312,89);
    # até `limite_reducao` reduz `reducao_a - reducao_b * rendimento`.
    isencao: Decimal | None = None
    limite_reducao: Decimal | None = None
    reducao_a: Decimal | None = None
    reducao_b: Decimal | None = None
    aliquota_inss: Decimal = D("0.11")  # contribuinte individual (sócio), até o teto


PARAMETROS: dict[int, Parametros] = {
    2025: Parametros(
        salario_minimo=D("1518.00"), teto_inss=D("8157.41"),
        faixas_irrf=((D("2428.80"), D(0), D(0)), (D("2826.65"), D("0.075"), D("182.16")),
                     (D("3751.05"), D("0.15"), D("394.16")), (D("4664.68"), D("0.225"), D("675.49")),
                     (None, D("0.275"), D("908.73"))),
        deducao_dependente=D("189.59"), desconto_simplificado=D("607.20")),
    2026: Parametros(
        salario_minimo=D("1621.00"), teto_inss=D("8475.55"),
        faixas_irrf=((D("2428.80"), D(0), D(0)), (D("2826.65"), D("0.075"), D("182.16")),
                     (D("3751.05"), D("0.15"), D("394.16")), (D("4664.68"), D("0.225"), D("675.49")),
                     (None, D("0.275"), D("908.73"))),
        deducao_dependente=D("189.59"), desconto_simplificado=D("607.20"),
        isencao=D("5000.00"), limite_reducao=D("7350.00"),
        reducao_a=D("978.62"), reducao_b=D("0.133145")),
}


def parametros(comp: date) -> Parametros:
    """Parâmetros do ano da competência (ou do último ano cadastrado)."""
    anos = sorted(PARAMETROS)
    ano = max((a for a in anos if a <= comp.year), default=anos[0])
    return PARAMETROS[ano]


def _r(v: Decimal) -> Decimal:
    return v.quantize(CENTAVO, rounding=ROUND_HALF_UP)


@dataclass
class Calculo:
    valor: Decimal
    base_inss: Decimal
    inss: Decimal
    base_irrf: Decimal
    deducao: str  # legal | simplificado
    irrf_tabela: Decimal
    reducao: Decimal
    irrf: Decimal
    liquido: Decimal
    avisos: list[str]


def calcular(valor: Decimal, comp: date, dependentes: int = 0, p: Parametros | None = None) -> Calculo:
    p = p or parametros(comp)
    valor = _r(D(valor))
    avisos = []
    if valor < p.salario_minimo:
        avisos.append(f"Pró-labore abaixo do salário mínimo (R$ {p.salario_minimo}): o INSS mínimo é sobre o salário mínimo.")
    base_inss = min(valor, p.teto_inss)
    inss = _r(base_inss * p.aliquota_inss)
    legal = inss + p.deducao_dependente * max(dependentes, 0)
    if p.desconto_simplificado > legal:
        base_irrf, deducao = valor - p.desconto_simplificado, "simplificado"
    else:
        base_irrf, deducao = valor - legal, "legal"
    base_irrf = max(_r(base_irrf), D(0))
    imposto = D(0)
    for limite, aliq, parcela in p.faixas_irrf:
        if limite is None or base_irrf <= limite:
            imposto = max(_r(base_irrf * aliq - parcela), D(0))
            break
    reducao = D(0)
    if p.isencao is not None and imposto > 0:
        if valor <= p.isencao:
            reducao = imposto  # até R$ 5.000,00 o imposto fica zerado
        elif valor <= p.limite_reducao:
            reducao = min(imposto, max(_r(p.reducao_a - p.reducao_b * valor), D(0)))
    irrf = imposto - reducao
    return Calculo(valor=valor, base_inss=base_inss, inss=inss, base_irrf=base_irrf, deducao=deducao,
                   irrf_tabela=imposto, reducao=reducao, irrf=irrf, liquido=valor - inss - irrf, avisos=avisos)
