from datetime import date

from tests.conftest import nfse
from tests.test_api import login


def _empresa(client, **extra):
    r = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora",
                                           "data_abertura": "2020-01-01", **extra})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _importar(client, eid, notas):
    arquivos = [("arquivos", (f"n{i}.xml", nfse(chave=str(i), numero=num, comp=c, valor=v).encode(), "text/xml"))
                for i, (num, c, v) in enumerate(notas, start=1)]
    assert client.post(f"/api/empresas/{eid}/importar-xml", files=arquivos).status_code == 200


def test_alertas_quebra_de_sequencia_e_sublimite(client):
    login(client)
    eid = _empresa(client)
    _importar(client, eid, [("10", "2026-09", "3500000.00"), ("11", "2026-10", "1000.00"),
                            ("14", "2026-10", "1000.00")])
    r = client.get("/api/analise/alertas", params={"competencia": "2026-10"})
    assert r.status_code == 200, r.text
    d = r.json()
    titulos = {a["titulo"]: a for a in d["alertas"]}
    assert "12 a 13" in titulos["Quebra de sequência de notas"]["detalhe"]
    assert "Perto do sublimite" in titulos
    assert "Sem certificado digital" in titulos
    assert "Empresa sem CNAE" in titulos
    assert d["resumo"]["media"] >= 3
    assert d["empresas"] == 1
    assert client.get("/api/analise/alertas", params={"competencia": "10/2026"}).status_code == 400


def test_relatorio_analitico(client):
    login(client)
    eid = _empresa(client)
    _importar(client, eid, [("1", "2026-09", "10000.00"), ("2", "2026-10", "5000.00"), ("3", "2026-10", "3000.00")])
    d = client.get(f"/api/analise/empresas/{eid}/relatorio", params={"fim": "2026-10"}).json()
    assert len(d["meses"]) == 12 and d["meses"][-1]["competencia"] == "2026-10"
    assert d["meses"][-1]["receita"] == "8000.00" and d["meses"][-1]["notas"] == 2
    assert d["resumo"]["receita"] == "18000.00" and d["resumo"]["notas"] == 3
    assert d["tomadores"]["lista"][0]["nome"] == "CLIENTE SA"
    assert sum(sum(l) for l in d["calor"]) == 3
    assert "ISS" in d["tributos"]
    assert client.get("/api/analise/empresas/999/relatorio", params={"fim": "2026-10"}).status_code == 404


def test_fator_r_projecao(client):
    login(client)
    eid = _empresa(client, fator_r=True, anexo_padrao="V")
    _importar(client, eid, [("1", "2026-09", "10000.00"), ("2", "2026-10", "10000.00")])
    itens = [{"competencia": "2026-09", "receita": None, "folha": "2000.00"},
             {"competencia": "2026-10", "receita": None, "folha": "2000.00"}]
    client.put(f"/api/empresas/{eid}/receitas-historicas", json=itens)
    d = client.get(f"/api/analise/empresas/{eid}/fator-r", params={"competencia": "2026-11"}).json()
    assert d["rbt12"] == "20000.00"
    assert d["anexo"] == "V"
    assert d["folha12"] == "4000.00" and d["folha_faltante"] == "1600.00"
    assert float(d["comparacao"]["economia_mensal"]) > 0
    # Com bastante folha extra a projeção chega ao Anexo III
    d2 = client.get(f"/api/analise/empresas/{eid}/fator-r",
                    params={"competencia": "2026-11", "folha_extra": 5000, "meses_projecao": 3}).json()
    assert len(d2["projecao"]) == 3 and d2["projecao"][-1]["anexo"] == "III"
