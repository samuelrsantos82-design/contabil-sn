"""Analista: classifica CNAEs para o Simples Nacional com o Claude (API da Anthropic).

A classificação é uma sugestão. O usuário pode alterar qualquer CNAE manualmente.
"""
from typing import Literal

import anthropic
from pydantic import BaseModel

MODELO = "claude-opus-5-5"
TAMANHO_LOTE = 50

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


def classificar(cnaes: list[tuple[str, str]], api_key: str | None = None,
                cliente: anthropic.Anthropic | None = None) -> list[Classificacao]:
    """cnaes: lista de (codigo, descricao). Envia um lote ao Claude e devolve a classificação."""
    client = cliente or (anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic())
    lista = "\n".join(f"{c} - {d}" for c, d in cnaes)
    try:
        resp = client.beta.messages.parse(
            model=MODELO,
            max_tokens=16000,
            system=INSTRUCOES,
            messages=[{"role": "user", "content": f"Classifique estes CNAEs:\n{lista}"}],
            output_format=Resposta,
            output_config={"effort": "high"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
    except anthropic.AuthenticationError:
        raise ErroAnalista("Chave da API da Anthropic inválida. Confira em Configurações > Analista.")
    except anthropic.PermissionDeniedError:
        raise ErroAnalista("A chave da API não tem permissão para usar o modelo.")
    except anthropic.RateLimitError:
        raise ErroAnalista("Limite de uso da API atingido. Tente novamente em alguns minutos.")
    except anthropic.APIStatusError as e:
        raise ErroAnalista(f"Erro na API da Anthropic ({e.status_code}): {e.message}")
    except anthropic.APIConnectionError:
        raise ErroAnalista("Sem conexão com a API da Anthropic.")
    if resp.stop_reason == "refusal":
        raise ErroAnalista("O Analista recusou este lote.")
    if resp.stop_reason == "max_tokens" or resp.parsed_output is None:
        raise ErroAnalista("Resposta do Analista incompleta.")
    pedidos = {c for c, _ in cnaes}
    return [i for i in resp.parsed_output.itens if i.codigo in pedidos]
