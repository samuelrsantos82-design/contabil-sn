"""v0.19.1: tabela cTribNac da NFS-e e descrição oficial em Serviço e Notas Fiscais."""
import io

from openpyxl import Workbook

from tests.test_api import login
from tests.test_servicos import _empresa, _xml


def test_tabela_embutida_busca_e_consulta(client):
    login(client)
    r = client.get("/api/ctribnac").json()
    assert r["total"] >= 330 and r["importados"] == 0
    assert client.get("/api/ctribnac", params={"busca": "01.07"}).json()["itens"][0]["codigo"] == "010701"
    achados = client.get("/api/ctribnac", params={"busca": "suporte técnico"}).json()["itens"]
    assert any(i["codigo"] == "010701" for i in achados)
    c = client.get("/api/ctribnac/01.01.01").json()
    assert c["descricao"] == "Análise e desenvolvimento de sistemas." and c["incidencia_texto"] == "Estabelecimento do prestador"
    assert client.get("/api/ctribnac/999999").status_code == 404


def test_servico_e_nota_usam_descricao_oficial(client):
    login(client)
    eid = _empresa(client)["id"]
    arq = [("arquivos", ("1.xml", _xml("1", "172001", "500.00", desc="texto livre da nota").encode(), "text/xml"))]
    assert client.post(f"/api/empresas/{eid}/importar-xml", files=arq).json()["nova"] == 1
    s = client.get("/api/servicos").json()["servicos"][0]
    assert s["descricao"] == "Consultoria e assessoria econômica ou financeira."
    n = client.get(f"/api/empresas/{eid}/notas", params={"competencia": "2026-10"}).json()["notas"][0]
    assert n["descricao_servico"] == "Consultoria e assessoria econômica ou financeira."
    assert n["descricao_nf"] == "texto livre da nota" and n["descricao_oficial"] is True

    # cadastro manual: a descrição vem da tabela; código fora da tabela exige descrição
    r = client.post("/api/servicos", json={"codigo_tributacao": "01.01.01", "descricao": "qualquer"})
    assert r.status_code == 200 and r.json()["descricao"] == "Análise e desenvolvimento de sistemas."
    assert client.post("/api/servicos", json={"codigo_tributacao": "98.76.54"}).status_code == 400
    r = client.post("/api/servicos", json={"codigo_tributacao": "98.76.54", "descricao": "Serviço local"})
    assert r.status_code == 200 and r.json()["descricao_oficial"] is False


def test_importar_planilha_oficial(client):
    login(client)
    eid = _empresa(client)["id"]
    client.post(f"/api/empresas/{eid}/importar-xml",
                files=[("arquivos", ("1.xml", _xml("1", "010101", "100.00").encode(), "text/xml"))])
    wb = Workbook()
    ws = wb.active
    ws.append(["Item LC 116", "Código de Tributação Nacional", "Descrição", "Incidência"])
    ws.append(["01.01", "01.01.01", "Análise e desenvolvimento de sistemas (nova redação).", "EP"])
    ws.append(["98.76", "98.76.54", "Serviço criado na tabela nova.", "LP"])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/ctribnac/importar", files={"arquivo": ("tabela.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    assert r.json() == {"lidos": 2, "novos": 1, "alterados": 1, "servicos_atualizados": 1}
    assert client.get("/api/servicos").json()["servicos"][0]["descricao"].endswith("(nova redação).")
    assert client.get("/api/ctribnac/987654").json()["incidencia"] == "LP"
    ruim = client.post("/api/ctribnac/importar", files={"arquivo": ("x.csv", b"a;b\n1;2\n", "text/csv")})
    assert ruim.status_code == 400
