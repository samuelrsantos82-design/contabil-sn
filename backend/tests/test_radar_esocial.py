"""v0.16.0: fechamento S-1299 com a opção da DCTFWeb, Radar e-Social e Tabelas de Cálculo (INSS e IRRF)."""
from datetime import date
from decimal import Decimal as D
from types import SimpleNamespace

from lxml import etree

from app.routers.trabalhista import regra_fechamento
from app.services import esocial_eventos as ev
from tests.test_api import login
from tests.test_esocial_envio import ESocialFalso, _enviar, _simular
from tests.test_trabalhista import _preparar, validar_xsd

COMP = "2026-11"


def _radar(client, eid):
    r = client.get("/api/trabalhista/radar", params={"competencia": COMP}).json()
    return next(x for x in r["empresas"] if x["empresa_id"] == eid), r


def _consultar(client):
    return client.post("/api/trabalhista/fases/consultar", json={}).json()


def _ate_fase3(client, e):
    for fase in (1, 1, 2, 3):
        assert _enviar(client, fase, e["id"])["enviados"] == 1
        _consultar(client)


def _fechar(client, eid, dctf=False):
    return client.post("/api/trabalhista/fechamento",
                       json={"competencia": COMP, "empresas": [eid], "transmitir_dctfweb": dctf}).json()


def test_s1299_transdctfweb_valido_no_xsd():
    e = SimpleNamespace(cnpj="11222333000181", esocial_class_trib="01")
    com = ev.s1299(e, date(2026, 11, 1), True, True, 1, trans_dctfweb=True).xml
    sem = ev.s1299(e, date(2026, 11, 1), True, True, 1).xml
    assert b"<transDCTFWeb>S</transDCTFWeb>" in com and b"transDCTFWeb" not in sem
    # antes de 10/2021 não vai; no MEI vai sempre
    assert b"transDCTFWeb" not in ev.s1299(e, date(2021, 9, 1), True, True, 1, trans_dctfweb=True).xml
    mei = SimpleNamespace(cnpj="11222333000181", esocial_class_trib="04")
    assert b"<transDCTFWeb>S</transDCTFWeb>" in ev.s1299(mei, date(2026, 11, 1), False, False, 1).xml
    # valida contra o XSD oficial (com uma assinatura de mentira só para a estrutura)
    from app.services.esocial import assinar
    from app.services.certificados import pem_chave_e_cert
    from tests.test_certificado import gera_pfx
    chave, cert = pem_chave_e_cert(gera_pfx(), "1234")
    validar_xsd("S-1299", assinar(com, chave, cert))


def test_regras_do_fechamento():
    e = SimpleNamespace(esocial_class_trib="01")
    comp = date(2026, 11, 1)
    base = {"estados": {"S-1200": [], "S-1210": []}, "s1000_ok": True, "ultimo": None, "socios_pl": [],
            "tem_pl": False, "tem_remun": False, "tem_pgtos": False}
    assert regra_fechamento(e, comp, base, date(2026, 12, 18)) is None  # sem movimento
    assert "futura" in regra_fechamento(e, date(2027, 1, 1), base, date(2026, 12, 18))
    assert "S-1000" in regra_fechamento(e, comp, {**base, "s1000_ok": False}, date(2026, 12, 18))
    assert "Calcule o pró-labore" in regra_fechamento(e, comp, {**base, "socios_pl": [1]}, date(2026, 12, 18))
    pend = {**base, "estados": {"S-1200": [{"tipo": "S-1200", "descricao": "Remuneração", "situacao": "rejeitado"}], "S-1210": []}}
    assert "S-1200 Remuneração" in regra_fechamento(e, comp, pend, date(2026, 12, 18))
    assert "já fechada" in regra_fechamento(e, comp, {**base, "ultimo": SimpleNamespace(situacao="aceito")}, date(2026, 12, 18))
    assert "aguardando" in regra_fechamento(e, comp, {**base, "ultimo": SimpleNamespace(situacao="enviado")}, date(2026, 12, 18))
    # rejeitado pode fechar de novo
    assert regra_fechamento(e, comp, {**base, "ultimo": SimpleNamespace(situacao="rejeitado")}, date(2026, 12, 18)) is None


