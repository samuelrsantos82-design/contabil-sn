"""v0.10.0: Radar PGDAS (recibo, declaração, extrato e DAS por empresa e download em lote)."""
import base64
import io
import zipfile
from datetime import date

import pytest

from app.routers import apuracao as rota
from app.services import radar_pgdas as rp
from app.services.integra_contador import ErroIntegra
from tests.conftest import nfse
from tests.test_api import login


def b64(txt: str) -> str:
    return base64.b64encode(txt.encode()).decode()


class FakeIntegra:
    def __init__(self):
        self.chamadas = []

    def consultar_declaracoes(self, cnpj, ano):
        self.chamadas.append(("ano", cnpj, ano))
        return {"dados": {"anoCalendario": ano, "periodos": [{"periodoApuracao": int(f"{ano}10"), "operacoes": [
            {"tipoOperacao": "Declaração Original", "indiceDeclaracao": {
                "numeroDeclaracao": "D1", "dataHoraTransmissao": f"{ano}1105101500"}},
            {"tipoOperacao": "Declaração Retificadora", "indiceDeclaracao": {
                "numeroDeclaracao": "D2", "dataHoraTransmissao": f"{ano}1110093000"}},
            {"tipoOperacao": "Geração de DAS", "indiceDas": {
                "numeroDas": "07000000000000001", "datahoraEmissaoDas": f"{ano}1110093100", "dasPago": False}},
        ]}]}}

    def ultima_declaracao(self, cnpj, pa):
        self.chamadas.append(("ultima", cnpj, pa))
        if str(pa).endswith("09"):
            raise ErroIntegra("SERPRO (404): Não há declaração para o período")
        return {"dados": {"numeroDeclaracao": "D2", "recibo": {"nomeArquivo": "r.pdf", "pdf": b64(f"RECIBO {cnpj}")},
                          "declaracao": {"nomeArquivo": "d.pdf", "pdf": b64(f"DECL {cnpj}")}}}

    def extrato_das(self, cnpj, numero):
        self.chamadas.append(("extrato", cnpj, numero))
        return {"dados": {"numeroDas": numero, "extrato": {"nomeArquivo": "e.pdf", "pdf": b64(f"EXTRATO {numero}")}}}

    def gerar_das(self, cnpj, pa):
        self.chamadas.append(("das", cnpj, pa))
        return {"dados": [{"pdf": b64(f"DAS {cnpj}"), "detalhamento": [{"numeroDocumento": "07000000000000002"}]}]}

    def declarar(self, cnpj, decl, pa, transmitir):
        return {"status": 200, "dados": {"idDeclaracao": "D9", "dataHoraTransmissao": "20261112143000",
                                         "recibo": {"pdf": b64("RECIBO T")}, "declaracao": {"pdf": b64("DECL T")},
                                         "valoresDevidos": [{"codigoTributo": 1001, "valor": 10.0}]}}


@pytest.fixture
def fake(monkeypatch):
    f = FakeIntegra()
    monkeypatch.setattr(rota, "cliente_integra", lambda db: f)
    return f


def _empresa(client, cnpj, codigo, nome, anexo="III"):
    r = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": cnpj, "codigo": codigo, "razao_social": nome,
                                           "data_abertura": "2020-01-01", "anexo_padrao": anexo})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def test_periodos_do_ano_pega_a_ultima_transmissao():
    p = FakeIntegra().consultar_declaracoes("1", 2026)
    info = rp.periodos_do_ano(p)[date(2026, 10, 1)]
    assert info["numero_declaracao"] == "D2" and info["numero_das"] == "07000000000000001"
    # 10/11/2026 09:30 em Brasília = 12:30 UTC
    assert info["transmitida_em"].isoformat() == "2026-11-10T12:30:00+00:00"


def test_nome_arquivo_sem_caracteres_proibidos():
    assert rp.nome_arquivo("12", 'A/B: "C" LTDA', "das", date(2026, 10, 1)) == "12 - AB C LTDA - DAS 10-2026.pdf"


def test_radar_consulta_documentos_e_cache(client, fake):
    login(client)
    e1 = _empresa(client, "11.222.333/0001-81", "1", "Alfa LTDA")
    _empresa(client, "45.997.418/0001-53", "2", "Beta LTDA")
    linhas = client.get("/api/radar-pgdas?ano=2026&mes=10").json()["linhas"]
    assert len(linhas) == 2 and all(lin["transmitida_em"] is None for lin in linhas)

    r = client.post("/api/radar-pgdas/consultar", json={"empresas": [e1], "ano": 2026})
    assert r.json() == {"consultadas": 1, "erros": []}
    lin = next(x for x in client.get("/api/radar-pgdas?ano=2026&mes=10").json()["linhas"] if x["empresa_id"] == e1)
    assert lin["transmitida_em"].startswith("2026-11-10T12:30") and lin["numero_das"] == "07000000000000001"

    # recibo: busca uma vez e guarda (recibo e declaração vêm juntos)
    r = client.get(f"/api/radar-pgdas/{e1}/2026-10/recibo")
    assert r.status_code == 200 and r.content == b"RECIBO 11222333000181"
    assert r.headers["content-type"] == "application/pdf"
    assert client.get(f"/api/radar-pgdas/{e1}/2026-10/declaracao").content == b"DECL 11222333000181"
    assert [c[0] for c in fake.chamadas].count("ultima") == 1

    # extrato usa o número do DAS da consulta
    assert client.get(f"/api/radar-pgdas/{e1}/2026-10/extrato").content == b"EXTRATO 07000000000000001"
    # gerar o DAS troca o número e descarta o extrato antigo
    assert client.get(f"/api/radar-pgdas/{e1}/2026-10/das").content == b"DAS 11222333000181"
    lin = next(x for x in client.get("/api/radar-pgdas?ano=2026&mes=10").json()["linhas"] if x["empresa_id"] == e1)
    assert lin["documentos"]["extrato"] is None and lin["documentos"]["recibo"] and lin["documentos"]["das"]
    assert client.get(f"/api/radar-pgdas/{e1}/2026-10/extrato").content == b"EXTRATO 07000000000000002"

    # sem declaração no período: erro claro
    r = client.get(f"/api/radar-pgdas/{e1}/2026-09/recibo")
    assert r.status_code == 502 and "Recibo de 09/2026" in r.json()["detail"]


