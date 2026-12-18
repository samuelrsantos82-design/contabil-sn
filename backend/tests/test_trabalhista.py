"""v0.13.0: pró-labore dos sócios e eventos do e-Social (S-1000, S-1005, S-1010, S-1020,
S-2300, S-1200, S-1210 e S-1299), validados contra os esquemas XSD oficiais (leiaute S-1.3)."""
import io
import zipfile
from datetime import date
from decimal import Decimal as D
from pathlib import Path

import httpx
import pytest
from lxml import etree

from app.services import esocial as es
from app.services.certificados import pem_chave_e_cert
from app.services.prolabore import calcular
from tests.test_api import login
from tests.test_certificado import gera_pfx

XSD = Path(__file__).parent / "xsd_esocial"
ARQ_XSD = {"S-1000": "evtInfoEmpregador", "S-1005": "evtTabEstab", "S-1010": "evtTabRubrica", "S-1020": "evtTabLotacao",
           "S-2300": "evtTSVInicio", "S-2306": "evtTSVAltContr", "S-1200": "evtRemun", "S-1210": "evtPgtos", "S-1299": "evtFechaEvPer"}
_esquemas = {}


def validar_xsd(tipo: str, xml: str | bytes):
    if tipo not in _esquemas:
        _esquemas[tipo] = etree.XMLSchema(etree.parse(str(XSD / f"{ARQ_XSD[tipo]}.xsd")))
    doc = etree.fromstring(xml.encode() if isinstance(xml, str) else xml)
    esquema = _esquemas[tipo]
    assert esquema.validate(doc), f"{tipo}: {esquema.error_log}"


PF = {"cep": "01310100", "uf": "SP", "pais": "Brasil", "data_nascimento": "1980-05-20", "estado_civil": "Casado(a)",
      "raca_cor": "Parda", "grau_instrucao": "Ensino Superior completo", "logradouro": "Avenida Paulista", "numero": "1000",
      "bairro": "Bela Vista", "municipio": "São Paulo"}
SOCIO = {**PF, "cpf": "529.982.247-25", "nome": "Joao da Silva", "responsavel_legal": True, "valor_cotas": 10000,
         "tem_pro_labore": True, "valor_pro_labore": "6000.00", "sexo": "M", "esocial_inicio": "2024-01-10",
         "cbo": "121010", "cargo": "Sócio administrador", "telefone": "11999998888", "email": "joao@x.com.br"}
EMPRESA = {"competencia_inicio": "2020-01", "cnpj": "11.222.333/0001-81", "razao_social": "Prestadora LTDA", "codigo": "7",
           "capital_social": 10000, "cnaes": [{"codigo": "6201501", "descricao": "Software", "principal": True}]}


def test_calculo_pro_labore_2026():
    c = calcular(D("6000"), date(2026, 11, 1))
    assert c.inss == D("660.00") and c.base_irrf == D("5340.00") and c.deducao == "legal"
    assert c.irrf_tabela == D("559.77") and c.reducao == D("179.75") and c.irrf == D("380.02")
    assert c.liquido == D("4959.98")
    # até R$ 5.000,00 o IR fica zerado (Lei 15.270/2025); acima de 7.350,00, sem redução
    assert calcular(D("5000"), date(2026, 1, 1)).irrf == 0
    alto = calcular(D("10000"), date(2026, 1, 1))
    assert alto.inss == D("932.31") and alto.reducao == 0  # INSS limitado ao teto (8.475,55)
    assert calcular(D("1000"), date(2026, 1, 1)).avisos  # abaixo do salário mínimo
    # 2025: sem a redução
    assert calcular(D("5000"), date(2025, 6, 1)).irrf > 0


def _empresa(client, **extra):
    r = client.post("/api/empresas", json={**EMPRESA, "socios": [SOCIO], **extra})
    assert r.status_code == 200, r.text
    return r.json()


