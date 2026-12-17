"""Declaração de faturamento dos últimos 12 meses (PDF)."""
from datetime import date
from decimal import Decimal

from fpdf import FPDF

MESES = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro",
         "Outubro", "Novembro", "Dezembro"]

ROXO = (96, 36, 182)
ROXO_ESCURO = (35, 11, 74)
LARANJA = (249, 115, 22)
CINZA_TEXTO = (71, 85, 105)
CINZA_CLARO = (241, 245, 249)
LINHA = (226, 232, 240)
PRETO = (15, 23, 42)


def _t(v) -> str:
    """As fontes padrão do PDF usam Latin-1: troca o que não cabe."""
    s = str(v if v is not None else "")
    for a, b in {"—": "-", "–": "-", "“": '"', "”": '"', "’": "'", "•": "-"}.items():
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def brl(v: Decimal) -> str:
    s = f"{Decimal(v):,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_cnpj(c: str) -> str:
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if c and len(c) == 14 else c or ""


def fmt_cpf(c: str | None) -> str:
    return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}" if c and len(c) == 11 else c or ""


def data_extenso(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1].lower()} de {d.year}"


class _Pdf(FPDF):
    rodape = ""

    def footer(self):
        self.set_y(-14)
        self.set_draw_color(*LINHA)
        self.line(18, self.get_y() - 2, 192, self.get_y() - 2)
        self.set_font("Helvetica", "", 7.5)
        self.set_text_color(148, 163, 184)
        self.cell(0, 5, _t(self.rodape), align="L")
        self.cell(0, 5, _t(f"Página {self.page_no()}"), align="R")