def test_radar_e_fechamento_com_dctfweb(client, monkeypatch):
    login(client)
    e = _preparar(client)
    falso = ESocialFalso()
    _simular(monkeypatch, falso)

    l, r = _radar(client, e["id"])
    assert r["prazo"] == "2026-12-15"
    assert l["colunas"]["S-1200"]["status"] == "nao_enviado" and l["colunas"]["S-1210"]["status"] == "nao_enviado"
    assert l["pode_fechar"] is False and "S-1000" in l["motivo"]
    assert _fechar(client, e["id"])["resultados"][0]["ok"] is False

    _ate_fase3(client, e)
    l, _ = _radar(client, e["id"])
    assert l["colunas"]["S-1200"]["status"] == "aceito" and l["colunas"]["S-1210"]["status"] == "aceito"
    assert l["pode_fechar"] is True and l["colunas"]["DCTFWEB"]["status"] == "sem"

    f = _fechar(client, e["id"], dctf=True)
    assert f["enviados"] == 1 and "DCTFWeb" in f["resultados"][0]["mensagem"]
    l, _ = _radar(client, e["id"])
    assert l["colunas"]["S-1299"]["status"] == "enviado" and l["colunas"]["DCTFWEB"]["status"] == "enviado"
    assert _fechar(client, e["id"])["resultados"][0]["ok"] is False  # não fecha duas vezes

    _consultar(client)
    l, _ = _radar(client, e["id"])
    assert l["colunas"]["S-1299"]["status"] == "aceito" and l["colunas"]["DCTFWEB"]["status"] == "transmitida"
    assert "já fechada" in l["motivo"]
    # o lote do fechamento foi no grupo 3, com transDCTFWeb e evtRemun/evtPgtos = S
    ultimo = [p for p in falso.pedidos if "EnviarLoteEventos" in p.headers["SOAPAction"]][-1]
    raiz = etree.fromstring(ultimo.content)
    assert next(raiz.iter("{*}envioLoteEventos")).get("grupo") == "3"
    assert next(raiz.iter("{*}transDCTFWeb")).text == "S"
    assert next(raiz.iter("{*}evtRemun")).text == "S" and next(raiz.iter("{*}evtPgtos")).text == "S"
    # as fases do acompanhamento não ficam com o lote do fechamento
    fases = client.get("/api/trabalhista/fases", params={"competencia": COMP, "empresa_id": e["id"]}).json()
    assert fases["empresas"][0]["fases"]["3"]["status"] == "concluido"


def test_fechamento_sem_dctfweb_fica_em_andamento(client, monkeypatch):
    login(client)
    e = _preparar(client)
    _simular(monkeypatch, ESocialFalso())
    _ate_fase3(client, e)
    assert _fechar(client, e["id"], dctf=False)["enviados"] == 1
    _consultar(client)
    l, _ = _radar(client, e["id"])
    assert l["colunas"]["S-1299"]["status"] == "aceito" and l["colunas"]["DCTFWEB"]["status"] == "em_andamento"


def test_fechamento_rejeitado_aparece_e_pode_reenviar(client, monkeypatch):
    login(client)
    e = _preparar(client)
    falso = ESocialFalso()
    _simular(monkeypatch, falso)
    _ate_fase3(client, e)
    falso.rejeitar = {"S-1299": ("1300", "Existem eventos pendentes para o período")}
    _fechar(client, e["id"], dctf=True)
    _consultar(client)
    l, _ = _radar(client, e["id"])
    c = l["colunas"]["S-1299"]
    assert c["status"] == "rejeitado" and c["eventos"][0]["ocorrencias"][0]["codigo"] == "1300"
    assert l["pode_fechar"] is True and l["colunas"]["DCTFWEB"]["status"] == "sem"


# ---------------- Tabelas de Cálculo ----------------
def test_tabelas_padrao_e_vigente(client):
    login(client)
    r = client.get("/api/tabelas-calculo", params={"competencia": "2026-11"}).json()
    vig = {t["vigencia"]: t for t in r["inss"]}
    assert set(vig) == {"2025-01", "2026-01"}
    t26 = vig["2026-01"]
    assert t26["salario_minimo"] == "1621.00" and t26["teto"] == "8475.55" and t26["aliquota_ci"] == "11"
    assert [f["ate"] for f in t26["faixas"]] == ["1621.00", "2902.84", "4354.27", "8475.55"]
    assert r["vigente"]["inss"] == t26["id"]
    irrf = {t["vigencia"]: t for t in r["irrf"]}
    assert set(irrf) == {"2025-05", "2026-01"}
    assert irrf["2026-01"]["isencao_ate"] == "5000.00" and irrf["2026-01"]["faixas"][-1]["ate"] is None
    assert r["vigente"]["irrf"] == irrf["2026-01"]["id"]
    assert client.get("/api/tabelas-calculo", params={"competencia": "2025-06"}).json()["vigente"]["irrf"] == irrf["2025-05"]["id"]


def _inss_2027(**extra):
    return {"vigencia": "2027-01", "salario_minimo": "1700.00", "teto": "8900.00", "aliquota_ci": "11",
            "faixas": [{"ate": "1700.00", "aliquota": "7.5"}, {"ate": "3000.00", "aliquota": "9"},
                       {"ate": "4500.00", "aliquota": "12"}, {"ate": "8900.00", "aliquota": "14"}], **extra}


