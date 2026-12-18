"""v0.15.0: envio ao e-Social pelo webservice (lote assíncrono), acompanhamento das 3 fases,
configurações do e-Social; erro registrado nas Etapas da competência e auditoria Anexo V."""
from pathlib import Path

import httpx
from lxml import etree

from app.routers import trabalhista
from app.services import esocial_envio as envio
from tests.test_api import login
from tests.test_trabalhista import _preparar

XSD_LOTE = etree.XMLSchema(etree.parse(str(Path(__file__).parent / "xsd_esocial" / "EnvioLoteEventos-v1_1_1.xsd")))
NS_RET_ENVIO = "http://www.esocial.gov.br/schema/lote/eventos/envio/retornoEnvio/v1_1_0"
NS_RET_PROC = "http://www.esocial.gov.br/schema/lote/eventos/envio/retornoProcessamento/v1_3_0"


def _soap(corpo: str) -> bytes:
    return (f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><r>{corpo}</r>'
            f"</s:Body></s:Envelope>").encode()


class ESocialFalso:
    """Simula o webservice: guarda os lotes e responde à consulta. rejeitar: {tipo: (codigo, descricao)}."""

    def __init__(self, rejeitar=None, aguardar=0):
        self.lotes: dict[str, list[tuple[str, str]]] = {}
        self.pedidos: list[httpx.Request] = []
        self.rejeitar = rejeitar or {}
        self.aguardar = aguardar

    def __call__(self, req: httpx.Request):
        self.pedidos.append(req)
        raiz = etree.fromstring(req.content)
        if "EnviarLoteEventos" in req.headers["SOAPAction"]:
            lote = next(raiz.iter("{%s}eSocial" % envio.NS_LOTE))
            assert XSD_LOTE.validate(lote), XSD_LOTE.error_log
            evts = []
            for e in lote.iter("{*}evento"):
                filho = e[0][0]  # eSocial > evtXXX
                evts.append((e.get("Id"), etree.QName(filho).localname))
            prot = f"1.2.202612.{len(self.lotes) + 1:019d}"
            self.lotes[prot] = evts
            return httpx.Response(200, content=_soap(
                f'<eSocial xmlns="{NS_RET_ENVIO}"><retornoEnvioLoteEventos><status><cdResposta>201</cdResposta>'
                f"<descResposta>Lote Recebido com Sucesso.</descResposta></status><dadosRecepcaoLote>"
                f"<dhRecepcao>2026-12-17T10:00:00</dhRecepcao><versaoAplicativoRecepcao>1</versaoAplicativoRecepcao>"
                f"<protocoloEnvio>{prot}</protocoloEnvio></dadosRecepcaoLote></retornoEnvioLoteEventos></eSocial>"))
        prot = next(raiz.iter("{*}protocoloEnvio")).text
        if self.aguardar:
            self.aguardar -= 1
            return httpx.Response(200, content=_soap(
                f'<eSocial xmlns="{NS_RET_PROC}"><retornoProcessamentoLoteEventos><status><cdResposta>101</cdResposta>'
                f"<descResposta>Lote Aguardando Processamento.</descResposta></status></retornoProcessamentoLoteEventos></eSocial>"))
        corpo = ""
        for i, (id_evt, evt) in enumerate(self.lotes[prot], start=1):
            tipo = {"evtInfoEmpregador": "S-1000", "evtTabEstab": "S-1005", "evtTabRubrica": "S-1010",
                    "evtTabLotacao": "S-1020", "evtTSVInicio": "S-2300", "evtTSVAltContr": "S-2306", "evtRemun": "S-1200",
                    "evtPgtos": "S-1210", "evtFechaEvPer": "S-1299"}[evt]
            if tipo in self.rejeitar:
                cod, desc = self.rejeitar.pop(tipo)
                proc = (f"<cdResposta>401</cdResposta><descResposta>Evento rejeitado</descResposta><ocorrencias><ocorrencia>"
                        f"<tipo>1</tipo><codigo>{cod}</codigo><descricao>{desc}</descricao>"
                        f"<localizacao>/eSocial/{evt}</localizacao></ocorrencia></ocorrencias>")
                recibo = ""
            else:
                proc = "<cdResposta>201</cdResposta><descResposta>Sucesso.</descResposta>"
                recibo = f"<recibo><nrRecibo>1.1.000000000000000{i:04d}</nrRecibo></recibo>"
            corpo += (f'<evento Id="{id_evt}"><retornoEvento><eSocial xmlns="http://www.esocial.gov.br/schema/evt/retornoEvento/v1_2_1">'
                      f"<retornoEvento><processamento>{proc}</processamento>{recibo}</retornoEvento></eSocial></retornoEvento></evento>")
        return httpx.Response(200, content=_soap(
            f'<eSocial xmlns="{NS_RET_PROC}"><retornoProcessamentoLoteEventos><status><cdResposta>201</cdResposta>'
            f"<descResposta>Lote Processado com Sucesso.</descResposta></status>"
            f"<retornoEventos>{corpo}</retornoEventos></retornoProcessamentoLoteEventos></eSocial>"))


