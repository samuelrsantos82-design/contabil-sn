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


def _arquivo_tom() -> Path:
    return _arquivo().with_name("municipios_tom.csv")


@lru_cache(maxsize=1)
def _tabela_tom() -> dict[str, str]:
    """v0.14.0: código IBGE (7 dígitos) -> código TOM/SIAFI da Receita (4 dígitos), usado
    na DEFIS. Fonte: base pública kelvins/municipios-brasileiros (coluna siafi_id, licença MIT)."""
    try:
        linhas = _arquivo_tom().read_text(encoding="utf-8").splitlines()[1:]
    except OSError:
        return {}
    return dict(linha.split(";", 1) for linha in linhas if ";" in linha)


def tom_do_ibge(codigo: str | None) -> str | None:
    return _tabela_tom().get((codigo or "").strip()) if codigo else None


def ibge_do_tom(tom: str | None, uf: str | None = None) -> str | None:
    tom = (tom or "").strip().zfill(4)
    for ibge, t in _tabela_tom().items():
        if t == tom and (not uf or uf_do_codigo(ibge) == uf.upper()):
            return ibge
    return None
