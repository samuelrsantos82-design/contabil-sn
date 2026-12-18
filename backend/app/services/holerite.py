"""v0.17.0: holerite (recibo de pagamento) do pró-labore em PDF: A4 com duas vias iguais
(empresa e contribuinte), separadas por uma linha de corte."""
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fpdf import FPDF

from .declaracao import MESES, _t, brl, fmt_cnpj, fmt_cpf


@dataclass
class DadosHolerite:
    empresa: str
    cnpj: str
    endereco: str
    socio: str
    cpf: str
    cargo: str | None
    cbo: str | None
    categoria: str
    competencia: date
    pagamento: date | None
    valor: Decimal
    inss: Decimal
    irrf: Decimal
    liquido: Decimal
    aliquota_inss: Decimal  # %
    base_inss: Decimal
    base_irrf: Decimal
    deducao: str  # legal | simplificado
    reducao: Decimal
    dependentes: int
    rubricas: dict  # papel -> código
    admissao: date | None = None  # v0.20.1: início do pró-labore (data de admissão)


def _v(x: Decimal) -> str:
    return brl(x).replace("R$ ", "")


# v0.20.1: modelo clean, só em tons de cinza
G_ESCURO = (38, 38, 38)
G_TEXTO = (64, 64, 64)
G_ROTULO = (115, 115, 115)
G_LINHA = (214, 214, 214)
G_FUNDO = (245, 245, 245)


