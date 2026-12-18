"""Cálculo do Simples Nacional (LC 123/2006, com redação da LC 155/2016).

Este cálculo é uma PRÉVIA para conferência. O valor oficial vem do PGDAS-D
(Integra Contador). Tabelas vigentes em 2026.
"""
from dataclasses import asdict, dataclass, field
from decimal import ROUND_HALF_UP, Decimal

D = Decimal
LIMITES = [D(180000), D(360000), D(720000), D(1800000), D(3600000), D(4800000)]

# (alíquota nominal %, parcela a deduzir) por faixa
TABELAS = {
    "I":   [(4.0, 0), (7.3, 5940), (9.5, 13860), (10.7, 22500), (14.3, 87300), (19.0, 378000)],
    "II":  [(4.5, 0), (7.8, 5940), (10.0, 13860), (11.2, 22500), (14.7, 85500), (30.0, 720000)],
    "III": [(6.0, 0), (11.2, 9360), (13.5, 17640), (16.0, 35640), (21.0, 125640), (33.0, 648000)],
    "IV":  [(4.5, 0), (9.0, 8100), (10.2, 12420), (14.0, 39780), (22.0, 183780), (33.0, 828000)],
    "V":   [(15.5, 0), (18.0, 4500), (19.5, 9900), (20.5, 17100), (23.0, 62100), (30.5, 540000)],
}

TRIBUTOS = ["IRPJ", "CSLL", "COFINS", "PIS", "CPP", "ICMS", "IPI", "ISS"]
# Repartição dos tributos (%) por faixa. Ordem: IRPJ, CSLL, COFINS, PIS, CPP, ICMS, IPI, ISS
REPARTICAO = {
    "I": [
        (5.50, 3.50, 12.74, 2.76, 41.50, 34.00, 0, 0),
        (5.50, 3.50, 12.74, 2.76, 41.50, 34.00, 0, 0),
        (5.50, 3.50, 12.74, 2.76, 42.00, 33.50, 0, 0),
        (5.50, 3.50, 12.74, 2.76, 42.00, 33.50, 0, 0),
        (5.50, 3.50, 12.74, 2.76, 42.00, 33.50, 0, 0),
        (13.50, 10.00, 28.27, 6.13, 42.10, 0, 0, 0),
    ],
    "II": [
        (5.50, 3.50, 11.51, 2.49, 37.50, 32.00, 7.50, 0),
        (5.50, 3.50, 11.51, 2.49, 37.50, 32.00, 7.50, 0),
        (5.50, 3.50, 11.51, 2.49, 37.50, 32.00, 7.50, 0),
        (5.50, 3.50, 11.51, 2.49, 37.50, 32.00, 7.50, 0),
        (5.50, 3.50, 11.51, 2.49, 37.50, 32.00, 7.50, 0),
        (8.50, 7.50, 20.96, 4.54, 23.50, 0, 35.00, 0),
    ],
    "III": [
        (4.00, 3.50, 12.82, 2.78, 43.40, 0, 0, 33.50),
        (4.00, 3.50, 14.05, 3.05, 43.40, 0, 0, 32.00),
        (4.00, 3.50, 13.64, 2.96, 43.40, 0, 0, 32.50),
        (4.00, 3.50, 13.64, 2.96, 43.40, 0, 0, 32.50),
        (4.00, 3.50, 12.82, 2.78, 43.40, 0, 0, 33.50),
        (35.00, 15.00, 16.03, 3.47, 30.50, 0, 0, 0),
    ],
    "IV": [
        (18.80, 15.20, 17.67, 3.83, 0, 0, 0, 44.50),
        (19.80, 15.20, 20.55, 4.45, 0, 0, 0, 40.00),
        (20.80, 15.20, 19.73, 4.27, 0, 0, 0, 40.00),
        (17.80, 19.20, 18.90, 4.10, 0, 0, 0, 40.00),
        (18.80, 19.20, 18.08, 3.92, 0, 0, 0, 40.00),
        (53.50, 21.50, 20.55, 4.45, 0, 0, 0, 0),
    ],
    "V": [
        (25.00, 15.00, 14.10, 3.05, 28.85, 0, 0, 14.00),
        (23.00, 15.00, 14.10, 3.05, 27.85, 0, 0, 17.00),
        (24.00, 15.00, 14.92, 3.23, 23.85, 0, 0, 19.00),
        (21.00, 15.00, 15.74, 3.41, 23.85, 0, 0, 21.00),
        (23.00, 12.50, 14.10, 3.05, 23.85, 0, 0, 23.50),
        (35.00, 15.50, 16.44, 3.56, 29.50, 0, 0, 0),
    ],
}

TETO_ISS = D("5")  # alíquota efetiva máxima do ISS no Simples (%)


def _r2(v: Decimal) -> Decimal:
    return v.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def faixa_de(rbt12: Decimal) -> int:
    for i, lim in enumerate(LIMITES):
        if rbt12 <= lim:
            return i
    return len(LIMITES) - 1


