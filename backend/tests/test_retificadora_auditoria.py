"""v0.9.0: transmitir retificadora, auditoria PGDAS x Sistema e serviço prestado ao exterior."""
import base64

import pytest

from app.routers import apuracao as rota
from app.services.integra_contador import ErroIntegra, montar_declaracao, pede_retificadora, valor_devido
from app.services.nfse_parser import tomador_exterior
from app.services.pgdas_pdf import total_devido
from tests.conftest import nfse
from tests.test_api import login

ERRO_400 = ("SERPRO (400): SN-Entregar: O tipo de declaração 1-Original não está de acordo com a base de dados. "
            "O correto é 2-Retificadora.")


class FakeIntegra:
    def __init__(self):
        self.enviadas = []
        self.recusar_original = True

    def declarar(self, cnpj, decl, pa, transmitir):
        self.enviadas.append(decl)
        if transmitir and decl["tipoDeclaracao"] == 1 and self.recusar_original:
            raise ErroIntegra(ERRO_400)
        return {"status": 200, "dados": {"idDeclaracao": "0001", "valoresDevidos": [
            {"codigoTributo": 1001, "valor": 40.0}, {"codigoTributo": 1002, "valor": 20.0}]}}

    def ultima_declaracao(self, cnpj, pa):
        return {"dados": {"numeroDeclaracao": "99", "declaracao": {"pdf": base64.b64encode(b"x").decode()}}}


@pytest.fixture
def fake(monkeypatch):
    f = FakeIntegra()
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    return f


def _empresa_com_nota(client, xml=None):
    eid = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora",
                                             "data_abertura": "2020-01-01", "anexo_padrao": "IV"}).json()["id"]
    xml = xml or nfse(comp="2026-10", valor="1000.00")
    assert client.post(f"/api/empresas/{eid}/importar-xml",
                       files=[("arquivos", ("n.xml", xml.encode(), "text/xml"))]).status_code == 200
    return eid


def _aud(client, base):
    return {a["id"]: a for a in client.get(base + "/previa").json()["auditoria"]}


def test_retificadora_so_depois_do_erro(client, fake):
    login(client)
    eid = _empresa_com_nota(client)
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    client.post(base)
    # antes do erro, a retificadora é recusada
    r = client.post(base + "/serpro", json={"transmitir": True, "confirmo": True, "retificadora": True})
    assert r.status_code == 400 and "retificadora" in r.json()["detail"].lower()

    r = client.post(base + "/serpro", json={"transmitir": True, "confirmo": True})
    assert r.status_code == 502 and "Transmitir retificadora" in r.json()["detail"]
    s = client.get(base + "/previa").json()["salva"]
    assert s["exige_retificadora"] is True and s["situacao"] == "rascunho"
    assert _aud(client, base)["pgdas"]["status"] == "atencao"

    r = client.post(base + "/serpro", json={"transmitir": True, "confirmo": True, "retificadora": True})
    assert r.status_code == 200, r.text
    s = r.json()
    assert fake.enviadas[-1]["tipoDeclaracao"] == 2
    assert s["situacao"] == "transmitida" and s["exige_retificadora"] is False
    assert s["pgdas_valor"] == "60.00" and s["pgdas_origem"] == "transmissao"


def test_auditoria_pgdas_x_sistema(client, fake, monkeypatch):
    login(client)
    eid = _empresa_com_nota(client)
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    aud = _aud(client, base)
    assert aud["pgdas"]["status"] == "ok" and aud["pgdas"]["acao"] == "consultar_pgdas"
    sistema = client.get(base + "/previa").json()["calculo"]["valor_das"]

    import app.services.pgdas_pdf as pp
    monkeypatch.setattr(pp, "texto_pdf", lambda b: f"Total do Débito Exigível (R$)\n0,00 0,00 {sistema.replace('.', ',')}")
    r = client.post(base + "/consultar-pgdas")
    assert r.status_code == 200, r.text
    assert r.json()["pgdas_origem"] == "consulta" and r.json()["numero_declaracao"] == "99"
    assert _aud(client, base)["pgdas"]["status"] == "ok"

    monkeypatch.setattr(pp, "texto_pdf", lambda b: "Total do Débito Exigível (R$)\n10,00 1.234,56")
    client.post(base + "/consultar-pgdas")
    aud = _aud(client, base)["pgdas"]
    assert aud["status"] == "erro" and "R$ 1.234,56" in aud["detalhe"]


def test_servico_prestado_ao_exterior(client):
    login(client)
    xml = nfse(comp="2026-10").replace(
        "<toma><CNPJ>45997418000153</CNPJ><xNome>CLIENTE SA</xNome></toma>",
        "<toma><NIF>98-7654321</NIF><xNome>ACME INC</xNome><end><endExt><cPais>US</cPais>"
        "<cEndPost>10001</cEndPost><xCidade>New York</xCidade><xEstProvReg>NY</xEstProvReg></endExt>"
        "<xLgr>5th Ave</xLgr><nro>1</nro></end></toma>")
    eid = _empresa_com_nota(client, xml)
    aud = _aud(client, f"/api/empresas/{eid}/apuracoes/2026-10")["exterior"]
    assert aud["status"] == "atencao" and "(US)" in aud["detalhe"] and "R$ 1.000,00" in aud["detalhe"]


