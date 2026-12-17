"""v0.14.0: DEFIS (Tributário > Defis) pelo Integra Contador."""
import base64
from datetime import date

import pytest

from app.routers import apuracao as rota
from app.services import defis as sd
from app.services.integra_contador import ErroIntegra
from app.services.municipios import ibge_do_tom, tom_do_ibge
from tests.conftest import nfse
from tests.test_api import login
from tests.test_quadro_societario import PF


def b64(t: str) -> str:
    return base64.b64encode(t.encode()).decode()


class FakeDefis:
    def __init__(self):
        self.enviados = []
        self.erro = None

    def defis_transmitir(self, cnpj, dados):
        if self.erro:
            raise self.erro
        self.enviados.append((cnpj, dados))
        return {"status": 200, "dados": {"idDefis": f"0000000020{dados['ano']}001",
                                         "reciboPdf": b64("RECIBO DEFIS"), "declaracaoPdf": b64("DECL DEFIS")}}

    def defis_declaracoes(self, cnpj):
        return {"dados": [{"anoCalendario": 2024, "idDefis": "000000002024001", "tipo": 1, "dataHora": "20250310101500"},
                          {"anoCalendario": 2024, "idDefis": "000000002024002", "tipo": 2, "dataHora": "20250320101500"}]}

    def defis_ultima(self, cnpj, ano):
        return {"dados": {"idDefis": f"0000000020{ano}002", "recibo": b64(f"RECIBO {ano}"), "declaracao": b64(f"DECL {ano}")}}

    def defis_declaracao(self, cnpj, id_defis):
        return {"dados": {"recibo": b64(f"RECIBO {id_defis}"), "declaracao": b64(f"DECL {id_defis}")}}


@pytest.fixture
def fake(monkeypatch):
    f = FakeDefis()
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    return f


def _empresa(client):
    r = client.post("/api/empresas", json={
        "competencia_inicio": "2024-01", "cnpj": "11.222.333/0001-81", "codigo": "7", "razao_social": "Alfa LTDA",
        "data_abertura": "2020-01-01", "anexo_padrao": "III", "capital_social": "10000.00",
        "socios": [{"cpf": "529.982.247-25", "nome": "Ana", "responsavel_legal": True, "valor_cotas": "6000.00", **PF},
                   {"cpf": "111.444.777-35", "nome": "Bia", "responsavel_legal": False, "valor_cotas": "4000.00", **PF}]})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def test_tom_da_receita():
    assert tom_do_ibge("3550308") == "7107"  # São Paulo (exemplo da documentação)
    assert ibge_do_tom("7107", "SP") == "3550308" and ibge_do_tom("7107", "RJ") is None