def anexo_por_fator_r(folha12: Decimal, rbt12: Decimal) -> str:
    if rbt12 <= 0:
        return "V"
    return "III" if folha12 / rbt12 >= D("0.28") else "V"


def aliquota_efetiva(anexo: str, rbt12: Decimal) -> tuple[Decimal, int]:
    """Devolve (alíquota efetiva em %, índice da faixa)."""
    f = faixa_de(rbt12)
    nominal, deduzir = TABELAS[anexo][f]
    if rbt12 <= 0:
        return D(str(nominal)), f
    efetiva = (rbt12 * D(str(nominal)) / 100 - D(deduzir)) / rbt12 * 100
    return efetiva, f


def reparticao(anexo: str, faixa: int, efetiva: Decimal) -> dict[str, Decimal]:
    """Alíquota efetiva de cada tributo (%), aplicando o teto de 5% do ISS."""
    perc = dict(zip(TRIBUTOS, (D(str(p)) for p in REPARTICAO[anexo][faixa])))
    por_tributo = {t: efetiva * p / 100 for t, p in perc.items()}
    iss = por_tributo["ISS"]
    if iss > TETO_ISS:
        excesso = iss - TETO_ISS
        por_tributo["ISS"] = TETO_ISS
        federais = {t: v for t, v in por_tributo.items() if t != "ISS" and v > 0}
        soma = sum(federais.values())
        for t, v in federais.items():
            por_tributo[t] = v + excesso * v / soma
    return por_tributo


@dataclass
class ParcelaReceita:
    anexo: str
    receita: Decimal
    iss_retido: bool = False


@dataclass
class ResultadoAnexo:
    anexo: str
    iss_retido: bool
    receita: Decimal
    faixa: int
    aliquota_efetiva: Decimal
    tributos: dict
    valor: Decimal


@dataclass
class ResultadoApuracao:
    rbt12: Decimal
    receita_mes: Decimal
    valor_das: Decimal
    parcelas: list = field(default_factory=list)
    avisos: list = field(default_factory=list)
    fator_r: bool = False  # v0.18.0: alguma receita foi ao III/V pelo Fator R de um serviço

    def como_dict(self):
        def conv(o):
            if isinstance(o, Decimal):
                return str(o)
            if isinstance(o, dict):
                return {k: conv(v) for k, v in o.items()}
            if isinstance(o, list):
                return [conv(v) for v in o]
            return o
        return conv(asdict(self))


def calcular(parcelas: list[ParcelaReceita], rbt12: Decimal, meses_atividade: int = 12) -> ResultadoApuracao:
    """Calcula o DAS do mês.

    rbt12: receita bruta dos 12 meses anteriores ao período de apuração.
    meses_atividade: se a empresa tem menos de 12 meses, o RBT12 é proporcionalizado
    (média mensal x 12). No 1º mês de atividade usa-se a própria receita do mês x 12.
    """
    receita_mes = sum((p.receita for p in parcelas), D(0))
    avisos = []
    rbt12_calc = rbt12
    if meses_atividade <= 0:
        rbt12_calc = receita_mes * 12
        avisos.append("Primeiro mês de atividade: RBT12 = receita do mês x 12.")
    elif meses_atividade < 12:
        rbt12_calc = rbt12 / meses_atividade * 12
        avisos.append(f"Empresa com {meses_atividade} meses: RBT12 proporcionalizado.")
    if rbt12_calc > LIMITES[-1]:
        avisos.append("RBT12 acima de R$ 4,8 milhões: a empresa excede o limite do Simples Nacional.")
    elif rbt12_calc > LIMITES[4]:
        avisos.append("RBT12 acima do sublimite de R$ 3,6 milhões: ISS e ICMS devem ser recolhidos fora do DAS.")

    agrupado: dict[tuple[str, bool], Decimal] = {}
    for p in parcelas:
        agrupado[(p.anexo, p.iss_retido)] = agrupado.get((p.anexo, p.iss_retido), D(0)) + p.receita

    resultados = []
    total = D(0)
    for (anexo, retido), receita in sorted(agrupado.items()):
        efetiva, faixa = aliquota_efetiva(anexo, rbt12_calc)
        trib = reparticao(anexo, faixa, efetiva)
        if retido:
            trib["ISS"] = D(0)  # ISS já retido pelo tomador, não entra no DAS
        valores = {t: _r2(receita * a / 100) for t, a in trib.items() if a > 0}
        valor = sum(valores.values(), D(0))
        total += valor
        resultados.append(ResultadoAnexo(
            anexo=anexo, iss_retido=retido, receita=_r2(receita), faixa=faixa + 1,
            aliquota_efetiva=efetiva.quantize(D("0.0001")), tributos=valores, valor=valor,
        ))
    return ResultadoApuracao(rbt12=_r2(rbt12_calc), receita_mes=_r2(receita_mes),
                             valor_das=_r2(total), parcelas=resultados, avisos=avisos)
