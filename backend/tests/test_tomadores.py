"""v0.8.0: cadastro de tomadores e CPF do responsável legal na declaração de faturamento."""
import io
import sqlite3

from tests.conftest import nfse
from tests.test_api import login
from tests.test_quadro_societario import PF

END_TOMA = ("<end><endNac><cMun>3170206</cMun><CEP>38400100</CEP></endNac>"
            "<xLgr>Av. Afonso Pena</xLgr><nro>100</nro><xBairro>Centro</xBairro></end>")


def _empresa(client, **extra):
    r = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora",
                                           "municipio": "SAO PAULO", "uf": "SP", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _importar(client, eid, *xmls):
    arqs = [("arquivos", (f"n{i}.xml", x.encode(), "text/xml")) for i, x in enumerate(xmls)]
    r = client.post(f"/api/empresas/{eid}/importar-xml", files=arqs)
    assert r.status_code == 200, r.text
    return r.json()


def test_tomador_padrao_codigo_1(client):
    login(client)
    lista = client.get("/api/tomadores").json()
    assert len(lista) == 1
    t = lista[0]
    assert t["codigo"] == 1 and t["documento"] == "00000000000100" and t["nome"] == "Tomador Padrão"
    assert t["cep"] == "00000000" and t["logradouro"] == "Rua Padrao" and t["municipio"] == "Uberlândia"
    assert t["uf"] == "MG" and t["pais"] == "Brasil" and t["padrao"] is True
    assert client.delete(f"/api/tomadores/{t['id']}").status_code == 400


def test_importar_xml_cadastra_sem_duplicar(client):
    login(client)
    eid = _empresa(client)["id"]
    com_end = nfse(chave="1", numero="1").replace("<xNome>CLIENTE SA</xNome>", "<xNome>CLIENTE SA</xNome>" + END_TOMA)
    _importar(client, eid, com_end, nfse(chave="2", numero="2"),
              nfse(chave="3", numero="3", toma="52998224725").replace("<CNPJ>52998224725</CNPJ>", "<CPF>52998224725</CPF>"))
    lista = client.get("/api/tomadores").json()
    assert [t["codigo"] for t in lista] == [1, 2, 3]
    cli = lista[1]
    assert cli["documento"] == "45997418000153" and cli["nome"] == "CLIENTE SA" and cli["notas"] == 2
    assert cli["cep"] == "38400100" and cli["municipio"] == "Uberlândia" and cli["uf"] == "MG"
    assert cli["logradouro"] == "Av. Afonso Pena, 100 - Centro" and cli["pais"] == "Brasil"
    assert lista[2]["documento"] == "52998224725"
    # importar de novo não duplica
    _importar(client, eid, nfse(chave="4", numero="4"))
    assert len(client.get("/api/tomadores").json()) == 3
    # notas recebidas (empresa é a tomadora) não viram tomador
    _importar(client, eid, nfse(chave="5", numero="5", prest="45997418000153", toma="11222333000181"))
    assert len(client.get("/api/tomadores").json()) == 3


def test_cadastro_manual(client):
    login(client)
    r = client.post("/api/tomadores", json={"documento": "45.997.418/0001-53", "nome": " Cliente  X ", "cep": "38400-100",
                                            "logradouro": "Rua A", "municipio": "Uberlandia", "uf": "mg", "pais": "Brasil"})
    assert r.status_code == 200, r.text
    t = r.json()
    assert t["codigo"] == 2 and t["nome"] == "Cliente X" and t["uf"] == "MG" and t["cep"] == "38400100"
    assert client.post("/api/tomadores", json={"documento": "45997418000153", "nome": "Outro"}).status_code == 400
    assert client.post("/api/tomadores", json={"documento": "45997418000154", "nome": "Outro"}).status_code == 400
    r = client.put(f"/api/tomadores/{t['id']}", json={**t, "nome": "Cliente Y"})
    assert r.status_code == 200 and r.json()["nome"] == "Cliente Y" and r.json()["codigo"] == 2
    assert client.delete(f"/api/tomadores/{t['id']}").status_code == 200
    # o código não é reaproveitado de forma a repetir: o próximo é o maior + 1
    t3 = client.post("/api/tomadores", json={"documento": "52998224725", "nome": "Pessoa"}).json()
    assert t3["codigo"] == 2


def test_migracao_cadastra_tomadores_das_notas_ja_importadas(client, tmp_path):
    """Base da v0.7.0 (sem a tabela de tomadores): ao atualizar, os tomadores das notas viram cadastro."""
    login(client)
    eid = _empresa(client)["id"]
    _importar(client, eid, nfse(chave="1", numero="1"))
    from app import db
    from app.main import app
    from fastapi.testclient import TestClient
    caminho = next(tmp_path.rglob("*.db"))
    db.reset_engine()
    con = sqlite3.connect(caminho)
    con.execute("DROP TABLE tomadores")
    con.commit()
    con.close()
    with TestClient(app) as c2:
        login_ok = c2.post("/api/auth/login", json={"email": "admin@teste.com", "senha": "senha12345"})
        assert login_ok.status_code == 200, login_ok.text
        lista = c2.get("/api/tomadores").json()
    assert [(t["codigo"], t["documento"]) for t in lista] == [(1, "00000000000100"), (2, "45997418000153")]


def test_declaracao_com_cpf_do_responsavel(client):
    login(client)
    socios = [{**PF, "cpf": "529.982.247-25", "nome": "Joao", "responsavel_legal": False, "valor_cotas": 4000},
              {**PF, "cpf": "111.444.777-35", "nome": "Maria Souza", "responsavel_legal": True, "valor_cotas": 6000}]
    eid = _empresa(client, socios=socios, capital_social=10000)["id"]
    _importar(client, eid, nfse(chave="1", numero="1", valor="5000.00"))
    r = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/declaracao-faturamento")
    assert r.status_code == 200
    from pypdf import PdfReader
    texto = PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
    assert "Maria Souza" in texto and "CPF 111.444.777-35" in texto and "529.982.247-25" not in texto
