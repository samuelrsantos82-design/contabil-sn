"""Cliente da API Integra Contador (SERPRO).

Documentação: https://apicenter.estaleiro.serpro.gov.br/documentacao/api-integra-contador/
Contratação:  https://loja.serpro.gov.br/integracontador

Fluxo:
1. POST https://autenticacao.sapi.serpro.gov.br/authenticate com mTLS (e-CNPJ do
   contratante), Basic(consumer_key:consumer_secret) e header role-type: TERCEIROS.
   Devolve access_token e jwt_token.
2. POST {gateway}/{Apoiar|Consultar|Declarar|Emitir|Monitorar} com os dois tokens
   e o corpo {contratante, autorPedidoDados, contribuinte, pedidoDados}.

Sistema PGDASD (Simples Nacional):
- TRANSDECLARACAO11  (Declarar): calcula e, se indicadorTransmissao=true, transmite
- GERARDAS12         (Emitir):   gera o DAS de um período
- CONSDECLARACAO13   (Consultar): declarações e DAS de um ano
- CONSULTIMADECREC14 (Consultar): última declaração/recibo de um período
- CONSEXTRATO16      (Consultar): extrato da apuração de um DAS

Sistema DEFIS (v0.14.0):
- TRANSDECLARACAO141 (Declarar):  transmite a DEFIS de um ano-calendário
- CONSDECLARACAO142  (Consultar): todas as DEFIS transmitidas (período não decadente)
- CONSULTIMADECREC143 (Consultar): recibo e declaração da última DEFIS de um ano
- CONSDECREC144      (Consultar): recibo e declaração de uma DEFIS (idDefis)

Timeout (documentação "Política de Timeout"): o gateway responde em até 30 s. Um 504
é um estado INDETERMINADO: a Receita pode ter concluído a operação mesmo sem devolver
o documento. Nesses casos não se reenvia na hora (geraria DAS/declaração em duplicidade).
"""
import base64
import json
import re
import ssl
import time
from dataclasses import dataclass
from typing import Callable

import httpx

URL_AUTH = "https://autenticacao.sapi.serpro.gov.br/authenticate"
URL_GATEWAY = "https://gateway.apiserpro.serpro.gov.br/integra-contador/v1"
# Ambiente de demonstração do SERPRO (dados fictícios, sem custo e sem certificado)
URL_GATEWAY_TRIAL = "https://gateway.apiserpro.serpro.gov.br/integra-contador-trial/v1"
TOKEN_TRIAL = "06aef429-a981-3ec5-a1f8-71d38d86481e"

ACAO_POR_SERVICO = {
    "TRANSDECLARACAO11": "Declarar",
    "GERARDAS12": "Emitir",
    "CONSDECLARACAO13": "Consultar",
    "CONSULTIMADECREC14": "Consultar",
    "CONSDECREC15": "Consultar",
    "CONSEXTRATO16": "Consultar",
    "TRANSDECLARACAO141": "Declarar",
    "CONSDECLARACAO142": "Consultar",
    "CONSULTIMADECREC143": "Consultar",
    "CONSDECREC144": "Consultar",
    "GERARGUIA31": "Emitir",
    "CONSRECIBO32": "Consultar",
    # v0.22.0: Pagamentos e-CAC (PAGTOWEB)
    "PAGAMENTOS71": "Consultar",
    "COMPARRECADACAO72": "Emitir",
    "CONTACONSDOCARRPG73": "Consultar",
}

# Sequencial de cada serviço no Catálogo de Serviços: vai no X-Request-Tag, que aparece no
# relatório de consumo detalhado do SERPRO (Área do Cliente) e ajuda a achar chamadas repetidas.
SEQUENCIAL_SERVICO = {
    "TRANSDECLARACAO11": 1, "GERARDAS12": 2, "CONSDECLARACAO13": 3, "CONSULTIMADECREC14": 4,
    "CONSDECREC15": 5, "CONSEXTRATO16": 6,
    "TRANSDECLARACAO141": 14, "CONSDECLARACAO142": 15, "CONSULTIMADECREC143": 16, "CONSDECREC144": 17,
    "GERARGUIA31": 31, "CONSRECIBO32": 32,
    "PAGAMENTOS71": 71, "COMPARRECADACAO72": 72, "CONTACONSDOCARRPG73": 73,
}


