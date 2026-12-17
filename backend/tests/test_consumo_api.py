"""v0.11.0: Consumo API (registro das chamadas ao Integra Contador e valor por faixa)."""
from datetime import datetime, timezone

import pytest

from app.services import consumo_api as ca
from app.services.integra_contador import ClienteIntegra, ErroIntegra
from tests.test_api import login


def test_faixa_cobra_todo_o_mes_pelo_preco_da_faixa_atingida():
    tab = ca.PRECOS_PADRAO
    assert ca.faixa(tab["consulta"], 1) == (1, 0.24)
    assert ca.faixa(tab["consulta"], 300) == (1, 0.24)
    assert ca.faixa(tab["consulta"], 301) == (2, 0.21)
    assert ca.faixa(tab["declaracao"], 10001) == (8, 0.12)
    r = ca.custo(tab, {"consulta": 400, "emissao": 400, "declaracao": 400})
    assert r["categorias"]["consulta"] == {"quantidade": 400, "faixa": 2, "preco": 0.21, "valor": 84.0}
    assert r["categorias"]["emissao"]["valor"] == 128.0
    assert r["categorias"]["declaracao"]["valor"] == 144.0
    assert r["total"] == 356.0


def test_categoria_segue_a_acao_do_servico():
    assert ca.categoria_do_servico("TRANSDECLARACAO11") == "declaracao"
    assert ca.categoria_do_servico("GERARDAS12") == "emissao"
    assert ca.categoria_do_servico("CONSEXTRATO16") == "consulta"


def test_tabela_editada_valida_faixas():
    with pytest.raises(ValueError):
        ca.validar_tabela({**ca.PRECOS_PADRAO, "consulta": [[300, 0.2], [100, 0.1], [None, 0.05]]})
    t = ca.validar_tabela({**ca.PRECOS_PADRAO, "consulta": [{"ate": 10, "preco": 1}, {"ate": 999, "preco": 0.5}]})
    assert t["consulta"] == [[10, 1.0], [None, 0.5]]


def test_cliente_avisa_cada_chamada_com_sucesso_ou_erro(monkeypatch):
    vistos = []
    cli = ClienteIntegra("11222333000181", modo_teste=True, ao_chamar=vistos.append)
    monkeypatch.setattr(cli, "_chamar", lambda *a: {"dados": {}})
    cli.gerar_das("45997418000153", 202611)

    def falha(tok, cnpj, sis, serv, dados, versao, registro):
        registro["status_http"] = 400
        raise ErroIntegra("SERPRO (400): erro")
    monkeypatch.setattr(cli, "_chamar", falha)
    with pytest.raises(ErroIntegra):
        cli.ultima_declaracao("45997418000153", 202611)
    assert [(v["servico"], v["ok"], v["demonstracao"]) for v in vistos] == [
        ("GERARDAS12", True, True), ("CONSULTIMADECREC14", False, True)]
    assert vistos[1]["status_http"] == 400 and "erro" in vistos[1]["mensagem"]


def _registrar(servico, cnpj="45997418000153", ok=True, status=200, demo=False, quando=None):
    from app import db as dbm
    from app.models import ConsumoApi
    dbm.get_engine()
    with dbm._Session() as s:
        reg = ca.registrador(s)
        reg({"cnpj": cnpj, "sistema": "PGDASD", "servico": servico, "ok": ok, "status_http": status,
             "mensagem": None if ok else "falhou", "demonstracao": demo})
        s.commit()
        if quando:
            ultimo = s.query(ConsumoApi).order_by(ConsumoApi.id.desc()).first()
            ultimo.data_hora = quando
            s.commit()


