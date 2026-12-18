"""v0.15.0: envio dos eventos ao e-Social pelo webservice (lote assíncrono).

Manual de Orientação do Desenvolvedor (MOD), seções 7.5 e 7.6:
- EnviarLoteEventos: lote com até 50 eventos do mesmo grupo (1 tabelas, 2 não
  periódicos, 3 periódicos) e do mesmo empregador; cada evento vai assinado
  (XMLDSig) e o lote não é assinado. A conexão é mTLS com o certificado do
  transmissor (o escritório, com procuração eletrônica, ou a própria empresa).
  Resposta 201 = lote recebido, com o protocoloEnvio.
- ConsultarLoteEventos: com o protocolo, devolve 101 (aguardando processamento)
  ou o retorno de cada evento (processamento/cdResposta 201 ou 202 = aceito, com
  o número do recibo; outros códigos = rejeitado, com as ocorrências).
"""
import json
import logging
import re
import ssl
from dataclasses import dataclass, field

import httpx
from lxml import etree

log = logging.getLogger("contabil.esocial.envio")

URL_ENVIO = {
    1: "https://webservices.envio.esocial.gov.br/servicos/empregador/enviarloteeventos/WsEnviarLoteEventos.svc",
    2: "https://webservices.producaorestrita.esocial.gov.br/servicos/empregador/enviarloteeventos/WsEnviarLoteEventos.svc",
}
URL_CONSULTA = {
    1: "https://webservices.consulta.esocial.gov.br/servicos/empregador/consultarloteeventos/WsConsultarLoteEventos.svc",
    2: "https://webservices.producaorestrita.esocial.gov.br/servicos/empregador/consultarloteeventos/WsConsultarLoteEventos.svc",
}
NS_SRV_ENVIO = "http://www.esocial.gov.br/servicos/empregador/lote/eventos/envio/v1_1_0"
# v0.15.1: o serviço de consulta é v1_1_0 (WSDL WsConsultarLoteEventos-v1_1_0); com v1_0_0 o e-Social
# responde HTTP 500 "ContractFilter mismatch". O XML de dentro (consultaLoteEventos) continua v1_0_0.
NS_SRV_CONSULTA = "http://www.esocial.gov.br/servicos/empregador/lote/eventos/envio/consulta/retornoProcessamento/v1_1_0"
NS_LOTE = "http://www.esocial.gov.br/schema/lote/eventos/envio/v1_1_1"
NS_CONSULTA = "http://www.esocial.gov.br/schema/lote/eventos/envio/consulta/retornoProcessamento/v1_0_0"
ACAO_ENVIO = NS_SRV_ENVIO + "/ServicoEnviarLoteEventos/EnviarLoteEventos"
ACAO_CONSULTA = NS_SRV_CONSULTA + "/ServicoConsultarLoteEventos/ConsultarLoteEventos"
MAX_EVENTOS = 50

# Grupo do lote de cada evento (MOD: 1 tabelas, 2 não periódicos, 3 periódicos)
GRUPO = {"S-1000": 1, "S-1005": 1, "S-1010": 1, "S-1020": 1, "S-2300": 2, "S-2306": 2,
         "S-1200": 3, "S-1210": 3, "S-1299": 3}
# Fases do acompanhamento (Trabalhista > Eventos e-Social)
FASES = {
    1: ("Fase 1 · S-1000 - Eventos", "Empregador, estabelecimento, rubricas e lotação", ["S-1000", "S-1005", "S-1010", "S-1020"]),
    2: ("Fase 2 · S-2000 - Eventos", "Sócios com pró-labore (trabalhador sem vínculo)", ["S-2300"]),
    # v0.16.0: o S-1299 saiu da Fase 3; o fechamento é pedido no Radar e-Social (com a opção da DCTFWeb)
    3: ("Fase 3 · Eventos Periódicos", "Remuneração e pagamento do mês (o fechamento S-1299 é feito no Radar e-Social)",
        ["S-1200", "S-1210"]),
}
FASE_FECHAMENTO = 4  # lote do S-1299 (Radar e-Social > Fechar e-Social)
FASE_ALTERACAO = 5  # v0.17.3: lote do S-2306 (Trabalhista > Alteração Pró-labore)
FASE_DO_TIPO = {t: f for f, (_, _, tipos) in FASES.items() for t in tipos}
# Dentro da fase, um evento só vai depois que estes estiverem aceitos no e-Social
DEPENDE = {"S-1005": ["S-1000"], "S-1010": ["S-1000"], "S-1020": ["S-1000"], "S-1299": ["S-1200", "S-1210"]}