def limpa_credencial(v: str | None) -> str:
    """Remove espaços, quebras de linha, caracteres invisíveis e aspas que
    costumam vir junto quando a chave é copiada da Área do Cliente SERPRO."""
    v = re.sub(r"^\s*basic\s+", "", v or "", flags=re.I)
    v = re.sub(r"[\s\u200b\u200c\u200d\ufeff\u00a0]", "", v)
    return v.strip("'\"")


MSG_401 = ("O SERPRO recusou a Consumer Key / Consumer Secret (erro 401). Confira em Configurações > "
           "Integra Contador: (1) copie as duas chaves de novo na Área do Cliente SERPRO "
           "(cliente.serpro.gov.br), no contrato do Integra Contador de PRODUÇÃO; (2) não inverta a Key "
           "com o Secret; (3) se você gerou chaves novas, as antigas deixam de valer; (4) o contrato precisa "
           "estar ativo e o certificado selecionado deve ser o e-CNPJ do mesmo CNPJ do contrato.")


class ErroIntegra(RuntimeError):
    def __init__(self, msg: str, resposta=None, indeterminado: bool = False):
        super().__init__(msg)
        self.resposta = resposta
        # True quando não se sabe se a Receita concluiu a operação (504 ou sem resposta)
        self.indeterminado = indeterminado


MSG_INDETERMINADO = ("A Receita não respondeu a tempo. A operação PODE ter sido concluída mesmo assim "
                     "(o SERPRO avisa que o 504 é um estado indeterminado). Não repita agora: aguarde alguns "
                     "minutos e confira antes de pedir de novo.")


@dataclass
class Tokens:
    access_token: str
    jwt_token: str
    expira_em: float