def _via(pdf: FPDF, d: DadosHolerite, y0: float, rotulo: str):
    X, W = 14, 182
    # título
    pdf.set_xy(X, y0 + 1)
    pdf.set_font("Helvetica", "B", 16)
    pdf.set_text_color(*G_ESCURO)
    pdf.cell(120, 8, _t("RECIBO DE PAGAMENTO"))
    pdf.set_xy(X + W - 75, y0 + 1)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(*G_ROTULO)
    pdf.cell(75, 3.5, _t(rotulo.upper()), align="R")
    pdf.set_xy(X + W - 75, y0 + 4.5)
    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(*G_ESCURO)
    pdf.cell(75, 6, _t(f"{MESES[d.competencia.month - 1]}/{d.competencia.year}"), align="R")
    pdf.set_xy(X, y0 + 9.5)
    pdf.set_font("Helvetica", "", 7.5)
    pdf.set_text_color(*G_ROTULO)
    pdf.cell(120, 4, _t("Pró-labore"))
    pdf.set_draw_color(*G_ESCURO)
    pdf.set_line_width(0.5)
    pdf.line(X, y0 + 15, X + W, y0 + 15)
    pdf.set_line_width(0.2)

    # empresa e contribuinte
    y = y0 + 18

    def campo(rot, val, x, yy, larg):
        pdf.set_xy(x, yy)
        pdf.set_font("Helvetica", "B", 6.3)
        pdf.set_text_color(*G_ROTULO)
        pdf.cell(larg, 3.5, _t(rot.upper()))
        pdf.set_xy(x, yy + 3.5)
        pdf.set_font("Helvetica", "", 8.6)
        pdf.set_text_color(*G_ESCURO)
        pdf.cell(larg, 4.5, _t(val or "-"))

    campo("Empresa", d.empresa[:62], X, y, 120)
    campo("CNPJ", fmt_cnpj(d.cnpj), X + 132, y, 50)
    campo("Contribuinte", d.socio[:46], X, y + 10, 82)
    campo("CPF", fmt_cpf(d.cpf), X + 84, y + 10, 34)
    campo("Data de admissão", f"{d.admissao:%d/%m/%Y}" if d.admissao else "-", X + 132, y + 10, 50)
    cbo = f"CBO {d.cbo}" if d.cbo else ""
    cargo = " - ".join(filter(None, [(d.cargo or "")[:60], cbo]))
    campo("Cargo", cargo or f"Categoria {d.categoria}", X, y + 20, 120)
    campo("Pagamento", f"{d.pagamento:%d/%m/%Y}" if d.pagamento else "-", X + 132, y + 20, 50)

    # tabela de verbas: linhas suaves e fundo alternado
    y += 31
    cols = [(18, "Código", "L"), (84, "Descrição", "L"), (24, "Referência", "R"), (28, "Proventos", "R"), (28, "Descontos", "R")]
    pdf.set_fill_color(*G_FUNDO)
    pdf.rect(X, y, W, 6, "F")
    pdf.set_xy(X, y)
    pdf.set_font("Helvetica", "B", 6.8)
    pdf.set_text_color(*G_ROTULO)
    for larg, nome, al in cols:
        pdf.cell(larg, 6, _t(" " + nome.upper() + " ") if al == "L" else _t(nome.upper() + " "), align=al)
    pdf.set_draw_color(*G_LINHA)
    pdf.line(X, y + 6, X + W, y + 6)
    linhas = [
        (d.rubricas.get("pro_labore", "100"), "Pró-labore", "", d.valor, None),
        (d.rubricas.get("inss", "900"), "INSS contribuinte individual", f"{d.aliquota_inss:.2f}%".replace(".", ","), None, d.inss),
    ]
    if d.irrf:
        linhas.append((d.rubricas.get("irrf", "901"), "IRRF sobre pró-labore", "tabela", None, d.irrf))
    while len(linhas) < 4:
        linhas.append(("", "", "", None, None))
    y += 6
    pdf.set_font("Helvetica", "", 8.6)
    pdf.set_text_color(*G_TEXTO)
    for k, (cod, desc, ref, prov, desc_v) in enumerate(linhas):
        if k % 2 == 1:
            pdf.set_fill_color(*G_FUNDO)
            pdf.rect(X, y, W, 6, "F")
        pdf.set_xy(X, y)
        pdf.cell(18, 6, _t(" " + cod))
        pdf.cell(84, 6, _t(" " + desc))
        pdf.cell(24, 6, _t(ref + " "), align="R")
        pdf.cell(28, 6, (_v(prov) + " ") if prov is not None else "", align="R")
        pdf.cell(28, 6, (_v(desc_v) + " ") if desc_v is not None else "", align="R")
        y += 6
        pdf.line(X, y, X + W, y)

    # totais
    tot_desc = d.inss + d.irrf
    pdf.set_xy(X, y + 1)
    pdf.set_font("Helvetica", "B", 7)
    pdf.set_text_color(*G_ROTULO)
    pdf.cell(126, 5, _t("TOTAIS "), align="R")
    pdf.set_text_color(*G_ESCURO)
    pdf.set_font("Helvetica", "B", 8.6)
    pdf.cell(28, 5, _v(d.valor) + " ", align="R")
    pdf.cell(28, 5, _v(tot_desc) + " ", align="R")
    # líquido
    y += 8
    pdf.set_draw_color(*G_ESCURO)
    pdf.set_line_width(0.35)
    pdf.rect(X + W - 64, y, 64, 11)
    pdf.set_line_width(0.2)
    pdf.set_xy(X + W - 62, y + 1)
    pdf.set_font("Helvetica", "B", 6.5)
    pdf.set_text_color(*G_ROTULO)
    pdf.cell(60, 3.5, _t("VALOR LÍQUIDO A RECEBER"))
    pdf.set_xy(X + W - 62, y + 4.5)
    pdf.set_font("Helvetica", "B", 12)
    pdf.set_text_color(*G_ESCURO)
    pdf.cell(60, 6, _t(brl(d.liquido)), align="R")
    # bases
    pdf.set_xy(X, y + 1)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(*G_ROTULO)
    ir = "desconto simplificado" if d.deducao == "simplificado" else f"deduções legais, {d.dependentes} dependente{'' if d.dependentes == 1 else 's'}"
    pdf.multi_cell(W - 70, 3.6, _t(
        f"Base INSS: {brl(d.base_inss)}   Base IRRF: {brl(d.base_irrf)} ({ir})"
        + (f"\nRedução Lei 15.270/2025: {brl(d.reducao)}" if d.reducao else "")))

    # assinatura
    y += 16
    pdf.set_xy(X, y)
    pdf.set_font("Helvetica", "", 7.4)
    pdf.set_text_color(*G_TEXTO)
    pdf.multi_cell(104, 3.6, _t(f"Declaro ter recebido de {d.empresa} a importância líquida de {brl(d.liquido)}, "
                                 f"referente ao pró-labore de {MESES[d.competencia.month - 1].lower()}/{d.competencia.year}, "
                                 "com os descontos acima."))
    pdf.set_draw_color(*G_ROTULO)
    pdf.line(X + 116, y + 9, X + W, y + 9)
    pdf.set_xy(X + 116, y + 9.5)
    pdf.set_font("Helvetica", "", 7)
    pdf.set_text_color(*G_ROTULO)
    pdf.cell(W - 116, 3.5, _t(f"Data ____/____/______     {d.socio[:34]}"), align="C")


def holerite(d: DadosHolerite) -> bytes:
    """Uma página A4 com duas vias do holerite (1ª via empresa, 2ª via contribuinte)."""
    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(False)
    pdf.add_page()
    _via(pdf, d, 10, "1ª via · empresa".replace("·", "-"))
    # linha de corte
    pdf.set_draw_color(*G_LINHA)
    pdf.set_dash_pattern(dash=1.5, gap=1.5)
    pdf.line(8, 148.5, 202, 148.5)
    pdf.set_dash_pattern()
    pdf.set_xy(8, 146)
    pdf.set_font("Helvetica", "", 6)
    pdf.set_text_color(*G_ROTULO)
    pdf.cell(194, 3, _t("recorte aqui"), align="C")
    _via(pdf, d, 154, "2ª via · contribuinte".replace("·", "-"))
    pdf.set_title(_t(f"Recibo de pagamento {d.socio} {d.competencia:%m-%Y}"))
    return bytes(pdf.output())
