"""Leitura do PDF da declaração / extrato do PGDAS-D.

O Integra Contador não devolve as receitas anteriores e a folha em JSON: o
serviço CONSULTIMADECREC14 devolve o PDF da declaração. Nele estão as seções
"2.2.1) Mercado Interno" (receitas brutas anteriores), "2.3) Folha de Salários
Anteriores" e a "Receita Bruta do PA (RPA)".
"""
import io
import re
from datetime import date
from decimal import Decimal

_MES_VALOR = re.compile(r"(\d{2})/(\d{4})\s*\|?\s*(-?[\d.]+,\d{2})")


def _valor(txt: str) -> Decimal:
    return Decimal(txt.replace(".", "").replace(",", "."))


def _meses(trecho: str) -> dict[date, Decimal]:
    res = {}
    for mm, aaaa, v in _MES_VALOR.findall(trecho or ""):
        if 1 <= int(mm) <= 12:
            res[date(int(aaaa), int(mm), 1)] = _valor(v)
    return res


def texto_pdf(pdf: bytes) -> str:
    from pypdf import PdfReader
    leitor = PdfReader(io.BytesIO(pdf))
    return "\n".join((p.extract_text() or "") for p in leitor.pages)


def ler_texto(texto: str) -> dict:
    """Devolve {pa, receita_pa, receitas: {mes: valor}, folhas: {mes: valor}}."""
    pa = None
    m = re.search(r"Per[ií]odo\s*de\s*Apura[çc][ãa]o\s*\(PA\)\s*:?\s*(\d{2})/(\d{4})", texto, re.I)
    if not m:
        m = re.search(r"Per[ií]odo\s*de\s*Apura[çc][ãa]o\s*:?\s*\d{2}/(\d{2})/(\d{4})", texto, re.I)
    if m:
        pa = date(int(m.group(2)), int(m.group(1)), 1)
    rpa = None
    m = re.search(r"\(RPA\)[^\d\n]*?(?:Compet[êe]ncia)?\s*([\d.]+,\d{2})", texto, re.I)
    if m:
        rpa = _valor(m.group(1))
    sec = re.search(r"2\.2\.1\)?\s*Mercado\s*Interno(.*?)(?:2\.2\.2\)|2\.3\))", texto, re.I | re.S)
    receitas = _meses(sec.group(1) if sec else "")
    sec = re.search(r"2\.3\)?\s*Folha\s*de\s*Sal[áa]rios\s*Anteriores(.*?)(?:2\.3\.1\)|2\.4\))", texto, re.I | re.S)
    folhas = _meses(sec.group(1) if sec else "")
    if pa and rpa is not None:
        receitas[pa] = rpa
    return {"pa": pa, "receita_pa": rpa, "receitas": receitas, "folhas": folhas}


def ler_pdf(pdf: bytes) -> dict:
    return ler_texto(texto_pdf(pdf))


_VALOR = re.compile(r"-?[\d.]+,\d{2}")


def total_devido(texto: str) -> Decimal | None:
    """Valor total do DAS na declaração do PGDAS-D: a última coluna (Total) da linha
    "Total do Débito Exigível" do quadro "Total Geral da Empresa"."""
    for rotulo in (r"Total\s*do\s*D[ée]bito\s*Exig[íi]vel", r"Total\s*do\s*D[ée]bito\s*Declarado",
                   r"Valor\s*Total\s*do\s*D[ée]bito"):
        ms = list(re.finditer(rotulo, texto, re.I))
        if not ms:
            continue
        trecho = texto[ms[-1].end():ms[-1].end() + 600]
        # a linha de valores do quadro: IRPJ, CSLL, COFINS, PIS, CPP, ICMS, IPI, ISS e Total
        for linha in trecho.splitlines():
            vals = _VALOR.findall(linha)
            if len(vals) >= 2:
                return _valor(vals[-1])
        vals = _VALOR.findall(trecho)
        if vals:
            return _valor(vals[min(len(vals), 9) - 1])
    return None
