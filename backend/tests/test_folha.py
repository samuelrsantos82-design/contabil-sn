"""v0.17.0: Cadastro Pró-labore (dados e status do S-2300) e Cálculo Folha (cálculo, envio dos periódicos com
fechamento agendado e DCTFWeb, holerite em PDF, recibo/DARF da DCTFWeb e download em lote)."""
import base64
from datetime import date
import io
import zipfile

from pypdf import PdfReader

from app.routers import folha as fl
from tests.test_api import login
from tests.test_esocial_envio import ESocialFalso, _enviar, _simular
from tests.test_trabalhista import SOCIO, _empresa, _preparar

COMP = "2026-11"


def _cad(client):
    return client.get("/api/trabalhista/pro-labore/cadastro").json()


def _folha(client, comp=COMP):
    return client.get("/api/trabalhista/folha", params={"competencia": comp}).json()


def test_cadastro_pro_labore_regras_e_status_s2300(client, monkeypatch):
    login(client)
    e = _preparar(client)
    c = _cad(client)
    l = c["linhas"][0]
    assert l["valor"] == "6000.00" and l["inicio"] == "2024-01-10" and l["categoria"] == "723"
    assert l["s2300"]["situacao"] == "pronto"
    sid = l["socio_id"]
    base = {"valor": "6500.00", "inicio": "2024-01-10", "categoria": "723", "dependentes": 1, "cbo": "121010", "cargo": "Diretor"}
    for extra, trecho in [({"valor": "0"}, "valor"), ({"categoria": "701"}, "Categoria"), ({"cbo": "12"}, "CBO"),
                          ({"dependentes": -1}, "Dependentes")]:
        r = client.put(f"/api/trabalhista/pro-labore/socio/{sid}", json={**base, **extra})
        assert r.status_code == 400 and trecho in r.json()["detail"], r.text
    assert client.put(f"/api/trabalhista/pro-labore/socio/{sid}", json=base).status_code == 200
    l = _cad(client)["linhas"][0]
    assert l["valor"] == "6500.00" and l["dependentes"] == 1 and l["cargo"] == "Diretor"

    # S-2300 aceito: o início não muda mais aqui
    _simular(monkeypatch, ESocialFalso())
    for f in (1, 1):
        _enviar(client, f, e["id"])
        client.post("/api/trabalhista/fases/consultar", json={})
    r = client.post("/api/trabalhista/pro-labore/s2300/enviar", json={"empresas": [e["id"]]}).json()
    assert r["enviados"] == 1, r
    client.post("/api/trabalhista/fases/consultar", json={})
    assert _cad(client)["linhas"][0]["s2300"]["situacao"] == "aceito"
    r = client.put(f"/api/trabalhista/pro-labore/socio/{sid}", json={**base, "inicio": "2024-02-01"})
    assert r.status_code == 400 and "S-2300" in r.json()["detail"]


def test_quadro_societario_sem_valor_do_pro_labore(client):
    login(client)
    e = _empresa(client, socios=[{**SOCIO, "valor_pro_labore": None, "esocial_inicio": None}])
    assert e["socios"][0]["tem_pro_labore"] is True
    assert _cad(client)["linhas"][0]["valor"] is None


def test_folha_so_a_partir_do_inicio(client):
    login(client)
    _empresa(client, socios=[{**SOCIO, "esocial_inicio": "2026-11-20"}])
    assert _folha(client, "2026-10")["linhas"] == [] and _folha(client, "2026-10")["inicio_depois"] == 1
    f = _folha(client, "2026-11")
    l = f["linhas"][0]
    assert l["calculado"] is False and l["inss"] == "660.00" and l["docs"]["holerite"] is False
    r = client.post("/api/trabalhista/folha/calcular", json={"competencia": "2026-10", "socio_ids": [l["socio_id"]]}).json()
    assert r["gerados"] == [] and "começa em 11/2026" in r["erros"][0]
    r = client.post("/api/trabalhista/folha/calcular", json={"competencia": COMP, "socio_ids": [l["socio_id"]]}).json()
    assert len(r["gerados"]) == 1 and not r["erros"]
    l = _folha(client)["linhas"][0]
    assert l["calculado"] is True and l["docs"]["holerite"] is True and l["data_pagamento"] == "2026-11-30"


