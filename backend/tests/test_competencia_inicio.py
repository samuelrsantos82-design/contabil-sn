"""v0.12.0: Competência início (antigo "Cliente desde") filtra as empresas nas telas com competência."""
import io
import sqlite3

from openpyxl import Workbook

from app.services import opencnpj, planilhas
from tests.test_api import login


def _empresa(client, cnpj, nome, comp, codigo=None):
    corpo = {"cnpj": cnpj, "razao_social": nome, "codigo": codigo, "data_abertura": "2020-01-01"}
    if comp is not None:
        corpo["competencia_inicio"] = comp
    return client.post("/api/empresas", json=corpo)


def _ids(lista, chave="empresa_id"):
    return {x[chave] for x in lista}


def test_obrigatoria_para_empresa_nova_e_formato_mes_ano(client):
    login(client)
    r = _empresa(client, "11222333000181", "A", None)
    assert r.status_code == 400 and "Competência início" in r.json()["detail"]
    assert _empresa(client, "11222333000181", "A", "13/2025").status_code == 422
    r = _empresa(client, "11222333000181", "A", "03/2025")
    assert r.status_code == 200 and r.json()["competencia_inicio"] == "2025-03"
    eid = r.json()["id"]
    # data completa vira o mês
    e = client.put(f"/api/empresas/{eid}", json={"cnpj": "11222333000181", "razao_social": "A",
                                                 "competencia_inicio": "2025-04-17"}).json()
    assert e["competencia_inicio"] == "2025-04"


def test_telas_so_listam_quem_ja_era_cliente(client):
    login(client)
    antiga = _empresa(client, "11222333000181", "ANTIGA", "2026-01").json()["id"]
    nova = _empresa(client, "45997418000153", "NOVA", "2026-10").json()["id"]
    for comp, esperado in (("2026-09", {antiga}), ("2026-10", {antiga, nova}), ("2026-11", {antiga, nova})):
        assert _ids(client.get(f"/api/esteira?competencia={comp}").json()["cartoes"]) == esperado, comp
        assert _ids(client.get(f"/api/esteira/apuracoes?competencia={comp}").json()) == esperado
        assert _ids(client.get(f"/api/esocial?competencia={comp}").json()["empresas"]) == esperado
        alertas = client.get(f"/api/analise/alertas?competencia={comp}").json()["alertas"]
        assert nova not in _ids(alertas) or comp >= "2026-10"
    # Radar anual: a empresa nova só tem linhas a partir de outubro
    linhas = client.get("/api/radar-pgdas?ano=2026").json()["linhas"]
    assert sorted(l["competencia"] for l in linhas if l["empresa_id"] == nova)[0] == "2026-10"
    assert sorted(l["competencia"] for l in linhas if l["empresa_id"] == antiga)[0] == "2026-01"
    # lote recusa a empresa antes da Competência início
    r = client.post("/api/esteira/apuracoes/lote", json={"competencia": "2026-09", "empresas": [nova], "operacao": "salvar"}).json()
    assert r["erro"] == 1 and "Competência início" in r["resultados"][0]["mensagem"]


def test_planilha_le_competencia_inicio():
    assert planilhas.competencia_celula("03/2024").isoformat() == "2024-03-01"
    assert planilhas.competencia_celula("2024-3").isoformat() == "2024-03-01"
    assert planilhas.competencia_celula("15/03/2024").isoformat() == "2024-03-01"
    assert planilhas.competencia_celula(None) is None


def test_importar_excel_exige_competencia_para_nova(client, monkeypatch):
    login(client)
    dados = opencnpj.DadosCnpj(cnpj="11222333000181", razao_social="IMPORTADA LTDA", nome_fantasia=None,
                               data_inicio=None, municipio="SAO PAULO", uf="SP", cnaes=[])
    monkeypatch.setattr(opencnpj, "consultar", lambda *a, **k: dados)
    monkeypatch.setattr("app.routers.empresas.time.sleep", lambda s: None)
    wb = Workbook()
    ws = wb.active
    ws.append(["Código", "CNPJ", "Competência início"])
    ws.append(["1", "11.222.333/0001-81", None])
    ws.append(["2", "45.997.418/0001-53", "05/2025"])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/empresas/excel/importar",
                    files={"arquivo": ("e.xlsx", buf.getvalue(), "application/octet-stream")}).json()
    st = {l["cnpj"]: l for l in r["linhas"]}
    assert st["11222333000181"]["status"] == "erro" and "Competência início" in st["11222333000181"]["mensagem"]
    assert st["45997418000153"]["status"] == "criada"
    e = client.get(f"/api/empresas/{st['45997418000153']['empresa_id']}").json()
    assert e["competencia_inicio"] == "2025-05"


def test_migracao_cliente_desde_vira_competencia(tmp_path, monkeypatch):
    banco = tmp_path / "contabil.db"
    con = sqlite3.connect(banco)
    con.execute("CREATE TABLE empresas (id INTEGER PRIMARY KEY, cnpj VARCHAR(14), razao_social VARCHAR(200), "
                "anexo_padrao VARCHAR(3), fator_r BOOLEAN, ultimo_nsu INTEGER, ativa BOOLEAN, cliente_desde DATE)")
    con.execute("INSERT INTO empresas VALUES (1, '11222333000181', 'COM DATA', 'III', 0, 0, 1, '2024-03-15')")
    con.execute("INSERT INTO empresas VALUES (2, '45997418000153', 'SEM DATA', 'III', 0, 0, 1, NULL)")
    con.commit()
    con.close()
    monkeypatch.setenv("CONTABIL_DATA_DIR", str(tmp_path))
    from app import db
    from app.config import get_settings
    get_settings.cache_clear()
    db.reset_engine()
    db.init_db()
    con = sqlite3.connect(banco)
    assert con.execute("SELECT id, competencia_inicio FROM empresas ORDER BY id").fetchall() == [(1, "2024-03-01"), (2, None)]
    con.execute("UPDATE empresas SET competencia_inicio = NULL WHERE id = 1")
    con.commit()
    db.reset_engine()
    db.init_db()  # rodar de novo não refaz a migração
    assert con.execute("SELECT competencia_inicio FROM empresas WHERE id = 1").fetchone() == (None,)
    db.reset_engine()
    get_settings.cache_clear()
