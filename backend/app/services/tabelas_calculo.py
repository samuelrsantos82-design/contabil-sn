"""v0.16.0: Tabelas de Cálculo (Trabalhista): INSS e Imposto de Renda Pessoa Física, por vigência.

O cálculo do pró-labore (services/prolabore.py) usa a tabela vigente na competência: a de
maior vigência (mês/ano de início) igual ou anterior a ela.

Regras do cadastro (validar_inss / validar_irrf):
- uma tabela por vigência (mês/ano);
- valores positivos e com 2 casas; alíquotas entre 0 e 100%;
- faixas com limites crescentes e alíquotas crescentes;
- INSS: a 1ª faixa vai até o salário mínimo e a última até o teto; o teto é maior que o mínimo;
- IRRF: a 1ª faixa é isenta (0%), a última não tem limite e a parcela a deduzir de cada faixa
  é a da anterior + limite anterior x (alíquota - alíquota anterior), com tolerância de centavos
  (é assim que a Receita monta a tabela, sem "degrau" de imposto entre as faixas);
- redução da Lei 15.270/2025 (opcional): isenção até < limite da redução, e a fórmula
  (a - b x rendimento) chega a zero no limite da redução.
"""
import json
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import TabelaInss, TabelaIrrf
from . import configuracoes
from .prolabore import PARAMETROS, Parametros

D = Decimal

# Tabelas que já vêm cadastradas (uma vez; se o usuário apagar, não voltam)
INSS_PADRAO = [
    # vigência, salário mínimo, teto, faixas (até, alíquota %), observação
    (date(2025, 1, 1), "1518.00", "8157.41",
     [("1518.00", "7.5"), ("2793.88", "9"), ("4190.83", "12"), ("8157.41", "14")],
     "Portaria Interministerial MPS/MF nº 6/2025"),
    (date(2026, 1, 1), "1621.00", "8475.55",
     [("1621.00", "7.5"), ("2902.84", "9"), ("4354.27", "12"), ("8475.55", "14")],
     "Portaria Interministerial MPS/MF 2026 (salário mínimo R$ 1.621,00)"),
]
FAIXAS_IRRF_2025 = [("2428.80", "0", "0"), ("2826.65", "7.5", "182.16"), ("3751.05", "15", "394.16"),
                    ("4664.68", "22.5", "675.49"), (None, "27.5", "908.73")]
IRRF_PADRAO = [
    # vigência, faixas (até, alíquota %, deduzir), dependente, simplificado, isenção, redução até, a, b, obs
    (date(2025, 5, 1), FAIXAS_IRRF_2025, "189.59", "607.20", None, None, None, None,
     "Lei 15.191/2025 (a partir de maio/2025)"),
    (date(2026, 1, 1), FAIXAS_IRRF_2025, "189.59", "607.20", "5000.00", "7350.00", "978.62", "0.133145",
     "Lei 15.270/2025: redução do imposto até R$ 7.350,00"),
]


def garantir_padrao(db: Session):
    if configuracoes.ler(db, "tabelas_calculo_padrao") == "1":
        return
    if not db.scalar(select(TabelaInss.id).limit(1)):
        for vig, sm, teto, faixas, obs in INSS_PADRAO:
            db.add(TabelaInss(vigencia=vig, salario_minimo=D(sm), teto=D(teto), aliquota_ci=D("11"),
                              faixas_json=json.dumps([{"ate": a, "aliquota": al} for a, al in faixas]), observacao=obs))
    if not db.scalar(select(TabelaIrrf.id).limit(1)):
        for vig, faixas, dep, simp, isen, red, a, b, obs in IRRF_PADRAO:
            db.add(TabelaIrrf(vigencia=vig, deducao_dependente=D(dep), desconto_simplificado=D(simp),
                              isencao_ate=D(isen) if isen else None, reducao_ate=D(red) if red else None,
                              reducao_a=D(a) if a else None, reducao_b=D(b) if b else None, observacao=obs,
                              faixas_json=json.dumps([{"ate": x, "aliquota": y, "deduzir": z} for x, y, z in faixas])))
    configuracoes.gravar(db, "tabelas_calculo_padrao", "1")