# Situação do lote na consulta (MOD 7.6.10)
LOTE_AGUARDANDO = "101"
LOTE_OK = ("201", "202")
EVENTO_OK = ("201", "202")


class ErroEnvio(Exception):
    pass


@dataclass
class RetornoEvento:
    id_evento: str
    cd_resposta: str
    desc_resposta: str
    recibo: str | None = None
    ocorrencias: list[dict] = field(default_factory=list)

    @property
    def aceito(self) -> bool:
        return self.cd_resposta in EVENTO_OK


@dataclass
class RetornoLote:
    cd_resposta: str
    desc_resposta: str
    protocolo: str | None = None
    ocorrencias: list[dict] = field(default_factory=list)
    eventos: list[RetornoEvento] = field(default_factory=list)

    @property
    def aguardando(self) -> bool:
        return self.cd_resposta == LOTE_AGUARDANDO


# ---------- XML ----------
def _sem_declaracao(xml: bytes) -> bytes:
    return re.sub(rb"^\s*<\?xml[^>]*\?>\s*", b"", xml)


def lote(grupo: int, raiz_empregador: str, transmissor: str, eventos: list[tuple[str, bytes]]) -> bytes:
    """XML do lote (sem assinatura). eventos: (Id do evento, XML do evento já assinado)."""
    if not eventos:
        raise ErroEnvio("Nenhum evento para enviar")
    if len(eventos) > MAX_EVENTOS:
        raise ErroEnvio(f"O e-Social aceita até {MAX_EVENTOS} eventos por lote")
    tp_transm = 1 if len(transmissor) == 14 else 2
    corpo = b"".join(f'<evento Id="{i}">'.encode() + _sem_declaracao(x) + b"</evento>" for i, x in eventos)
    return (f'<eSocial xmlns="{NS_LOTE}"><envioLoteEventos grupo="{grupo}">'
            f"<ideEmpregador><tpInsc>1</tpInsc><nrInsc>{raiz_empregador}</nrInsc></ideEmpregador>"
            f"<ideTransmissor><tpInsc>{tp_transm}</tpInsc><nrInsc>{transmissor}</nrInsc></ideTransmissor>"
            f"<eventos>").encode() + corpo + b"</eventos></envioLoteEventos></eSocial>"


def consulta(protocolo: str) -> bytes:
    return (f'<eSocial xmlns="{NS_CONSULTA}"><consultaLoteEventos>'
            f"<protocoloEnvio>{protocolo}</protocoloEnvio></consultaLoteEventos></eSocial>").encode()


def envelope(ns_servico: str, metodo: str, wrapper: str, conteudo: bytes) -> bytes:
    return (f'<soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/" xmlns:v1="{ns_servico}">'
            f"<soapenv:Header/><soapenv:Body><v1:{metodo}><v1:{wrapper}>").encode() + conteudo + (
            f"</v1:{wrapper}></v1:{metodo}></soapenv:Body></soapenv:Envelope>").encode()


def _filho(el, nome):
    return el.find("{*}" + nome) if el is not None else None


def _txt(el, *caminho) -> str:
    for nome in caminho:
        el = _filho(el, nome)
        if el is None:
            return ""
    return (el.text or "").strip()


