import io
from datetime import date
from decimal import Decimal as D

import httpx
import pytest
from openpyxl import Workbook

from app.services import esocial as es
from app.services.certificados import pem_chave_e_cert
from tests.test_api import login
from tests.test_certificado import gera_pfx

RET_IDS = b"""<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>
<ConsultarIdentificadoresEventosEmpregadorResponse xmlns="http://www.esocial.gov.br/servicos/empregador/consulta/identificadores-eventos/v1_0_0">
<ConsultarIdentificadoresEventosEmpregadorResult>
<eSocial xmlns="http://www.esocial.gov.br/schema/consulta/identificadores-eventos/retorno/v1_0_0">
<retornoConsultaIdentificadoresEvts><status><cdResposta>201</cdResposta><descResposta>OK</descResposta></status>
<retornoIdentificadoresEvts><identificadoresEvts><id>ID1112223330000002026100100000000001</id><nrRec>1.2.3</nrRec></identificadoresEvts></retornoIdentificadoresEvts>
</retornoConsultaIdentificadoresEvts></eSocial></ConsultarIdentificadoresEventosEmpregadorResult></ConsultarIdentificadoresEventosEmpregadorResponse></s:Body></s:Envelope>"""

RET_DOWNLOAD = b"""<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><r>
<eSocial xmlns="http://www.esocial.gov.br/schema/download/retornoSolicitacao/v1_0_0"><download>
<status><cdResposta>201</cdResposta></status><arquivo><evento>
<eSocial xmlns="http://www.esocial.gov.br/schema/evt/evtCS/v_S_01_02_00"><evtCS Id="X"><infoCS><ideEstab><ideLotacao>
<basesRemun><indIncid>1</indIncid><codCateg>101</codCateg><basesCp><vrBcCp00>5000.00</vrBcCp00><vrBcCp13>0</vrBcCp13></basesCp></basesRemun>
<basesRemun><indIncid>1</indIncid><codCateg>721</codCateg><basesCp><vrBcCp00>3000.50</vrBcCp00></basesCp></basesRemun>
</ideLotacao></ideEstab></infoCS></evtCS></eSocial>
<eSocial xmlns="http://www.esocial.gov.br/schema/evt/evtFGTS/v_S_01_02_00"><evtFGTS><infoFGTS><ideEstab><ideLotacao>
<infoBaseFGTS><basePerApur><tpValor>11</tpValor><remFGTS>5000.00</remFGTS></basePerApur></infoBaseFGTS></ideLotacao></ideEstab>
<infoDpsFGTS><dpsPerAp><vrFGTS>400.00</vrFGTS></dpsPerAp></infoDpsFGTS></infoFGTS></evtFGTS></eSocial>
</evento></arquivo></download></eSocial></r></s:Body></s:Envelope>"""


def test_assinatura_xml():
    chave, cert = pem_chave_e_cert(gera_pfx(), "1234")
    xml = es.assinar(es.pedido_identificadores("11222333000181", "2026-10"), chave, cert)
    assert b"<Signature" in xml and b"rsa-sha256" in xml and b"<nrInsc>11222333</nrInsc>" in xml
    from signxml import XMLVerifier
    XMLVerifier().verify(xml, x509_cert=cert)  # assinatura válida


def test_ler_folha_s5011_s5013():
    f = es.ler_folha(RET_DOWNLOAD)
    assert f.remuneracao == D("8000.50") and f.fgts == D("400.00") and f.total == D("8400.50")
    with pytest.raises(es.ErroEsocial):
        es.ler_folha(b"<a><cdResposta>201</cdResposta></a>")


def test_cliente_esocial_mock():
    chave, cert = pem_chave_e_cert(gera_pfx(), "1234")
    acoes = []

    def h(req):
        acoes.append(req.headers["soapaction"])
        assert b"<Signature" in req.content
        return httpx.Response(200, content=RET_IDS if "Identificadores" in req.headers["soapaction"] else RET_DOWNLOAD)
    cli = es.ClienteEsocial(None, chave, cert, "homologacao", transport=httpx.MockTransport(h))
    assert cli.folha("11222333000181", date(2026, 10, 1)).total == D("8400.50")
    assert len(acoes) == 2


def test_bloqueio_dias_1_a_7():
    assert es.bloqueio_calendario(date(2026, 12, 4))
    assert es.bloqueio_calendario(date(2026, 12, 8)) is None


def test_importar_planilha_folha(client):
    login(client)
    a = client.post("/api/empresas", json={"competencia_inicio": "2020-01", "cnpj": "11222333000181", "razao_social": "A", "codigo": "184"}).json()["id"]
    wb = Workbook()
    ws = wb.active
    ws.append(["Código", "Valor da folha"])
    ws.append([184, "R$ 12.345,67"])
    ws.append(["999", 10])
    ws.append(["184", None])
    buf = io.BytesIO()
    wb.save(buf)
    r = client.post("/api/esocial/importar", params={"competencia": "2026-11"},
                    files={"arquivo": ("f.xlsx", buf.getvalue())}).json()
    assert r["gravadas"] == 1 and len(r["erros"]) == 1 and "999" in r["erros"][0]
    lst = client.get("/api/esocial", params={"competencia": "2026-11"}).json()
    linha = next(x for x in lst["empresas"] if x["empresa_id"] == a)
    assert linha["folha"] == "12345.67" and linha["origem"] == "planilha"
    # a mesma folha aparece na apuração (folha do próprio mês do PGDAS-D)
    assert client.get(f"/api/empresas/{a}/apuracoes/2026-11/previa").json()["folha_pa"] == "12345.67"
    # editar à mão
    client.put(f"/api/esocial/{a}", params={"competencia": "2026-11"}, json={"folha": "0"})
    linha = next(x for x in client.get("/api/esocial", params={"competencia": "2026-11"}).json()["empresas"])
    assert linha["folha"] == "0.00" and linha["origem"] == "manual"
    assert client.get("/api/esocial/planilha", params={"competencia": "2026-11"}).status_code == 200