def test_socio_pro_labore_validacoes_e_id_preservado(client):
    login(client)
    r = client.post("/api/empresas", json={**EMPRESA, "socios": [{**SOCIO, "cpf": None}]})
    assert r.status_code == 400 and "CPF" in r.json()["detail"]
    # v0.17.0: o valor do pró-labore é informado no Cadastro Pró-labore (Trabalhista), não no Quadro Societário
    r = client.post("/api/empresas", json={**EMPRESA, "socios": [{**SOCIO, "valor_pro_labore": "-1"}]})
    assert r.status_code == 400 and "negativo" in r.json()["detail"]
    assert client.post("/api/empresas", json={**EMPRESA, "socios": [{**SOCIO, "sexo": "X"}]}).status_code == 422
    e = _empresa(client)
    s = e["socios"][0]
    assert s["tem_pro_labore"] is True and float(s["valor_pro_labore"]) == 6000 and s["cbo"] == "121010"
    # alterar a empresa mantém o mesmo sócio (o histórico do pró-labore fica ligado a ele)
    r = client.put(f"/api/empresas/{e['id']}", json={**EMPRESA, "socios": [{**SOCIO, "id": s["id"], "valor_pro_labore": "7000"}]})
    assert r.status_code == 200 and r.json()["socios"][0]["id"] == s["id"]
    assert float(r.json()["socios"][0]["valor_pro_labore"]) == 7000
    # dados do e-Social da empresa
    r = client.put(f"/api/empresas/{e['id']}", json={**EMPRESA, "esocial_ini_valid": "2021-05", "esocial_class_trib": "01",
                                                     "aliq_rat": 1, "fap": "1.0000"})
    assert r.status_code == 200 and r.json()["esocial_ini_valid"] == "2021-05" and r.json()["esocial_class_trib"] == "01"
    # um PUT sem os campos do e-Social (ex.: importação por Excel) não apaga o que já estava
    r = client.put(f"/api/empresas/{e['id']}", json=EMPRESA)
    assert r.json()["esocial_class_trib"] == "01" and r.json()["aliq_rat"] == 1
    assert client.put(f"/api/empresas/{e['id']}", json={**EMPRESA, "aliq_rat": 5}).status_code == 422


def test_cadastro_pro_labore_e_ultima_competencia(client):
    login(client)
    e = _empresa(client)
    lst = client.get("/api/trabalhista/pro-labore", params={"competencia": "2026-11"}).json()
    linha = lst["linhas"][0]
    assert linha["razao_social"] == "Prestadora LTDA" and linha["cpf"] == "52998224725" and linha["valor"] == "6000.00"
    assert linha["ultima_competencia"] is None and linha["gerado"] is None
    for comp in ("2026-10", "2026-11"):
        r = client.post("/api/trabalhista/pro-labore/gerar", json={"competencia": comp, "socio_ids": [linha["socio_id"]]}).json()
        assert not r["erros"] and r["gerados"][0]["inss"] == "660.00"
    lst = client.get("/api/trabalhista/pro-labore", params={"competencia": "2026-10"}).json()
    assert lst["linhas"][0]["ultima_competencia"] == "2026-11"
    assert lst["linhas"][0]["gerado"]["liquido"] == "4959.98" and lst["linhas"][0]["gerado"]["data_pagamento"] == "2026-10-31"
    # sócio sem pró-labore não aparece
    client.put(f"/api/empresas/{e['id']}", json={**EMPRESA, "socios": [{**SOCIO, "id": e["socios"][0]["id"], "tem_pro_labore": False}]})
    assert client.get("/api/trabalhista/pro-labore", params={"competencia": "2026-10"}).json()["linhas"] == []


def test_rubricas_padrao_e_lotacoes(client):
    login(client)
    rub = client.get("/api/trabalhista/rubricas").json()
    assert {r["papel"]: r["natureza"] for r in rub} == {"pro_labore": "3508", "inss": "9201", "irrf": "9203"}
    nova = {"codigo": "200", "descricao": "Pró-labore adicional", "natureza": "3508", "tipo": 1, "inc_cp": "11",
            "inc_irrf": "11", "inc_fgts": "00", "papel": "pro_labore", "inicio_validade": "2024-01"}
    r = client.post("/api/trabalhista/rubricas", json=nova)
    assert r.status_code == 200, r.text
    assert client.post("/api/trabalhista/rubricas", json=nova).status_code == 400  # código repetido
    papeis = {r["codigo"]: r["papel"] for r in client.get("/api/trabalhista/rubricas").json()}
    assert papeis["200"] == "pro_labore" and papeis["100"] is None  # só uma rubrica por função
    assert client.post("/api/trabalhista/rubricas", json={**nova, "codigo": "201", "natureza": "35"}).status_code == 422

    e = _empresa(client)
    assert client.post("/api/trabalhista/lotacoes/padrao", json={"empresa_ids": [e["id"]]}).json() == {"criadas": 1}
    assert client.post("/api/trabalhista/lotacoes/padrao", json={"empresa_ids": [e["id"]]}).json() == {"criadas": 0}
    lots = client.get("/api/trabalhista/lotacoes", params={"empresa_id": e["id"]}).json()
    assert lots[0]["codigo"] == "001" and lots[0]["fpas"] == "515" and lots[0]["cod_terceiros"] == "0115"
    r = client.post("/api/trabalhista/lotacoes", json={"empresa_id": e["id"], "codigo": "001", "inicio_validade": "2024-01"})
    assert r.status_code == 400
    r = client.put(f"/api/trabalhista/lotacoes/{lots[0]['id']}", json={**lots[0], "fpas": "51"})
    assert r.status_code == 422


