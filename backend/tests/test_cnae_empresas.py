import io
from datetime import date

from openpyxl import Workbook, load_workbook

from app.services import analista, ibge_cnae, opencnpj
from tests.test_api import login


def test_interpretar_opencnpj():
    js = {"razao_social": "EMPRESA X LTDA", "nome_fantasia": "X", "data_inicio_atividade": "2019-05-02",
          "municipio": "UBERLANDIA", "uf": "MG", "cnae_principal": "6920601",
          "cnaes_secundarios": ["7020400", "8219999"],
          "cnaes": [{"codigo": "6920601", "descricao": "Atividades de contabilidade", "is_principal": True},
                    {"codigo": "7020400", "descricao": "Consultoria em gestão", "is_principal": False}]}
    d = opencnpj.interpretar(js, "11222333000181")
    assert d.razao_social == "EMPRESA X LTDA" and d.data_inicio == date(2019, 5, 2)
    cn = {c: (desc, p) for c, desc, p in d.cnaes}
    assert cn["6920601"] == ("Atividades de contabilidade", True)
    assert cn["7020400"][1] is False and "8219999" in cn


def test_interpretar_opencnpj_formato_objeto():
    js = {"razao_social": "Y", "data_inicio_atividade": "20200110",
          "cnae_principal": {"codigo": "47.81-4-00", "descricao": "Comércio varejista de vestuário"}}
    d = opencnpj.interpretar(js, "1")
    assert d.cnaes == [("4781400", "Comércio varejista de vestuário", True)]
    assert d.data_inicio == date(2020, 1, 10)


def test_ibge():
    item = {"id": "6201501", "descricao": "DESENVOLVIMENTO DE PROGRAMAS",
            "classe": {"grupo": {"divisao": {"secao": {"id": "J", "descricao": "INFORMAÇÃO E COMUNICAÇÃO"}}}}}
    assert ibge_cnae.interpretar([item]) == [("6201501", "DESENVOLVIMENTO DE PROGRAMAS", "J - INFORMAÇÃO E COMUNICAÇÃO")]
    assert ibge_cnae.formatar("6201501") == "6201-5/01"


def _dados_falsos(cnpj, cliente=None):
    return opencnpj.DadosCnpj(cnpj=cnpj, razao_social=f"EMPRESA {cnpj[:4]}", data_inicio=date(2020, 1, 1),
                              municipio="UBERLANDIA", uf="MG",
                              cnaes=[("6920601", "Contabilidade", True), ("7020400", "Consultoria", False)])


def test_importar_exportar_excel(client, monkeypatch):
    login(client)
    monkeypatch.setattr(opencnpj, "consultar", _dados_falsos)
    monkeypatch.setattr("app.routers.empresas.time.sleep", lambda s: None)
    r = client.get("/api/empresas/excel/modelo")
    assert r.status_code == 200
    wb = Workbook()
    ws = wb.active
    ws.append(["Código", "CNPJ"])
    ws.append([1, "11.222.333/0001-81"])
    ws.append(["002", 45997418000153])
    ws.append(["003", "123"])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/empresas/excel/importar", files={"arquivo": ("e.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    assert r.json()["resumo"] == {"criada": 2, "atualizada": 0, "pendente": 0, "erro": 1}
    emp = client.get("/api/empresas").json()
    assert {e["codigo"] for e in emp} == {"1", "002"}
    assert emp[0]["cnaes"][0]["principal"] is True and len(emp[0]["cnaes"]) == 2

    # classificação manual do CNAE principal reflete no anexo das empresas
    r = client.patch("/api/cnaes/6920601", json={"situacao": "permitido", "anexo": "III", "fator_r": False})
    assert r.json()["origem"] == "manual"
    assert {e["anexo_padrao"] for e in client.get("/api/empresas").json()} == {"III"}
    client.patch("/api/cnaes/6920601", json={"situacao": "permitido", "anexo": "V", "fator_r": True})
    assert all(e["fator_r"] and e["anexo_padrao"] == "V" for e in client.get("/api/empresas").json())

    x = client.get("/api/empresas/excel/exportar")
    ws = load_workbook(io.BytesIO(x.content)).active
    cab = [c.value for c in ws[1]]
    assert cab[:3] == ["Código", "CNPJ", "Razão Social"] and "CNAE Principal" in cab and cab.count("Fator R") == 2
    linha = [c.value for c in ws[2]]
    assert linha[cab.index("CNAE Principal")].startswith("6920-6/01")
    assert linha[cab.index("CNAE Principal") + 1] == "Sim"

    lista = client.get("/api/cnaes", params={"filtro": "minhas"}).json()
    assert lista["total"] == 2 and lista["itens"][0]["empresas"] == 2