def _ocorrencias(el) -> list[dict]:
    saida = []
    if el is None:
        return saida
    for oc in el.iter("{*}ocorrencia"):
        tipo = _txt(oc, "tipo")
        saida.append({"codigo": _txt(oc, "codigo"), "descricao": _txt(oc, "descricao"),
                      "tipo": {"1": "Erro", "2": "Advertência"}.get(tipo, tipo),
                      "localizacao": _txt(oc, "localizacao")})
    return saida


def _status(raiz) -> tuple[str, str, list[dict]]:
    st = next(raiz.iter("{*}status"), None)
    if st is None:
        raise ErroEnvio("Resposta do e-Social sem o status do lote")
    return _txt(st, "cdResposta"), _txt(st, "descResposta"), _ocorrencias(_filho(st, "ocorrencias"))


def ler_retorno_envio(resposta: bytes) -> RetornoLote:
    raiz = etree.fromstring(resposta)
    cd, desc, oc = _status(raiz)
    protocolo = next((el.text.strip() for el in raiz.iter("{*}protocoloEnvio") if el.text), None)
    return RetornoLote(cd, desc, protocolo, oc)


def ler_retorno_processamento(resposta: bytes) -> RetornoLote:
    raiz = etree.fromstring(resposta)
    cd, desc, oc = _status(raiz)
    r = RetornoLote(cd, desc, next((el.text.strip() for el in raiz.iter("{*}protocoloEnvio") if el.text), None), oc)
    for evt in raiz.iter("{*}evento"):
        id_evt = evt.get("Id")
        if not id_evt:
            continue
        proc = next(evt.iter("{*}processamento"), None)
        rec = next(evt.iter("{*}recibo"), None)
        r.eventos.append(RetornoEvento(
            id_evento=id_evt, cd_resposta=_txt(proc, "cdResposta"), desc_resposta=_txt(proc, "descResposta"),
            recibo=_txt(rec, "nrRecibo") or None, ocorrencias=_ocorrencias(_filho(proc, "ocorrencias"))))
    return r


def ocorrencias_json(oc: list[dict]) -> str | None:
    return json.dumps(oc, ensure_ascii=False) if oc else None


# ---------- Cliente ----------
class ClienteEnvio:
    def __init__(self, ssl_ctx: ssl.SSLContext | None, ambiente: int = 1,
                 transport: httpx.BaseTransport | None = None, timeout: float = 120):
        self.ambiente = 2 if ambiente == 2 else 1
        kw = {"transport": transport} if transport else {"verify": ssl_ctx}
        self.http = httpx.Client(timeout=timeout, **kw)

    def close(self):
        self.http.close()

    def _post(self, url: str, acao: str, corpo: bytes) -> bytes:
        try:
            r = self.http.post(url, content=corpo, headers={
                "Content-Type": "text/xml; charset=utf-8", "SOAPAction": f'"{acao}"'})
        except httpx.HTTPError as ex:
            log.warning("e-Social: falha de conexão: %s", ex)
            raise ErroEnvio(f"Não foi possível conectar ao e-Social: {ex}") from ex
        if r.status_code >= 400:
            falha = re.search(r"<faultstring[^>]*>(.*?)</faultstring>", r.text, re.S)
            raise ErroEnvio(f"e-Social respondeu HTTP {r.status_code}: "
                            f"{(falha.group(1) if falha else r.text[:300]).strip()}")
        return r.content

    def enviar(self, grupo: int, raiz_empregador: str, transmissor: str, eventos: list[tuple[str, bytes]]) -> RetornoLote:
        corpo = envelope(NS_SRV_ENVIO, "EnviarLoteEventos", "loteEventos",
                         lote(grupo, raiz_empregador, transmissor, eventos))
        return ler_retorno_envio(self._post(URL_ENVIO[self.ambiente], ACAO_ENVIO, corpo))

    def consultar(self, protocolo: str) -> RetornoLote:
        corpo = envelope(NS_SRV_CONSULTA, "ConsultarLoteEventos", "consulta", consulta(protocolo))
        return ler_retorno_processamento(self._post(URL_CONSULTA[self.ambiente], ACAO_CONSULTA, corpo))
