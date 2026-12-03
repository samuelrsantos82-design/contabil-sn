import base64
import gzip
from datetime import date
from decimal import Decimal as D

from app.services.nfse_adn import interpreta_resposta
from app.services.nfse_parser import chave_cancelada, ler_nfse
from tests.conftest import nfse


def test_ler_nfse():
    d = ler_nfse(nfse(valor="1500.50", ret="2"))
    assert d.prestador_doc == "11222333000181"
    assert d.tomador_doc == "45997418000153"
    assert d.valor_servico == D("1500.50")
    assert d.iss_retido is True
    assert d.competencia == date(2026, 10, 10)
    assert d.chave_acesso.startswith("355030")


def test_resposta_adn_gzip():
    xml = nfse()
    b64 = base64.b64encode(gzip.compress(xml.encode())).decode()
    r = interpreta_resposta({"StatusProcessamento": "DOCUMENTOS_LOCALIZADOS",
                             "LoteDFe": [{"NSU": 7, "ChaveAcesso": "X", "TipoDocumento": "NFSE", "ArquivoXml": b64}]})
    assert r.documentos[0].nsu == 7
    assert r.documentos[0].xml == xml


def test_evento_cancelamento():
    ev = """<evento xmlns="http://www.sped.fazenda.gov.br/nfse"><infEvento><pedRegEvento><infPedReg>
    <chNFSe>ABC123</chNFSe><e101101><xDesc>Cancelamento</xDesc></e101101></infPedReg></pedRegEvento></infEvento></evento>"""
    assert chave_cancelada(ev) == "ABC123"
    assert chave_cancelada(nfse()) is None