def declaracao_faturamento(empresa: dict, meses: list[tuple[date, Decimal]], local: str, hoje: date,
                           contador: dict | None) -> bytes:
    """empresa: razao_social, cnpj, endereco, responsavel_legal, responsavel_cpf.
    meses: [(primeiro dia do mês, receita bruta)] do mais antigo ao mais recente.
    contador: nome, crc, cpf (ou None)."""
    pdf = _Pdf(format="A4")
    pdf.rodape = f"Declaração de faturamento - {empresa['razao_social']} - emitida em {hoje:%d/%m/%Y}"
    pdf.set_auto_page_break(True, 18)
    pdf.set_margins(18, 18, 18)
    pdf.add_page()
    W = 174  # largura útil

    # Faixa do título
    pdf.set_fill_color(*ROXO_ESCURO)
    pdf.rect(0, 0, 210, 44, "F")
    pdf.set_fill_color(*ROXO)
    pdf.rect(0, 40, 210, 4, "F")
    pdf.set_fill_color(*LARANJA)
    pdf.rect(0, 40, 62, 4, "F")
    pdf.set_xy(18, 13)
    pdf.set_text_color(253, 186, 116)
    pdf.set_font("Helvetica", "B", 8)
    pdf.cell(0, 4, _t("SIMPLES NACIONAL  ·  RECEITA BRUTA").replace("·", "-"), new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 21)
    pdf.cell(0, 11, _t("Declaração de Faturamento"), new_x="LMARGIN", new_y="NEXT")
    ini, fim = meses[0][0], meses[-1][0]
    pdf.set_font("Helvetica", "", 10)
    pdf.set_text_color(221, 214, 254)
    pdf.cell(0, 5, _t(f"Últimos 12 meses: {MESES[ini.month - 1].lower()}/{ini.year} a {MESES[fim.month - 1].lower()}/{fim.year}"))

    # Dados da empresa
    pdf.set_xy(18, 54)
    pdf.set_fill_color(*CINZA_CLARO)
    y0 = pdf.get_y()
    pdf.rect(18, y0, W, 34, "F")
    pdf.set_fill_color(*ROXO)
    pdf.rect(18, y0, 1.6, 34, "F")

    def campo(rotulo, valor, x, y, largura):
        pdf.set_xy(x, y)
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_text_color(*CINZA_TEXTO)
        pdf.cell(largura, 4, _t(rotulo.upper()))
        pdf.set_xy(x, y + 4)
        pdf.set_font("Helvetica", "", 10)
        pdf.set_text_color(*PRETO)
        pdf.multi_cell(largura, 5, _t(valor or "-"))

    campo("Razão social", empresa["razao_social"], 24, y0 + 4, 112)
    campo("CNPJ", fmt_cnpj(empresa["cnpj"]), 140, y0 + 4, 48)
    campo("Endereço", empresa.get("endereco"), 24, y0 + 17, 164)

    # Texto da declaração
    pdf.set_xy(18, y0 + 42)
    pdf.set_font("Helvetica", "", 10.5)
    pdf.set_text_color(*PRETO)
    pdf.multi_cell(W, 6, _t(
        f"A empresa acima identificada, inscrita no CNPJ sob o nº {fmt_cnpj(empresa['cnpj'])}, declara, para os devidos "
        "fins, como verídica a seguinte relação de faturamento (receita bruta) dos seus últimos 12 (doze) meses:"))
    pdf.ln(4)

    # Tabela
    col = [70, 34, 70]
    pdf.set_fill_color(*ROXO)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 9)
    pdf.cell(col[0], 9, _t("  Mês"), fill=True)
    pdf.cell(col[1], 9, _t("Ano"), fill=True, align="C")
    pdf.cell(col[2], 9, _t("Faturamento (R$)  "), fill=True, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 10)
    total = Decimal(0)
    for i, (m, v) in enumerate(meses):
        total += v
        pdf.set_fill_color(*(CINZA_CLARO if i % 2 else (255, 255, 255)))
        pdf.set_text_color(*PRETO)
        pdf.cell(col[0], 7.5, _t(f"  {MESES[m.month - 1]}"), fill=True)
        pdf.set_text_color(*CINZA_TEXTO)
        pdf.cell(col[1], 7.5, str(m.year), fill=True, align="C")
        pdf.set_text_color(*PRETO)
        pdf.cell(col[2], 7.5, _t(brl(v) + "  "), fill=True, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_draw_color(*ROXO)
    pdf.set_line_width(0.5)
    pdf.line(18, pdf.get_y(), 18 + W, pdf.get_y())
    pdf.set_font("Helvetica", "B", 10.5)
    pdf.set_fill_color(237, 227, 255)
    pdf.set_text_color(*ROXO_ESCURO)
    pdf.cell(col[0] + col[1], 9, _t("  Total dos 12 meses"), fill=True)
    pdf.cell(col[2], 9, _t(brl(total) + "  "), fill=True, align="R", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.set_text_color(*CINZA_TEXTO)
    pdf.cell(0, 6, _t(f"Média mensal: {brl((total / 12).quantize(Decimal('0.01')))}"), new_x="LMARGIN", new_y="NEXT")

    # Local e data
    pdf.ln(5)
    pdf.set_font("Helvetica", "", 10.5)
    pdf.set_text_color(*PRETO)
    pdf.cell(0, 6, _t(f"{local}, {data_extenso(hoje)}." if local else f"{data_extenso(hoje)}."), new_x="LMARGIN", new_y="NEXT")

    # Assinaturas
    if pdf.get_y() > 240:
        pdf.add_page()
    y = max(pdf.get_y() + 22, 232)
    larg = 80

    def assinatura(x, nome, papel, extra):
        pdf.set_draw_color(*PRETO)
        pdf.set_line_width(0.3)
        pdf.line(x, y, x + larg, y)
        pdf.set_xy(x, y + 1.5)
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_text_color(*PRETO)
        pdf.multi_cell(larg, 5, _t(nome or " "), align="C")
        pdf.set_x(x)
        pdf.set_font("Helvetica", "", 8.5)
        pdf.set_text_color(*CINZA_TEXTO)
        pdf.multi_cell(larg, 4.5, _t(papel + (f"\n{extra}" if extra else "")), align="C")

    cpf_resp = empresa.get("responsavel_cpf")
    assinatura(18, empresa.get("responsavel_legal"), "Representante legal",
               f"CPF {fmt_cpf(cpf_resp)}" if cpf_resp else "CPF ___.___.___-__")
    c = contador or {}
    extra = " · ".join(x for x in [f"CRC nº {c['crc']}" if c.get("crc") else "",
                                   f"CPF {fmt_cpf(c['cpf'])}" if c.get("cpf") else ""] if x).replace("·", "-")
    assinatura(18 + W - larg, c.get("nome"), "Contador", extra or "CRC nº ________")
    return bytes(pdf.output())
