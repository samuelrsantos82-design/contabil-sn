"""v0.17.2: data de pagamento do pró-labore e dos lucros, conforme a regra escolhida no Cadastro Pró-labore.

- ultimo_dia: último dia da competência do cálculo.
- quinto_dia_util: 5º dia útil do mês seguinte à competência. Como na CLT (art. 459) e na orientação do
  Ministério do Trabalho para salários, o sábado conta como dia útil; domingos e feriados nacionais não contam.
"""
from calendar import monthrange
from datetime import date, timedelta

REGRAS = {
    "ultimo_dia": "Último dia da competência do cálculo",
    "quinto_dia_util": "5º dia útil da competência posterior ao cálculo",
}
PADRAO = "ultimo_dia"


def _pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


def feriados_nacionais(ano: int) -> set[date]:
    fixos = [(1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (12, 25)]
    if ano >= 2024:
        fixos.append((11, 20))  # Dia Nacional de Zumbi e da Consciência Negra (Lei 14.759/2023)
    return {date(ano, m, d) for m, d in fixos} | {_pascoa(ano) - timedelta(days=2)}  # Sexta-feira Santa


def ultimo_dia(comp: date) -> date:
    return date(comp.year, comp.month, monthrange(comp.year, comp.month)[1])


def quinto_dia_util(comp: date) -> date:
    """5º dia útil do mês seguinte à competência (sábado conta; domingo e feriado nacional não)."""
    d = ultimo_dia(comp)
    feriados = feriados_nacionais(d.year + 1) | feriados_nacionais(d.year)
    uteis = 0
    while uteis < 5:
        d += timedelta(days=1)
        if d.weekday() != 6 and d not in feriados:
            uteis += 1
    return d


def data_pagamento(regra: str | None, comp: date) -> date:
    return quinto_dia_util(comp) if regra == "quinto_dia_util" else ultimo_dia(comp)


def _util(d: date) -> bool:
    """Dia com expediente bancário: segunda a sexta, fora dos feriados nacionais."""
    return d.weekday() < 5 and d not in feriados_nacionais(d.year)


def _mes_seguinte(comp: date, dia: int) -> date:
    return date(comp.year + comp.month // 12, comp.month % 12 + 1, dia)


def prazo_pgdas(comp: date) -> date:
    """v0.17.5: prazo do PGDAS-D, dia 20 do mês seguinte. Sem expediente no dia 20, o sistema
    conta até o primeiro dia útil seguinte (leitura mais favorável, para não marcar multa a mais)."""
    d = _mes_seguinte(comp, 20)
    while not _util(d):
        d += timedelta(days=1)
    return d


def prazo_dctfweb(comp: date) -> date:
    """v0.17.5: prazo da DCTFWeb mensal, dia 15 do mês seguinte; sem expediente bancário no dia 15,
    vale o dia útil imediatamente anterior (IN RFB 2.005/2021, art. 19)."""
    d = _mes_seguinte(comp, 15)
    while not _util(d):
        d -= timedelta(days=1)
    return d