def test_enviar_eventos_com_fechamento_agendado_e_dctfweb(client, monkeypatch):
    login(client)
    e = _preparar(client)
    falso = ESocialFalso()
    _simular(monkeypatch, falso)
    for f in (1, 1, 2):
        _enviar(client, f, e["id"])
        client.post("/api/trabalhista/fases/consultar", json={})
    r = client.post("/api/trabalhista/folha/enviar", json={"competencia": COMP, "empresas": [e["id"]], "remuneracao": True,
                                                            "fechamento": True, "dctfweb": True}).json()
    etapas = {x["etapa"]: x for x in r["resultados"][0]["etapas"]}
    assert etapas["Remuneração e pagamento"]["ok"] and "Agendado" in etapas["Fechamento"]["mensagem"]
    l = _folha(client)["linhas"][0]
    assert l["s1200"]["situacao"] == "enviado" and "agendado" in l["s1299"]["texto"]
    c = client.post("/api/trabalhista/fases/consultar", json={}).json()  # aceita S-1200/S-1210 e já fecha
    assert c["fechamentos"] and "DCTFWeb" in c["fechamentos"][0]
    client.post("/api/trabalhista/fases/consultar", json={})
    l = _folha(client)["linhas"][0]
    assert l["s1200"]["situacao"] == "aceito" and l["s1210"]["situacao"] == "aceito"
    assert l["s1299"]["status"] == "aceito" and l["dctfweb"]["status"] == "transmitida"
    # depois de enviado, o cálculo não muda
    r = client.post("/api/trabalhista/folha/calcular", json={"competencia": COMP, "socio_ids": [l["socio_id"]]}).json()
    assert not r["gerados"] and "já foi aceita" in r["erros"][0]


PDF_FALSO = b"%PDF-1.4 teste"


class IntegraFalso:
    def __init__(self):
        self.chamadas = []

    def dctfweb_recibo(self, cnpj, ano, mes):
        self.chamadas.append(("recibo", cnpj, ano, mes))
        return {"dados": {"PDFByteArrayBase64": base64.b64encode(PDF_FALSO).decode()}}

    def dctfweb_darf(self, cnpj, ano, mes):
        self.chamadas.append(("darf", cnpj, ano, mes))
        return {"dados": {"PDFByteArrayBase64": base64.b64encode(PDF_FALSO).decode()}}


def test_holerite_dctfweb_e_baixar_em_lote(client, monkeypatch):
    login(client)
    e = _preparar(client)  # já calcula 11/2026
    integra = IntegraFalso()
    monkeypatch.setattr(fl, "cliente_integra", lambda db: integra)
    sid = _folha(client)["linhas"][0]["socio_id"]
    r = client.get(f"/api/trabalhista/folha/{e['id']}/{COMP}/holerite", params={"socio_id": sid})
    assert r.status_code == 200 and r.content[:4] == b"%PDF"
    pdf = PdfReader(io.BytesIO(r.content))
    texto = pdf.pages[0].extract_text()
    assert len(pdf.pages) == 1 and texto.count("RECIBO DE PAGAMENTO") == 2 and "Holerite" not in texto and "CONTRIBUINTE" in texto  # duas vias na mesma página
    assert "1ª VIA" in texto and "2ª VIA" in texto and "5.340,00" in texto  # base do IR

    # DARF: emitido uma vez e guardado
    for _ in range(2):
        assert client.get(f"/api/trabalhista/folha/{e['id']}/{COMP}/darf").content == PDF_FALSO
    assert [c[0] for c in integra.chamadas] == ["darf"] and integra.chamadas[0][2:] == (2026, 11)
    assert _folha(client)["linhas"][0]["docs"]["darf"]

    # lote: duas empresas, os 3 documentos, tudo na mesma pasta
    e2 = _empresa(client, cnpj="45.997.418/0001-53", razao_social="Outra LTDA", codigo="8")
    client.post("/api/trabalhista/pro-labore/gerar", json={"competencia": COMP, "socio_ids": [e2["socios"][0]["id"]]})
    r = client.post("/api/trabalhista/folha/baixar", json={"itens": [{"empresa_id": e["id"], "competencia": COMP},
                                                                     {"empresa_id": e2["id"], "competencia": COMP}],
                                                            "tipos": ["holerite", "recibo", "darf"]})
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    nomes = z.namelist()
    assert len(nomes) == 6 and len({n.split("/")[0] for n in nomes}) == 1
    assert nomes[0].startswith("Folha pró-labore 11-2026/")
    assert sum("Holerite" in n for n in nomes) == 2 and sum("DARF" in n for n in nomes) == 2