def _simular(monkeypatch, falso):
    monkeypatch.setattr(trabalhista, "cliente_envio",
                        lambda ctx, amb: envio.ClienteEnvio(None, amb, transport=httpx.MockTransport(falso)))


def _fases(client, eid):
    r = client.get("/api/trabalhista/fases", params={"competencia": "2026-11", "empresa_id": eid}).json()
    return r["empresas"][0]["fases"]


def _enviar(client, fase, eid):
    return client.post(f"/api/trabalhista/fases/{fase}/enviar", json={"competencia": "2026-11", "empresas": [eid]}).json()


def test_config_esocial(client):
    login(client)
    cfg = client.get("/api/trabalhista/esocial-config").json()
    assert cfg["ambiente"] in (1, 2) and cfg["certificado"] is None
    _preparar(client)
    cfg = client.put("/api/trabalhista/esocial-config", json={"ambiente": 2, "usar_cert_empresa": False}).json()
    assert cfg["ambiente"] == 2 and cfg["ambiente_nome"] == "Produção restrita"
    assert cfg["transmissor"] == "11222333000181" and cfg["usar_cert_empresa"] is False
    assert client.put("/api/trabalhista/esocial-config", json={"ambiente": 3}).status_code == 400


def test_envio_das_tres_fases(client, monkeypatch):
    login(client)
    e = _preparar(client)
    client.put("/api/trabalhista/esocial-config", json={"ambiente": 2})
    falso = ESocialFalso(rejeitar={"S-1010": ("1234", "Rubrica com natureza inválida")}, aguardar=1)
    _simular(monkeypatch, falso)

    f = _fases(client, e["id"])
    assert f["1"]["status"] == "pronto" and f["1"]["texto"].endswith("S-1000")  # S-1000 vai primeiro
    assert f["2"]["status"] == "bloqueado" and f["3"]["status"] == "bloqueado"
    assert _enviar(client, 2, e["id"])["resultados"][0]["ok"] is False  # fase 2 antes da 1

    # Fase 1: S-1000 sozinho, depois as tabelas
    r = _enviar(client, 1, e["id"])
    assert r["enviados"] == 1, r
    assert _fases(client, e["id"])["1"]["status"] == "processando"
    c = client.post("/api/trabalhista/fases/consultar", json={}).json()
    assert c["aguardando"] == 1  # 101: ainda processando
    c = client.post("/api/trabalhista/fases/consultar", json={}).json()
    assert c["processado"] == 1
    f = _fases(client, e["id"])
    s1000 = next(x for x in f["1"]["eventos"] if x["tipo"] == "S-1000")
    assert s1000["situacao"] == "aceito" and s1000["recibo"]
    assert f["1"]["status"] == "pronto" and "S-1005" in f["1"]["texto"]

    r = _enviar(client, 1, e["id"])
    assert r["resultados"][0]["eventos"] == 5  # S-1005, 3 x S-1010, S-1020
    client.post("/api/trabalhista/fases/consultar", json={})
    f = _fases(client, e["id"])
    assert f["1"]["status"] == "erro"  # uma rubrica rejeitada, com a ocorrência clara
    rej = [x for x in f["1"]["eventos"] if x["situacao"] == "rejeitado"]
    assert len(rej) == 1 and rej[0]["ocorrencias"][0]["codigo"] == "1234"
    assert rej[0]["ocorrencias"][0]["descricao"] == "Rubrica com natureza inválida"
    assert rej[0]["ocorrencias"][0]["tipo"] == "Erro"
    assert f["2"]["status"] == "bloqueado"

    # reenvio do rejeitado
    assert _enviar(client, 1, e["id"])["resultados"][0]["eventos"] == 1
    client.post("/api/trabalhista/fases/consultar", json={})
    f = _fases(client, e["id"])
    assert f["1"]["status"] == "concluido" and f["2"]["status"] == "pronto"

    # Fase 2: S-2300 do sócio
    assert _enviar(client, 2, e["id"])["enviados"] == 1
    client.post("/api/trabalhista/fases/consultar", json={})
    f = _fases(client, e["id"])
    assert f["2"]["status"] == "concluido" and f["3"]["status"] == "pronto"

    # Fase 3: S-1200 e S-1210 (grupo 3); o S-1299 é pedido no Radar e-Social (v0.16.0)
    assert _enviar(client, 3, e["id"])["resultados"][0]["eventos"] == 2
    client.post("/api/trabalhista/fases/consultar", json={})
    f = _fases(client, e["id"])
    assert f["3"]["status"] == "concluido" and all(x["tipo"] != "S-1299" for x in f["3"]["eventos"])
    assert _enviar(client, 3, e["id"])["resultados"][0]["ok"] is False  # nada mais a enviar
    r = client.post("/api/trabalhista/fechamento", json={"competencia": "2026-11", "empresas": [e["id"]]}).json()
    assert r["enviados"] == 1, r
    client.post("/api/trabalhista/fases/consultar", json={})

    # grupos dos lotes e endereços da produção restrita
    envios = [p for p in falso.pedidos if "EnviarLoteEventos" in p.headers["SOAPAction"]]
    assert all("producaorestrita" in str(p.url) for p in falso.pedidos)
    grupos = [next(etree.fromstring(p.content).iter("{*}envioLoteEventos")).get("grupo") for p in envios]
    assert grupos == ["1", "1", "1", "2", "3", "3"]
    # tpAmb dos eventos segue a configuração (2 = produção restrita)
    assert b"<tpAmb>2</tpAmb>" in envios[0].content


