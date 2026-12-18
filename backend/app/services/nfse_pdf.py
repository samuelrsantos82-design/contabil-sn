"""v0.17.6: PDF de uma NFS-e (espelho) montado a partir dos dados da nota guardada no sistema.
Não substitui o DANFSe oficial do Portal Nacional: é um documento auxiliar para conferência."""
from datetime import timedelta, timezone
from decimal import Decimal

from fpdf import FPDF

from .declaracao import CINZA_CLARO, CINZA_TEXTO, LARANJA, LINHA, PRETO, ROXO, ROXO_ESCURO, _t, brl, fmt_cnpj
from .municipios import nome_municipio, uf_do_codigo
from .nfse_parser import endereco_tomador

BRASILIA = timezone(timedelta(hours=-3))


def _doc(d: str | None) -> str:
    if not d:
        return "-"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return fmt_cnpj(d)


def _bloco(pdf: FPDF, titulo: str, linhas: list[tuple[str, str]], x=14, w=182):
    pdf.set_x(x)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_text_color(*ROXO)
    pdf.cell(w, 6, _t(titulo.upper()), new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*LINHA)
    pdf.line(x, pdf.get_y(), x + w, pdf.get_y())
    pdf.ln(1.5)
    for rot, val in linhas:
        pdf.set_x(x)
        pdf.set_font("Helvetica", "", 8)
        pdf.set_text_color(*CINZA_TEXTO)
        pdf.cell(42, 5, _t(rot))
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.set_text_color(*PRETO)
        pdf.multi_cell(w - 42, 5, _t(val or "-"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)


def pdf_nfse(n) -> bytes:
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    X, W = 14, 182
    pdf.set_fill_color(*ROXO_ESCURO)
    pdf.rect(X, 12, W, 24, "F")
    pdf.set_fill_color(*LARANJA)
    pdf.rect(X, 36, 50, 1.4, "F")
    pdf.set_fill_color(*ROXO)
    pdf.rect(X + 50, 36, W - 50, 1.4, "F")
    pdf.set_xy(X + 5, 15)
    pdf.set_font("Helvetica", "B", 7)
    pdf.set_text_color(253, 186, 116)
    pdf.cell(120, 4, _t("NOTA FISCAL DE SERVIÇO ELETRÔNICA (NFS-e)"))
    pdf.set_xy(X + 5, 20)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(255, 255, 255)
    pdf.cell(110, 9, _t(f"NFS-e nº {n.numero or '-'}"))
    pdf.set_xy(X + W - 70, 15)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(221, 214, 254)
    emissao = n.data_emissao
    if emissao is not None and emissao.tzinfo is not None:
        emissao = emissao.astimezone(BRASILIA)  # gravada sem fuso = horário do XML (Brasília)
    pdf.multi_cell(66, 4.2, _t(f"Emissão: {emissao:%d/%m/%Y %H:%M}" if emissao else "Emissão: -")
                   + "\n" + _t(f"Competência: {n.competencia:%m/%Y}" if n.competencia else "Competência: -")
                   + "\n" + _t("Situação: CANCELADA" if n.cancelada else "Situação: normal"), align="R")
    pdf.set_y(42)
    if n.cancelada:
        pdf.set_fill_color(255, 228, 230)
        pdf.set_text_color(190, 18, 60)
        pdf.set_font("Helvetica", "B", 9)
        pdf.set_x(X)
        pdf.cell(W, 8, _t("NOTA CANCELADA"), align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)
    pdf.set_x(X)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(*CINZA_TEXTO)
    pdf.cell(W, 4, _t(f"Chave de acesso: {n.chave_acesso}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)

    _bloco(pdf, "Prestador do serviço", [("Nome / razão social", n.prestador_nome or "-"), ("CPF / CNPJ", _doc(n.prestador_doc))])
    end = endereco_tomador(n.xml) if n.xml else {}
    local = ", ".join(x for x in [end.get("logradouro"), end.get("municipio"), end.get("uf")] if x)
    _bloco(pdf, "Tomador do serviço", [("Nome / razão social", n.tomador_nome or "-"), ("CPF / CNPJ", _doc(n.tomador_doc)),
                                       ("Endereço", local or "-")])
    mun = n.municipio_incidencia
    _bloco(pdf, "Serviço prestado", [
        ("Código do serviço", n.codigo_servico or "-"),
        ("Município de incidência", f"{nome_municipio(mun) or mun} / {uf_do_codigo(mun) or ''}".strip(" /") if mun else "-"),
        ("Descrição", n.descricao_servico or "-"),
    ])

    # valores
    pdf.set_x(X)
    pdf.set_font("Helvetica", "B", 7.5)
    pdf.set_text_color(*ROXO)
    pdf.cell(W, 6, _t("VALORES"), new_x="LMARGIN", new_y="NEXT")
    caixas = [("Valor do serviço", n.valor_servico), ("ISS", n.valor_iss),
              ("ISS retido pelo tomador", "Sim" if n.iss_retido else "Não"), ("Valor líquido", n.valor_liquido)]
    larg = W / len(caixas)
    y = pdf.get_y() + 1
    for i, (rot, val) in enumerate(caixas):
        x = X + i * larg
        ultimo = i == len(caixas) - 1
        pdf.set_fill_color(*(ROXO_ESCURO if ultimo else CINZA_CLARO))
        pdf.rect(x + (1 if i else 0), y, larg - 1, 17, "F")
        pdf.set_xy(x + 4, y + 2.5)
        pdf.set_font("Helvetica", "", 7)
        pdf.set_text_color(*((221, 214, 254) if ultimo else CINZA_TEXTO))
        pdf.cell(larg - 8, 4, _t(rot))
        pdf.set_xy(x + 4, y + 8)
        pdf.set_font("Helvetica", "B", 11)
        pdf.set_text_color(*((255, 255, 255) if ultimo else PRETO))
        pdf.cell(larg - 8, 6, _t(brl(Decimal(val)) if isinstance(val, (Decimal, int, float)) else val))
    pdf.set_y(y + 24)
    pdf.set_x(X)
    pdf.set_font("Helvetica", "I", 7)
    pdf.set_text_color(*CINZA_TEXTO)
    pdf.multi_cell(W, 3.8, _t("Documento auxiliar gerado pelo Contábil SN a partir do XML da NFS-e, para conferência. "
                              "O documento oficial é o XML; o DANFSe oficial é emitido no Portal Nacional da NFS-e."))
    return bytes(pdf.output())
