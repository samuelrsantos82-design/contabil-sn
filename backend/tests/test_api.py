from tests.conftest import nfse
from tests.test_certificado import gera_pfx


def login(client):
    r = client.post("/api/auth/primeiro-acesso", json={"nome": "Admin", "email": "admin@teste.com", "senha": "senha12345"})
    assert r.status_code == 200, r.text


def test_fluxo_completo(client):
    assert client.get("/api/auth/estado").json() == {"precisa_configurar": True, "login": True}
    assert client.get("/api/empresas").status_code == 401
    login(client)
    assert client.get("/api/auth/estado").json() == {"precisa_configurar": False, "login": True}

    r = client.post("/api/certificados", files={"arquivo": ("c.pfx", gera_pfx(), "application/x-pkcs12")},
                    data={"senha": "1234"})
    assert r.status_code == 200, r.text
    cert_id = r.json()["id"]

    r = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora",
                                           "data_abertura": "2020-01-01"})
    assert r.status_code == 200, r.text
    eid = r.json()["id"]
    assert client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11222333000180", "razao_social": "X"}).status_code == 422

    arquivos = [("arquivos", (f"n{i}.xml", nfse(chave=str(i), numero=str(i), comp=c, valor=v, ret=ret).encode(), "text/xml"))
                for i, (c, v, ret) in enumerate([("2026-10", "10000.00", "1"), ("2026-10", "5000.00", "2"),
                                                 ("2026-09", "120000.00", "1")], start=1)]
    r = client.post(f"/api/empresas/{eid}/importar-xml", files=arquivos)
    assert r.json()["nova"] == 3
    r = client.post(f"/api/empresas/{eid}/importar-xml", files=arquivos[:1])
    assert r.json()["repetida"] == 1

    notas = client.get(f"/api/empresas/{eid}/notas", params={"competencia": "2026-10"}).json()
    assert notas["totais"]["quantidade"] == 2
    assert client.get(f"/api/empresas/{eid}/competencias").json() == ["2026-10", "2026-09"]

    p = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()
    assert p["calculo"]["rbt12"] == "120000.00"
    assert p["calculo"]["valor_das"] == "799.50"

    r = client.post(f"/api/empresas/{eid}/apuracoes/2026-10")
    assert r.json()["situacao"] == "rascunho"
    # sem configuração do Integra Contador
    r = client.post(f"/api/empresas/{eid}/apuracoes/2026-10/serpro", json={"transmitir": False})
    assert r.status_code == 400

    # usuário comum não acessa gestão de usuários
    client.post("/api/usuarios", json={"nome": "Op", "email": "op@teste.com", "senha": "senha12345"})
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"email": "op@teste.com", "senha": "senha12345"})
    assert r.status_code == 200
    assert client.get("/api/usuarios").status_code == 403
    assert client.post("/api/auth/login", json={"email": "op@teste.com", "senha": "errada"}).status_code == 401


def test_esteira(client):
    login(client)
    cert = client.post("/api/certificados", files={"arquivo": ("c.pfx", gera_pfx(), "application/x-pkcs12")}, data={"senha": "1234"}).json()
    client.put("/api/sistema/integra-contador", json={"cnpj_contratante": "11222333000181", "certificado_id": cert["id"]})
    eid = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11222333000181", "razao_social": "A",
                                             "cnaes": [{"codigo": "6201501", "descricao": "Software", "principal": True}]}).json()["id"]
    client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "45997418000153", "razao_social": "B"})
    client.post(f"/api/empresas/{eid}/importar-xml", files=[("arquivos", ("n.xml", nfse(comp="2026-11").encode(), "text/xml"))])
    r = client.get("/api/esteira", params={"competencia": "2026-11"}).json()
    etapas = {c["razao_social"]: c["etapa"] for c in r["cartoes"]}
    assert etapas == {"A": "importado", "B": "aguardando"}
    assert r["cartoes"][0]["alertas"] == [] and r["cartoes"][1]["alertas"] == ["Sem CNAE"]
    assert r["vencimento"] == "2026-12-20"
    client.post(f"/api/empresas/{eid}/apuracoes/2026-11")
    r = client.get("/api/esteira", params={"competencia": "2026-11"}).json()
    assert r["cartoes"][0]["etapa"] == "apurado"


def test_todas_as_empresas_e_sem_nf(client):
    from datetime import datetime, timezone

    from app import db as dbm
    from app.models import Empresa
    login(client)
    a = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11222333000181", "razao_social": "Prestadora"}).json()["id"]
    b = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "45997418000153", "razao_social": "Tomadora"}).json()["id"]
    # importação geral: a nota vai para as duas (emitida na A, recebida na B)
    r = client.post("/api/empresas/0/importar-xml", files=[("arquivos", ("n.xml", nfse().encode(), "text/xml"))])
    assert r.json()["nova"] == 1
    todas = client.get("/api/empresas/0/notas", params={"competencia": "2026-10"}).json()
    assert {n["empresa_nome"] for n in todas["notas"]} == {"Prestadora", "Tomadora"}
    assert client.get("/api/empresas/0/competencias").json() == ["2026-10"]
    ap = client.get("/api/esteira/apuracoes", params={"competencia": "2026-10"}).json()
    assert {x["empresa_id"]: x["quantidade_notas"] for x in ap} == {a: 1, b: 0}

    # B consultou o portal em novembro e não teve nota: card "Sem NF" em Notas importadas
    dbm.get_engine()
    with dbm._Session() as s:
        s.get(Empresa, b).ultima_importacao = datetime(2026, 11, 3, 15, 0, tzinfo=timezone.utc)
        s.commit()
    cart = {c["empresa_id"]: c for c in client.get("/api/esteira", params={"competencia": "2026-11"}).json()["cartoes"]}
    assert cart[b]["etapa"] == "importado" and cart[b]["sem_notas"] is True
    assert cart[a]["etapa"] == "aguardando"


