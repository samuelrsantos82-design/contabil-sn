import base64
import gzip

import httpx
import pytest

from app.services import nfse_adn as adn
from tests.conftest import nfse

ESC = "99888777000166"
CLI = "11222333000181"


def _cli(handler, cert=ESC):
    return adn.ClienteADN(None, "homologacao", cnpj_certificado=cert, transport=httpx.MockTransport(handler))


def test_procuracao_envia_cnpj_consulta_e_le_lote():
    xml = nfse()
    b64 = base64.b64encode(gzip.compress(xml.encode())).decode()
    vistos = []

    def h(req):
        vistos.append(dict(req.url.params))
        assert req.headers["user-agent"] == "ContabilSN"
        return httpx.Response(200, json={"StatusProcessamento": "DOCUMENTOS_LOCALIZADOS", "TipoConsulta": "Procuracao",
                                         "LoteDFe": [{"NSU": 3, "ChaveAcesso": "X", "TipoDocumento": "NFSE",
                                                      "ArquivoXml": b64}]})
    docs, ultimo = _cli(h).baixar_tudo(CLI, 0)
    assert vistos[0] == {"cnpjConsulta": CLI, "lote": "true"}
    assert ultimo == 3 and docs[0].xml == xml


def test_certificado_da_propria_empresa_nao_envia_cnpj():
    vistos = []

    def h(req):
        vistos.append(dict(req.url.params))
        return httpx.Response(404, json={"StatusProcessamento": "NENHUM_DOCUMENTO_LOCALIZADO"})
    assert _cli(h, cert=CLI).baixar_tudo(CLI, 0) == ([], 0)
    assert "cnpjConsulta" not in vistos[0]


def test_sem_procuracao_mensagem_clara():
    def h(req):
        return httpx.Response(400, json={"StatusProcessamento": "REJEICAO", "Erros": [
            {"Codigo": "E2245", "Descricao": f"Não há procuração da inscrição {CLI} para a inscrição {ESC}"}]})
    with pytest.raises(adn.ErroADN) as ex:
        _cli(h).baixar_tudo(CLI, 0)
    assert ex.value.codigo == "E2245"
    assert "procuração" in str(ex.value) and "Receita Federal" in str(ex.value)


def test_desconexao_tenta_tls12():
    modos = []

    def fabrica(pfx, senha, modo, amb, cert):
        modos.append(modo)

        def h(req):
            if modo == "padrao":
                raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
            return httpx.Response(404, json={"StatusProcessamento": "NENHUM_DOCUMENTO_LOCALIZADO"})
        return adn.ClienteADN(None, amb, cnpj_certificado=cert, transport=httpx.MockTransport(h))

    docs, ultimo, modo = adn.baixar_com_certificado(b"", "", CLI, 5, "homologacao", ESC, fabrica=fabrica)
    assert modos == ["padrao", "tls12"] and modo == "tls12" and ultimo == 5


def test_desconexao_nos_dois_modos():
    def fabrica(pfx, senha, modo, amb, cert):
        def h(req):
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return adn.ClienteADN(None, amb, cnpj_certificado=cert, transport=httpx.MockTransport(h))
    with pytest.raises(adn.FalhaConexao):
        adn.baixar_com_certificado(b"", "", CLI, 0, "homologacao", ESC, fabrica=fabrica)
    tent = adn.diagnosticar(b"", "", CLI, "homologacao", ESC, fabrica=fabrica)
    assert len(tent) == 2 and not any(t["ok"] for t in tent)


def test_contexto_tls12_e_post_handshake():
    import ssl

    from app.services.certificados import contexto_ssl
    from tests.test_certificado import gera_pfx
    ctx = contexto_ssl(gera_pfx(), "1234", tls12=True)
    assert ctx.post_handshake_auth is True
    assert ctx.maximum_version == ssl.TLSVersion.TLSv1_2


def test_limpa_credencial_serpro():
    from app.services.integra_contador import limpa_credencial as l
    assert l(' "abc DEF​"\n') == "abcDEF"
    assert l("Basic xyz") == "xyz"
    assert l("basicoKey") == "basicoKey"
    assert l(None) == ""


TEXTO_PGDAS = """Extrato do Simples Nacional
Período de Apuração (PA): 04/2026
Receita Bruta do PA (RPA) - Competência 80.220,40 0,00 80.220,40
2.2) Receitas Brutas Anteriores (R$)
2.2.1) Mercado Interno
01/2025 69.536,00 02/2025 74.378,00 03/2025 70.080,00 04/2025 87.677,81
01/2026 71.913,48 02/2026 115.716,00 03/2026 82.429,40
2.2.2) Mercado Externo
01/2025 0,00 02/2025 0,00
2.3) Folha de Salários Anteriores (R$)
01/2026 10.000,00 02/2026 12.500,50
2.4) Fator r
"""


def test_le_pdf_pgdas():
    from datetime import date
    from decimal import Decimal as D

    from app.services.pgdas_pdf import ler_texto
    r = ler_texto(TEXTO_PGDAS)
    assert r["pa"] == date(2026, 4, 1)
    assert r["receitas"][date(2026, 4, 1)] == D("80220.40")
    assert r["receitas"][date(2026, 2, 1)] == D("115716.00")
    assert len(r["receitas"]) == 8  # 7 anteriores + PA, sem o mercado externo
    assert r["folhas"] == {date(2026, 1, 1): D("10000.00"), date(2026, 2, 1): D("12500.50")}
    assert ler_texto(TEXTO_PGDAS.replace("01/2026 10.000,00 02/2026 12.500,50", "Nenhuma"))["folhas"] == {}


def test_declaracao_sem_atividade_zerada():
    from app.services.integra_contador import montar_declaracao
    d = montar_declaracao("11222333000181", [{"anexo": "III", "iss_retido": False, "receita": "0"},
                                             {"anexo": "III", "iss_retido": False, "receita": "100.5"}], 100.5,
                          {"202601": 10}, {"202601": 0, "202602": 50})
    at = d["estabelecimentos"][0]["atividades"]
    assert len(at) == 1 and at[0]["valorAtividade"] == 100.5
    assert d["folhasSalario"] == [{"pa": 202602, "valor": 50.0}]
    sem = montar_declaracao("11222333000181", [], 0)
    assert "atividades" not in sem["estabelecimentos"][0] and sem["receitaPaCompetenciaInterno"] == 0


@pytest.mark.parametrize("status", [200, 400, 404])
def test_e2220_sem_documentos_novos_nao_e_erro(status):
    """v0.20.2: E2220 (nenhum documento a partir do NSU) quer dizer 'sem notas novas'."""
    def h(req):
        return httpx.Response(status, json={"StatusProcessamento": "REJEICAO", "Erros": [
            {"Codigo": "E2220", "Descricao": "Nenhum documento localizado - não existem documentos fiscais "
                                             "para o Contribuinte a partir do NSU informado."}]})
    assert _cli(h).baixar_tudo(CLI, 7) == ([], 7)


def test_e2220_junto_com_outro_erro_continua_erro():
    def h(req):
        return httpx.Response(400, json={"StatusProcessamento": "REJEICAO", "Erros": [
            {"Codigo": "E2220", "Descricao": "Nenhum documento"}, {"Codigo": "E2245", "Descricao": "Sem procuração"}]})
    with pytest.raises(adn.ErroADN):
        _cli(h).baixar_tudo(CLI, 0)
