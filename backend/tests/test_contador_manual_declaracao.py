from tests.conftest import nfse
from tests.test_api import login
from app.services import opencnpj


def _empresa(client, **extra):
    r = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora",
                                           "data_abertura": "2020-01-01", "municipio": "SAO PAULO", "uf": "SP", **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_contador_cadastro_e_padrao(client):
    login(client)
    e = _empresa(client)
    assert e["contador_id"] is None
    assert client.post("/api/contadores", json={"nome": "Ana", "cpf": "111.111.111-11"}).status_code == 422
    r = client.post("/api/contadores", json={"codigo": "1", "nome": "Ana  Souza", "cpf": "529.982.247-25", "crc": "sp-123456/o-7"})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["nome"] == "Ana Souza" and c["cpf"] == "52998224725" and c["crc"] == "SP-123456/O-7"
    # o primeiro contador vira o responsável das empresas sem contador
    assert client.get(f"/api/empresas/{e['id']}").json()["contador"]["nome"] == "Ana Souza"
    # empresa nova recebe o único contador por padrão
    e2 = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "45.997.418/0001-53", "razao_social": "Outra"}).json()
    assert e2["contador_id"] == c["id"]
    assert client.post("/api/contadores", json={"nome": "Ana 2", "cpf": "52998224725"}).status_code == 400
    lista = client.get("/api/contadores").json()
    assert lista[0]["empresas"] == 2
    assert client.delete(f"/api/contadores/{c['id']}").status_code == 200
    assert client.get(f"/api/empresas/{e['id']}").json()["contador_id"] is None


def test_endereco_completo_e_consulta_cnpj():
    d = opencnpj.interpretar({
        "razao_social": "X LTDA", "tipo_logradouro": "RUA", "logradouro": "DAS FLORES", "numero": "123",
        "complemento": "SALA   4", "bairro": "CENTRO", "cep": "01001-000", "municipio": "SAO PAULO", "uf": "SP",
        "QSA": [{"nome_socio": "JOAO", "qualificacao_socio": "Sócio"},
                {"nome_socio": "MARIA", "qualificacao_socio": "Sócio-Administrador"}]}, "11222333000181")
    assert d.logradouro == "RUA DAS FLORES" and d.complemento == "SALA 4" and d.cep == "01001000"
    assert d.responsavel_legal == "MARIA" and len(d.socios) == 2


def test_empresa_endereco(client):
    login(client)
    e = _empresa(client, logradouro="RUA DAS FLORES", numero="123", complemento="SALA 4", bairro="CENTRO",
                 cep="01001000", responsavel_legal="MARIA")
    assert e["endereco_completo"] == "RUA DAS FLORES, 123 - SALA 4 - CENTRO - SAO PAULO/SP - CEP 01001-000"
    assert e["responsavel_legal"] == "MARIA"


def test_notas_manuais(client):
    login(client)
    eid = _empresa(client)["id"]
    texto = ("Número\tData\tCNPJ\tServiço\tValor\n"
             "101\t05/10/2026\t45.997.418/0001-53\tConsultoria\t1.500,00\n"
             "102\t2026-10-06\t45997418000153\tSuporte\t250.5\n"
             "102\t06/10/2026\t45997418000150\t\tabc\n"
             "x\t31/02/2026\t\tTeste\t-1\n")
    r = client.post(f"/api/empresas/{eid}/notas-manuais/validar", json={"texto": texto})
    d = r.json()
    assert d["validas"] == 2 and d["com_erro"] == 2 and d["total"] == "1750.50"
    erros = d["linhas"][2]["erros"]
    assert "número repetido na planilha" in erros and "CNPJ/CPF do tomador inválido" in erros
    assert "descrição do serviço vazia" in erros and "valor inválido" in erros
    assert len(d["linhas"][3]["erros"]) == 4
    # com erros não importa nada
    assert client.post(f"/api/empresas/{eid}/notas-manuais", json={"texto": texto}).status_code == 400
    ok = "\n".join(texto.split("\n")[:3])
    r = client.post(f"/api/empresas/{eid}/notas-manuais", json={"texto": ok})
    assert r.json() == {"importadas": 2, "total": "1750.50"}
    notas = client.get(f"/api/empresas/{eid}/notas", params={"competencia": "2026-10"}).json()
    assert notas["totais"]["valor_servico"] == "1750.50" and all(n["manual"] for n in notas["notas"])
    # repetir acusa nota existente
    d = client.post(f"/api/empresas/{eid}/notas-manuais/validar", json={"texto": ok}).json()
    assert d["validas"] == 0 and "nota já existe no sistema" in d["linhas"][0]["erros"]
    # entra na apuração
    p = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()
    assert p["calculo"]["receita_mes"] == "1750.50"
    nid = notas["notas"][0]["id"]
    assert client.get(f"/api/notas/{nid}/xml").status_code == 404
    assert client.delete(f"/api/notas/{nid}").status_code == 200


def test_declaracao_faturamento_pdf(client):
    login(client)
    eid = _empresa(client, responsavel_legal="MARIA")["id"]
    client.post("/api/contadores", json={"nome": "Ana Souza", "crc": "SP-1"})
    arquivos = [("arquivos", ("n.xml", nfse(chave="1", numero="1", comp="2026-10", valor="5000.00").encode(), "text/xml"))]
    client.post(f"/api/empresas/{eid}/importar-xml", files=arquivos)
    r = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/declaracao-faturamento")
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    from pypdf import PdfReader
    import io
    texto = PdfReader(io.BytesIO(r.content)).pages[0].extract_text()
    assert "Outubro" in texto and "R$ 5.000,00" in texto and "Novembro" in texto  # nov/2025 a out/2026
    assert "MARIA" in texto and "Ana Souza" in texto and "CRC nº SP-1" in texto and "Sao Paulo/SP" in texto