def test_historico_parcial_e_folha_obrigatoria(client):
    login(client)
    eid = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11222333000181", "razao_social": "P", "anexo_padrao": "III",
                                             "fator_r": True, "data_abertura": "2020-01-01"}).json()["id"]
    client.post(f"/api/empresas/{eid}/importar-xml", files=[("arquivos", ("n.xml", nfse(comp="2026-10").encode(), "text/xml"))])
    # só a folha: a receita do mês continua vindo das notas
    r = client.put(f"/api/empresas/{eid}/receitas-historicas", json=[{"competencia": "2026-10", "folha": "0"}])
    out = {x["competencia"]: x for x in r.json()}
    if "2026-10" in out:
        assert out["2026-10"]["receita"] is None and out["2026-10"]["folha"] == "0.00"
    p = client.get(f"/api/empresas/{eid}/apuracoes/2026-11/previa").json()
    assert p["meses"][-1]["receita"] == "1000.00" and p["meses"][-1]["folha"] == "0.00"
    assert p["meses"][0]["folha"] is None
    # receita informada prevalece; limpar volta para as notas
    client.put(f"/api/empresas/{eid}/receitas-historicas", json=[{"competencia": "2026-10", "receita": "5000"}])
    assert client.get(f"/api/empresas/{eid}/apuracoes/2026-11/previa").json()["meses"][-1]["receita"] == "5000.00"
    client.put(f"/api/empresas/{eid}/receitas-historicas", json=[{"competencia": "2026-10", "receita": None}])
    p = client.get(f"/api/empresas/{eid}/apuracoes/2026-11/previa").json()
    assert p["meses"][-1]["receita"] == "1000.00" and p["meses"][-1]["folha"] == "0.00"
    # atividade sujeita ao Fator R exige folha dos 13 meses antes de enviar ao SERPRO (v0.17.5: o Anexo III sozinho não)
    client.post(f"/api/empresas/{eid}/apuracoes/2026-10")
    r = client.post(f"/api/empresas/{eid}/apuracoes/2026-10/serpro", json={"transmitir": False})
    assert r.status_code == 400 and "folha" in r.json()["detail"] and "10/2025" in r.json()["detail"]


import pytest  # noqa: E402


@pytest.mark.parametrize("client", ["false"], indirect=True)
def test_sem_login_entra_direto(client):
    assert client.get("/api/auth/estado").json() == {"precisa_configurar": False, "login": False}
    eu = client.get("/api/auth/eu").json()
    assert eu["admin"] is True and eu["login"] is False
    assert client.get("/api/empresas").status_code == 200
    assert client.get("/api/usuarios").status_code == 200  # é administrador
    # usuário já existente vira o usuário padrão
    assert client.get("/api/auth/eu").json()["id"] == eu["id"]


def test_status_do_fluxo_no_painel(client):
    from app import db as dbm
    from app.models import Apuracao, Empresa
    login(client)
    a = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11222333000181", "razao_social": "A", "codigo": "2"}).json()["id"]
    b = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "45997418000153", "razao_social": "B", "codigo": "10"}).json()["id"]
    client.post(f"/api/empresas/{a}/importar-xml", files=[("arquivos", ("n.xml", nfse(comp="2026-10").encode(), "text/xml"))])
    client.post(f"/api/empresas/{a}/apuracoes/2026-10")
    # busca no portal sem certificado: fica registrado como erro na etapa Notas
    assert client.post(f"/api/empresas/{b}/importar-nfse").status_code == 400
    dbm.get_engine()
    with dbm._Session() as s:
        from datetime import datetime, timezone
        s.get(Empresa, b).importacao_em = datetime(2026, 10, 5, tzinfo=timezone.utc)
        ap = s.query(Apuracao).filter_by(empresa_id=a).one()
        ap.erro_etapa, ap.erro_msg = "serpro", "SN-Entregar: erro"
        s.commit()
    r = client.get("/api/esteira", params={"competencia": "2026-10"}).json()
    st = {c["empresa_id"]: c["status"] for c in r["cartoes"]}
    assert [f["id"] for f in r["fluxo"]] == ["notas", "apuracao", "transmissao", "das"]
    assert st[a]["notas"]["status"] == "concluido"
    assert st[a]["apuracao"] == {"status": "erro", "detalhe": "SN-Entregar: erro"}
    assert st[a]["transmissao"]["status"] == "aguardando"
    assert st[b]["notas"]["status"] == "erro" and "certificado" in st[b]["notas"]["detalhe"]
    # v0.15.0: salvar de novo a prévia não apaga o erro da etapa do SERPRO (fica registrado
    # até a própria etapa dar certo)
    client.post(f"/api/empresas/{a}/apuracoes/2026-10")
    r = client.get("/api/esteira", params={"competencia": "2026-10"}).json()
    assert next(c for c in r["cartoes"] if c["empresa_id"] == a)["status"]["apuracao"]["status"] == "erro"
    with dbm._Session() as s:
        ap = s.query(Apuracao).filter_by(empresa_id=a).one()
        ap.erro_etapa = "apurar"
        s.commit()
    # o erro da própria etapa Apurar some quando ela dá certo
    client.post(f"/api/empresas/{a}/apuracoes/2026-10")
    r = client.get("/api/esteira", params={"competencia": "2026-10"}).json()
    assert next(c for c in r["cartoes"] if c["empresa_id"] == a)["status"]["apuracao"]["status"] == "execucao"
