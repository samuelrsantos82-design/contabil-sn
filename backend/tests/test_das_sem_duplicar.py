"""v0.14.0: Transmitir/Gerar DAS numa ação só e o DAS sem duplicar na Receita.

Cada GERARDAS12 emite um DAS novo (uma linha a mais no PGDAS-D/e-CAC). O sistema
reaproveita o DAS guardado, não deixa dois pedidos rodarem juntos e, se a Receita não
responder (504), só gera outro com confirmação."""
from datetime import date, datetime, timezone

import httpx
import pytest
from sqlalchemy.orm import Session

from app.routers import apuracao as rota
from app.services import integra_contador as ic
from app.services import radar_pgdas as rp
from app.services.integra_contador import ClienteIntegra, ErroIntegra
from tests.conftest import nfse
from tests.test_api import login
from tests.test_radar_pgdas import FakeIntegra, _empresa


@pytest.fixture
def fake(monkeypatch):
    f = FakeIntegra()
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    return f


def _preparar(client):
    login(client)
    eid = _empresa(client, "11.222.333/0001-81", "1", "Alfa LTDA", anexo="IV")
    assert client.post(f"/api/empresas/{eid}/importar-xml",
                       files=[("arquivos", ("n.xml", nfse(comp="2026-10").encode(), "text/xml"))]).status_code == 200
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    client.post(base)
    client.post(base + "/ciencia-quebra")
    return eid, base


def _qtd_das(fake):
    return [c[0] for c in fake.chamadas].count("das")


def test_transmitir_gerar_das_numa_acao_e_sem_repetir(client, fake):
    eid, base = _preparar(client)
    assert client.post(base + "/transmitir-das", json={}).status_code == 400  # sem confirmar

    r = client.post(base + "/transmitir-das", json={"confirmo": True})
    assert r.status_code == 200, r.text
    js = r.json()
    assert js["transmitiu"] and js["apuracao"]["situacao"] == "transmitida" and js["apuracao"]["das_gerado_em"]
    assert js["das"]["pdf_base64"] and js["das"]["reaproveitado"] is False and js["das_erro"] is None
    assert _qtd_das(fake) == 1

    # clicar de novo (ou Gerar DAS, ou abrir o DAS no Radar) não emite outro DAS
    js = client.post(base + "/transmitir-das", json={"confirmo": True}).json()
    assert not js["transmitiu"] and js["das"]["reaproveitado"] is True
    assert client.post(base + "/das").json()["reaproveitado"] is True
    assert client.get(f"/api/radar-pgdas/{eid}/2026-10/das").status_code == 200
    client.post("/api/radar-pgdas/baixar", json={"itens": [{"empresa_id": eid, "competencia": "2026-10"}], "tipos": ["das"]})
    assert _qtd_das(fake) == 1


def test_transmitiu_mas_o_das_falhou(client, fake, monkeypatch):
    _, base = _preparar(client)

    def falha(cnpj, pa):
        raise ErroIntegra("SERPRO (400): erro qualquer")
    monkeypatch.setattr(fake, "gerar_das", falha)
    js = client.post(base + "/transmitir-das", json={"confirmo": True}).json()
    assert js["transmitiu"] and js["apuracao"]["situacao"] == "transmitida"
    assert js["das"] is None and "erro qualquer" in js["das_erro"]


def test_sem_resposta_da_receita_pede_confirmacao(client, fake, monkeypatch):
    _, base = _preparar(client)
    client.post(base + "/serpro", json={"transmitir": True, "confirmo": True})
    original = fake.gerar_das

    def timeout(cnpj, pa):
        fake.chamadas.append(("das", cnpj, pa))
        raise ErroIntegra("SERPRO (504) GERARDAS12: " + ic.MSG_INDETERMINADO, indeterminado=True)
    monkeypatch.setattr(fake, "gerar_das", timeout)
    r = client.post(base + "/das")
    assert r.status_code == 502 and "PODE ter sido concluída" in r.json()["detail"]

    monkeypatch.setattr(fake, "gerar_das", original)
    r = client.post(base + "/das")
    assert r.status_code == 409 and "PODE ter sido gerado" in r.json()["detail"]
    assert _qtd_das(fake) == 1  # o bloqueio não chamou o SERPRO
    # no Radar também fica bloqueado
    assert "PODE ter sido gerado" in client.get(base.replace("/api/empresas/", "/api/radar-pgdas/")
                                               .replace("/apuracoes", "") + "/das").json()["detail"]

    r = client.post(base + "/das", json={"confirmar_pendente": True})
    assert r.status_code == 200 and r.json()["reaproveitado"] is False
    assert client.post(base + "/das").json()["reaproveitado"] is True  # pendência resolvida
    assert _qtd_das(fake) == 2


