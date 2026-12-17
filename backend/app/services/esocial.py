"""Consulta da folha de pagamento no eSocial (Download Cirúrgico).

Fluxo (Manual de Orientação do Desenvolvedor - MOD, webservices de download):
1. ConsultarIdentificadoresEventosEmpregador (tpEvt=S-1299, perApur=AAAA-MM)
   -> ids do fechamento dos eventos periódicos do mês.
2. SolicitarDownloadEventosPorId -> devolve o evento e o retorno do
   processamento, onde vêm os totalizadores S-5011 (contribuições: bases de
   remuneração) e S-5013 (FGTS).
Folha (Fator R) = remunerações (salários, pró-labore, 13º) + FGTS do mês.

Regras do eSocial:
- os pedidos são XML assinados (XMLDSig) pelo empregador ou por procurador
  com procuração eletrônica para o eSocial (aqui: certificado do escritório);
- a conexão é mTLS com o certificado do transmissor;
- no máximo 10 chamadas por dia (por empregador) a estes serviços e nenhuma
  do dia 1 ao dia 7 de cada mês.
"""
import logging
import re
import ssl
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

import httpx
from lxml import etree

log = logging.getLogger("contabil.esocial")

HOST = {
    "producao": "https://webservices.download.esocial.gov.br",
    "homologacao": "https://webservices.producaorestrita.esocial.gov.br",
}
CAMINHO_IDENT = "/servicos/empregador/dwlcirurgico/WsConsultarIdentificadoresEventos.svc"
CAMINHO_DOWNLOAD = "/servicos/empregador/dwlcirurgico/WsSolicitarDownloadEventos.svc"
NS_SRV_IDENT = "http://www.esocial.gov.br/servicos/empregador/consulta/identificadores-eventos/v1_0_0"
NS_SRV_DOWN = "http://www.esocial.gov.br/servicos/empregador/download/solicitacao/v1_0_0"
NS_IDENT_EMPREGADOR = "http://www.esocial.gov.br/schema/consulta/identificadores-eventos/empregador/v1_0_0"
NS_IDENT_TABELA = "http://www.esocial.gov.br/schema/consulta/identificadores-eventos/tabela/v1_0_0"
NS_DOWNLOAD_ID = "http://www.esocial.gov.br/schema/download/solicitacao/id/v1_0_0"
C14N = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
LIMITE_DIARIO = 10


class ErroEsocial(Exception):
    pass


@dataclass
class FolhaEsocial:
    remuneracao: Decimal = Decimal(0)
    fgts: Decimal = Decimal(0)
    eventos: list[str] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return self.remuneracao + self.fgts


def bloqueio_calendario(hoje: date) -> str | None:
    if hoje.day <= 7:
        return ("O eSocial não aceita consultas de download do dia 1 ao dia 7 de cada mês. "
                "Tente a partir do dia 8, ou importe a folha pela planilha.")
    return None


# ---------- XML ----------
def pedido_identificadores(cnpj: str, per_apur: str, tp_evt: str = "S-1299") -> bytes:
    return (f'<eSocial xmlns="{NS_IDENT_EMPREGADOR}"><consultaIdentificadoresEvts>'
            f"<ideEmpregador><tpInsc>1</tpInsc><nrInsc>{cnpj[:8]}</nrInsc></ideEmpregador>"
            f"<consultaEvtsEmpregador><tpEvt>{tp_evt}</tpEvt><perApur>{per_apur}</perApur></consultaEvtsEmpregador>"
            f"</consultaIdentificadoresEvts></eSocial>").encode()


def pedido_identificadores_tabela(cnpj: str, tp_evt: str) -> bytes:
    """v0.13.0: identificadores dos eventos de tabela (S-1005, S-1010, S-1020) do empregador."""
    return (f'<eSocial xmlns="{NS_IDENT_TABELA}"><consultaIdentificadoresEvts>'
            f"<ideEmpregador><tpInsc>1</tpInsc><nrInsc>{cnpj[:8]}</nrInsc></ideEmpregador>"
            f"<consultaEvtsTabela><tpEvt>{tp_evt}</tpEvt></consultaEvtsTabela>"
            f"</consultaIdentificadoresEvts></eSocial>").encode()


