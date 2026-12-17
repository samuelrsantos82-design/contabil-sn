"""v0.7.0: cadastro em abas (novos campos, quadro societário e migração do responsável legal)."""
import sqlite3
from decimal import Decimal

from app.services import opencnpj
from tests.test_api import login

PF = {"cep": "01310-100", "uf": "SP", "pais": "Brasil", "data_nascimento": "1980-05-20", "estado_civil": "Casado(a)",
      "raca_cor": "Parda", "grau_instrucao": "Ensino Superior completo"}
BASE = {"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora", "municipio": "SAO PAULO", "uf": "SP"}


def _post(client, **extra):
    return client.post("/api/empresas", json={**BASE, **extra})


def test_interpretar_campos_novos():
    d = opencnpj.interpretar({
        "razao_social": "X LTDA", "email": "CONTATO@X.COM.BR", "natureza_juridica": "Sociedade Empresária Limitada",
        "capital_social": "10000,00",
        "telefones": [{"ddd": "11", "numero": "37971128", "is_fax": True}, {"ddd": "11", "numero": "23958400", "is_fax": False}],
        "QSA": [{"nome_socio": "JOAO", "qualificacao_socio": "Sócio", "cnpj_cpf_socio": "***133807**"},
                {"nome_socio": "MARIA", "qualificacao_socio": "Sócio-Administrador", "cnpj_cpf_socio": "***222333**"}]},
        "11222333000181")
    assert d.telefone == "(11) 2395-8400 / (11) 3797-1128"
    assert d.email == "contato@x.com.br" and d.natureza_juridica.startswith("Sociedade")
    assert d.capital_social == Decimal("10000.00")
    assert d.socios[0]["cpf"] is None and d.socios[0]["cpf_parcial"] == "***133807**"


def test_campos_novos_e_quadro(client):
    login(client)
    socios = [{**PF, "cpf": "529.982.247-25", "nome": "Joao", "responsavel_legal": False, "valor_cotas": 4000,
               "logradouro": "Avenida Paulista", "numero": "1000", "municipio": "São Paulo"},
              {**PF, "nome": "Maria", "responsavel_legal": True, "valor_cotas": 6000}]
    r = _post(client, telefone="(11) 2395-8400", email="a@b.com", natureza_juridica="LTDA", competencia_inicio="2024-03",
              ativa=False, capital_social=10000, observacao="Cliente indicado", socios=socios)
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["telefone"] == "(11) 2395-8400" and e["competencia_inicio"] == "2024-03" and e["ativa"] is False
    assert e["observacao"] == "Cliente indicado" and float(e["capital_social"]) == 10000
    assert [s["nome"] for s in e["socios"]] == ["Joao", "Maria"] and e["socios"][0]["cpf"] == "52998224725"
    assert e["socios"][0]["cep"] == "01310100" and e["socios"][0]["data_nascimento"] == "1980-05-20"
    assert e["socios"][0]["municipio"] == "São Paulo" and e["socios"][1]["estado_civil"] == "Casado(a)"
    assert e["responsavel_legal"] == "Maria"  # a declaração de faturamento continua usando este campo

    # sem mandar sócios, o quadro não é mexido
    r = client.put(f"/api/empresas/{e['id']}", json={**BASE, "capital_social": 10000})
    assert r.status_code == 200 and len(r.json()["socios"]) == 2


def test_validacoes_quadro(client):
    login(client)
    ok = {**PF, "nome": "A", "responsavel_legal": True, "valor_cotas": 500}
    r = _post(client, capital_social=500, socios=[{"nome": "A", "responsavel_legal": True, "valor_cotas": 500}])
    assert r.status_code == 400 and "Sócio A: preencha CEP, UF, País, Data de nascimento" in r.json()["detail"]
    r = _post(client, capital_social=500, socios=[{**ok, "estado_civil": "Viúvo"}])
    assert r.status_code == 422
    r = _post(client, capital_social=1000, socios=[ok, {**ok, "nome": "B"}])
    assert r.status_code == 400 and "um responsável legal" in r.json()["detail"]
    r = _post(client, capital_social=1000, socios=[{**ok, "responsavel_legal": False}])
    assert r.status_code == 400 and "responsável legal" in r.json()["detail"]
    r = _post(client, capital_social=1000, socios=[ok, {**ok, "nome": "B", "responsavel_legal": False, "valor_cotas": 400}])
    assert r.status_code == 400 and "deve ser igual ao capital social" in r.json()["detail"]
    assert "R$ 100,00" in r.json()["detail"]
    r = _post(client, capital_social=1000, socios=[{**ok, "cpf": "111.111.111-11", "valor_cotas": 1000}])
    assert r.status_code == 422 and "CPF" in r.text
    r = _post(client, email="sem-arroba", socios=[])
    assert r.status_code == 422
    r = _post(client, capital_social=1000, socios=[ok, {**ok, "nome": "B", "responsavel_legal": False}])
    assert r.status_code == 200


