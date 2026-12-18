"""v0.18.0: cadastro de serviços e tributação pelo anexo do serviço."""
from tests.conftest import nfse
from tests.test_api import login


def _xml(chave, cod, valor, comp="2026-10", desc="Servico"):
    return nfse(chave=chave, numero=chave, comp=comp, valor=valor).replace(
        "<cTribNac>010101</cTribNac><xDescServ>Consultoria</xDescServ>",
        f"<cTribNac>{cod}</cTribNac><xDescServ>{desc}</xDescServ>")


def _empresa(client):
    r = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81",
                                           "razao_social": "Prestadora", "data_abertura": "2020-01-01", "anexo_padrao": "III"})
    assert r.status_code == 200, r.text
    return r.json()


def _regra(client, emp, regra):
    dados = {k: v for k, v in emp.items() if k in ("competencia_inicio", "cnpj", "razao_social", "data_abertura", "anexo_padrao", "fator_r")}
    dados["competencia_inicio"] = "2020-01"
    r = client.put(f"/api/empresas/{emp['id']}", json=dados | {"tributacao_anexo": regra})
    assert r.status_code == 200, r.text
    assert r.json()["tributacao_anexo"] == regra


def _parcelas(client, eid):
    p = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()
    return {(x["anexo"], x["receita"]) for x in p["calculo"]["parcelas"]}, p


def test_servicos_cadastro_automatico_e_regra_do_anexo(client):
    login(client)
    emp = _empresa(client)
    eid = emp["id"]
    arq = [("arquivos", (f"{i}.xml", _xml(str(i), cod, v, desc=d).encode(), "text/xml"))
           for i, (cod, v, d) in enumerate([("010701", "1000.00", "Suporte"), ("070201", "3000.00", "Obra"),
                                            ("172001", "500.00", "Consultoria"), ("010701", "200.00", "Suporte"),
                                            ("010701", "50000.00", "Suporte")], start=1)]
    # a última nota é de setembro, só para o RBT12
    arq[-1] = ("arquivos", ("5.xml", _xml("5", "010701", "50000.00", comp="2026-09").encode(), "text/xml"))
    assert client.post(f"/api/empresas/{eid}/importar-xml", files=arq).json()["nova"] == 5

    # cadastro automático: um serviço por código, sem anexo
    lista = client.get("/api/servicos").json()["servicos"]
    assert {s["codigo_tributacao"]: s["anexo"] for s in lista} == {"010701": None, "070201": None, "172001": None}
    sup = next(s for s in lista if s["codigo_tributacao"] == "010701")
    assert sup["codigo_formatado"] == "01.07.01" and sup["descricao"].startswith("Suporte técnico em informática") and sup["descricao_oficial"] and sup["notas"] == 3

    # padrão automático: tudo no anexo da empresa, como antes
    antes, p = _parcelas(client, eid)
    assert antes == {("III", "4700.00")} and p["exige_folha"] is False

    # conforme anexo do serviço, sem classificar: usa o padrão e avisa
    _regra(client, emp, "servico")
    mesmo, p = _parcelas(client, eid)
    assert mesmo == antes and any("Serviço sem anexo" in a for a in p["calculo"]["avisos"])

    ids = {s["codigo_tributacao"]: s["id"] for s in lista}
    def salvar(cod, **k):
        r = client.put(f"/api/servicos/{ids[cod]}", json={"codigo_tributacao": cod, "descricao": "x" * 5} | k)
        assert r.status_code == 200, r.text
    salvar("010701", anexo="III")
    salvar("070201", anexo="IV")
    salvar("172001", anexo="V", fator_r=True)
    par, p = _parcelas(client, eid)
    # sem folha: Fator R = 0% -> o serviço com Fator R vai ao V
    assert par == {("III", "1200.00"), ("IV", "3000.00"), ("V", "500.00")}, par
    assert p["exige_folha"] is True

    notas = client.get(f"/api/empresas/{eid}/notas", params={"competencia": "2026-10", "tipo": "emitida"}).json()["notas"]
    por_num = {n["numero"]: n for n in notas}
    assert por_num["2"]["anexo_exibe"] == "Anexo IV" and por_num["2"]["anexo_origem"] == "servico"
    assert por_num["3"]["anexo_exibe"] == "III ou V (Fator R)"

    # Fator R só para III ou V; código com 6 dígitos; sem repetir
    assert client.put(f"/api/servicos/{ids['070201']}", json={"codigo_tributacao": "070201", "descricao": "Obra", "anexo": "IV", "fator_r": True}).status_code == 400
    assert client.post("/api/servicos", json={"codigo_tributacao": "0107", "descricao": "Curto"}).status_code == 422
    assert client.post("/api/servicos", json={"codigo_tributacao": "01.07.01", "descricao": "Repetido"}).status_code == 400
    novo = client.post("/api/servicos", json={"codigo_tributacao": "01.03.01", "descricao": "Hospedagem", "anexo": "III"})
    assert novo.status_code == 200 and novo.json()["origem"] == "manual" and novo.json()["codigo"] == 4
    assert client.delete(f"/api/servicos/{ids['010701']}").status_code == 400  # tem notas
    assert client.delete(f"/api/servicos/{novo.json()['id']}").status_code == 200

    # voltar ao padrão automático devolve o cálculo de antes
    _regra(client, emp, "padrao")
    assert _parcelas(client, eid)[0] == antes


def test_regra_invalida_e_nao_muda_sem_enviar(client):
    login(client)
    emp = _empresa(client)
    assert emp["tributacao_anexo"] == "padrao"
    dados = {"competencia_inicio": "2020-01", "cnpj": emp["cnpj"], "razao_social": "Prestadora"}
    assert client.put(f"/api/empresas/{emp['id']}", json=dados | {"tributacao_anexo": "os dois"}).status_code == 422
    _regra(client, emp, "servico")
    # um salvamento que não manda o campo (ex.: importação) não volta ao padrão
    assert client.put(f"/api/empresas/{emp['id']}", json=dados).json()["tributacao_anexo"] == "servico"