class ClienteIntegra:
    def __init__(self, cnpj_contratante: str, consumer_key: str = "", consumer_secret: str = "",
                 ssl_ctx: ssl.SSLContext | None = None, modo_teste: bool = False, timeout: float = 40,
                 ao_chamar: Callable[[dict], None] | None = None):
        self.cnpj = cnpj_contratante
        self.key = limpa_credencial(consumer_key)
        self.secret = limpa_credencial(consumer_secret)
        self.ssl_ctx = ssl_ctx
        self.modo_teste = modo_teste
        self.timeout = timeout
        self._tokens: Tokens | None = None
        # v0.11.0: avisado a cada requisição ao gateway (Consumo API)
        self.ao_chamar = ao_chamar

    def autenticar(self) -> Tokens:
        if self.modo_teste:
            return Tokens(TOKEN_TRIAL, TOKEN_TRIAL, time.time() + 3600)
        if self._tokens and self._tokens.expira_em > time.time() + 60:
            return self._tokens
        if not (self.ssl_ctx and self.key and self.secret):
            raise ErroIntegra("Configure Consumer Key, Consumer Secret e o certificado do escritório.")
        basic = base64.b64encode(f"{self.key}:{self.secret}".encode()).decode()
        with httpx.Client(verify=self.ssl_ctx, timeout=self.timeout) as http:
            r = http.post(URL_AUTH, data={"grant_type": "client_credentials"}, headers={
                "Authorization": f"Basic {basic}",
                "role-type": "TERCEIROS",
                "Content-Type": "application/x-www-form-urlencoded",
            })
        if r.status_code == 401:
            raise ErroIntegra(f"{MSG_401} Detalhe técnico: {r.text[:200]}")
        if r.status_code != 200:
            raise ErroIntegra(f"Falha na autenticação SERPRO ({r.status_code}): {r.text[:300]}")
        js = r.json()
        self._tokens = Tokens(js["access_token"], js["jwt_token"], time.time() + int(js.get("expires_in", 3600)))
        return self._tokens

    def chamar(self, cnpj_contribuinte: str, id_sistema: str, id_servico: str, dados: dict,
               versao: str = "1.0") -> dict:
        tok = self.autenticar()
        registro = {"cnpj": cnpj_contribuinte, "sistema": id_sistema, "servico": id_servico,
                    "demonstracao": self.modo_teste, "ok": False, "status_http": None, "mensagem": None}
        try:
            js = self._chamar(tok, cnpj_contribuinte, id_sistema, id_servico, dados, versao, registro)
            registro["ok"] = True
            return js
        except Exception as ex:
            registro["mensagem"] = str(ex)[:300]
            raise
        finally:
            if self.ao_chamar:
                try:
                    self.ao_chamar(registro)
                except Exception:  # noqa: BLE001 - registrar o consumo nunca pode derrubar a operação
                    pass

    def _chamar(self, tok: Tokens, cnpj_contribuinte: str, id_sistema: str, id_servico: str, dados: dict,
                versao: str, registro: dict) -> dict:
        acao = ACAO_POR_SERVICO.get(id_servico, "Consultar")
        base = URL_GATEWAY_TRIAL if self.modo_teste else URL_GATEWAY
        corpo = {
            "contratante": {"numero": self.cnpj, "tipo": 2},
            "autorPedidoDados": {"numero": self.cnpj, "tipo": 2},
            "contribuinte": {"numero": cnpj_contribuinte, "tipo": 2},
            "pedidoDados": {
                "idSistema": id_sistema,
                "idServico": id_servico,
                "versaoSistema": versao,
                # CONSDECLARACAO142 (DEFIS) exige o campo dados vazio
                "dados": "" if dados is None else json.dumps(dados, ensure_ascii=False),
            },
        }
        headers = {"Authorization": f"Bearer {tok.access_token}", "jwt_token": tok.jwt_token,
                   "Content-Type": "application/json",
                   "X-Request-Tag": f"2{self.cnpj}2{cnpj_contribuinte}{SEQUENCIAL_SERVICO.get(id_servico, 0):02d}"[:32]}
        efetivo = acao in ("Declarar", "Emitir")  # gera documento/declaração na Receita
        # Uma única tentativa: o httpx não repete a requisição. Se não vier resposta, o
        # resultado é indeterminado para quem emite/declara (pode ter sido gravado na Receita).
        try:
            with httpx.Client(verify=self.ssl_ctx or True, timeout=self.timeout) as http:
                r = http.post(f"{base}/{acao}", json=corpo, headers=headers)
        except httpx.TimeoutException:
            raise ErroIntegra(f"{id_servico}: sem resposta do SERPRO em {self.timeout:.0f} s. "
                              + (MSG_INDETERMINADO if efetivo else "Tente de novo em instantes."),
                              indeterminado=efetivo)
        except httpx.HTTPError as ex:
            raise ErroIntegra(f"{id_servico}: falha de comunicação com o SERPRO ({ex.__class__.__name__}). "
                              + (MSG_INDETERMINADO if efetivo else "Tente de novo em instantes."),
                              indeterminado=efetivo)
        registro["status_http"] = r.status_code
        if r.status_code == 504:
            raise ErroIntegra(f"SERPRO (504) {id_servico}: " + (MSG_INDETERMINADO if efetivo else
                              "a Receita não respondeu a tempo. Tente de novo em instantes."),
                              indeterminado=efetivo)
        try:
            js = r.json()
        except ValueError:
            raise ErroIntegra(f"Resposta inválida do SERPRO ({r.status_code}): {r.text[:300]}")
        if r.status_code >= 300:
            msgs = "; ".join(m.get("texto", "") for m in js.get("mensagens", []) if isinstance(m, dict))
            raise ErroIntegra(f"SERPRO ({r.status_code}): {msgs or r.text[:300]}", js)
        if js.get("status") and int(js["status"]) >= 300:
            msgs = "; ".join(m.get("texto", "") for m in js.get("mensagens", []) if isinstance(m, dict))
            raise ErroIntegra(f"SERPRO ({js['status']}): {msgs}", js)
        if isinstance(js.get("dados"), str) and js["dados"]:
            try:
                js["dados"] = json.loads(js["dados"])
            except ValueError:
                pass
        return js

    # ---- PGDAS-D -------------------------------------------------------
    def declarar(self, cnpj: str, declaracao: dict, pa: int, transmitir: bool) -> dict:
        dados = {
            "cnpjCompleto": cnpj,
            "pa": pa,
            "indicadorTransmissao": transmitir,
            "indicadorComparacao": False,
            "declaracao": declaracao,
        }
        return self.chamar(cnpj, "PGDASD", "TRANSDECLARACAO11", dados)

    def gerar_das(self, cnpj: str, pa: int) -> dict:
        """ATENÇÃO: cada chamada emite um DAS NOVO na Receita (uma linha a mais em
        "Gerar DAS" no PGDAS-D/e-CAC). Chame só por radar_pgdas.emitir_das, que reaproveita
        o DAS guardado e impede duas emissões ao mesmo tempo."""
        return self.chamar(cnpj, "PGDASD", "GERARDAS12", {"periodoApuracao": str(pa)})

    def consultar_declaracoes(self, cnpj: str, ano: int) -> dict:
        return self.chamar(cnpj, "PGDASD", "CONSDECLARACAO13", {"anoCalendario": str(ano)})

    def ultima_declaracao(self, cnpj: str, pa: int) -> dict:
        return self.chamar(cnpj, "PGDASD", "CONSULTIMADECREC14", {"periodoApuracao": str(pa)})

    def extrato_das(self, cnpj: str, numero_das: str) -> dict:
        return self.chamar(cnpj, "PGDASD", "CONSEXTRATO16", {"numeroDas": str(numero_das)})


    # ---- DEFIS ---------------------------------------------------------
    def defis_transmitir(self, cnpj: str, dados: dict) -> dict:
        return self.chamar(cnpj, "DEFIS", "TRANSDECLARACAO141", dados)

    def defis_declaracoes(self, cnpj: str) -> dict:
        return self.chamar(cnpj, "DEFIS", "CONSDECLARACAO142", None)

    def defis_ultima(self, cnpj: str, ano: int) -> dict:
        return self.chamar(cnpj, "DEFIS", "CONSULTIMADECREC143", {"ano": int(ano)})

    def defis_declaracao(self, cnpj: str, id_defis: str) -> dict:
        return self.chamar(cnpj, "DEFIS", "CONSDECREC144", {"idDefis": str(id_defis)})

    # ---- DCTFWeb (v0.17.0) -------------------------------------------
    # categoria GERAL_MENSAL = declaração mensal; anoPA/mesPA = período de apuração.
    # A resposta traz o PDF em base64 (PDFByteArrayBase64).
    def dctfweb_recibo(self, cnpj: str, ano: int, mes: int) -> dict:
        return self.chamar(cnpj, "DCTFWEB", "CONSRECIBO32",
                           {"categoria": "GERAL_MENSAL", "anoPA": f"{ano:04d}", "mesPA": f"{mes:02d}"})

    def dctfweb_darf(self, cnpj: str, ano: int, mes: int) -> dict:
        """ATENÇÃO: emite um DARF na Receita. Chame só por folha.obter_dctfweb, que reaproveita o guardado."""
        return self.chamar(cnpj, "DCTFWEB", "GERARGUIA31",
                           {"categoria": "GERAL_MENSAL", "anoPA": f"{ano:04d}", "mesPA": f"{mes:02d}"})


