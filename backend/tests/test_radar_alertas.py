"""v0.17.5: multa por atraso (MAED) e malha no Radar PGDAS; multa da DCTFWeb no Radar e-Social."""
from datetime import date, datetime, timezone

from app.routers.radar_pgdas import _alertas
from app.services import radar_pgdas as rp
from app.services.datas_pagamento import prazo_dctfweb, prazo_pgdas


def test_prazos():
    assert prazo_pgdas(date(2026, 1, 1)) == date(2026, 2, 20)   # sexta
    assert prazo_pgdas(date(2025, 12, 1)) == date(2026, 1, 20)  # terça
    assert prazo_pgdas(date(2026, 5, 1)) == date(2026, 6, 22)   # 20/06/2026 é sábado: vai para segunda
    assert prazo_dctfweb(date(2026, 1, 1)) == date(2026, 2, 13)  # 15/02/2026 é domingo: volta para sexta
    assert prazo_dctfweb(date(2026, 10, 1)) == date(2026, 11, 13)  # 15/11 feriado (domingo): sexta 13


def test_periodos_le_malha_e_data_da_original():
    resp = {"dados": {"anoCalendario": 2026, "periodos": [{"periodoApuracao": 202601, "operacoes": [
        {"tipoOperacao": "Declaração Original", "indiceDeclaracao": {"numeroDeclaracao": "1", "dataHoraTransmissao": "20260225100000", "malha": None}},
        {"tipoOperacao": "Declaração Retificadora", "indiceDeclaracao": {"numeroDeclaracao": "2", "dataHoraTransmissao": "20260310100000", "malha": "Retida em Malha"}},
    ]}]}}
    info = rp.periodos_do_ano(resp)[date(2026, 1, 1)]
    assert info["numero_declaracao"] == "2" and info["malha"] == "Retida em Malha"
    assert info["original_em"].astimezone(rp.BRASILIA).date() == date(2026, 2, 25)


def test_alertas_multa_e_malha():
    br = lambda *a: datetime(*a, tzinfo=rp.BRASILIA).astimezone(timezone.utc)
    a = _alertas(date(2026, 1, 1), br(2026, 2, 25, 10), "Retida em Malha")
    assert a["multa_atraso"] and a["em_malha"] and a["prazo"] == "2026-02-20"
    assert not _alertas(date(2026, 1, 1), br(2026, 2, 20, 23), None)["multa_atraso"]  # no prazo
    assert not _alertas(date(2025, 10, 1), br(2025, 12, 1, 10), None)["multa_atraso"]  # entrega antes de 2026
    assert not _alertas(date(2026, 1, 1), br(2026, 2, 10), "Liberada")["em_malha"]


def test_dctfweb_transmitida_depois_do_prazo_tem_multa(client, monkeypatch):
    from sqlalchemy import select
    from app.db import get_db
    from app.models import EsocialEvento
    from tests.test_api import login
    from tests.test_esocial_envio import ESocialFalso, _simular
    from tests.test_radar_esocial import _ate_fase3, _consultar, _fechar, _radar
    from tests.test_trabalhista import _preparar
    login(client)
    e = _preparar(client)
    _simular(monkeypatch, ESocialFalso())
    _ate_fase3(client, e)
    _fechar(client, e["id"], dctf=True)
    _consultar(client)
    db = next(get_db())
    ev = db.scalar(select(EsocialEvento).where(EsocialEvento.tipo == "S-1299"))
    for quando, multa in ((datetime(2026, 12, 15, 20, tzinfo=timezone.utc), False),   # 17h em Brasília, no prazo
                          (datetime(2026, 12, 16, 13, tzinfo=timezone.utc), True)):
        ev.processado_em = quando
        db.commit()
        d = _radar(client, e["id"])[0]["colunas"]["DCTFWEB"]
        assert d["status"] == "transmitida" and d["prazo"] == "2026-12-15" and d["multa_atraso"] is multa, d
    assert "MAED" in d["texto"]
    db.close()