def _preparar(client):
    cert = client.post("/api/certificados", files={"arquivo": ("c.pfx", gera_pfx(), "application/x-pkcs12")}, data={"senha": "1234"}).json()
    client.put("/api/sistema/integra-contador", json={"cnpj_contratante": "11222333000181", "certificado_id": cert["id"]})
    e = _empresa(client, esocial_ini_valid="2021-05", esocial_class_trib="01", aliq_rat=1, fap="1.0000")
    client.post("/api/trabalhista/lotacoes/padrao", json={"empresa_ids": [e["id"]]})
    client.post("/api/trabalhista/pro-labore/gerar", json={"competencia": "2026-11", "socio_ids": [e["socios"][0]["id"]]})
    return e


def test_eventos_pendencias(client):
    login(client)
    e = _empresa(client, socios=[{**SOCIO, "sexo": None, "esocial_inicio": None}])
    r = client.get(f"/api/trabalhista/eventos/{e['id']}", params={"competencia": "2026-11"}).json()
    pend = {x["tipo"]: x["pendencias"] for x in r["eventos"]}
    assert "Classificação tributária" in pend["S-1000"][1] and pend["S-1005"]  # falta início da validade
    assert "Lotação" in pend["S-1020"][0]
    assert "sexo" in pend["S-2300"][0] and "data de início" in pend["S-2300"][0]
    assert pend["S-1010"] == []  # rubricas prontas
    r = client.post(f"/api/trabalhista/eventos/{e['id']}/gerar", json={"competencia": "2026-11"}).json()
    assert r["gerados"] == 3 and r["pendencias"] and r["assinado"] is False


def test_gerar_eventos_validos_no_xsd(client):
    login(client)
    e = _preparar(client)
    r = client.get(f"/api/trabalhista/eventos/{e['id']}", params={"competencia": "2026-11"}).json()
    tipos = [x["tipo"] for x in r["eventos"]]
    assert tipos == ["S-1000", "S-1005", "S-1010", "S-1010", "S-1010", "S-1020", "S-2300", "S-1200", "S-1210", "S-1299"]
    assert all(not x["pendencias"] for x in r["eventos"]), r["eventos"]
    g = client.post(f"/api/trabalhista/eventos/{e['id']}/gerar", json={"competencia": "2026-11"}).json()
    assert g["gerados"] == 10 and g["assinado"] is True and not g["pendencias"]
    r = client.get(f"/api/trabalhista/eventos/{e['id']}", params={"competencia": "2026-11"}).json()
    ids = set()
    for x in r["eventos"]:
        xml = client.get(f"/api/trabalhista/eventos/xml/{x['ultimo']['id']}")
        assert xml.status_code == 200
        validar_xsd(x["tipo"], xml.content)  # inclui a assinatura (obrigatória no XSD)
        ids.add(x["ultimo"]["id_evento"])
    assert len(ids) == 10 and all(len(i) == 36 for i in ids)
    s1200 = next(x for x in r["eventos"] if x["tipo"] == "S-1200")
    xml = client.get(f"/api/trabalhista/eventos/xml/{s1200['ultimo']['id']}").text
    assert "<vrRubr>6000.00</vrRubr>" in xml and "<vrRubr>660.00</vrRubr>" in xml and "<vrRubr>380.02</vrRubr>" in xml
    assert "<codLotacao>001</codLotacao>" in xml and "<perApur>2026-11</perApur>" in xml
    # v0.17.1: S-2300 com o estabelecimento (localTrabGeral), obrigatório para 723 com início desde 22/01/2024
    s2300 = next(x for x in r["eventos"] if x["tipo"] == "S-2300")
    xml = client.get(f"/api/trabalhista/eventos/xml/{s2300['ultimo']['id']}").text
    assert "<localTrabGeral><tpInsc>1</tpInsc><nrInsc>11222333000181</nrInsc></localTrabGeral>" in xml
    assert "<nmCargo>" in xml
    z = client.get(f"/api/trabalhista/eventos/{e['id']}/zip", params={"competencia": "2026-11"})
    assert z.status_code == 200 and len(zipfile.ZipFile(io.BytesIO(z.content)).namelist()) == 10
    # só alguns eventos
    g = client.post(f"/api/trabalhista/eventos/{e['id']}/gerar", json={"competencia": "2026-11", "itens": ["S-1000|11222333000181"]}).json()
    assert g["gerados"] == 1