# ---------- validação ----------
class ErroTabela(ValueError):
    pass


def _dec(v, nome: str, casas: int = 2, pode_zero: bool = True) -> Decimal:
    try:
        x = D(str(v).replace(",", ".")) if v not in (None, "") else None
    except Exception:  # noqa: BLE001
        x = None
    if x is None or not x.is_finite():
        raise ErroTabela(f"{nome}: informe um número")
    if x < 0 or (x == 0 and not pode_zero):
        raise ErroTabela(f"{nome}: deve ser maior que zero")
    if -x.as_tuple().exponent > casas:
        raise ErroTabela(f"{nome}: use no máximo {casas} casas decimais")
    return x


def _aliq(v, nome: str) -> Decimal:
    x = _dec(v, nome, casas=4)
    if x > 100:
        raise ErroTabela(f"{nome}: a alíquota é em %, entre 0 e 100")
    return x


def validar_inss(salario_minimo, teto, aliquota_ci, faixas: list[dict]) -> tuple[Decimal, Decimal, Decimal, list[dict]]:
    sm = _dec(salario_minimo, "Salário mínimo", pode_zero=False)
    tt = _dec(teto, "Teto do INSS", pode_zero=False)
    ci = _aliq(aliquota_ci, "Alíquota do contribuinte individual")
    if tt <= sm:
        raise ErroTabela("O teto do INSS deve ser maior que o salário mínimo")
    if not faixas:
        raise ErroTabela("Informe as faixas do INSS")
    saida, ant_lim, ant_aliq = [], D(0), D(-1)
    for i, f in enumerate(faixas, start=1):
        lim = _dec(f.get("ate"), f"Faixa {i}: limite", pode_zero=False)
        al = _aliq(f.get("aliquota"), f"Faixa {i}: alíquota")
        if lim <= ant_lim:
            raise ErroTabela(f"Faixa {i}: o limite deve ser maior que o da faixa anterior")
        if al <= ant_aliq:
            raise ErroTabela(f"Faixa {i}: a alíquota deve ser maior que a da faixa anterior")
        saida.append({"ate": f"{lim:.2f}", "aliquota": str(al.normalize())})
        ant_lim, ant_aliq = lim, al
    if D(saida[0]["ate"]) != sm:
        raise ErroTabela("A 1ª faixa do INSS vai até o salário mínimo")
    if D(saida[-1]["ate"]) != tt:
        raise ErroTabela("A última faixa do INSS vai até o teto")
    return sm, tt, ci, saida


TOLERANCIA = D("0.02")