def test_datas_de_pagamento_do_cadastro(client):
    """v0.17.2: Data Pagamento Pró-labore e Data Pagamento Lucros (último dia ou 5º dia útil do mês seguinte)."""
    from app.services.datas_pagamento import quinto_dia_util, ultimo_dia
    # sábado conta, domingo e feriado nacional não
    assert quinto_dia_util(date(2026, 11, 1)) == date(2026, 12, 5)  # 1/12 ter ... 5/12 sáb
    assert quinto_dia_util(date(2026, 12, 1)) == date(2027, 1, 7)  # 1/1 feriado, 3/1 domingo
    assert quinto_dia_util(date(2026, 3, 1)) == date(2026, 4, 7)  # 3/4 Sexta-feira Santa, 5/4 domingo
    assert ultimo_dia(date(2028, 2, 1)) == date(2028, 2, 29)
    login(client)
    e = _preparar(client)
    l = _cad(client)["linhas"][0]
    assert l["pagamento_pro_labore"] == "ultimo_dia" and l["pagamento_lucros"] == "ultimo_dia"
    base = {"valor": "6000.00", "inicio": l["inicio"], "categoria": "723"}
    r = client.put(f"/api/trabalhista/pro-labore/socio/{l['socio_id']}", json={**base, "pagamento_pro_labore": "outro"})
    assert r.status_code == 400
    r = client.put(f"/api/trabalhista/pro-labore/socio/{l['socio_id']}",
                   json={**base, "pagamento_pro_labore": "quinto_dia_util", "pagamento_lucros": "quinto_dia_util"})
    assert r.status_code == 200
    l = _cad(client)["linhas"][0]
    assert l["pagamento_pro_labore"] == "quinto_dia_util" and l["pagamento_lucros"] == "quinto_dia_util"
    # o cálculo sem data informada usa a regra do cadastro
    client.post("/api/trabalhista/folha/calcular", json={"competencia": "2026-10", "socio_ids": [l["socio_id"]]})
    f = client.get("/api/trabalhista/folha", params={"competencia": "2026-10"}).json()
    assert f["linhas"][0]["data_pagamento"] == "2026-11-07"  # 1/11 domingo, 2/11 Finados, sábado 7/11 é o 5º


def test_s2300_rejeitado_reenvia_com_estabelecimento(client, monkeypatch):
    """v0.17.3: S-2300 rejeitado (erro 8, sem localTrabGeral) é reenviado com XML novo, com o estabelecimento,
    e o detalhe mostra a versão que gerou o XML enviado."""
    login(client)
    e = _preparar(client)
    falso = ESocialFalso()
    _simular(monkeypatch, falso)
    for f in (1, 1):
        _enviar(client, f, e["id"])
        client.post("/api/trabalhista/fases/consultar", json={})
    falso.rejeitar = {"S-2300": ("401", "Conteudo do evento inválido.")}
    client.post("/api/trabalhista/pro-labore/s2300/enviar", json={"empresas": [e["id"]]})
    client.post("/api/trabalhista/fases/consultar", json={})
    st = _cad(client)["linhas"][0]["s2300"]
    assert st["situacao"] == "rejeitado" and st["com_local_trabalho"] and st["versao"].startswith("ContabilSN")
    falso.rejeitar = {}
    r = client.post("/api/trabalhista/pro-labore/s2300/enviar", json={"empresas": [e["id"]]}).json()
    assert r["enviados"] == 1, r
    client.post("/api/trabalhista/fases/consultar", json={})
    st = _cad(client)["linhas"][0]["s2300"]
    assert st["situacao"] == "aceito"
    xml = client.get(f"/api/trabalhista/eventos/xml/{st['xml_id']}").text
    assert "<localTrabGeral><tpInsc>1</tpInsc><nrInsc>11222333000181</nrInsc></localTrabGeral>" in xml