def pedido_download(cnpj: str, ids: list[str]) -> bytes:
    ids_xml = "".join(f"<id>{i}</id>" for i in ids)
    return (f'<eSocial xmlns="{NS_DOWNLOAD_ID}"><download>'
            f"<ideEmpregador><tpInsc>1</tpInsc><nrInsc>{cnpj[:8]}</nrInsc></ideEmpregador>"
            f"<solicDownloadEvtsPorId>{ids_xml}</solicDownloadEvtsPorId></download></eSocial>").encode()


def assinar(xml: bytes, chave_pem: bytes, cert_pem: bytes) -> bytes:
    """Assinatura XMLDSig envelopada (RSA-SHA256, C14N), como pede o eSocial."""
    from signxml import XMLSigner, methods
    raiz = etree.fromstring(xml)
    signer = XMLSigner(method=methods.enveloped, signature_algorithm="rsa-sha256",
                       digest_algorithm="sha256", c14n_algorithm=C14N)
    signer.namespaces = {None: "http://www.w3.org/2000/09/xmldsig#"}
    assinado = signer.sign(raiz, key=chave_pem, cert=cert_pem)
    return etree.tostring(assinado)


def envelope(ns_servico: str, metodo: str, wrapper: str, conteudo: bytes) -> bytes:
    return (f'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:v1="{ns_servico}">'
            f"<soapenv:Header/><soapenv:Body><v1:{metodo}><v1:{wrapper}>").encode() + conteudo + (
            f"</v1:{wrapper}></v1:{metodo}></soapenv:Body></soapenv:Envelope>").encode()


def _locais(raiz, nome: str):
    return raiz.iter("{*}" + nome)


def _texto(raiz, nome: str) -> str:
    for el in _locais(raiz, nome):
        return (el.text or "").strip()
    return ""


def _dec(v: str | None) -> Decimal:
    try:
        return Decimal((v or "0").strip())
    except Exception:  # noqa: BLE001
        return Decimal(0)


def ler_identificadores(resposta: bytes) -> list[str]:
    raiz = etree.fromstring(resposta)
    cd = _texto(raiz, "cdResposta")
    if cd and cd not in ("200", "201", "202"):
        raise ErroEsocial(f"eSocial respondeu {cd}: {_texto(raiz, 'descResposta')}")
    return [el.text.strip() for el in _locais(raiz, "id") if el.text]


def ler_folha(resposta: bytes) -> FolhaEsocial:
    """Soma, nos totalizadores S-5011 (evtCS) e S-5013 (evtFGTS) que vierem na
    resposta do download, as bases de remuneração e o FGTS do mês."""
    raiz = etree.fromstring(resposta)
    cd = _texto(raiz, "cdResposta")
    if cd and cd not in ("200", "201", "202") and not list(_locais(raiz, "evtCS")):
        raise ErroEsocial(f"eSocial respondeu {cd}: {_texto(raiz, 'descResposta')}")
    f = FolhaEsocial()
    for cs in _locais(raiz, "evtCS"):
        f.eventos.append("S-5011")
        for bases in _locais(cs, "basesCp"):
            for nome in ("vrBcCp00", "vrBcCp15", "vrBcCp20", "vrBcCp25", "vrBcCp13"):
                for el in bases.iter("{*}" + nome):
                    f.remuneracao += _dec(el.text)
    for fg in _locais(raiz, "evtFGTS"):
        f.eventos.append("S-5013")
        achou = False
        for el in fg.iter("{*}vrFGTS"):
            f.fgts += _dec(el.text)
            achou = True
        if not achou:  # leiautes sem o valor: 8% da base do FGTS do mês
            base = sum((_dec(el.text) for el in fg.iter("{*}remFGTS")), Decimal(0))
            f.fgts += (base * Decimal("0.08")).quantize(Decimal("0.01"))
    if not f.eventos:
        raise ErroEsocial("O eSocial não devolveu os totalizadores da folha (S-5011) para este mês. "
                          "Confira se a folha do mês foi fechada (S-1299).")
    return f


