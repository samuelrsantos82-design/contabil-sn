"""Analista: classifica CNAEs para o Simples Nacional com o Google Gemini (cota gratuita).

A chave é criada de graça no Google AI Studio (https://aistudio.google.com/apikey).
A classificação é uma sugestão. O usuário pode alterar qualquer CNAE manualmente.
"""
import json
import time
from typing import Literal

from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

MODELO_PADRAO = "gemini-3.8-flash"
TAMANHO_LOTE = 50
# A cota gratuita permite poucas chamadas por minuto: espaçamos os lotes
INTERVALO_ENTRE_LOTES = 7

INSTRUCOES = """Você é um contador especialista no Simples Nacional (LC 123/2006, com a redação da LC 155/2016, e Resolução CGSN nº 140/2018).
Para cada subclasse CNAE recebida, classifique:

- situacao:
  - "permitido": a atividade pode ser exercida por empresa do Simples Nacional.
  - "vedado": a atividade impede a opção (art. 17 da LC 123 e Anexo VI da Resolução CGSN 140, CNAEs impeditivos).
  - "ambiguo": o código abrange tanto atividades permitidas quanto vedadas (CNAEs ambíguos do Anexo VI). A empresa pode optar se declarar que exerce apenas a parte permitida.
- anexo: "I" (comércio), "II" (indústria), "III", "IV" ou "V" (serviços), conforme art. 18 §§ 5º-B a 5º-I da LC 123. Para atividades sujeitas ao Fator R (§ 5º-M e § 5º-J), informe anexo "V" e fator_r true. Para vedado, anexo null. Para ambíguo, informe o anexo da parte permitida.
- fator_r: true somente se a tributação depende do Fator R (Anexo III quando folha/receita >= 28%, senão Anexo V).
- justificativa: uma frase curta em português citando o fundamento (ex.: "LC 123, art. 18, § 5º-B, inciso VI").

Responda com um item para cada código recebido, mantendo o código exatamente como veio (7 dígitos)."""


class Classificacao(BaseModel):
    codigo: str
    situacao: Literal["permitido", "vedado", "ambiguo"]
    anexo: Literal["I", "II", "III", "IV", "V"] | None
    fator_r: bool
    justificativa: str


class Resposta(BaseModel):
    itens: list[Classificacao]


class ErroAnalista(RuntimeError):
    pass


def _ler(resp) -> Resposta:
    if isinstance(getattr(resp, "parsed", None), Resposta):
        return resp.parsed
    try:
        return Resposta.model_validate(json.loads(resp.text or ""))
    except (ValueError, ValidationError):
        raise ErroAnalista("Resposta do Analista incompleta ou fora do formato.")


def _gerar(client, modelo: str | None, conteudo: str, instrucoes: str, esquema, tentativas: int):
    """Uma chamada ao Gemini com resposta em JSON no esquema pedido (com novas tentativas)."""
    config = types.GenerateContentConfig(
        system_instruction=instrucoes,
        response_mime_type="application/json",
        response_schema=esquema,
        temperature=0,
    )
    for i in range(tentativas):
        try:
            return client.models.generate_content(model=modelo or MODELO_PADRAO, contents=conteudo, config=config)
        except errors.ClientError as e:
            if e.code == 429 and i < tentativas - 1:
                time.sleep(30 * (i + 1))  # limite por minuto da cota gratuita
                continue
            if e.code == 429:
                raise ErroAnalista("Cota gratuita do Gemini esgotada por agora. Tente de novo mais tarde (a cota diária renova à meia-noite do Pacífico).")
            if e.code in (400, 401, 403) and "key" in str(e).lower():
                raise ErroAnalista("Chave do Google Gemini inválida. Confira em Configurações > Analista.")
            if e.code == 404:
                raise ErroAnalista(f"Modelo {modelo or MODELO_PADRAO} não encontrado. Ajuste em Configurações > Analista.")
            raise ErroAnalista(f"Erro na API do Gemini ({e.code}): {getattr(e, 'message', e)}")
        except errors.ServerError as e:
            if i < tentativas - 1:
                time.sleep(5 * (i + 1))
                continue
            raise ErroAnalista(f"Gemini indisponível no momento ({e.code}). Tente mais tarde.")
        except OSError:
            raise ErroAnalista("Sem conexão com a API do Gemini.")