def test_dois_pedidos_ao_mesmo_tempo(client, fake):
    eid, base = _preparar(client)
    client.post(base + "/serpro", json={"transmitir": True, "confirmo": True})
    with rp.trava_das(eid, date(2026, 10, 1)):
        r = client.post(base + "/das")
    assert r.status_code == 429 and "em andamento" in r.json()["detail"]
    assert _qtd_das(fake) == 0
    assert client.post(base + "/das").status_code == 200


def test_das_vencido_e_gerado_de_novo(client, fake):
    eid, base = _preparar(client)
    client.post(base + "/transmitir-das", json={"confirmo": True})
    from app import db as banco
    from app.models import DocumentoPgdas
    with Session(banco.get_engine()) as s:
        doc = s.query(DocumentoPgdas).filter_by(empresa_id=eid, tipo="das").one()
        doc.obtido_em = datetime(2026, 11, 5, 12, tzinfo=timezone.utc)
        assert rp.das_desatualizado(doc, date(2026, 10, 1), hoje=date(2026, 11, 21))
        assert not rp.das_desatualizado(doc, date(2026, 10, 1), hoje=date(2026, 11, 20))


def test_retificadora_descarta_o_das_antigo(client, fake):
    eid, base = _preparar(client)
    client.post(base + "/transmitir-das", json={"confirmo": True})
    from app import db as banco
    with Session(banco.get_engine()) as s:
        rp.registrar_transmissao(s, eid, date(2026, 10, 1), {"dados": {"idDeclaracao": "D10"}})
        s.commit()
        assert rp.documento(s, eid, date(2026, 10, 1), "das") is None


_CLIENTE_HTTP = httpx.Client


def _cliente_com_resposta(monkeypatch, resposta):
    pedidos = []

    def tratar(req: httpx.Request):
        pedidos.append(req)
        if isinstance(resposta, Exception):
            raise resposta
        return resposta

    def fabrica(*a, **kw):
        kw.pop("verify", None)
        return _CLIENTE_HTTP(transport=httpx.MockTransport(tratar))
    monkeypatch.setattr(ic.httpx, "Client", fabrica)
    return ClienteIntegra("33683111000107", modo_teste=True), pedidos


def test_cliente_504_e_timeout_sao_indeterminados_e_sem_repeticao(monkeypatch):
    cli, pedidos = _cliente_com_resposta(monkeypatch, httpx.Response(504, json={"mensagens": []}))
    with pytest.raises(ErroIntegra) as ex:
        cli.gerar_das("11222333000181", 202610)
    assert ex.value.indeterminado and len(pedidos) == 1
    assert pedidos[0].headers["X-Request-Tag"] == "233683111000107211222333000181" + "02"

    cli, pedidos = _cliente_com_resposta(monkeypatch, httpx.ReadTimeout("lento"))
    with pytest.raises(ErroIntegra) as ex:
        cli.gerar_das("11222333000181", 202610)
    assert ex.value.indeterminado and len(pedidos) == 1

    # consulta sem resposta não é indeterminada (não gera nada na Receita)
    cli, _ = _cliente_com_resposta(monkeypatch, httpx.Response(504, json={}))
    with pytest.raises(ErroIntegra) as ex:
        cli.consultar_declaracoes("11222333000181", 2026)
    assert not ex.value.indeterminado