def test_atualizar_pelo_cnpj_preenche_socios(client, monkeypatch):
    login(client)
    eid = _post(client).json()["id"]
    dados = opencnpj.interpretar({"razao_social": "PRESTADORA LTDA", "capital_social": "5000,00", "email": "x@y.com",
                                  "QSA": [{"nome_socio": "MARIA", "qualificacao_socio": "Sócio-Administrador"}]},
                                 "11222333000181")
    monkeypatch.setattr(opencnpj, "consultar", lambda *a, **k: dados)
    e = client.post(f"/api/empresas/{eid}/atualizar-cnpj").json()
    assert e["email"] == "x@y.com" and float(e["capital_social"]) == 5000
    assert e["socios"][0]["nome"] == "MARIA" and e["socios"][0]["responsavel_legal"] is True
    assert float(e["socios"][0]["valor_cotas"]) == 5000  # sócio único fica com todo o capital
    c = client.get("/api/empresas/consulta-cnpj/11222333000181").json()
    assert c["socios"][0]["responsavel_legal"] is True and float(c["capital_social"]) == 5000


def test_migracao_responsavel_vira_socio(tmp_path, monkeypatch):
    banco = tmp_path / "contabil.db"
    con = sqlite3.connect(banco)
    con.execute("CREATE TABLE empresas (id INTEGER PRIMARY KEY, cnpj VARCHAR(14), razao_social VARCHAR(200), "
                "anexo_padrao VARCHAR(3), fator_r BOOLEAN, ultimo_nsu INTEGER, ativa BOOLEAN, responsavel_legal VARCHAR(160))")
    con.execute("INSERT INTO empresas VALUES (1, '11222333000181', 'ANTIGA', 'III', 0, 0, 1, 'MARIA SILVA')")
    con.execute("INSERT INTO empresas VALUES (2, '45997418000153', 'SEM RESP', 'III', 0, 0, 1, NULL)")
    con.commit()
    con.close()
    monkeypatch.setenv("CONTABIL_DATA_DIR", str(tmp_path))
    from app import db
    from app.config import get_settings
    get_settings.cache_clear()
    db.reset_engine()
    db.init_db()
    db.init_db()  # rodar de novo não duplica
    con = sqlite3.connect(banco)
    assert con.execute("SELECT empresa_id, nome, responsavel_legal FROM empresa_socios").fetchall() == [(1, "MARIA SILVA", 1)]
    assert con.execute("SELECT responsavel_legal FROM empresas WHERE id=1").fetchone() == ("MARIA SILVA",)
    cols = {r[1] for r in con.execute("PRAGMA table_info(empresas)")}
    assert {"telefone", "email", "natureza_juridica", "cliente_desde", "competencia_inicio", "capital_social", "observacao"} <= cols
    db.reset_engine()
    get_settings.cache_clear()


def test_consulta_cep(monkeypatch):
    import httpx
    from app.services import cep

    def viacep_ok(req):
        if "viacep" in str(req.url):
            return httpx.Response(200, json={"cep": "01310-100", "logradouro": "Avenida Paulista", "complemento": "de 612 a 1510 - lado par",
                                             "bairro": "Bela Vista", "localidade": "São Paulo", "uf": "SP"})
        raise AssertionError("não devia chamar a reserva")
    d = cep.consultar("01310-100", httpx.Client(transport=httpx.MockTransport(viacep_ok)))
    assert d == {"cep": "01310100", "logradouro": "Avenida Paulista", "complemento": "de 612 a 1510 - lado par",
                 "bairro": "Bela Vista", "municipio": "São Paulo", "uf": "SP", "pais": "Brasil"}

    def viacep_fora(req):  # ViaCEP fora do ar: usa a BrasilAPI
        if "viacep" in str(req.url):
            return httpx.Response(503)
        return httpx.Response(200, json={"cep": "01310100", "state": "SP", "city": "São Paulo", "neighborhood": "Bela Vista",
                                         "street": "Avenida Paulista"})
    d = cep.consultar("01310100", httpx.Client(transport=httpx.MockTransport(viacep_fora)))
    assert d["municipio"] == "São Paulo" and d["pais"] == "Brasil"

    def inexistente(req):
        return httpx.Response(200, json={"erro": "true"}) if "viacep" in str(req.url) else httpx.Response(404)
    try:
        cep.consultar("99999999", httpx.Client(transport=httpx.MockTransport(inexistente)))
        assert False
    except cep.ErroCep as ex:
        assert "não encontrado" in str(ex)


def test_rota_cep(client, monkeypatch):
    from app.services import cep
    login(client)
    monkeypatch.setattr(cep, "consultar", lambda c, cliente=None: {"cep": "01310100", "municipio": "São Paulo", "uf": "SP", "pais": "Brasil"})
    assert client.get("/api/empresas/consulta-cep/01310-100").json()["uf"] == "SP"
    monkeypatch.setattr(cep, "consultar", lambda c, cliente=None: (_ for _ in ()).throw(cep.ErroCep("CEP não encontrado")))
    assert client.get("/api/empresas/consulta-cep/99999999").status_code == 404