# ---------- Cliente ----------
class ClienteEsocial:
    def __init__(self, ssl_ctx: ssl.SSLContext | None, chave_pem: bytes, cert_pem: bytes,
                 ambiente: str = "producao", transport: httpx.BaseTransport | None = None, timeout: float = 90):
        self.base = HOST["homologacao" if ambiente == "homologacao" else "producao"]
        self.chave_pem, self.cert_pem = chave_pem, cert_pem
        kw = {"transport": transport} if transport else {"verify": ssl_ctx}
        self.http = httpx.Client(timeout=timeout, **kw)

    def close(self):
        self.http.close()

    def _post(self, caminho: str, acao: str, corpo: bytes) -> bytes:
        try:
            r = self.http.post(self.base + caminho, content=corpo, headers={
                "Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{acao}"'})
        except httpx.HTTPError as ex:
            log.warning("eSocial: falha de conexão: %s", ex)
            raise ErroEsocial(f"Não foi possível conectar ao eSocial: {ex}") from ex
        if r.status_code >= 400:
            falha = re.search(r"<faultstring[^>]*>(.*?)</faultstring>", r.text, re.S)
            raise ErroEsocial(f"eSocial respondeu {r.status_code}: {(falha.group(1) if falha else r.text[:300]).strip()}")
        return r.content

    def identificadores(self, cnpj: str, per_apur: str, tp_evt: str = "S-1299") -> list[str]:
        pedido = assinar(pedido_identificadores(cnpj, per_apur, tp_evt), self.chave_pem, self.cert_pem)
        corpo = envelope(NS_SRV_IDENT, "ConsultarIdentificadoresEventosEmpregador", "consultaEventosEmpregador", pedido)
        return ler_identificadores(self._post(
            CAMINHO_IDENT, f"{NS_SRV_IDENT}/ServicoConsultarIdentificadoresEventos/ConsultarIdentificadoresEventosEmpregador",
            corpo))

    def identificadores_tabela(self, cnpj: str, tp_evt: str) -> list[str]:
        pedido = assinar(pedido_identificadores_tabela(cnpj, tp_evt), self.chave_pem, self.cert_pem)
        corpo = envelope(NS_SRV_IDENT, "ConsultarIdentificadoresEventosTabela", "consultaEventosTabela", pedido)
        return ler_identificadores(self._post(
            CAMINHO_IDENT, f"{NS_SRV_IDENT}/ServicoConsultarIdentificadoresEventos/ConsultarIdentificadoresEventosTabela",
            corpo))

    def download(self, cnpj: str, ids: list[str]) -> bytes:
        pedido = assinar(pedido_download(cnpj, ids), self.chave_pem, self.cert_pem)
        corpo = envelope(NS_SRV_DOWN, "SolicitarDownloadEventosPorId", "solicitacao", pedido)
        return self._post(CAMINHO_DOWNLOAD,
                          f"{NS_SRV_DOWN}/ServicoSolicitarDownloadEventos/SolicitarDownloadEventosPorId", corpo)

    def folha(self, cnpj: str, competencia: date) -> FolhaEsocial:
        per = competencia.strftime("%Y-%m")
        ids = self.identificadores(cnpj, per, "S-1299")
        if not ids:
            raise ErroEsocial(f"Não há fechamento da folha (S-1299) no eSocial em {competencia:%m/%Y}. "
                              "Sem folha fechada, informe o valor à mão ou pela planilha (0 se não houve folha).")
        return ler_folha(self.download(cnpj, ids[-10:]))