def test_importar_xml_do_esocial(client):
    """Os XML gerados (como os baixados do e-Social) trazem de volta os cadastros."""
    login(client)
    e = _preparar(client)
    client.post(f"/api/trabalhista/eventos/{e['id']}/gerar", json={"competencia": "2026-11"})
    r = client.get(f"/api/trabalhista/eventos/{e['id']}/zip", params={"competencia": "2026-11"})
    pacote = r.content
    # apaga os cadastros: rubrica 100, lotação, dados do empregador e os dados do sócio no e-Social
    rub = {x["codigo"]: x for x in client.get("/api/trabalhista/rubricas").json()}
    client.delete(f"/api/trabalhista/rubricas/{rub['100']['id']}")
    lot = client.get("/api/trabalhista/lotacoes", params={"empresa_id": e["id"]}).json()[0]
    client.delete(f"/api/trabalhista/lotacoes/{lot['id']}")
    sid = e["socios"][0]["id"]
    client.put(f"/api/empresas/{e['id']}", json={**EMPRESA, "esocial_ini_valid": None, "esocial_class_trib": None, "aliq_rat": None,
                                                 "socios": [{**SOCIO, "id": sid, "tem_pro_labore": False, "valor_pro_labore": None,
                                                             "sexo": None, "cbo": None, "esocial_inicio": None}]})
    r = client.post("/api/trabalhista/importar-xml", files={"arquivo": ("eventos.zip", pacote, "application/zip")}).json()
    assert r["importados"] == {"S-1000": 1, "S-1005": 1, "S-1010": 3, "S-1020": 1, "S-2300": 1}, r
    emp = client.get(f"/api/empresas/{e['id']}").json()
    # v0.15.3: o S-1005 gerado não leva mais a alíquota RAT (só com processo), então ela não volta
    assert emp["esocial_class_trib"] == "01" and emp["esocial_ini_valid"] == "2021-05" and emp["aliq_rat"] is None
    s = emp["socios"][0]
    assert s["id"] == sid and s["tem_pro_labore"] is True and s["sexo"] == "M" and s["cbo"] == "121010"
    assert s["esocial_inicio"] == "2024-01-10" and s["esocial_categoria"] == "723"
    assert client.get("/api/trabalhista/lotacoes", params={"empresa_id": e["id"]}).json()[0]["codigo"] == "001"
    assert "100" in {x["codigo"] for x in client.get("/api/trabalhista/rubricas").json()}
    # empregador não cadastrado e arquivo inválido
    r = client.post("/api/trabalhista/importar-xml", files={"arquivo": ("x.xml", b"<a>", "text/xml")}).json()
    assert "não é um XML válido" in r["mensagens"][0]


RET_TABELA = b"""<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><r>
<eSocial xmlns="http://www.esocial.gov.br/schema/consulta/identificadores-eventos/retorno/v1_0_0">
<retornoConsultaIdentificadoresEvts><status><cdResposta>201</cdResposta></status>
<retornoIdentificadoresEvts><identificadoresEvts><id>ID1112223330000002024010100000000001</id></identificadoresEvts></retornoIdentificadoresEvts>
</retornoConsultaIdentificadoresEvts></eSocial></r></s:Body></s:Envelope>"""


def test_cliente_esocial_tabela_mock():
    chave, cert = pem_chave_e_cert(gera_pfx(), "1234")
    corpos = []

    def h(req):
        corpos.append(req.content)
        return httpx.Response(200, content=RET_TABELA)
    cli = es.ClienteEsocial(None, chave, cert, "homologacao", transport=httpx.MockTransport(h))
    assert cli.identificadores_tabela("11222333000181", "S-1010") == ["ID1112223330000002024010100000000001"]
    assert b"<tpEvt>S-1010</tpEvt>" in corpos[0] and b"consultaEventosTabela" in corpos[0]
