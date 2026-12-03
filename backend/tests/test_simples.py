from decimal import Decimal as D

from app.services import simples


def test_aliquota_efetiva_anexo_iii_faixa2():
    # RBT12 = 300.000 -> faixa 2 do Anexo III: (300000*11,2% - 9360)/300000 = 8,08%
    ef, faixa = simples.aliquota_efetiva("III", D(300000))
    assert faixa == 1
    assert ef.quantize(D("0.01")) == D("8.08")


def test_calculo_das_com_iss_retido():
    parcelas = [simples.ParcelaReceita("III", D(10000)), simples.ParcelaReceita("III", D(5000), iss_retido=True)]
    res = simples.calcular(parcelas, D(120000))
    # faixa 1: 6%; sem retenção 600,00; com retenção 300,00 - ISS (33,5%) = 199,50
    assert res.valor_das == D("799.50")


def test_teto_iss_5_por_cento():
    ef, faixa = simples.aliquota_efetiva("III", D(3000000))
    trib = simples.reparticao("III", faixa, ef)
    assert trib["ISS"] == D(5)
    assert sum(trib.values()).quantize(D("0.0001")) == ef.quantize(D("0.0001"))


def test_fator_r():
    assert simples.anexo_por_fator_r(D(30000), D(100000)) == "III"
    assert simples.anexo_por_fator_r(D(20000), D(100000)) == "V"


def test_primeiro_mes():
    res = simples.calcular([simples.ParcelaReceita("III", D(10000))], D(0), meses_atividade=0)
    assert res.rbt12 == D(120000)
