"""v0.18.1: PGDAS-D devolve 500 mas entrega a declaração; declaração sem DAS a pagar."""
from datetime import datetime, timedelta, timezone

import pytest

from app.routers import apuracao as rota
from app.services.integra_contador import ErroIntegra
from tests.conftest import nfse
from tests.test_api import login
from tests.test_radar_pgdas import FakeIntegra, b64

BRASILIA = timezone(timedelta(hours=-3))


class Integra500(FakeIntegra):
    """Transmissão responde 500; a consulta mostra a declaração entregue em `entregue_em`."""

    def __init__(self, entregue_em):
        super().__init__()
        self.entregue_em = entregue_em
        self.das = 0

    def declarar(self, cnpj, decl, pa, transmitir):
        if transmitir:
            raise ErroIntegra("SERPRO (500): SN-Entregar: Houve um problema na transmissão. Tente novamente mais tarde.")
        return super().declarar(cnpj, decl, pa, transmitir)

    def consultar_declaracoes(self, cnpj, ano):
        ops = []
        if self.entregue_em:
            ops = [{"indiceDeclaracao": {"numeroDeclaracao": "D500",
                                         "dataHoraTransmissao": self.entregue_em.astimezone(BRASILIA).strftime("%Y%m%d%H%M%S")}}]
        return {"dados": {"periodos": [{"periodoApuracao": int(f"{ano}10"), "operacoes": ops}]}}

    def ultima_declaracao(self, cnpj, pa):
        return {"dados": {"numeroDeclaracao": "D500", "recibo": {"pdf": b64("RECIBO")}, "declaracao": {"pdf": b64("DECL")}}}

    def gerar_das(self, cnpj, pa):
        self.das += 1
        return super().gerar_das(cnpj, pa)


def _preparar(client, com_nota=True):
    login(client)
    eid = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81",
                                             "razao_social": "Alfa", "data_abertura": "2020-01-01"}).json()["id"]
    if com_nota:
        client.post(f"/api/empresas/{eid}/importar-xml", files=[("arquivos", ("1.xml", nfse().encode(), "text/xml"))])
    assert client.post(f"/api/empresas/{eid}/apuracoes/2026-10").status_code == 200
    assert client.post(f"/api/empresas/{eid}/apuracoes/2026-10/fechar").status_code == 200
    return eid


def test_500_mas_entregue_fica_transmitida(client, monkeypatch):
    f = Integra500(datetime.now(timezone.utc))
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    eid = _preparar(client)
    r = client.post(f"/api/empresas/{eid}/apuracoes/2026-10/transmitir-das", json={"confirmo": True})
    assert r.status_code == 200, r.text
    a = r.json()["apuracao"]
    assert a["situacao"] == "transmitida" and a["numero_declaracao"] == "D500" and a["erro_etapa"] is None
    assert r.json()["das"] is not None and f.das == 1


def test_500_sem_entrega_recente_continua_erro_e_confirmar_depois(client, monkeypatch):
    f = Integra500(None)
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    eid = _preparar(client)
    r = client.post(f"/api/empresas/{eid}/apuracoes/2026-10/transmitir-das", json={"confirmo": True})
    assert r.status_code == 502 and "Confirmar entrega" in r.json()["detail"]
    # ainda não aparece na Receita
    assert client.post(f"/api/empresas/{eid}/apuracoes/2026-10/confirmar-transmissao").status_code == 404
    # declaração antiga (de outro sistema) não conta
    f.entregue_em = datetime.now(timezone.utc) - timedelta(days=30)
    assert client.post(f"/api/empresas/{eid}/apuracoes/2026-10/confirmar-transmissao").status_code == 404
    # aparece no e-CAC logo depois do erro
    f.entregue_em = datetime.now(timezone.utc)
    r = client.post(f"/api/empresas/{eid}/apuracoes/2026-10/confirmar-transmissao")
    assert r.status_code == 200 and r.json()["situacao"] == "transmitida"


def test_sem_das_a_pagar_nao_e_erro(client, monkeypatch):
    f = Integra500(None)
    f.declarar = lambda cnpj, decl, pa, transmitir: {"status": 200, "dados": {"idDeclaracao": "D0", "valoresDevidos": []}}
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    eid = _preparar(client, com_nota=False)
    r = client.post(f"/api/empresas/{eid}/apuracoes/2026-10/transmitir-das", json={"confirmo": True})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["sem_das"] is True and j["das"] is None and j["das_erro"] is None and f.das == 0
    assert j["apuracao"]["sem_das"] is True and j["apuracao"]["erro_etapa"] is None
    r = client.post(f"/api/empresas/{eid}/apuracoes/2026-10/das")
    assert r.status_code == 422 and "Sem DAS a pagar" in r.json()["detail"]
    assert client.get(f"/api/empresas/{eid}/apuracoes/2026-10/previa").json()["salva"]["erro_etapa"] is None
