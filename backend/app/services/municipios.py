"""Tabela de municípios do IBGE (código de 7 dígitos -> nome), embutida no sistema.

A NFS-e nacional traz só o código IBGE do município do tomador; o nome vem daqui,
sem precisar de internet. Os 2 primeiros dígitos do código indicam a UF.
"""
import sys
from functools import lru_cache
from pathlib import Path

UF_POR_CODIGO = {
    "11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO",
    "21": "MA", "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA",
    "31": "MG", "32": "ES", "33": "RJ", "35": "SP",
    "41": "PR", "42": "SC", "43": "RS",
    "50": "MS", "51": "MT", "52": "GO", "53": "DF",
}


def _arquivo() -> Path:
    # Quando empacotado com PyInstaller os dados ficam em sys._MEIPASS/dados
    base = Path(getattr(sys, "_MEIPASS", ""))
    for p in (base / "dados" / "municipios_ibge.csv", Path(__file__).parent.parent / "dados" / "municipios_ibge.csv"):
        if p.is_file():
            return p
    return Path(__file__).parent.parent / "dados" / "municipios_ibge.csv"


@lru_cache(maxsize=1)
def _tabela() -> dict[str, str]:
    try:
        linhas = _arquivo().read_text(encoding="utf-8").splitlines()[1:]
    except OSError:
        return {}
    return dict(linha.split(";", 1) for linha in linhas if ";" in linha)


def nome_municipio(codigo: str | None) -> str | None:
    return _tabela().get((codigo or "").strip()) if codigo else None


def uf_do_codigo(codigo: str | None) -> str | None:
    return UF_POR_CODIGO.get((codigo or "")[:2]) if codigo else None


def _sem_acento(s: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").upper().strip()


def codigo_por_nome(nome: str | None, uf: str | None) -> str | None:
    """Código IBGE a partir do nome do município e da UF (para cadastro manual)."""
    if not nome or not uf:
        return None
    alvo, uf = _sem_acento(nome), uf.upper()
    return next((c for c, n in _tabela().items() if UF_POR_CODIGO.get(c[:2]) == uf and _sem_acento(n) == alvo), None)
