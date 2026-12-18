"""Cliente da API de Distribuição de DF-e do Ambiente de Dados Nacional (ADN)
da NFS-e, módulo Contribuintes.

Documentação: https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica
Swagger (produção restrita): https://adn.producaorestrita.nfse.gov.br/contribuintes/docs/index.html

Autenticação: mTLS com certificado ICP-Brasil (A1).

Procuração (Manual de Distribuição v1.1):
- sem cnpjConsulta, a API devolve os documentos do titular do certificado;
- com cnpjConsulta de outro CNPJ (base diferente), o titular do certificado
  (o escritório) precisa ter procuração eletrônica do cliente, cadastrada pelo
  cliente no Portal de Serviços da Receita Federal, para o serviço NFS-e.
  Sem ela o ADN devolve o erro E2245.
Consulta: GET /DFe/{NSU}?cnpjConsulta=...&lote=true devolve até 50 documentos
a partir do NSU informado. Cada documento vem compactado em GZip e codificado
em Base64 no campo ArquivoXml.
"""
import base64
import gzip
import logging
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
    tipo_consulta: str | None = None  # InscricaoCertificado | CnpjBase | Procuracao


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
        tipo_consulta=_get(js, "TipoConsulta"),
    )


log = logging.getLogger("contabil.adn")

USER_AGENT = "ContabilSN"

LINK_PROCURACAO = "https://servicos.receitafederal.gov.br"


def _fmt_cnpj(c: str | None) -> str:
    c = c or ""
    if len(c) == 14:
        return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}"
    return c


class ErroADN(Exception):
    """Erro com mensagem pronta para mostrar ao usuário."""

    def __init__(self, mensagem: str, codigo: str | None = None, tecnico: str | None = None):
        super().__init__(mensagem)
        self.codigo = codigo
        self.tecnico = tecnico


class FalhaConexao(ErroADN):
    """O servidor derrubou a conexão ou não respondeu (tentamos outro modo TLS)."""


CODIGOS_SEM_DOCUMENTOS = {"E2220"}


def _so_sem_documentos(erros: list) -> bool:
    """True quando o ADN só avisou que não há documentos a partir do NSU (E2220)."""
    codigos = set()
    for e in erros or []:
        if isinstance(e, dict):
            codigos.add(str(_get(e, "Codigo", default="") or "").upper())
        else:
            texto = str(e).upper()
            codigos.add("E2220" if "E2220" in texto else texto)
    return bool(codigos) and codigos <= CODIGOS_SEM_DOCUMENTOS


def traduz_erros(erros: list, cnpj: str, cnpj_cert: str | None) -> ErroADN:
    """Transforma a lista Erros do ADN em uma mensagem clara."""
    itens = []
    for e in erros or []:
        if isinstance(e, dict):
            itens.append((str(_get(e, "Codigo", default="") or ""),
                          str(_get(e, "Descricao", "Mensagem", default="") or ""),
                          str(_get(e, "Complemento", default="") or "")))
        else:
            itens.append(("", str(e), ""))
    tecnico = "; ".join(" ".join(p for p in i if p) for i in itens)
    codigos = {c.upper() for c, _, _ in itens}
    cli, esc = _fmt_cnpj(cnpj), _fmt_cnpj(cnpj_cert)
    if "E2245" in codigos:
        return ErroADN(
            f"O cliente {cli} ainda não deu procuração ao escritório ({esc}) para a NFS-e. "
            f"O cliente (com o certificado dele ou conta gov.br) deve acessar o Portal de Serviços da "
            f"Receita Federal ({LINK_PROCURACAO}) > Procurações > Nova autorização, informar o CNPJ do "
            f"escritório e marcar o serviço da NFS-e. Depois disso, tente de novo.", "E2245", tecnico)
    if codigos & {"E2210", "E2211", "E2212", "E2213", "E2214"}:
        return ErroADN(
            "O Portal Nacional recusou o certificado digital (inválido, vencido, revogado ou cadeia "
            "ICP-Brasil incompleta). Confira o certificado do escritório em Configurações.",
            next(iter(codigos & {"E2210", "E2211", "E2212", "E2213", "E2214"})), tecnico)
    if codigos & {"E2246", "E2247"}:
        return ErroADN(f"O CNPJ {cli} foi recusado pelo Portal Nacional (dígito verificador inválido). "
                       "Confira o cadastro da empresa.", "E2246", tecnico)
    primeiro = itens[0] if itens else ("", "erro desconhecido", "")
    return ErroADN(f"O Portal Nacional devolveu um erro: {tecnico or primeiro[1]}", primeiro[0] or None, tecnico)


