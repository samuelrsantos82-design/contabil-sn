"""Cliente da API de Distribuição de DF-e do Ambiente de Dados Nacional (ADN)
da NFS-e, módulo Contribuintes.

Documentação: https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica
Swagger (produção restrita): https://adn.producaorestrita.nfse.gov.br/contribuintes/docs/index.html

Autenticação: mTLS com certificado ICP-Brasil (A1) da empresa consultada.
Consulta: GET /DFe/{NSU}?cnpjConsulta=...&lote=true devolve até 50 documentos
a partir do NSU informado. Cada documento vem compactado em GZip e codificado
em Base64 no campo ArquivoXml.
"""
import base64
import gzip
import ssl
from dataclasses import dataclass, field

import httpx

URLS = {
    "producao": "https://adn.nfse.gov.br/contribuintes",
    "homologacao": "https://adn.producaorestrita.nfse.gov.br/contribuintes",
}


@dataclass
class DocumentoDFe:
    nsu: int
    chave_acesso: str
    tipo_documento: str  # NFSE, EVENTO, ...
    tipo_evento: str | None
    xml: str


@dataclass
class RespostaLote:
    status: str
    documentos: list[DocumentoDFe] = field(default_factory=list)
    erros: list = field(default_factory=list)
    alertas: list = field(default_factory=list)


def _get(d: dict, *nomes, default=None):
    """Busca uma chave ignorando maiúsculas/minúsculas."""
    low = {k.lower(): v for k, v in d.items()}
    for n in nomes:
        if n.lower() in low:
            return low[n.lower()]
    return default


def descompacta(arquivo_b64: str) -> str:
    dados = base64.b64decode(arquivo_b64)
    try:
        dados = gzip.decompress(dados)
    except OSError:
        pass  # já veio descompactado
    return dados.decode("utf-8")


def interpreta_resposta(js: dict) -> RespostaLote:
    docs = []
    for item in _get(js, "LoteDFe", default=[]) or []:
        arq = _get(item, "ArquivoXml")
        if not arq:
            continue
        docs.append(DocumentoDFe(
            nsu=int(_get(item, "NSU", default=0)),
            chave_acesso=str(_get(item, "ChaveAcesso", default="")),
            tipo_documento=str(_get(item, "TipoDocumento", default="")).upper(),
            tipo_evento=_get(item, "TipoEvento"),
            xml=descompacta(arq),
        ))
    return RespostaLote(
        status=str(_get(js, "StatusProcessamento", default="")),
        documentos=docs,
        erros=_get(js, "Erros", default=[]) or [],
        alertas=_get(js, "Alertas", default=[]) or [],
    )


class ClienteADN:
    def __init__(self, ssl_ctx: ssl.SSLContext, ambiente: str = "producao", timeout: float = 60):
        self.base = URLS[ambiente]
        self.http = httpx.Client(verify=ssl_ctx, timeout=timeout, headers={"Accept": "application/json"})

    def close(self):
        self.http.close()

    def lote(self, nsu: int, cnpj: str) -> RespostaLote:
        r = self.http.get(f"{self.base}/DFe/{nsu}", params={"cnpjConsulta": cnpj, "lote": "true"})
        if r.status_code == 404:
            # Sem documentos a partir deste NSU
            try:
                return interpreta_resposta(r.json())
            except ValueError:
                return RespostaLote(status="NENHUM_DOCUMENTO_LOCALIZADO")
        if r.status_code >= 400:
            try:
                det = r.json()
            except ValueError:
                det = r.text[:500]
            raise RuntimeError(f"ADN respondeu {r.status_code}: {det}")
        return interpreta_resposta(r.json())

    def baixar_tudo(self, cnpj: str, nsu_inicial: int, max_lotes: int = 200):
        """Percorre os lotes a partir do NSU, devolvendo (documentos, ultimo_nsu)."""
        nsu = nsu_inicial
        todos: list[DocumentoDFe] = []
        for _ in range(max_lotes):
            # Pedimos a partir do último NSU conhecido e descartamos o que já temos,
            # o que funciona tanto se a API incluir quanto se excluir o NSU pedido.
            resp = self.lote(nsu, cnpj)
            if resp.erros and not resp.documentos:
                raise RuntimeError(f"ADN retornou erro: {resp.erros}")
            novos = [d for d in resp.documentos if d.nsu > nsu]
            if not novos:
                break
            todos.extend(novos)
            nsu = max(d.nsu for d in novos)
            if len(resp.documentos) < 50:
                break
        return todos, nsu
