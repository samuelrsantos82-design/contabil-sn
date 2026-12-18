"""v0.20.3: Resetar a apuração (Outras ações) volta para Calcular e salvar."""
from datetime import datetime, timezone

from app.routers import apuracao as rota
from tests.test_transmissao_500 import Integra500, _preparar

B = "/api/empresas/{eid}/apuracoes/2026-10"


class IntegraOk(Integra500):
    """Transmite normalmente; a consulta mostra (ou não) a declaração na Receita."""

    def declarar(self, cnpj, decl, pa, transmitir):
        return super(Integra500, self).declarar(cnpj, decl, pa, transmitir)


def _transmitida(client, monkeypatch, na_receita):
    f = IntegraOk(datetime.now(timezone.utc) if na_receita else None)
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    eid = _preparar(client)
    b = B.format(eid=eid)
    assert client.post(b + "/serpro", json={"transmitir": True, "confirmo": True}).json()["situacao"] == "transmitida"
    return eid, b


def test_resetar_sem_declaracao_na_receita(client, monkeypatch):
    eid, b = _transmitida(client, monkeypatch, na_receita=False)
    d = client.get(b + "/resetar").json()
    assert d["situacao"] == "transmitida" and d["origem"] == "transmissao"
    assert d["receita"]["consultada"] and d["receita"]["tem_declaracao"] is False
    assert client.post(b + "/resetar", json={}).status_code == 400  # pede confirmação
    r = client.post(b + "/resetar", json={"confirmo": True})
    assert r.status_code == 200, r.text
    a = r.json()["apuracao"]
    assert a["situacao"] == "rascunho" and a["fechada"] is False and a["numero_declaracao"] is None
    assert r.json()["retificadora"] is False and a["exige_retificadora"] is False
    # recomeça pelo primeiro passo
    assert client.post(b).status_code == 200
    assert client.post(b + "/fechar").status_code == 200


def test_resetar_com_declaracao_na_receita_vira_retificadora(client, monkeypatch):
    eid, b = _transmitida(client, monkeypatch, na_receita=True)
    r = client.post(b + "/resetar", json={"confirmo": True}).json()
    assert r["retificadora"] is True and r["apuracao"]["exige_retificadora"] is True
    assert r["apuracao"]["situacao"] == "rascunho"


def test_resetar_rascunho(client, monkeypatch):
    monkeypatch.setattr(rota, "cliente_integra", lambda db: IntegraOk(None))
    eid = _preparar(client)
    r = client.post(B.format(eid=eid) + "/resetar", json={"confirmo": True})
    assert r.status_code == 200 and r.json()["apuracao"]["fechada"] is False