def validar_irrf(faixas: list[dict], deducao_dependente, desconto_simplificado, isencao_ate=None, reducao_ate=None,
                 reducao_a=None, reducao_b=None) -> dict:
    if len(faixas or []) < 2:
        raise ErroTabela("Informe ao menos 2 faixas do IRRF")
    saida, ant_lim, ant_aliq, ant_ded = [], D(0), None, D(0)
    for i, f in enumerate(faixas, start=1):
        ultima = i == len(faixas)
        lim = None if ultima and f.get("ate") in (None, "") else _dec(f.get("ate"), f"Faixa {i}: limite", pode_zero=False)
        al = _aliq(f.get("aliquota"), f"Faixa {i}: alíquota")
        ded = _dec(f.get("deduzir") or 0, f"Faixa {i}: parcela a deduzir")
        if ultima and lim is not None:
            raise ErroTabela("A última faixa do IRRF não tem limite (\"acima de\")")
        if not ultima and lim is None:
            raise ErroTabela(f"Faixa {i}: informe o limite")
        if i == 1 and (al != 0 or ded != 0):
            raise ErroTabela("A 1ª faixa do IRRF é isenta (alíquota 0 e nada a deduzir)")
        if lim is not None and lim <= ant_lim:
            raise ErroTabela(f"Faixa {i}: o limite deve ser maior que o da faixa anterior")
        if ant_aliq is not None:
            if al <= ant_aliq:
                raise ErroTabela(f"Faixa {i}: a alíquota deve ser maior que a da faixa anterior")
            esperado = ant_ded + ant_lim * (al - ant_aliq) / 100
            if abs(esperado - ded) > TOLERANCIA:
                raise ErroTabela(f"Faixa {i}: a parcela a deduzir deveria ser R$ {esperado:.2f} "
                                 f"(parcela anterior + limite anterior x diferença das alíquotas)")
        saida.append({"ate": f"{lim:.2f}" if lim is not None else None, "aliquota": str(al.normalize()), "deduzir": f"{ded:.2f}"})
        ant_lim, ant_aliq, ant_ded = (lim or ant_lim), al, ded
    r = {"faixas": saida, "deducao_dependente": _dec(deducao_dependente, "Dedução por dependente"),
         "desconto_simplificado": _dec(desconto_simplificado or 0, "Desconto simplificado"),
         "isencao_ate": None, "reducao_ate": None, "reducao_a": None, "reducao_b": None}
    campos = (isencao_ate, reducao_ate, reducao_a, reducao_b)
    if any(v not in (None, "") for v in campos):
        if any(v in (None, "") for v in campos):
            raise ErroTabela("Redução do imposto: preencha os 4 campos (isenção até, redução até, a e b) ou deixe todos vazios")
        isen = _dec(isencao_ate, "Isenção até", pode_zero=False)
        red = _dec(reducao_ate, "Redução até", pode_zero=False)
        a = _dec(reducao_a, "Redução: valor a", pode_zero=False)
        b = _dec(reducao_b, "Redução: fator b", casas=6, pode_zero=False)
        if red <= isen:
            raise ErroTabela("Redução até deve ser maior que Isenção até")
        if abs(a - b * red) > D("1.00"):
            raise ErroTabela(f"Redução: a fórmula a - b x rendimento deve dar zero em R$ {red:.2f} "
                             f"(hoje dá R$ {a - b * red:.2f})")
        r.update(isencao_ate=isen, reducao_ate=red, reducao_a=a, reducao_b=b)
    return r


# ---------- tabela vigente ----------
def _vigente(db: Session, modelo, comp: date):
    ini = date(comp.year, comp.month, 1)
    t = db.scalar(select(modelo).where(modelo.vigencia <= ini).order_by(modelo.vigencia.desc()).limit(1))
    return t or db.scalar(select(modelo).order_by(modelo.vigencia).limit(1))


def tabelas_vigentes(db: Session, comp: date) -> tuple[TabelaInss | None, TabelaIrrf | None]:
    return _vigente(db, TabelaInss, comp), _vigente(db, TabelaIrrf, comp)


def parametros(db: Session, comp: date) -> Parametros:
    """Parâmetros do pró-labore pelas tabelas cadastradas (sem tabela, os valores internos de prolabore.py)."""
    from .prolabore import parametros as internos
    inss, irrf = tabelas_vigentes(db, comp)
    base = internos(comp)
    if inss is None and irrf is None:
        return base
    faixas = base.faixas_irrf
    kw = {}
    if irrf is not None:
        faixas = tuple((D(f["ate"]) if f["ate"] else None, D(f["aliquota"]) / 100, D(f["deduzir"]))
                       for f in json.loads(irrf.faixas_json))
        kw = dict(deducao_dependente=irrf.deducao_dependente, desconto_simplificado=irrf.desconto_simplificado,
                  isencao=irrf.isencao_ate, limite_reducao=irrf.reducao_ate, reducao_a=irrf.reducao_a,
                  reducao_b=irrf.reducao_b)
    else:
        kw = dict(deducao_dependente=base.deducao_dependente, desconto_simplificado=base.desconto_simplificado,
                  isencao=base.isencao, limite_reducao=base.limite_reducao, reducao_a=base.reducao_a, reducao_b=base.reducao_b)
    return Parametros(
        salario_minimo=inss.salario_minimo if inss else base.salario_minimo,
        teto_inss=inss.teto if inss else base.teto_inss,
        aliquota_inss=(inss.aliquota_ci / 100) if inss else base.aliquota_inss,
        faixas_irrf=faixas, **kw)


__all__ = ["PARAMETROS", "ErroTabela", "garantir_padrao", "parametros", "tabelas_vigentes", "validar_inss", "validar_irrf"]