def test_alteracao_pro_labore_s2306_e_status_de_rubricas_e_lotacoes(client, monkeypatch):
    """v0.17.3: Alteração Pró-labore (um sócio ou em lote), S-2306 válido no XSD, valor vigente por competência,
    e o status do e-Social nas Rubricas (S-1010) e na Lotação Tributária (S-1020)."""
    from tests.test_trabalhista import validar_xsd
    login(client)
    e = _preparar(client)
    falso = ESocialFalso()
    _simular(monkeypatch, falso)
    rub = client.get("/api/trabalhista/rubricas").json()
    assert all(x["status"][0]["situacao"] == "pronto" for x in rub)
    for f in (1, 1):
        _enviar(client, f, e["id"])
        client.post("/api/trabalhista/fases/consultar", json={})
    rub = client.get("/api/trabalhista/rubricas").json()
    assert all(x["status"][0]["situacao"] == "aceito" and x["status"][0]["recibo"] for x in rub)
    lot = client.get("/api/trabalhista/lotacoes").json()
    assert lot[0]["status"]["situacao"] == "aceito"

    sid = _cad(client)["linhas"][0]["socio_id"]
    # regras
    r = client.post("/api/trabalhista/pro-labore/alteracoes", json={"socio_ids": [sid], "valor": "0", "data": "2026-12-01"})
    assert r.status_code == 400
    r = client.post("/api/trabalhista/pro-labore/alteracoes", json={"socio_ids": [sid], "valor": "7000", "data": "2023-01-01"}).json()
    assert not r["criadas"] and "início" in r["erros"][0]
    r = client.post("/api/trabalhista/pro-labore/alteracoes", json={"socio_ids": [sid], "valor": "7000.00", "data": "2026-12-01"}).json()
    assert len(r["criadas"]) == 1, r
    aid = r["criadas"][0]["id"]
    # o cálculo de 11/2026 continua com 6000; o de 12/2026 usa 7000
    f11 = client.get("/api/trabalhista/folha", params={"competencia": "2026-11"}).json()["linhas"][0]
    f12 = client.get("/api/trabalhista/folha", params={"competencia": "2026-12"}).json()["linhas"][0]
    assert f11["valor"] == "6000.00" and f12["valor"] == "7000.00"
    alt = client.get("/api/trabalhista/pro-labore/alteracoes").json()["linhas"][0]
    assert alt["valor"] == "7000.00" and alt["alteracoes"][0]["status"]["situacao"] == "pronto"
    # sem S-2300 aceito não envia
    r = client.post("/api/trabalhista/pro-labore/alteracoes/enviar", json={"ids": [aid]}).json()
    assert r["erros"] == 1 and "S-2300" in r["resultados"][0]["mensagem"]
    client.post("/api/trabalhista/pro-labore/s2300/enviar", json={"empresas": [e["id"]]})
    client.post("/api/trabalhista/fases/consultar", json={})
    r = client.post("/api/trabalhista/pro-labore/alteracoes/enviar", json={"ids": [aid]}).json()
    assert r["enviados"] == 1, r
    client.post("/api/trabalhista/fases/consultar", json={})
    st = client.get("/api/trabalhista/pro-labore/alteracoes").json()["linhas"][0]["alteracoes"][0]["status"]
    assert st["situacao"] == "aceito"
    xml = client.get(f"/api/trabalhista/eventos/xml/{st['xml_id']}").content
    validar_xsd("S-2306", xml)
    assert b"<dtAlteracao>2026-12-01</dtAlteracao>" in xml and b"<vrSalFx>7000.00</vrSalFx>" in xml
    assert b"<localTrabGeral>" in xml
    # enviada não pode ser excluída
    assert client.delete(f"/api/trabalhista/pro-labore/alteracoes/{aid}").status_code == 400
    # lote: nova alteração para o mesmo sócio; data anterior à última é recusada
    r = client.post("/api/trabalhista/pro-labore/alteracoes", json={"socio_ids": [sid, sid], "valor": "7500", "data": "2026-11-15"}).json()
    assert not r["criadas"] and "depois" in r["erros"][0]
    r = client.post("/api/trabalhista/pro-labore/alteracoes", json={"socio_ids": [sid], "valor": "7500", "data": "2027-01-01"}).json()
    aid2 = r["criadas"][0]["id"]
    assert client.delete(f"/api/trabalhista/pro-labore/alteracoes/{aid2}").status_code == 200
    assert client.get("/api/trabalhista/pro-labore/alteracoes").json()["linhas"][0]["valor"] == "7000.00"


