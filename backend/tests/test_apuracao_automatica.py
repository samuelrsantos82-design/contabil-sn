"""v0.20.0: Apuração automática agendada (robô da esteira com os portões do Painel de auditoria)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.routers import analise
from app.routers import apuracao as rota
from app.routers import apuracao_automatica as auto
from app.services import apuracao_automatica as robo
from app.services.integra_contador import ErroIntegra
from tests.conftest import nfse
from tests.test_api import login
from tests.test_radar_pgdas import FakeIntegra

BR = timezone(timedelta(hours=-3))


class Fake(FakeIntegra):
    """PGDAS-D que devolve `valor` no cálculo e na transmissão; conta transmissões e DAS."""

    def __init__(self, valor=10.0):
        super().__init__()
        self.valor = valor
        self.transmissoes = 0
        self.das = 0
        self.falhar = None

    def declarar(self, cnpj, decl, pa, transmitir):
        if self.falhar:
            raise ErroIntegra(self.falhar)
        r = super().declarar(cnpj, decl, pa, transmitir)
        r["dados"]["valoresDevidos"] = [{"codigoTributo": 1001, "valor": self.valor}]
        if transmitir:
            self.transmissoes += 1
        return r

    def gerar_das(self, cnpj, pa):
        self.das += 1
        return super().gerar_das(cnpj, pa)


def _direto(fn, *args):
    """No lugar da thread: roda na hora, numa sessão própria (como o agendador)."""
    from app import db as dbmod
    with dbmod._Session() as s:
        fn(s, *args)
    return True


@pytest.fixture
def fake(monkeypatch):
    f = Fake()
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    monkeypatch.setattr(auto, "disparar", _direto)
    # Nos testes não há certificado e a data real deixaria a guia vencida: tira esses dois itens
    original = analise.auditoria
    monkeypatch.setattr(analise, "auditoria", lambda *a, **k: [
        i for i in original(*a, **k) if i["id"] not in ("certificado", "vencimento")])
    return f


def _empresa(client, notas=(("1", "2026-10"),), cnpj="11.222.333/0001-81"):
    eid = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": cnpj, "razao_social": "Alfa",
                                             "data_abertura": "2020-01-01"}).json()["id"]
    arquivos = [("arquivos", (f"{i}.xml", nfse(chave=str(i), numero=n, comp=c).encode(), "text/xml"))
                for i, (n, c) in enumerate(notas, start=1)]
    if arquivos:
        assert client.post(f"/api/empresas/{eid}/importar-xml", files=arquivos).status_code == 200
    return eid


def _rotina(client, modo="conferir", **extra):
    dados = {"nome": "Rotina teste", "ativo": True, "modo": modo, "competencia_fixa": "2026-10",
             "buscar_notas": False, **extra}
    r = client.post("/api/apuracao-automatica/agendamentos", json=dados)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _valor_sistema(client, eid):
    return float(client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()["calculo"]["valor_das"])


def _executar(client, aid):
    r = client.post(f"/api/apuracao-automatica/agendamentos/{aid}/executar", json={})
    assert r.status_code == 200, r.text
    return client.get(f"/api/apuracao-automatica/execucoes/{r.json()['id']}").json()


def test_rotina_sugerida_vem_pausada_no_modo_so_conferir(client):
    login(client)
    lista = client.get("/api/apuracao-automatica/agendamentos").json()
    assert len(lista) == 1
    ag = lista[0]
    assert ag["nome"] == "Rotina mensal" and ag["ativo"] is False and ag["modo"] == "conferir"
    assert ag["dia"] == 5 and ag["hora"] == "07:00" and ag["todas_empresas"] is True
    assert ag["regras"]["aliquota"] == "parar" and ag["regras"]["certificado"] == "seguir"
    op = client.get("/api/apuracao-automatica/opcoes").json()
    assert [m["id"] for m in op["modos"]] == ["conferir", "aprovar", "automatico"] and op["modo_padrao"] == "conferir"


def test_modo_so_conferir_para_antes_de_transmitir(client, fake):
    login(client)
    eid = _empresa(client)
    fake.valor = _valor_sistema(client, eid)
    ex = _executar(client, _rotina(client))
    linha = ex["empresas"][0]
    assert linha["situacao"] == "pronta" and linha["etapa"] == "auditoria2", linha
    a = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()["salva"]
    assert a["fechada"] is True and a["situacao"] == "calculada_serpro"
    assert fake.transmissoes == 0 and fake.das == 0
    assert ex["situacao"] == "concluida"


def test_auditoria_1_vermelha_para_e_nao_fecha(client, fake):
    login(client)
    eid = _empresa(client, notas=(("1", "2026-09"), ("3", "2026-10")))  # falta a nota 2: quebra de sequência
    ex = _executar(client, _rotina(client, modo="automatico"))
    linha = ex["empresas"][0]
    assert linha["situacao"] == "parada" and linha["etapa"] == "auditoria1"
    assert "Quebra de sequência" in linha["motivo"]
    a = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()["salva"]
    assert a["fechada"] is False and a["situacao"] == "rascunho"
    assert fake.transmissoes == 0
    # Quebra não se libera na rotina (tem a ciência na Apuração)
    r = client.post(f"/api/apuracao-automatica/execucoes/{ex['id']}/empresas/{eid}/liberar", json={"item": "quebra"})
    assert r.status_code == 400
    # O aviso aparece na Apuração e na Central de alertas
    info = client.get(f"/api/apuracao-automatica/empresa/{eid}/2026-10").json()
    assert info["situacao"] == "parada" and info["agendamento"] == "Rotina teste"
    alertas = client.get("/api/analise/alertas", params={"competencia": "2026-10"}).json()["alertas"]
    assert any(x["categoria"] == "automacao" for x in alertas)
    # Depois da ciência, reexecutar segue a esteira
    assert client.post(f"/api/empresas/{eid}/apuracoes/2026-10/ciencia-quebra").status_code == 200
    fake.valor = _valor_sistema(client, eid)
    r = client.post(f"/api/apuracao-automatica/execucoes/{ex['id']}/empresas/{eid}/reexecutar")
    assert r.status_code == 200
    linha = client.get(f"/api/apuracao-automatica/execucoes/{ex['id']}").json()["empresas"][0]
    assert linha["situacao"] == "concluida" and fake.transmissoes == 1 and fake.das == 1


def test_auditoria_2_pgdas_diferente_para(client, fake):
    login(client)
    eid = _empresa(client)
    fake.valor = _valor_sistema(client, eid) + 50
    linha = _executar(client, _rotina(client, modo="automatico"))["empresas"][0]
    assert linha["situacao"] == "parada" and linha["etapa"] == "auditoria2"
    assert "PGDAS x Sistema" in linha["motivo"]
    assert fake.transmissoes == 0


def test_modo_aprovar_espera_e_transmite_depois(client, fake):
    login(client)
    eid = _empresa(client)
    fake.valor = _valor_sistema(client, eid)
    ex = _executar(client, _rotina(client, modo="aprovar"))
    assert ex["empresas"][0]["situacao"] == "aguardando_aprovacao" and fake.transmissoes == 0
    r = client.post(f"/api/apuracao-automatica/execucoes/{ex['id']}/aprovar", json={"empresas": None})
    assert r.status_code == 200 and r.json()["aprovadas"] == 1
    linha = client.get(f"/api/apuracao-automatica/execucoes/{ex['id']}").json()["empresas"][0]
    assert linha["situacao"] == "concluida" and linha["aprovada_por"] == "Admin"
    assert fake.transmissoes == 1 and fake.das == 1
    a = client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()["salva"]
    assert a["situacao"] == "transmitida" and a["das_gerado_em"]


def test_modo_automatico_nao_transmite_nem_gera_das_duas_vezes(client, fake):
    login(client)
    eid = _empresa(client)
    fake.valor = _valor_sistema(client, eid)
    aid = _rotina(client, modo="automatico")
    assert _executar(client, aid)["empresas"][0]["situacao"] == "concluida"
    assert _executar(client, aid)["empresas"][0]["situacao"] == "concluida"
    assert fake.transmissoes == 1 and fake.das == 1


def test_erro_tecnico_tenta_de_novo_e_depois_para(client, fake):
    login(client)
    _empresa(client)
    fake.falhar = "SERPRO (503): serviço indisponível"
    aid = _rotina(client, modo="automatico")
    linha = _executar(client, aid)["empresas"][0]
    assert linha["situacao"] == "erro_tecnico" and linha["tentativas"] == 1 and linha["proxima_tentativa"]
    _executar(client, aid)
    linha = _executar(client, aid)["empresas"][0]
    assert linha["situacao"] == "parada" and "3 vezes" in linha["motivo"]


def test_erro_de_regra_do_serpro_para_sem_tentar_de_novo(client, fake):
    login(client)
    _empresa(client)
    fake.falhar = "SERPRO (400): dados inválidos na declaração"
    linha = _executar(client, _rotina(client))["empresas"][0]
    assert linha["situacao"] == "parada" and linha["tentativas"] == 0


def test_liberar_item_vermelho_com_registro(client, fake, monkeypatch):
    login(client)
    eid = _empresa(client)
    fake.valor = _valor_sistema(client, eid)
    original = analise.auditoria
    monkeypatch.setattr(analise, "auditoria", lambda *a, **k: [
        i for i in original(*a, **k) if i["id"] not in ("certificado", "vencimento")]
        + [{"id": "anexo_v", "titulo": "Anexo V", "status": "erro", "detalhe": "Valide", "acao": None}])
    ex = _executar(client, _rotina(client))
    assert ex["empresas"][0]["situacao"] == "parada" and "Anexo V" in ex["empresas"][0]["motivo"]
    assert ex["empresas"][0]["itens_parada"] == ["anexo_v"]
    r = client.post(f"/api/apuracao-automatica/execucoes/{ex['id']}/empresas/{eid}/liberar", json={"item": "anexo_v"})
    assert r.status_code == 200
    linha = client.get(f"/api/apuracao-automatica/execucoes/{ex['id']}").json()["empresas"][0]
    assert linha["situacao"] == "pronta" and linha["liberados"][0]["por"] == "Admin"


def test_regra_dos_itens_amarelos():
    itens = [{"id": "aliquota", "titulo": "Distorção", "status": "atencao", "detalhe": "x"},
             {"id": "faturamento", "titulo": "Faturamento", "status": "atencao", "detalhe": "y"},
             {"id": "pgdas", "titulo": "PGDAS x Sistema", "status": "atencao", "detalhe": "sem valor"},
             {"id": "iss_retido", "titulo": "ISS", "status": "ok", "detalhe": "z"},
             {"id": "novo_item", "titulo": "Novo", "status": "atencao", "detalhe": "w"}]
    padrao = {k: v[1] for k, v in robo.ITENS_ATENCAO.items()}
    m = robo.portao(itens, padrao, set(), final=False)
    assert [x["item"] for x in m] == ["aliquota", "novo_item"]  # item novo também para
    assert m[0]["texto"].startswith("Distorção")
    assert len(robo.portao(itens, {**padrao, "aliquota": "seguir"}, {"novo_item"}, final=False)) == 0
    assert robo.portao(itens, {**padrao, "aliquota": "seguir"}, {"novo_item"}, final=True)[0]["item"] == "pgdas"


def test_agendador_respeita_dia_hora_e_repescagem(client, fake):
    login(client)
    _empresa(client, notas=())
    aid = _rotina(client, competencia_fixa=None, dia=5, hora="07:00", dia_limite=18)
    from app import db as dbmod
    with dbmod._Session() as s:
        assert robo.tick(s, datetime(2026, 12, 4, 9, 0, tzinfo=BR)) == []
        assert robo.tick(s, datetime(2026, 12, 5, 6, 59, tzinfo=BR)) == []
        assert len(robo.tick(s, datetime(2026, 12, 5, 7, 1, tzinfo=BR))) == 1
        assert robo.tick(s, datetime(2026, 12, 5, 9, 0, tzinfo=BR)) == []  # já rodou hoje
        assert len(robo.tick(s, datetime(2026, 12, 6, 7, 30, tzinfo=BR))) == 1  # repescagem do dia
        assert robo.tick(s, datetime(2026, 12, 19, 7, 30, tzinfo=BR)) == []  # passou do dia limite
    ex = client.get("/api/apuracao-automatica/execucoes", params={"agendamento_id": aid}).json()
    assert len(ex) == 1 and ex[0]["competencia"] == "2026-11"


def test_perdeu_o_horario_so_executa_se_marcado(client, fake):
    login(client)
    aid = _rotina(client, competencia_fixa=None, executar_ao_abrir=False)
    from app import db as dbmod
    with dbmod._Session() as s:
        assert robo.tick(s, datetime(2026, 12, 6, 10, 0, tzinfo=BR)) == []
    r = client.get(f"/api/apuracao-automatica/agendamentos/{aid}").json()
    dados = {k: r[k] for k in ("nome", "ativo", "modo", "todas_empresas", "empresas", "dia", "hora", "dia_limite",
                               "buscar_notas", "regras")}
    assert client.put(f"/api/apuracao-automatica/agendamentos/{aid}",
                      json={**dados, "executar_ao_abrir": True}).status_code == 200
    with dbmod._Session() as s:
        assert len(robo.tick(s, datetime(2026, 12, 6, 10, 0, tzinfo=BR))) == 1


def test_simular_nao_grava_nada(client, fake):
    login(client)
    eid = _empresa(client, notas=(("1", "2026-09"), ("3", "2026-10")))
    aid = _rotina(client)
    r = client.post(f"/api/apuracao-automatica/agendamentos/{aid}/simular", json={}).json()
    assert r["param"] == 1 and "Quebra" in r["empresas"][0]["motivos"][0]
    assert client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()["salva"] is None


def test_validacoes_do_agendamento(client):
    login(client)
    base = {"nome": "X", "modo": "conferir"}
    assert client.post("/api/apuracao-automatica/agendamentos", json={**base, "modo": "turbo"}).status_code == 400
    assert client.post("/api/apuracao-automatica/agendamentos", json={**base, "dia": 10, "dia_limite": 5}).status_code == 400
    assert client.post("/api/apuracao-automatica/agendamentos", json={**base, "todas_empresas": False}).status_code == 400
    assert client.post("/api/apuracao-automatica/agendamentos", json={**base, "hora": "25:00"}).status_code == 422


def test_executar_agora_antes_nao_impede_o_horario_agendado(client, fake):
    """v0.20.2: o usuário clicou em Executar agora no mesmo dia; no horário agendado a rotina roda igual."""
    login(client)
    _empresa(client, notas=())
    aid = _rotina(client, competencia_fixa=None, dia=18, hora="19:55", dia_limite=18)
    r = client.post(f"/api/apuracao-automatica/agendamentos/{aid}/executar", json={"competencia": "2026-11"})
    assert r.status_code == 200
    from app import db as dbmod
    with dbmod._Session() as s:
        assert robo.tick(s, datetime(2026, 12, 18, 19, 54, tzinfo=BR)) == []
        assert len(robo.tick(s, datetime(2026, 12, 18, 19, 55, tzinfo=BR))) == 1
        assert robo.tick(s, datetime(2026, 12, 18, 19, 56, tzinfo=BR)) == []  # uma vez só
    ag = client.get(f"/api/apuracao-automatica/agendamentos/{aid}").json()
    assert ag["agendada_em"] == "2026-12-18"


def test_mudar_o_dia_no_mesmo_mes_executa_de_novo(client, fake):
    login(client)
    _empresa(client, notas=())
    aid = _rotina(client, competencia_fixa=None, dia=5, hora="07:00", dia_limite=20)
    from app import db as dbmod
    with dbmod._Session() as s:
        assert len(robo.tick(s, datetime(2026, 12, 5, 7, 0, tzinfo=BR))) == 1
    r = client.get(f"/api/apuracao-automatica/agendamentos/{aid}").json()
    dados = {k: r[k] for k in ("nome", "ativo", "modo", "todas_empresas", "empresas", "competencia_fixa",
                               "hora", "dia_limite", "executar_ao_abrir", "buscar_notas", "regras")}
    assert client.put(f"/api/apuracao-automatica/agendamentos/{aid}", json={**dados, "dia": 18, "hora": "19:55"}).status_code == 200
    with dbmod._Session() as s:
        assert len(robo.tick(s, datetime(2026, 12, 18, 19, 56, tzinfo=BR))) == 1


def test_agendador_mostra_que_esta_ligado(client):
    login(client)
    r = client.get("/api/apuracao-automatica/agendador").json()
    assert r["ligado"] is False  # nos testes o agendador fica desligado
    robo.iniciar_agendador(intervalo=3600)
    try:
        assert client.get("/api/apuracao-automatica/agendador").json()["ligado"] is True
    finally:
        robo.parar_agendador()


def test_portal_falha_mas_ja_tem_notas_segue_a_apuracao(client, fake, monkeypatch):
    """v0.20.2: se a busca no Portal Nacional falhar e já houver notas da competência, a rotina segue com elas."""
    from fastapi import HTTPException
    from app.routers import notas

    def falha(eid, db):
        raise HTTPException(502, "O Portal Nacional devolveu um erro: E2299 instável")
    monkeypatch.setattr(notas, "importar_portal", falha)
    login(client)
    eid = _empresa(client)
    fake.valor = _valor_sistema(client, eid)
    linha = _executar(client, _rotina(client, buscar_notas=True))["empresas"][0]
    assert linha["situacao"] == "pronta" and linha["etapa"] == "auditoria2", linha
    aviso = [r for r in linha["log"] if r["etapa"] == "notas"]
    assert aviso and aviso[0]["status"] == "atencao" and "1 nota(s) de 10/2026" in aviso[0]["texto"]


def test_portal_falha_sem_notas_da_competencia_e_erro_tecnico(client, fake, monkeypatch):
    from fastapi import HTTPException
    from app.routers import notas

    monkeypatch.setattr(notas, "importar_portal",
                        lambda eid, db: (_ for _ in ()).throw(HTTPException(502, "Portal fora do ar")))
    login(client)
    _empresa(client, notas=(("1", "2026-09"),))
    linha = _executar(client, _rotina(client, buscar_notas=True))["empresas"][0]
    assert linha["situacao"] == "erro_tecnico" and linha["etapa"] == "notas", linha