def test_regras_do_cadastro_inss(client):
    login(client)
    assert client.post("/api/tabelas-calculo/inss", json=_inss_2027()).status_code == 200
    # mesma vigência
    r = client.post("/api/tabelas-calculo/inss", json=_inss_2027())
    assert r.status_code == 400 and "vigência" in r.json()["detail"]
    ruins = [
        ({"vigencia": "2028-01", "teto": "1500.00"}, "teto"),
        ({"vigencia": "2028-01", "faixas": [{"ate": "1800.00", "aliquota": "7.5"}, {"ate": "8900.00", "aliquota": "14"}]}, "salário mínimo"),
        ({"vigencia": "2028-01", "faixas": [{"ate": "1700.00", "aliquota": "7.5"}, {"ate": "8000.00", "aliquota": "14"}]}, "teto"),
        ({"vigencia": "2028-01", "faixas": [{"ate": "1700.00", "aliquota": "9"}, {"ate": "8900.00", "aliquota": "7.5"}]}, "alíquota"),
        ({"vigencia": "2028-01", "aliquota_ci": "120"}, "entre 0 e 100"),
        ({"vigencia": "2028-01", "salario_minimo": "1700.001"}, "casas"),
    ]
    for extra, trecho in ruins:
        r = client.post("/api/tabelas-calculo/inss", json=_inss_2027(**extra))
        assert r.status_code == 400 and trecho in r.json()["detail"], (extra, r.text)


def test_regras_do_cadastro_irrf_e_pro_labore_usa_tabela(client):
    login(client)
    base = client.get("/api/tabelas-calculo").json()["irrf"][0]
    nova = {**base, "vigencia": "2026-12", "deducao_dependente": "200.00"}
    nova["faixas"] = [dict(f) for f in base["faixas"]]
    nova["faixas"][2]["deduzir"] = "400.00"  # parcela a deduzir incoerente
    r = client.post("/api/tabelas-calculo/irrf", json=nova)
    assert r.status_code == 400 and "394.16" in r.json()["detail"]
    nova["faixas"][2]["deduzir"] = "394.16"
    nova["faixas"][-1]["ate"] = "9999.00"
    assert "última faixa" in client.post("/api/tabelas-calculo/irrf", json=nova).json()["detail"]
    nova["faixas"][-1]["ate"] = None
    assert "4 campos" in client.post("/api/tabelas-calculo/irrf", json={**nova, "reducao_b": None}).json()["detail"]
    assert "zero" in client.post("/api/tabelas-calculo/irrf", json={**nova, "reducao_a": "900.00"}).json()["detail"]
    r = client.post("/api/tabelas-calculo/irrf", json=nova)
    assert r.status_code == 200, r.text

    # pró-labore de 12/2026 com 1 dependente usa a dedução nova (200,00); 11/2026 usa a tabela de 2026-01
    s12 = client.get("/api/trabalhista/pro-labore/simular", params={"valor": "6000", "competencia": "2026-12", "dependentes": 1}).json()
    s11 = client.get("/api/trabalhista/pro-labore/simular", params={"valor": "6000", "competencia": "2026-11", "dependentes": 1}).json()
    assert D(s12["base_irrf"]) == D("6000") - D("660.00") - D("200.00")
    assert D(s11["base_irrf"]) == D("6000") - D("660.00") - D("189.59")

    # INSS do contribuinte individual segue a alíquota da tabela
    inss = client.get("/api/tabelas-calculo").json()["inss"][0]
    client.put(f"/api/tabelas-calculo/inss/{inss['id']}", json={**inss, "aliquota_ci": "20"})
    s = client.get("/api/tabelas-calculo/simular", params={"valor": "6000", "competencia": "2026-11"}).json()
    assert s["inss"] == "1200.00"

    # não apaga a última tabela
    ids = [t["id"] for t in client.get("/api/tabelas-calculo").json()["irrf"]]
    for i in ids[:-1]:
        assert client.delete(f"/api/tabelas-calculo/irrf/{i}").status_code == 200
    r = client.delete(f"/api/tabelas-calculo/irrf/{ids[-1]}")
    assert r.status_code == 400 and "única" in r.json()["detail"]


def test_s1000_de_outro_sistema_libera_fechamento(client, monkeypatch):
    """v0.16.1: empresa cujo S-1000 foi enviado por outro sistema (eventos importados do e-Social)."""
    login(client)
    e = _preparar(client)
    from app import db as banco
    from app.models import EsocialEvento
    from sqlalchemy.orm import Session
    l, _ = _radar(client, e["id"])
    assert "Buscar no e-Social" in l["motivo"]
    with Session(banco.get_engine()) as s:
        s.add(EsocialEvento(empresa_id=e["id"], tipo="S-1005", referencia="11222333000181", id_evento="X" * 36,
                            xml="<x/>", situacao="importado"))
        s.commit()
    l, _ = _radar(client, e["id"])
    assert "S-1000" not in (l["motivo"] or "")