def test_lote_recusado_fica_registrado(client, monkeypatch):
    login(client)
    e = _preparar(client)

    def recusa(req):
        return httpx.Response(200, content=_soap(
            f'<eSocial xmlns="{NS_RET_ENVIO}"><retornoEnvioLoteEventos><status><cdResposta>402</cdResposta>'
            f"<descResposta>Certificado sem procuração para o empregador.</descResposta></status>"
            f"</retornoEnvioLoteEventos></eSocial>"))
    _simular(monkeypatch, recusa)
    r = _enviar(client, 1, e["id"])
    assert r["erros"] == 1 and "procuração" in r["resultados"][0]["mensagem"]
    f = _fases(client, e["id"])
    assert f["1"]["status"] == "erro" and f["1"]["lote"]["situacao"] == "erro"
    s1000 = next(x for x in f["1"]["eventos"] if x["tipo"] == "S-1000")
    assert "procuração" in s1000["erro"]


def test_sem_certificado_nao_envia(client):
    login(client)
    from tests.test_trabalhista import _empresa
    e = _empresa(client, esocial_ini_valid="2021-05", esocial_class_trib="01", aliq_rat=1, fap="1.0000")
    r = _enviar(client, 1, e["id"])
    assert r["resultados"][0]["ok"] is False and "certificado" in r["resultados"][0]["mensagem"].lower()


def test_etapa_registra_erro_e_auditoria_anexo_v(client):
    from tests.test_apuracao_fluxo import _empresa as emp, _importar
    login(client)
    eid = emp(client)
    _importar(client, eid, [("1", "2026-09", "1000.00", "1"), ("3", "2026-10", "1000.00", "1")])
    base = f"/api/empresas/{eid}/apuracoes/2026-10"
    client.post(base)
    r = client.post(base + "/serpro", json={"transmitir": True, "confirmo": True})
    assert r.status_code == 400
    p = client.get(base + "/previa").json()
    assert p["salva"]["erro_etapa"] == "transmitir" and "quebra" in p["salva"]["erro_msg"]
    assert p["salva"]["erro_em"]
    # salvar de novo não apaga o erro registrado na etapa Transmitir
    client.post(base)
    assert client.get(base + "/previa").json()["salva"]["erro_etapa"] == "transmitir"
    aud = {a["id"]: a for a in p["auditoria"]}
    assert "cnae" not in aud and aud["anexo_v"]["status"] in ("ok", "erro")


def _wsdl(nome):
    raiz = etree.parse(str(Path(__file__).parent / "xsd_esocial" / nome)).getroot()
    acao = next(raiz.iter("{http://schemas.xmlsoap.org/wsdl/soap/}operation")).get("soapAction")
    return acao, raiz.get("targetNamespace")