class ClienteADN:
    def __init__(self, ssl_ctx: ssl.SSLContext | None, ambiente: str = "producao", timeout: float = 60,
                 cnpj_certificado: str | None = None, transport: httpx.BaseTransport | None = None):
        self.base = URLS[ambiente]
        self.cnpj_certificado = cnpj_certificado
        kw = {"transport": transport} if transport else {"verify": ssl_ctx}
        self.http = httpx.Client(timeout=timeout,
                                 headers={"Accept": "application/json", "User-Agent": USER_AGENT}, **kw)

    def close(self):
        self.http.close()

    def _params(self, cnpj: str) -> dict:
        p = {"lote": "true"}
        # Se o certificado é da própria empresa, não informamos cnpjConsulta
        if cnpj and cnpj != self.cnpj_certificado:
            p["cnpjConsulta"] = cnpj
        return p

    def _get_raw(self, nsu: int, cnpj: str) -> httpx.Response:
        try:
            return self.http.get(f"{self.base}/DFe/{nsu}", params=self._params(cnpj))
        except (httpx.RemoteProtocolError, httpx.ReadError, httpx.ConnectError, httpx.WriteError) as ex:
            log.warning("ADN: falha de conexão (%s): %s", type(ex).__name__, ex)
            raise FalhaConexao(
                "O Portal Nacional encerrou a conexão sem responder. Normalmente isso acontece quando o "
                "certificado digital não é aceito na conexão segura.", type(ex).__name__, str(ex)) from ex
        except httpx.TimeoutException as ex:
            raise ErroADN("O Portal Nacional demorou demais para responder. Tente novamente em alguns minutos.",
                          "TIMEOUT", str(ex)) from ex
        except ssl.SSLError as ex:
            raise FalhaConexao(f"Erro na conexão segura com o Portal Nacional: {ex}", "SSL", str(ex)) from ex

    def lote(self, nsu: int, cnpj: str) -> RespostaLote:
        r = self._get_raw(nsu, cnpj)
        try:
            js = r.json()
        except ValueError:
            js = None
        if isinstance(js, dict):
            resp = interpreta_resposta(js)
            if resp.erros and not resp.documentos:
                if _so_sem_documentos(resp.erros):
                    # E2220: não há documentos novos a partir do NSU informado.
                    # Não é erro: só quer dizer que não há notas novas no Portal.
                    return RespostaLote(status="NENHUM_DOCUMENTO_LOCALIZADO", alertas=resp.alertas,
                                        tipo_consulta=resp.tipo_consulta)
                raise traduz_erros(resp.erros, cnpj, self.cnpj_certificado)
        else:
            resp = None
        if r.status_code == 404:
            return resp or RespostaLote(status="NENHUM_DOCUMENTO_LOCALIZADO")
        if r.status_code in (401, 403, 495, 496):
            raise ErroADN("O Portal Nacional não aceitou o certificado digital (acesso negado). Confira se é "
                          "um e-CNPJ A1 válido do escritório.", str(r.status_code), r.text[:500])
        if r.status_code == 429:
            raise ErroADN("Muitas consultas seguidas ao Portal Nacional. Aguarde alguns minutos e tente de novo.",
                          "429", r.text[:500])
        if r.status_code >= 500:
            raise ErroADN(f"O Portal Nacional está instável (erro {r.status_code}). Tente mais tarde.",
                          str(r.status_code), r.text[:500])
        if r.status_code >= 400:
            raise ErroADN(f"O Portal Nacional respondeu {r.status_code}: {r.text[:300]}", str(r.status_code),
                          r.text[:500])
        if resp is None:
            raise ErroADN("O Portal Nacional devolveu uma resposta inesperada.", str(r.status_code), r.text[:500])
        return resp

    def baixar_tudo(self, cnpj: str, nsu_inicial: int, max_lotes: int = 200):
        """Percorre os lotes a partir do NSU, devolvendo (documentos, ultimo_nsu)."""
        nsu = nsu_inicial
        todos: list[DocumentoDFe] = []
        for _ in range(max_lotes):
            # Pedimos a partir do último NSU conhecido e descartamos o que já temos,
            # o que funciona tanto se a API incluir quanto se excluir o NSU pedido.
            resp = self.lote(nsu, cnpj)
            novos = [d for d in resp.documentos if d.nsu > nsu]
            if not novos:
                break
            todos.extend(novos)
            nsu = max(d.nsu for d in novos)
            if len(resp.documentos) < 50:
                break
        return todos, nsu