# Códigos de atividade do PGDAS-D usados no campo idAtividade. CONFIRA na tabela
# do manual do PGDAS-D/Integra Contador antes de transmitir em produção.
# Chave: (anexo, iss_retido)
ATIVIDADES_PADRAO = {
    ("III", False): 14,
    ("III", True): 15,
    ("IV", False): 16,
    ("IV", True): 17,
    ("V", False): 14,  # Anexo III/V sujeito ao Fator R usa o mesmo grupo de atividade
    ("V", True): 15,
}


def montar_declaracao(cnpj: str, parcelas: list[dict], receita_mes: float,
                      receitas_anteriores: dict | None = None, folhas: dict | None = None,
                      tipo: int = 1, folhas_com_zero: bool = False) -> dict:
    """Monta o objeto 'declaracao' do TRANSDECLARACAO11 a partir das parcelas apuradas.

    Regras do manual (Entregar Declaração Mensal):
    - atividade com valor zero é recusada ("O valor da atividade deve ser maior que zero");
    - sem receita no mês (sem movimento), o estabelecimento vai SEM a lista de atividades.
    receitas_anteriores / folhas: {AAAAMM: valor} dos meses anteriores (o PGDAS-D ignora
    os que já foram declarados; servem para a 1ª declaração e para o Fator R).
    tipo: 1 = Original, 2 = Retificadora.
    folhas_com_zero: v0.21.1, a partir do PA 11/2026 a folha (FS12) é obrigatória para todas as empresas;
    os meses sem folha vão com valor 0,00 em vez de ficarem de fora.
    """
    por_atividade: dict[int, float] = {}
    for p in parcelas:
        valor = round(float(p["receita"]), 2)
        if valor <= 0:
            continue
        ida = ATIVIDADES_PADRAO.get((p["anexo"], bool(p["iss_retido"])), 14)
        por_atividade[ida] = round(por_atividade.get(ida, 0) + valor, 2)
    estab: dict = {"cnpjCompleto": cnpj}
    if por_atividade:
        estab["atividades"] = [{"idAtividade": ida, "valorAtividade": v, "receitasAtividade": [{"valor": v}]}
                               for ida, v in por_atividade.items()]
    decl = {
        "tipoDeclaracao": tipo,
        "receitaPaCompetenciaInterno": round(sum(por_atividade.values()), 2) if por_atividade else 0,
        "receitaPaCompetenciaExterno": 0,
        "estabelecimentos": [estab],
    }
    if receitas_anteriores:
        decl["receitasBrutasAnteriores"] = [{"pa": int(pa), "valorInterno": round(float(v), 2), "valorExterno": 0}
                                            for pa, v in sorted(receitas_anteriores.items())]
    if folhas:
        decl["folhasSalario"] = [{"pa": int(pa), "valor": round(float(v), 2)}
                                 for pa, v in sorted(folhas.items()) if folhas_com_zero or float(v) > 0]
        if not decl["folhasSalario"]:
            del decl["folhasSalario"]
    return decl