def test_resumo_por_empresa_servico_e_valor(client):
    login(client)
    r = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "45997418000153", "codigo": "7", "razao_social": "ALFA LTDA", "data_abertura": "2020-01-01", "anexo_padrao": "III"})
    assert r.status_code in (200, 201), r.text
    dez = datetime(2026, 12, 10, 15, tzinfo=timezone.utc)
    for _ in range(3):
        _registrar("CONSULTIMADECREC14", quando=dez)
    _registrar("GERARDAS12", quando=dez)
    _registrar("TRANSDECLARACAO11", quando=dez)
    _registrar("TRANSDECLARACAO11", ok=False, status=None, quando=dez)  # não chegou ao SERPRO
    _registrar("CONSEXTRATO16", demo=True, quando=dez)  # demonstração não é cobrada
    _registrar("CONSEXTRATO16", cnpj="11222333000181", quando=dez)  # CNPJ sem cadastro
    _registrar("CONSEXTRATO16", quando=datetime(2026, 11, 5, tzinfo=timezone.utc))

    r = client.get("/api/consumo-api?mes=2026-12").json()
    assert r["totais"] == {"chamadas": 8, "cobraveis": 6, "demonstracao": 1, "erros": 1, "empresas": 2}
    assert r["custo"]["categorias"]["consulta"]["quantidade"] == 4
    assert r["custo"]["total"] == round(4 * 0.24 + 0.32 + 0.40, 2)
    alfa = next(l for l in r["por_empresa"] if l["codigo"] == "7")
    assert (alfa["consulta"], alfa["emissao"], alfa["declaracao"], alfa["erros"], alfa["demonstracao"]) == (3, 1, 1, 1, 1)
    assert alfa["valor"] == round(3 * 0.24 + 0.32 + 0.40, 2)
    assert any(l["razao_social"] == "CNPJ sem cadastro" for l in r["por_empresa"])
    assert r["historico"][-2]["mes"] == "2026-11" and r["historico"][-2]["consulta"] == 1
    assert r["por_dia"] == [{"dia": "2026-12-10", "quantidade": 6}]

    cham = client.get("/api/consumo-api/chamadas?mes=2026-12").json()
    assert len(cham) == 8 and sum(c["cobravel"] for c in cham) == 6
    assert client.get("/api/consumo-api/planilha?mes=2026-12").status_code == 200

    sim = client.post("/api/consumo-api/simular", json={"consulta": 1000, "emissao": 0, "declaracao": 101}).json()
    assert sim["categorias"]["consulta"]["preco"] == 0.21 and sim["categorias"]["declaracao"]["faixa"] == 2


def test_tabela_de_precos_editavel_e_restauravel(client):
    login(client)
    tab = {**ca.PRECOS_PADRAO, "consulta": [[None, 0.5]]}
    r = client.put("/api/consumo-api/precos", json={"tabela": tab})
    assert r.status_code == 200 and r.json()["personalizada"] is True
    assert client.post("/api/consumo-api/simular", json={"consulta": 2}).json()["total"] == 1.0
    r = client.put("/api/consumo-api/precos", json={"tabela": None}).json()
    assert r["personalizada"] is False and r["tabela"]["consulta"][0] == [300, 0.24]


def test_chamada_real_pela_apuracao_fica_registrada(client, monkeypatch):
    """A chamada feita pelo cliente montado em cliente_integra é gravada sozinha."""
    from app import db as dbm
    from app.routers.apuracao import cliente_integra
    login(client)
    client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "45997418000153", "codigo": "1", "razao_social": "ALFA LTDA", "data_abertura": "2020-01-01", "anexo_padrao": "III"})
    client.put("/api/sistema/integra-contador", json={"cnpj_contratante": "11222333000181", "modo_teste": True})
    monkeypatch.setattr(ClienteIntegra, "_chamar", lambda self, *a: {"dados": {}})
    dbm.get_engine()
    with dbm._Session() as s:
        cliente_integra(s).gerar_das("45997418000153", 202612)
    from app.routers.consumo_api import BRASILIA
    mes = datetime.now(BRASILIA).strftime("%Y-%m")
    r = client.get(f"/api/consumo-api/chamadas?mes={mes}").json()
    assert any(c["servico"] == "GERARDAS12" and c["demonstracao"] and c["codigo"] == "1" for c in r)


def test_registro_vai_com_a_operacao_quando_o_banco_esta_ocupado(client):
    """SQLite: se a própria operação já está gravando, o registro entra na mesma sessão."""
    import time
    from app import db as dbm
    from app.models import ConsumoApi, Contador
    login(client)
    dbm.get_engine()
    with dbm._Session() as s:
        s.add(Contador(codigo="9", nome="X", cpf="52998224725", crc="SP-1"))
        s.flush()  # segura o lock de escrita
        inicio = time.time()
        ca.registrador(s)({"cnpj": "45997418000153", "sistema": "PGDASD", "servico": "GERARDAS12", "ok": True,
                           "status_http": 200, "mensagem": None, "demonstracao": False})
        assert time.time() - inicio < 3
        s.commit()
    with dbm._Session() as s:
        assert s.query(ConsumoApi).count() == 1
