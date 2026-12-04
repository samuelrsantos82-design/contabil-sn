"""Lista oficial de subclasses CNAE pela API de serviços de dados do IBGE.

Documentação: https://servicodados.ibge.gov.br/api/docs/CNAE?versao=2
Endpoint: GET https://servicodados.ibge.gov.br/api/v2/cnae/subclasses
"""
import re

import httpx

URL = "https://servicodados.ibge.gov.br/api/v2/cnae/subclasses"


def formatar(codigo: str) -> str:
    """6201501 -> 6201-5/01"""
    c = re.sub(r"\D", "", codigo or "")
    return f"{c[:4]}-{c[4]}/{c[5:7]}" if len(c) == 7 else codigo


def _secao(item: dict) -> str | None:
    try:
        sec = item["classe"]["grupo"]["divisao"]["secao"]
        return f'{sec["id"]} - {sec["descricao"]}'.strip()
    except (KeyError, TypeError):
        return None


def interpretar(lista: list) -> list[tuple[str, str, str | None]]:
    saida = []
    for item in lista:
        cod = re.sub(r"\D", "", str(item.get("id", "")))
        if len(cod) == 7 and item.get("descricao"):
            saida.append((cod, str(item["descricao"]).strip(), _secao(item)))
    return saida


def baixar(timeout: float = 60) -> list[tuple[str, str, str | None]]:
    r = httpx.get(URL, timeout=timeout)
    r.raise_for_status()
    dados = interpretar(r.json())
    if len(dados) < 1000:
        raise RuntimeError(f"Resposta inesperada do IBGE ({len(dados)} subclasses)")
    return dados