def test_rbt12_importar_pro_labore_aceito_e_cpp_do_das(client, monkeypatch):
    """v0.17.4: Importar dados da Apuração atualiza só o mês: pró-labore do Cálculo Folha com S-1200 aceito
    + CPP do DAS; a folha do Fator R do mês passa a ser a soma. Meses anteriores ficam como estão."""
    from tests.conftest import nfse
    login(client)
    e = _preparar(client)
    eid = e["id"]
    xml = nfse(chave="1", numero="1", comp=COMP, valor="20000.00", ret="2").encode()
    assert client.post(f"/api/empresas/{eid}/importar-xml", files=[("arquivos", ("n.xml", xml, "text/xml"))]).status_code == 200
    # mês anterior com folha total antiga: não pode mudar
    client.put(f"/api/empresas/{eid}/receitas-historicas", json=[{"competencia": "2026-10", "folha": "5000.00"}])

    # S-1200 ainda não aceito: o pró-labore não entra, a CPP sim
    r = client.post(f"/api/empresas/{eid}/apuracoes/{COMP}/importar-folha").json()
    assert r["pro_labore"] is None and "S-1200" in r["avisos"][0]
    cpp = r["cpp"]
    assert float(cpp) > 0

    _simular(monkeypatch, ESocialFalso())
    for f in (1, 1, 2):
        _enviar(client, f, e["id"])
        client.post("/api/trabalhista/fases/consultar", json={})
    client.post("/api/trabalhista/folha/enviar", json={"competencia": COMP, "empresas": [eid], "remuneracao": True,
                                                       "fechamento": False, "dctfweb": False})
    client.post("/api/trabalhista/fases/consultar", json={})
    assert _folha(client)["linhas"][0]["s1200"]["situacao"] == "aceito"

    r = client.post(f"/api/empresas/{eid}/apuracoes/{COMP}/importar-folha").json()
    assert r["pro_labore"] == "6000.00" and r["cpp"] == cpp and r["avisos"] == []
    p = client.get(f"/api/empresas/{eid}/apuracoes/{COMP}/previa").json()
    assert p["pro_labore_pa"] == "6000.00" and p["cpp_pa"] == cpp and p["folha_origem_pa"] == "esocial"
    assert float(p["folha_pa"]) == 6000 + float(cpp)
    out = {m["competencia"]: m for m in p["meses"]}["2026-10"]
    assert out["folha"] == "5000.00" and out["pro_labore"] == "5000.00" and out["cpp"] is None

    # a tela grava as partes: a folha do Fator R é a soma
    client.put(f"/api/empresas/{eid}/receitas-historicas", json=[{"competencia": "2026-10", "pro_labore": "4000.00", "cpp": "300.00"}])
    p = client.get(f"/api/empresas/{eid}/apuracoes/{COMP}/previa").json()
    out = {m["competencia"]: m for m in p["meses"]}["2026-10"]
    assert out["folha"] == "4300.00" and out["cpp"] == "300.00"