def test_sugestao_validacao_e_transmissao(client, fake):
    login(client)
    eid = _empresa(client)
    # nota com ISS retido em São Paulo em 2025
    client.post(f"/api/empresas/{eid}/importar-xml",
                files=[("arquivos", ("n.xml", nfse(comp="2025-03", ret="2").encode(), "text/xml"))])
    lista = client.get("/api/defis?ano=2025").json()["linhas"]
    assert lista[0]["empresa_id"] == eid and lista[0]["situacao"] is None

    r = client.get(f"/api/defis/{eid}/2025").json()
    d = r["dados"]
    assert not r["salvo"] and d["inatividade"] == 2
    socios = {s["cpf"]: s for s in d["empresa"]["socios"]}
    assert socios["52998224725"]["participacaoCapitalSocial"] == 60.0
    est = d["empresa"]["estabelecimentos"][0]
    assert est["cnpjCompleto"] == "11222333000181"
    iss = est["issRetidosFonte"]
    assert iss and iss[0]["uf"] == "SP" and iss[0]["codMunicipio"] == "7107"
    assert not [p for p in r["pendencias"] if p["nivel"] == "erro"], r["pendencias"]

    # transmitir exige salvar e confirmar
    assert client.post(f"/api/defis/{eid}/2025/transmitir", json={"confirmo": True}).status_code == 400
    # participação errada e total de entradas menor que a soma: bloqueia
    d["empresa"]["socios"][0]["participacaoCapitalSocial"] = 50
    est["aquisicoesMercadoInterno"] = 100
    r = client.put(f"/api/defis/{eid}/2025", json={"dados": d}).json()
    msgs = " ".join(p["msg"] for p in r["pendencias"])
    assert "90.00%" in msgs and "Total de entradas" in msgs
    assert client.post(f"/api/defis/{eid}/2025/transmitir", json={"confirmo": True}).status_code == 400

    d["empresa"]["socios"][0]["participacaoCapitalSocial"] = 60
    est["totalEntradas"] = 100
    client.put(f"/api/defis/{eid}/2025", json={"dados": d})
    r = client.post(f"/api/defis/{eid}/2025/transmitir", json={"confirmo": True})
    assert r.status_code == 200, r.text
    assert r.json()["situacao"] == "transmitida" and r.json()["tipo"] == "1" and r.json()["id_defis"]
    cnpj, enviado = fake.enviados[0]
    # ano >= 2025: sem inatividade; sem campos auxiliares nem listas vazias
    assert cnpj == "11222333000181" and "inatividade" not in enviado and "_receita_ano" not in enviado
    s0 = enviado["empresa"]["socios"][0]
    assert "_nome" not in s0 and "comerciaisExportadoras" not in enviado["empresa"]
    assert "_municipio" not in enviado["empresa"]["estabelecimentos"][0]["issRetidosFonte"][0]
    assert client.get(f"/api/defis/{eid}/2025/recibo").content == b"RECIBO DEFIS"

    # transmitir de novo o mesmo ano = retificadora
    assert client.post(f"/api/defis/{eid}/2025/transmitir", json={"confirmo": True}).json()["tipo"] == "2"


def test_inatividade_obrigatoria_antes_de_2025():
    dados = {"ano": 2024, "inatividade": None, "empresa": {}}
    assert any(p["campo"] == "inatividade" for p in sd.validar(dados))
    assert not any(p["campo"] == "inatividade" for p in sd.validar({**dados, "ano": 2025}))
    assert sd.montar({"ano": 2024, "inatividade": 1, "empresa": {}})["inatividade"] == 1


def test_sem_resposta_bloqueia_nova_transmissao(client, fake):
    login(client)
    eid = _empresa(client)
    d = client.get(f"/api/defis/{eid}/2025").json()["dados"]
    client.put(f"/api/defis/{eid}/2025", json={"dados": d})
    fake.erro = ErroIntegra("SERPRO (504) TRANSDECLARACAO141: sem resposta", indeterminado=True)
    assert client.post(f"/api/defis/{eid}/2025/transmitir", json={"confirmo": True}).status_code == 502
    fake.erro = None
    assert client.post(f"/api/defis/{eid}/2025/transmitir", json={"confirmo": True}).status_code == 409
    assert fake.enviados == []
    r = client.post(f"/api/defis/{eid}/2025/transmitir", json={"confirmo": True, "confirmar_pendente": True})
    assert r.status_code == 200 and len(fake.enviados) == 1


def test_consultar_na_receita_e_documentos(client, fake):
    login(client)
    eid = _empresa(client)
    r = client.post(f"/api/defis/{eid}/consultar").json()["declaracoes"]
    assert [x["id_defis"] for x in r] == ["000000002024002", "000000002024001"]
    lin = client.get("/api/defis?ano=2024").json()["linhas"][0]
    assert lin["situacao"] == "transmitida" and lin["id_defis"] == "000000002024002" and lin["tipo"] == "2"
    assert client.get(f"/api/defis/{eid}/2024/declaracao").content == b"DECL 2024"
    assert client.get(f"/api/defis/{eid}/2024/recibo?id_defis=000000002024001").content == b"RECIBO 000000002024001"
    # o ano seguinte à competência início aparece; antes não
    assert client.get("/api/defis?ano=2023").json()["linhas"] == []


def test_consumo_api_reconhece_defis():
    from app.services.consumo_api import NOMES_SERVICO, categoria_do_servico
    assert categoria_do_servico("TRANSDECLARACAO141") == "declaracao"
    assert categoria_do_servico("CONSDECLARACAO142") == "consulta"
    assert NOMES_SERVICO["TRANSDECLARACAO141"] == "Transmitir DEFIS"
    assert date.today().year >= 2026