# ---- Retorno do PGDAS-D ------------------------------------------------
_RETIFICADORA = re.compile(r"correto\s+[ée]\s+2\s*-?\s*retificadora|tipo\s+de\s+declara[çc][ãa]o.*retificadora", re.I)


def pede_retificadora(msg: str | None) -> bool:
    """O PGDAS-D recusa a original quando a competência já foi declarada:
    'O tipo de declaração 1-Original não está de acordo com a base de dados. O correto é 2-Retificadora.'"""
    return bool(msg and _RETIFICADORA.search(msg))


_CHAVES_TOTAL = ("valorTotalDevido", "valorTotal", "valorDevidoTotal", "totalDevido", "valorTotalDebito")


def valor_devido(resp: dict | None) -> float | None:
    """Valor total do DAS no retorno do TRANSDECLARACAO11 (calcular ou transmitir).
    O retorno traz 'valoresDevidos' (lista por tributo); outras versões trazem um total."""
    dados = (resp or {}).get("dados")
    if isinstance(dados, list):
        dados = dados[0] if dados else None
    if not isinstance(dados, dict):
        return None
    for k in _CHAVES_TOTAL:
        if isinstance(dados.get(k), (int, float, str)) and str(dados[k]).strip():
            try:
                return round(float(dados[k]), 2)
            except ValueError:
                pass
    lista = dados.get("valoresDevidos")
    if isinstance(lista, list) and lista:
        try:
            return round(sum(float(x.get("valor") or 0) for x in lista if isinstance(x, dict)), 2)
        except (TypeError, ValueError):
            return None
    return None