MODOS = ("padrao", "tls12")


def _cliente(pfx: bytes, senha: str, modo: str, ambiente: str, cnpj_cert: str | None) -> ClienteADN:
    from .certificados import contexto_ssl
    return ClienteADN(contexto_ssl(pfx, senha, tls12=(modo == "tls12")), ambiente, cnpj_certificado=cnpj_cert)


def baixar_com_certificado(pfx: bytes, senha: str, cnpj: str, nsu: int, ambiente: str,
                           cnpj_cert: str | None, fabrica=_cliente):
    """Baixa os documentos tentando o modo TLS padrão e, se o servidor derrubar a
    conexão, o modo de compatibilidade (TLS 1.2). Devolve (docs, ultimo_nsu, modo)."""
    ultima: FalhaConexao | None = None
    for modo in MODOS:
        cli = fabrica(pfx, senha, modo, ambiente, cnpj_cert)
        try:
            docs, ultimo = cli.baixar_tudo(cnpj, nsu)
            return docs, ultimo, modo
        except FalhaConexao as ex:
            ultima = ex
            continue
        finally:
            cli.close()
    raise ultima  # type: ignore[misc]


def diagnosticar(pfx: bytes, senha: str, cnpj: str, ambiente: str, cnpj_cert: str | None,
                 fabrica=_cliente) -> list[dict]:
    """Faz uma consulta simples (NSU 0) em cada modo e descreve o que aconteceu."""
    res = []
    for modo in MODOS:
        item = {"modo": "TLS padrão" if modo == "padrao" else "TLS 1.2 (compatibilidade)", "ok": False}
        try:
            cli = fabrica(pfx, senha, modo, ambiente, cnpj_cert)
        except Exception as ex:  # noqa: BLE001
            item["mensagem"] = str(ex)
            res.append(item)
            continue
        try:
            r = cli.lote(0, cnpj)
            item.update(ok=True, status=r.status, tipo_consulta=r.tipo_consulta,
                        documentos=len(r.documentos),
                        mensagem="Conexão OK. " + (f"{len(r.documentos)} documento(s) disponível(is)."
                                                   if r.documentos else "Nenhum documento novo."))
        except ErroADN as ex:
            # Erro de negócio (ex.: sem procuração) prova que a conexão funcionou
            item.update(conectou=not isinstance(ex, FalhaConexao), codigo=ex.codigo, mensagem=str(ex),
                        tecnico=ex.tecnico)
        except Exception as ex:  # noqa: BLE001
            item.update(mensagem=f"{type(ex).__name__}: {ex}")
        finally:
            cli.close()
        res.append(item)
        if item["ok"] or item.get("conectou"):
            break
    return res