def test_anexo_manual_nao_e_sobrescrito(client, monkeypatch):
    login(client)
    r = client.post("/api/empresas", json={"cnpj": "11222333000181", "razao_social": "A", "anexo_padrao": "I",
                                           "anexo_manual": True,
                                           "cnaes": [{"codigo": "6920601", "descricao": "Contab", "principal": True}]})
    eid = r.json()["id"]
    client.patch("/api/cnaes/6920601", json={"situacao": "permitido", "anexo": "III"})
    assert client.get(f"/api/empresas/{eid}").json()["anexo_padrao"] == "I"


class _Resp:
    def __init__(self, itens):
        self.stop_reason = "end_turn"
        self.parsed_output = analista.Resposta(itens=itens)


class _ClienteFalso:
    def __init__(self):
        self.beta = self
        self.messages = self
        self.chamadas = []

    def parse(self, **kw):
        self.chamadas.append(kw)
        cods = [l.split(" - ")[0] for l in kw["messages"][0]["content"].splitlines()[1:]]
        return _Resp([analista.Classificacao(codigo=c, situacao="permitido", anexo="III", fator_r=False,
                                             justificativa="LC 123") for c in cods])


def test_analista_classifica(client, monkeypatch):
    login(client)
    falso = _ClienteFalso()
    original = analista.classificar
    monkeypatch.setattr(analista, "classificar", lambda pares, api_key=None: original(pares, cliente=falso))
    client.post("/api/empresas", json={"cnpj": "11222333000181", "razao_social": "A",
                                       "cnaes": [{"codigo": "6920601", "descricao": "Contab", "principal": True}]})
    assert client.post("/api/cnaes/analista", json={}).status_code == 400  # sem chave
    client.put("/api/sistema/analista", json={"api_key": "sk-ant-teste"})
    assert client.get("/api/sistema/analista").json() == {"configurado": True, "final": "este"}
    r = client.post("/api/cnaes/analista", json={"escopo": "minhas"})
    assert r.status_code == 200, r.text
    import time
    for _ in range(50):
        st = client.get("/api/cnaes/analista/status").json()
        if not st["rodando"]:
            break
        time.sleep(0.05)
    assert st["feitos"] == 1 and st["erros"] == []
    c = client.get("/api/cnaes", params={"busca": "6920"}).json()["itens"][0]
    assert c["origem"] == "analista" and c["anexo"] == "III"
    assert falso.chamadas[0]["model"] == "claude-opus-5-5"
    assert client.get("/api/empresas").json()[0]["anexo_padrao"] == "III"


def test_migracao_adiciona_colunas(tmp_path, monkeypatch):
    import sqlite3
    banco = tmp_path / "contabil.db"
    con = sqlite3.connect(banco)
    con.execute("CREATE TABLE empresas (id INTEGER PRIMARY KEY, cnpj VARCHAR(14), razao_social VARCHAR(200), "
                "anexo_padrao VARCHAR(3), fator_r BOOLEAN, ultimo_nsu INTEGER, ativa BOOLEAN)")
    con.execute("INSERT INTO empresas VALUES (1, '11222333000181', 'ANTIGA', 'III', 0, 0, 1)")
    con.commit()
    con.close()
    monkeypatch.setenv("CONTABIL_DATA_DIR", str(tmp_path))
    from app import db
    from app.config import get_settings
    get_settings.cache_clear()
    db.reset_engine()
    db.init_db()
    cols = {r[1] for r in sqlite3.connect(banco).execute("PRAGMA table_info(empresas)")}
    assert {"codigo", "anexo_manual", "dados_cnpj_em"} <= cols
    assert sqlite3.connect(banco).execute("SELECT razao_social, anexo_manual FROM empresas").fetchone() == ("ANTIGA", 0)
    db.reset_engine()
    get_settings.cache_clear()