def test_exterior_pelo_cadastro_de_tomadores(client):
    login(client)
    eid = _empresa_com_nota(client)
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    assert _aud(client, base)["exterior"]["status"] == "ok"
    from app import db as dbm
    from app.models import Tomador
    with dbm._Session() as s:
        s.query(Tomador).filter_by(documento="45997418000153").one().pais = "Portugal"
        s.commit()
    aud = _aud(client, base)["exterior"]
    assert aud["status"] == "atencao" and "Portugal" in aud["detalhe"]


def test_funcoes_auxiliares():
    assert pede_retificadora(ERRO_400)
    assert not pede_retificadora("SERPRO (400): Falta a folha de salários")
    assert montar_declaracao("1", [], 0, tipo=2)["tipoDeclaracao"] == 2
    assert valor_devido({"dados": {"valoresDevidos": [{"valor": 1.5}, {"valor": 2}]}}) == 3.5
    assert valor_devido({"dados": {"valorTotalDevido": "10.20"}}) == 10.2
    assert valor_devido({"dados": "x"}) is None
    txt = ("2.8) Total Geral da Empresa\nIRPJ CSLL COFINS PIS/Pasep INSS/CPP ICMS IPI ISS Total\n"
           "Total do Débito Exigível (R$)\n4,00 3,50 12,82 2,78 43,40 0,00 0,00 33,50 100,00\n")
    assert str(total_devido(txt)) == "100.00"
    assert total_devido("nada aqui") is None
    assert tomador_exterior(nfse()) is None
    assert tomador_exterior(nfse().replace("<CNPJ>45997418000153</CNPJ>", "<cNaoNIF>1</cNaoNIF>")) == ""


def test_folha_so_vai_com_atividade_sujeita_ao_fator_r(client, fake):
    """v0.17.5: com pró-labore/CPP gravados (Importar dados), empresa do Anexo III sem Fator R não manda a
    lista de folhas (o PGDAS-D recusa); empresa com Fator R manda."""
    fake.recusar_original = False
    login(client)
    eid = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora",
                                             "data_abertura": "2020-01-01", "anexo_padrao": "III"}).json()["id"]
    assert client.post(f"/api/empresas/{eid}/importar-xml",
                       files=[("arquivos", ("n.xml", nfse(comp="2026-10", valor="1000.00").encode(), "text/xml"))]).status_code == 200
    client.put(f"/api/empresas/{eid}/receitas-historicas",
               json=[{"competencia": "2026-09", "pro_labore": "1500.00", "cpp": "100.00"},
                     {"competencia": "2026-10", "pro_labore": "1500.00", "cpp": "100.00"}])
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    client.post(base)
    assert client.post(base + "/serpro", json={"transmitir": False}).status_code == 200, "sem Fator R"
    assert "folhasSalario" not in fake.enviadas[-1]

    e = client.get(f"/api/empresas/{eid}").json()
    client.put(f"/api/empresas/{eid}", json={**e, "fator_r": True})
    client.put(f"/api/empresas/{eid}/receitas-historicas",
               json=[{"competencia": f"{a}-{m:02d}", "pro_labore": "1500.00", "cpp": "100.00"}
                     for a, m in [(2025, x) for x in range(10, 13)] + [(2026, x) for x in range(1, 10)]])
    client.post(base)
    r = client.post(base + "/serpro", json={"transmitir": False})
    assert r.status_code == 200, r.text
    assert {"pa": 202610, "valor": 1600.0} in fake.enviadas[-1]["folhasSalario"]


def test_folha_obrigatoria_para_todas_a_partir_de_11_2026(client, fake):
    """v0.21.1: a partir do PA 11/2026 o PGDAS-D exige a folha (FS12) de todas as empresas, mesmo sem Fator R;
    os meses sem folha vão com 0,00."""
    fake.recusar_original = False
    login(client)
    eid = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Comércio",
                                             "data_abertura": "2020-01-01", "anexo_padrao": "III"}).json()["id"]
    assert client.post(f"/api/empresas/{eid}/importar-xml",
                       files=[("arquivos", ("n.xml", nfse(comp="2026-11", valor="1000.00").encode(), "text/xml"))]).status_code == 200
    base = f"/api/empresas/{eid}/apuracoes/2026-11"
    client.post(base)
    assert client.get(base + "/previa").json()["exige_folha"] is True
    # sem a folha dos meses, avisa antes de chamar o PGDAS-D
    r = client.post(base + "/serpro", json={"transmitir": False})
    assert r.status_code == 400 and "Falta informar a folha" in r.json()["detail"]
    meses = [(2025, 11), (2025, 12)] + [(2026, x) for x in range(1, 12)]
    client.put(f"/api/empresas/{eid}/receitas-historicas",
               json=[{"competencia": f"{a}-{m:02d}", "pro_labore": "1500.00" if m == 10 else "0", "cpp": "0"} for a, m in meses])
    client.post(base)
    r = client.post(base + "/serpro", json={"transmitir": False})
    assert r.status_code == 200, r.text
    fs = fake.enviadas[-1]["folhasSalario"]
    assert {"pa": 202610, "valor": 1500.0} in fs and {"pa": 202601, "valor": 0.0} in fs and len(fs) == 13
    # 10/2026 continua como antes: sem Fator R, sem a lista
    assert client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()["exige_folha"] is False
