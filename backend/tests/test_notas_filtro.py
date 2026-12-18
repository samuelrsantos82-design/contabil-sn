"""v0.17.6: Notas Fiscais com filtro por datas, exportar em Excel, PDF da nota e lote de XML."""
import io
import zipfile

from openpyxl import load_workbook

from tests.conftest import nfse
from tests.test_api import login


def _empresa(client, cnpj="11.222.333/0001-81", nome="Prestadora"):
    return client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": cnpj, "razao_social": nome,
                                              "data_abertura": "2020-01-01"}).json()["id"]


def test_filtro_datas_exportar_pdf_e_lote(client):
    login(client)
    eid = _empresa(client)
    arq = [("arquivos", (f"n{i}.xml", nfse(chave=str(i), numero=str(i), comp=c, valor=v).encode(), "text/xml"))
           for i, (c, v) in enumerate([("2026-08", "100.00"), ("2026-09", "200.00"), ("2026-10", "300.00")], start=1)]
    assert client.post(f"/api/empresas/{eid}/importar-xml", files=arq).status_code == 200

    # dhEmi = dia 10 às 09:00 de Brasília (até 23:59 do dia fim entra)
    r = client.get(f"/api/empresas/{eid}/notas", params={"inicio": "2026-09-10", "fim": "2026-10-10", "tipo": "emitida"}).json()
    assert sorted(n["numero"] for n in r["notas"]) == ["2", "3"] and r["totais"]["valor_servico"] == "500.00"
    r = client.get(f"/api/empresas/{eid}/notas", params={"inicio": "2026-09-11", "tipo": "emitida"}).json()
    assert [n["numero"] for n in r["notas"]] == ["3"]
    r = client.get(f"/api/empresas/{eid}/notas", params={"fim": "2026-09-09"}).json()
    assert [n["numero"] for n in r["notas"]] == ["1"]
    assert client.get(f"/api/empresas/{eid}/notas", params={"inicio": "2026-10-01", "fim": "2026-09-01"}).status_code == 400
    # sem datas continua pela competência
    assert len(client.get(f"/api/empresas/{eid}/notas", params={"competencia": "2026-09"}).json()["notas"]) == 1

    x = client.get(f"/api/empresas/{eid}/notas/exportar", params={"inicio": "2026-08-01", "fim": "2026-10-31", "tipo": "emitida"})
    assert x.status_code == 200
    ws = load_workbook(io.BytesIO(x.content)).active
    assert ws["A1"].value == "Empresa" and ws.max_row == 4 and ws["J2"].value == 300.0
    assert ws["D2"].value.hour == 9  # horário do XML (Brasília)

    nid = r["notas"][0]["id"]
    p = client.get(f"/api/notas/{nid}/pdf")
    assert p.status_code == 200 and p.content[:4] == b"%PDF"

    z = client.get(f"/api/empresas/{eid}/notas/lote-xml", params={"inicio": "2026-09-01", "fim": "2026-10-31"})
    nomes = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert len(nomes) == 2 and all(n.endswith(".xml") and "/" not in n for n in nomes)


def test_lote_de_varias_empresas_em_pastas(client):
    login(client)
    a = _empresa(client)
    b = _empresa(client, "45.997.418/0001-53", "Outra")
    client.post(f"/api/empresas/{a}/importar-xml", files=[("arquivos", ("a.xml", nfse(chave="1").encode(), "text/xml"))])
    client.post(f"/api/empresas/{b}/importar-xml", files=[("arquivos", ("b.xml", nfse(chave="2", prest="45997418000153", toma="11222333000181").encode(), "text/xml"))])
    z = client.get("/api/empresas/0/notas/lote-xml", params={"competencia": "2026-10", "empresas": f"{a},{b}"})
    nomes = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert len(nomes) == 2 and len({n.split("/")[0] for n in nomes}) == 2, nomes