def test_soap_igual_ao_wsdl_oficial():
    """v0.15.1: SOAPAction e namespace do corpo iguais aos WSDL do e-Social (a consulta com
    v1_0_0 dava HTTP 500 "ContractFilter mismatch")."""
    pedidos = []

    def h(req):
        pedidos.append(req)
        return httpx.Response(200, content=_soap(
            f'<eSocial xmlns="{NS_RET_PROC}"><retornoProcessamentoLoteEventos><status><cdResposta>101</cdResposta>'
            f"<descResposta>Aguardando</descResposta></status></retornoProcessamentoLoteEventos></eSocial>"))
    cli = envio.ClienteEnvio(None, 2, transport=httpx.MockTransport(h))
    assert cli.consultar("1.2.202612.0000000000000000001").aguardando
    acao, ns = _wsdl("WsConsultarLoteEventos-v1_1_0.wsdl")
    assert pedidos[0].headers["SOAPAction"] == f'"{acao}"'
    corpo = etree.fromstring(pedidos[0].content)
    assert next(corpo.iter("{%s}ConsultarLoteEventos" % ns)) is not None
    assert next(corpo.iter("{%s}consulta" % ns)) is not None
    assert next(corpo.iter("{%s}protocoloEnvio" % envio.NS_CONSULTA)).text == "1.2.202612.0000000000000000001"
    assert str(pedidos[0].url) == envio.URL_CONSULTA[2]
    acao, ns = _wsdl("WsEnviarLoteEventos-v1_1_0.wsdl")
    assert envio.ACAO_ENVIO == acao and envio.NS_SRV_ENVIO == ns


def test_falha_na_consulta_aparece_no_quadro(client, monkeypatch):
    login(client)
    e = _preparar(client)
    falso = ESocialFalso()

    def h(req):
        if "ConsultarLoteEventos" in req.headers["SOAPAction"]:
            return httpx.Response(500, content=b"<s:Envelope><s:Body><s:Fault><faultstring>ContractFilter mismatch</faultstring></s:Fault></s:Body></s:Envelope>")
        return falso(req)
    _simular(monkeypatch, h)
    assert _enviar(client, 1, e["id"])["enviados"] == 1
    c = client.post("/api/trabalhista/fases/consultar", json={}).json()
    assert c["erro"] == 1 and "ContractFilter" in c["mensagens"][0]
    f = _fases(client, e["id"])["1"]
    assert f["status"] == "erro" and "ContractFilter" in f["texto"] and f["lote"]["erro_consulta"]
    # a consulta seguinte dá certo e limpa o erro
    _simular(monkeypatch, falso)
    assert client.post("/api/trabalhista/fases/consultar", json={}).json()["processado"] == 1
    f = _fases(client, e["id"])["1"]
    assert f["lote"]["erro_consulta"] is None and f["status"] == "pronto"


def test_s1000_sempre_tem_indcoop_e_indconstr():
    """v0.15.2: o e-Social rejeitou o S-1000 sem indCoop ("Campo de preenchimento obrigatório:
    Indicativo de cooperativa"). Para PJ, indCoop e indConstr são obrigatórios."""
    from types import SimpleNamespace
    from datetime import date
    from app.services import esocial_eventos as ev
    e = SimpleNamespace(cnpj="11222333000181", esocial_ini_valid=date(2021, 5, 1), esocial_class_trib="01",
                        esocial_ind_coop=0, esocial_ind_constr=0, esocial_ind_des_folha=0, esocial_ind_porte=True,
                        esocial_ind_opt_reg_eletron=0)
    xml = ev.s1000(e, 1).xml
    assert b"<indCoop>0</indCoop>" in xml and b"<indConstr>0</indConstr>" in xml


def test_s1005_sem_rat_e_s1020_terceiros_0000_no_simples():
    """v0.15.3: erros 1504 (aliqRat igual à da legislação, sem processo) e 247 (codTercs
    incompatível: para classTrib 01 a 04 informar 0000)."""
    from types import SimpleNamespace
    from datetime import date
    from app.services import esocial_eventos as ev
    e = SimpleNamespace(cnpj="11222333000181", esocial_ini_valid=date(2021, 5, 1), esocial_class_trib="01",
                        cnae_preponderante="6201501", cnaes=[], aliq_rat=1, fap="1.0000")
    xml = ev.s1005(e, 1).xml
    assert b"aliqGilrat" not in xml and b"aliqRat" not in xml and b"<cnaePrep>6201501</cnaePrep>" in xml
    lot = SimpleNamespace(codigo="001", inicio_validade=date(2021, 5, 1), tipo="01", fpas="515", cod_terceiros="0115",
                          descricao=None)
    assert b"<codTercs>0000</codTercs>" in ev.s1020(e, lot, 1).xml
    e.esocial_class_trib = "99"
    assert b"<codTercs>0115</codTercs>" in ev.s1020(e, lot, 1).xml
