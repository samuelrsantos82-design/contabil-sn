import io

from openpyxl import load_workbook

from tests.conftest import nfse
from tests.test_api import login


def _empresa(client):
    r = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora",
                                           "data_abertura": "2020-01-01"})
    return r.json()["id"]


def _importar(client, eid, notas, inicio=1):
    arquivos = [("arquivos", (f"n{i}.xml", nfse(chave=str(i), numero=num, comp=c, valor=v, ret=ret).encode(), "text/xml"))
                for i, (num, c, v, ret) in enumerate(notas, start=inicio)]
    assert client.post(f"/api/empresas/{eid}/importar-xml", files=arquivos).status_code == 200


def test_previa_auditoria_fechar_reabrir(client):
    login(client)
    eid = _empresa(client)
    _importar(client, eid, [("1", "2026-09", "10000.00", "1"), ("2", "2026-10", "6000.00", "1"),
                            ("5", "2026-10", "4000.00", "2")])
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    p = client.get(base + "/previa").json()
    assert p["rba"] == "20000.00"
    assert p["receitas"]["iss_retido"] == "4000.00" and p["receitas"]["servicos"] == "10000.00"
    aud = {a["id"]: a for a in p["auditoria"]}
    assert aud["quebra"]["status"] == "erro" and "3 a 4" in aud["quebra"]["detalhe"]
    assert aud["certificado"]["status"] == "erro"
    assert aud["iss_retido"]["detalhe"].startswith("1 nota")

    # fechar congela: nova nota não muda o valor até reabrir
    assert client.post(base + "/fechar").json()["fechada"] is True
    _importar(client, eid, [("3", "2026-10", "50000.00", "1")], inicio=10)
    p2 = client.get(base + "/previa").json()
    assert p2["calculo"]["receita_mes"] == "10000.00"
    assert client.post(base).status_code == 400  # salvar bloqueado
    assert client.post(base + "/reabrir").json()["fechada"] is False
    assert client.get(base + "/previa").json()["calculo"]["receita_mes"] == "60000.00"

    # ciência da quebra (nota 4 ainda falta)
    assert client.post(base + "/ciencia-quebra").json()["ciencia_quebra"] is True
    aud = {a["id"]: a for a in client.get(base + "/previa").json()["auditoria"]}
    assert aud["quebra"]["status"] == "atencao"


def test_transmitir_exige_ciencia_da_quebra(client):
    login(client)
    eid = _empresa(client)
    _importar(client, eid, [("1", "2026-09", "1000.00", "1"), ("3", "2026-10", "1000.00", "1")])
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    client.post(base)
    r = client.post(base + "/serpro", json={"transmitir": True, "confirmo": True})
    assert r.status_code == 400 and "quebra de sequência" in r.json()["detail"]


def test_relatorio_conferencia_excel(client):
    login(client)
    eid = _empresa(client)
    _importar(client, eid, [("1", "2026-10", "6000.00", "1"), ("2", "2026-10", "4000.00", "2")])
    r = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/conferencia")
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames == ["Resumo", "Notas apuradas", "Notas não apuradas", "Auditoria"]
    ws = wb["Notas apuradas"]
    total = [c.value for c in ws[ws.max_row]]
    assert total[0] == "Total" and total[8] == 10000.0
    prev = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()
    assert abs(total[-1] - float(prev["calculo"]["valor_das"])) < 0.05


def test_lote(client):
    login(client)
    eid = _empresa(client)
    _importar(client, eid, [("1", "2026-10", "1000.00", "1")])
    r = client.post("/api/esteira/apuracoes/lote", json={"competencia": "2026-10", "empresas": [eid, 999], "operacao": "fechar"})
    d = r.json()
    assert d["ok"] == 1 and d["erro"] == 1
    linhas = client.get("/api/esteira/apuracoes", params={"competencia": "2026-10"}).json()
    assert linhas[0]["fechada"] is True and linhas[0]["situacao"] == "rascunho"
    assert client.post("/api/esteira/apuracoes/lote", json={"competencia": "2026-10", "empresas": [eid], "operacao": "x"}).status_code == 400
