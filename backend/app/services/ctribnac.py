"""v0.19.1: tabela cTribNac da NFS-e (códigos de tributação nacional, Anexo B do Sistema Nacional NFS-e).

A tabela vem embutida (app/dados/ctribnac.json) e é carregada no banco ao iniciar o sistema, sem apagar
o que o usuário importou. A descrição oficial de cada código é a que aparece no cadastro de serviços
e nas notas fiscais, no lugar do texto digitado na NFS-e.
"""
import csv
import io
import json
import re
import sys
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CTribNac

INCIDENCIA = {
    "EP": "Estabelecimento do prestador",
    "LP": "Local da prestação",
    "ET": "Estabelecimento do tomador",
    "N/A": "Não se aplica",
}


def _arquivo() -> Path:
    base = Path(getattr(sys, "_MEIPASS", ""))
    for p in (base / "dados" / "ctribnac.json", Path(__file__).parent.parent / "dados" / "ctribnac.json"):
        if p.is_file():
            return p
    return Path(__file__).parent.parent / "dados" / "ctribnac.json"


def normalizar(codigo) -> str | None:
    c = re.sub(r"\D", "", str(codigo or ""))
    return c if len(c) == 6 else None


def formatar(codigo: str | None) -> str:
    c = re.sub(r"\D", "", codigo or "")
    return f"{c[:2]}.{c[2:4]}.{c[4:6]}" if len(c) == 6 else c


def _limpar(texto) -> str:
    return " ".join(str(texto or "").split())


def embutida() -> list[dict]:
    try:
        return json.loads(_arquivo().read_text(encoding="utf-8"))["itens"]
    except (OSError, ValueError, KeyError):
        return []


def carregar_embutida(db: Session) -> int:
    """Cadastra os códigos da tabela embutida que ainda não estão no banco. Códigos importados pelo
    usuário não são alterados; os embutidos são atualizados se a tabela do sistema mudou."""
    atuais = {c.codigo: c for c in db.scalars(select(CTribNac))}
    novos = 0
    for it in embutida():
        cod = normalizar(it.get("codigo"))
        if not cod:
            continue
        c = atuais.get(cod)
        if c is None:
            db.add(CTribNac(codigo=cod, item_lc116=it.get("item_lc116"), descricao=_limpar(it.get("descricao")),
                            incidencia=it.get("incidencia"), origem="embutida"))
            novos += 1
        elif c.origem == "embutida" and c.descricao != _limpar(it.get("descricao")):
            c.descricao = _limpar(it.get("descricao"))
            c.item_lc116 = it.get("item_lc116")
            c.incidencia = it.get("incidencia")
    db.flush()
    return novos


def mapa(db: Session) -> dict[str, str]:
    """codigo -> descrição oficial."""
    return dict(db.execute(select(CTribNac.codigo, CTribNac.descricao)).all())


def descricao(db: Session, codigo: str | None) -> str | None:
    cod = normalizar(codigo)
    if not cod:
        return None
    c = db.get(CTribNac, cod)
    return c.descricao if c else None


def publico(c: CTribNac) -> dict:
    return {"codigo": c.codigo, "codigo_formatado": formatar(c.codigo), "item_lc116": c.item_lc116,
            "descricao": c.descricao, "incidencia": c.incidencia,
            "incidencia_texto": INCIDENCIA.get(c.incidencia or "", c.incidencia), "origem": c.origem,
            "atualizado_em": c.atualizado_em}


def _linhas_planilha(nome: str, conteudo: bytes) -> list[list]:
    if nome.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
        linhas = []
        for ws in wb.worksheets:
            linhas.extend(list(r) for r in ws.iter_rows(values_only=True))
        return linhas
    texto = conteudo.decode("utf-8-sig", "ignore")
    if texto.count("\ufffd") or not texto.strip():
        texto = conteudo.decode("latin-1")
    try:
        dialeto = csv.Sniffer().sniff(texto[:5000], delimiters=";,\t")
    except csv.Error:
        dialeto = csv.excel
    return [list(r) for r in csv.reader(io.StringIO(texto), dialeto)]


_COD = re.compile(r"^\s*(\d{2})\.?(\d{2})\.?(\d{2})\s*$")


def ler_planilha(nome: str, conteudo: bytes) -> list[dict]:
    """Lê a planilha oficial (xlsx ou csv). Em cada linha procura o código de 6 dígitos (com ou sem
    pontos) e usa como descrição o maior texto da linha."""
    itens: dict[str, dict] = {}
    for linha in _linhas_planilha(nome, conteudo):
        cod = None
        textos = []
        incid = None
        for v in linha:
            if v is None:
                continue
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                v = f"{int(v):06d}" if float(v).is_integer() and 10000 <= v <= 999999 else str(v)
            t = _limpar(v)
            m = _COD.match(t)
            if m and cod is None:
                cod = "".join(m.groups())
            elif t.upper() in INCIDENCIA:
                incid = t.upper()
            elif len(t) >= 3 and not re.fullmatch(r"[\d.,/ -]+", t):
                textos.append(t)
        if cod and textos:
            itens[cod] = {"codigo": cod, "item_lc116": f"{cod[:2]}.{cod[2:4]}",
                          "descricao": max(textos, key=len)[:1000], "incidencia": incid}
    return list(itens.values())


def importar(db: Session, itens: list[dict]) -> dict:
    novos = alterados = 0
    for it in itens:
        c = db.get(CTribNac, it["codigo"])
        if c is None:
            db.add(CTribNac(codigo=it["codigo"], item_lc116=it["item_lc116"], descricao=it["descricao"],
                            incidencia=it["incidencia"], origem="importada"))
            novos += 1
        else:
            if c.descricao != it["descricao"] or (it["incidencia"] and c.incidencia != it["incidencia"]):
                alterados += 1
            c.descricao = it["descricao"]
            c.item_lc116 = it["item_lc116"] or c.item_lc116
            c.incidencia = it["incidencia"] or c.incidencia
            c.origem = "importada"
    db.flush()
    return {"lidos": len(itens), "novos": novos, "alterados": alterados}