def test_baixar_varias_empresas_em_zip_com_pasta(client, fake):
    login(client)
    e1 = _empresa(client, "11.222.333/0001-81", "1", "Alfa LTDA")
    e2 = _empresa(client, "45.997.418/0001-53", "2", "Beta LTDA")
    itens = [{"empresa_id": e1, "competencia": "2026-10"}, {"empresa_id": e2, "competencia": "2026-10"}]

    r = client.post("/api/radar-pgdas/baixar", json={"itens": itens, "tipos": []})
    assert r.status_code == 400

    r = client.post("/api/radar-pgdas/baixar", json={"itens": itens, "tipos": ["das", "recibo", "extrato"]})
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    nomes = sorted(z.namelist())
    assert nomes == sorted(f"Radar PGDAS 10-2026/{n}" for n in [
        "1 - Alfa LTDA - DAS 10-2026.pdf", "1 - Alfa LTDA - Recibo 10-2026.pdf", "1 - Alfa LTDA - Extrato 10-2026.pdf",
        "2 - Beta LTDA - DAS 10-2026.pdf", "2 - Beta LTDA - Recibo 10-2026.pdf", "2 - Beta LTDA - Extrato 10-2026.pdf"])
    assert r.headers["x-radar-erros"] == "0"

    # uma empresa e um documento: vem o PDF direto
    r = client.post("/api/radar-pgdas/baixar", json={"itens": itens[:1], "tipos": ["recibo"]})
    assert r.headers["content-type"] == "application/pdf" and r.content == b"RECIBO 11222333000181"

    # o que falhar vai para ERROS.txt, o resto baixa
    itens.append({"empresa_id": e1, "competencia": "2026-09"})
    r = client.post("/api/radar-pgdas/baixar", json={"itens": itens, "tipos": ["recibo"]})
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert "Radar PGDAS 2026/ERROS.txt" in z.namelist() and r.headers["x-radar-erros"] == "1"


def test_transmissao_e_das_pela_apuracao_alimentam_o_radar(client, fake):
    login(client)
    eid = _empresa(client, "11.222.333/0001-81", "1", "Alfa LTDA", anexo="IV")
    assert client.post(f"/api/empresas/{eid}/importar-xml",
                       files=[("arquivos", ("n.xml", nfse(comp="2026-10").encode(), "text/xml"))]).status_code == 200
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    client.post(base)
    client.post(base + "/ciencia-quebra")
    # Anexo IV: o PGDAS-D não exige a folha
    r = client.post(base + "/serpro", json={"transmitir": True, "confirmo": True})
    assert r.status_code == 200, r.text
    lin = client.get("/api/radar-pgdas?ano=2026&mes=10").json()["linhas"][0]
    assert lin["transmitida_em"].startswith("2026-11-12T17:30") and lin["numero_declaracao"] == "D9"
    assert lin["documentos"]["recibo"] and lin["documentos"]["declaracao"]
    assert client.post(base + "/das").status_code == 200
    lin = client.get("/api/radar-pgdas?ano=2026&mes=10").json()["linhas"][0]
    assert lin["documentos"]["das"] and lin["numero_das"] == "07000000000000002"
    assert ("ultima" not in [c[0] for c in fake.chamadas])


def test_grade_anual_uma_linha_por_empresa(client, fake):
    """v0.14.0: Radar em grade (JAN a DEZ) com bolinha verde onde houve transmissão."""
    login(client)
    e1 = _empresa(client, "11.222.333/0001-81", "1", "Alfa LTDA")
    r = client.post("/api/empresas", json={"competencia_inicio": "2026-06", "cnpj": "45.997.418/0001-53", "codigo": "2",
                                           "razao_social": "Beta LTDA", "data_abertura": "2020-01-01"})
    e2 = r.json()["id"]
    client.post("/api/radar-pgdas/consultar", json={"empresas": [e1], "ano": 2026})
    g = client.get("/api/radar-pgdas/grade?ano=2026").json()
    assert [x["empresa_id"] for x in g["empresas"]] == [e1, e2]
    alfa, beta = g["empresas"]
    assert sorted(alfa["meses"]) == [f"{m:02d}" for m in range(1, 13)]
    assert alfa["meses"]["10"]["transmitida"] is True and alfa["meses"]["10"]["numero_das"] == "07000000000000001"
    assert alfa["meses"]["09"]["transmitida"] is False
    # Competência início 06/2026: antes disso a empresa não era cliente
    assert beta["meses"]["05"] is None and beta["meses"]["06"]["transmitida"] is False
    # Beta só passou a ser cliente em 2026: não aparece em 2025
    assert [x["empresa_id"] for x in client.get("/api/radar-pgdas/grade?ano=2025").json()["empresas"]] == [e1]