def classificar(cnaes: list[tuple[str, str]], api_key: str | None = None, modelo: str | None = None,
                cliente=None, tentativas: int = 3) -> list[Classificacao]:
    """cnaes: lista de (codigo, descricao). Envia um lote ao Gemini e devolve a classificação."""
    client = cliente or (genai.Client(api_key=api_key) if api_key else genai.Client())
    lista = "\n".join(f"{c} - {d}" for c, d in cnaes)
    resp = _gerar(client, modelo, f"Classifique estes CNAEs:\n{lista}", INSTRUCOES, Resposta, tentativas)
    pedidos = {c for c, _ in cnaes}
    return [i for i in _ler(resp).itens if i.codigo in pedidos]


# ---- v0.18.2: serviços (código de tributação nacional da NFS-e) ----
INSTRUCOES_SERVICOS = """Você é um contador especialista no Simples Nacional (LC 123/2006, com a redação da LC 155/2016, e Resolução CGSN nº 140/2018).
Cada item recebido é um serviço prestado, identificado pelo código de tributação nacional da NFS-e (cTribNac, 6 dígitos:
item, subitem e desdobro da lista de serviços da LC 116/2003, ex.: 010701 = item 1.07) e pela descrição usada nas notas.
Para cada serviço, classifique em qual anexo do Simples Nacional a receita é tributada:

- anexo: "III", "IV" ou "V" conforme art. 18 §§ 5º-B a 5º-I da LC 123 (use "I" ou "II" só se a receita for de comércio ou indústria).
  - Anexo IV: construção civil e serviços de vigilância, limpeza e conservação, obras e serviços advocatícios (§ 5º-C).
  - Serviços sujeitos ao Fator R (§ 5º-I e § 5º-M, ex.: medicina, engenharia, arquitetura, consultoria, tecnologia da informação, publicidade, auditoria, perícia): informe anexo "V" e fator_r true.
- fator_r: true somente se a tributação depende do Fator R (Anexo III quando folha/receita >= 28%, senão Anexo V).
- justificativa: uma frase curta em português citando o fundamento (ex.: "LC 123, art. 18, § 5º-I, inciso VI: Fator R").
- confianca: "alta" quando o código/descrição deixa clara a atividade; "baixa" quando a descrição é genérica ou o enquadramento depende da atividade real.

Responda com um item para cada código recebido, mantendo o código exatamente como veio (6 dígitos)."""


class ClassificacaoServico(BaseModel):
    codigo: str
    anexo: Literal["I", "II", "III", "IV", "V"]
    fator_r: bool
    justificativa: str
    confianca: Literal["alta", "baixa"] = "alta"


class RespostaServicos(BaseModel):
    itens: list[ClassificacaoServico]


def classificar_servicos(servicos: list[tuple[str, str]], api_key: str | None = None, modelo: str | None = None,
                         cliente=None, tentativas: int = 3) -> list[ClassificacaoServico]:
    """servicos: lista de (cTribNac, descrição). Devolve a sugestão de anexo e Fator R de cada um."""
    client = cliente or (genai.Client(api_key=api_key) if api_key else genai.Client())
    lista = "\n".join(f"{c} - {d}" for c, d in servicos)
    resp = _gerar(client, modelo, f"Classifique estes serviços:\n{lista}", INSTRUCOES_SERVICOS, RespostaServicos, tentativas)
    if isinstance(getattr(resp, "parsed", None), RespostaServicos):
        itens = resp.parsed.itens
    else:
        try:
            itens = RespostaServicos.model_validate(json.loads(resp.text or "")).itens
        except (ValueError, ValidationError):
            raise ErroAnalista("Resposta do Analista incompleta ou fora do formato.")
    pedidos = {c for c, _ in servicos}
    saida = []
    for i in itens:
        if i.codigo not in pedidos:
            continue
        if i.fator_r and i.anexo not in ("III", "V"):
            i.fator_r = False
        if i.fator_r:
            i.anexo = "V"
        saida.append(i)
    return saida
