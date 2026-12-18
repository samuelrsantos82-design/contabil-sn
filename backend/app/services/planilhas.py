"""Modelo, importação e exportação de empresas em Excel (.xlsx)."""
import io
import re
import unicodedata
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .ibge_cnae import formatar

VERDE = PatternFill("solid", fgColor="059669")
CINZA = PatternFill("solid", fgColor="F1F5F9")
BRANCO = Font(bold=True, color="FFFFFF")


def _norm(v) -> str:
    v = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", v.lower())


def _cabecalho(ws, colunas, larguras=None):
    ws.append(colunas)
    for i, _ in enumerate(colunas, 1):
        cel = ws.cell(row=1, column=i)
        cel.fill, cel.font = VERDE, BRANCO
        cel.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = (larguras or {}).get(i, 18)
    ws.freeze_panes = "A2"


def modelo() -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Empresas"
    _cabecalho(ws, ["Código", "CNPJ", "Competência início"], {1: 12, 2: 22, 3: 20})
    ws.append(["001", "00.000.000/0001-91", "01/2024"])
    for c in ws[2]:
        c.font = Font(italic=True, color="94A3B8")
    ws2 = wb.create_sheet("Instruções")
    for linha in [
        "Preencha uma empresa por linha com Código, CNPJ e Competência início (mês/ano, ex. 01/2024).",
        "A Competência início é obrigatória para empresas novas: a empresa só aparece nas telas a partir dela.",
        "O sistema consulta o CNPJ na base pública da Receita (OpenCNPJ) e preenche razão social,",
        "data de início, endereço e os CNAEs. O anexo e o Fator R vêm da classificação do menu CNAE.",
        "Apague a linha de exemplo antes de importar.",
    ]:
        ws2.append([linha])
    ws2.column_dimensions["A"].width = 100
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def competencia_celula(v) -> date | None:
    """Lê a Competência início de uma célula: data do Excel, "MM/AAAA", "AAAA-MM" ou "DD/MM/AAAA".
    Devolve o dia 1º do mês; None se vazia. ValueError se não der para ler."""
    if v in (None, ""):
        return None
    if isinstance(v, (datetime, date)):
        return date(v.year, v.month, 1)
    t = str(v).strip()
    for padrao, ordem in ((r"(\d{1,2})/(\d{4})", "ma"), (r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", "am"),
                          (r"\d{1,2}/(\d{1,2})/(\d{4})", "ma")):
        m = re.fullmatch(padrao, t)
        if m:
            mes, ano = (m.group(1), m.group(2)) if ordem == "ma" else (m.group(2), m.group(1))
            if 1 <= int(mes) <= 12:
                return date(int(ano), int(mes), 1)
    raise ValueError(f"Competência início inválida ({t}): use mês/ano, ex. 01/2024")


def ler_importacao(conteudo: bytes) -> list[dict]:
    """Devolve [{linha, codigo, cnpj, competencia_inicio}] a partir da primeira aba com a coluna CNPJ.
    competencia_inicio é date, None (coluna vazia) ou a mensagem de erro (str)."""
    wb = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    for ws in wb.worksheets:
        linhas = list(ws.iter_rows(values_only=True))
        for i, cab in enumerate(linhas[:10]):
            nomes = [_norm(c) for c in cab]
            if "cnpj" in nomes:
                ic = nomes.index("cnpj")
                icod = next((j for j, n in enumerate(nomes) if n in ("codigo", "cod", "codigoempresa")), None)
                icomp = next((j for j, n in enumerate(nomes) if n in ("competenciainicio", "competenciainicial",
                                                                      "clientedesde")), None)
                saida = []
                for n, lin in enumerate(linhas[i + 1:], start=i + 2):
                    if not lin or ic >= len(lin) or lin[ic] in (None, ""):
                        continue
                    cnpj = re.sub(r"\D", "", str(lin[ic]))
                    if isinstance(lin[ic], (int, float)):
                        cnpj = str(int(lin[ic])).zfill(14)  # Excel tira os zeros à esquerda
                    cod = lin[icod] if icod is not None and icod < len(lin) else None
                    if isinstance(cod, float) and cod.is_integer():
                        cod = int(cod)
                    try:
                        comp = competencia_celula(lin[icomp]) if icomp is not None and icomp < len(lin) else None
                    except ValueError as ex:
                        comp = str(ex)
                    saida.append({"linha": n, "codigo": str(cod).strip() if cod not in (None, "") else None,
                                  "cnpj": cnpj, "competencia_inicio": comp})
                return saida
    raise ValueError("Não encontrei a coluna CNPJ na planilha. Use o modelo disponível no sistema.")


def _sim_nao(v: bool) -> str:
    return "Sim" if v else "Não"


def _anexo(cl) -> str:
    if cl is None or cl.situacao is None:
        return "Não classificado"
    if cl.situacao == "vedado":
        return "Vedado ao Simples"
    base = f"Anexo {cl.anexo}" if cl.anexo else "Sem anexo"
    if cl.fator_r:
        base = "Anexo III ou V (Fator R)"
    return base + (" (ambíguo)" if cl.situacao == "ambiguo" else "")


def exportar(empresas, cnaes_por_codigo: dict) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Empresas"
    max_sec = max((sum(1 for c in e.cnaes if not c.principal) for e in empresas), default=0)
    colunas = ["Código", "CNPJ", "Razão Social", "Nome Fantasia", "Data Início Atividades", "Competência início",
               "Município", "UF", "Anexo Padrão", "CNAE Principal", "Fator R", "Anexo"]
    for i in range(1, max_sec + 1):
        colunas += [f"CNAE Secundário {i}", "Fator R", "Anexo"]
    larg = {1: 10, 2: 20, 3: 40, 4: 28, 5: 14, 6: 12, 7: 22, 8: 5, 9: 18}
    for i in range(10, len(colunas) + 1, 3):
        larg[i], larg[i + 1], larg[i + 2] = 55, 9, 22
    _cabecalho(ws, colunas, larg)
    for e in empresas:
        cnpj = e.cnpj
        anexo_padrao = "III ou V (Fator R)" if e.fator_r else f"Anexo {e.anexo_padrao}"
        linha = [e.codigo, f"{cnpj[:2]}.{cnpj[2:5]}.{cnpj[5:8]}/{cnpj[8:12]}-{cnpj[12:]}", e.razao_social,
                 e.nome_fantasia, e.data_abertura,
                 e.competencia_inicio.strftime("%m/%Y") if e.competencia_inicio else None,
                 e.municipio, e.uf, anexo_padrao]
        ordenados = sorted(e.cnaes, key=lambda c: (not c.principal, c.codigo))
        if not ordenados or not ordenados[0].principal:
            linha += ["", "", ""]
        for c in ordenados:
            cl = cnaes_por_codigo.get(c.codigo)
            desc = c.descricao or (cl.descricao if cl else "")
            linha += [f"{formatar(c.codigo)} - {desc}", _sim_nao(bool(cl and cl.fator_r)), _anexo(cl)]
        ws.append(linha)
    for cel in ws["E"][1:]:
        cel.number_format = "DD/MM/YYYY"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def exportar_cnaes(cnaes) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "CNAE"
    _cabecalho(ws, ["CNAE", "Descrição", "Situação no Simples", "Anexo", "Fator R", "Origem", "Observação"],
               {1: 12, 2: 70, 3: 18, 4: 8, 5: 9, 6: 10, 7: 70})
    rot = {"permitido": "Permitido", "vedado": "Vedado", "ambiguo": "Ambíguo", None: "Não classificado"}
    for c in cnaes:
        ws.append([formatar(c.codigo), c.descricao, rot.get(c.situacao, c.situacao), c.anexo,
                   _sim_nao(c.fator_r), {"analista": "Analista (IA)", "manual": "Manual"}.get(c.origem, ""),
                   c.observacao])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------- Folha de salários (menu eSocial) ----------
def modelo_folha(empresas, competencia: str) -> bytes:
    """Planilha com Código e Valor da folha já listando as empresas (razão social só de referência)."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Folha"
    _cabecalho(ws, ["Código", "Valor da folha", "Razão social (não precisa)"], {1: 12, 2: 18, 3: 50})
    for e in empresas:
        ws.append([e.codigo or "", None, e.razao_social])
        ws.cell(row=ws.max_row, column=3).font = Font(color="94A3B8")
    ws2 = wb.create_sheet("Instruções")
    for linha in [
        f"Folha de salários da competência {competencia[5:]}/{competencia[:4]} (a competência é escolhida na tela).",
        "Só as colunas Código e Valor da folha são lidas. Use 0 quando não houve folha.",
        "Valor da folha = salários + pró-labore + 13º + FGTS do mês (o que entra no Fator R).",
        "Linhas com valor em branco são ignoradas.",
    ]:
        ws2.append([linha])
    ws2.column_dimensions["A"].width = 100
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _valor_br(v):
    from decimal import Decimal, InvalidOperation
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return Decimal(str(round(float(v), 2)))
    s = re.sub(r"[^\d,.\-]", "", str(v))
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    try:
        return Decimal(s).quantize(Decimal("0.01"))
    except InvalidOperation:
        raise ValueError(f"valor inválido: {v}")


def ler_folha(conteudo: bytes) -> list[dict]:
    """Devolve [{linha, codigo, valor}] da primeira aba com as colunas Código e Valor da folha."""
    wb = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    for ws in wb.worksheets:
        linhas = list(ws.iter_rows(values_only=True))
        for i, cab in enumerate(linhas[:10]):
            nomes = [_norm(c) for c in cab]
            icod = next((j for j, n in enumerate(nomes) if n in ("codigo", "cod", "codigoempresa")), None)
            ival = next((j for j, n in enumerate(nomes) if n.startswith("valordafolha") or n in ("folha", "valorfolha", "valor")), None)
            if icod is None or ival is None:
                continue
            saida = []
            for n, lin in enumerate(linhas[i + 1:], start=i + 2):
                if not lin or max(icod, ival) >= len(lin):
                    continue
                cod, val = lin[icod], lin[ival]
                if cod in (None, "") or val in (None, ""):
                    continue
                if isinstance(cod, float) and cod.is_integer():
                    cod = int(cod)
                try:
                    valor = _valor_br(val)
                except ValueError as ex:
                    saida.append({"linha": n, "codigo": str(cod).strip(), "valor": None, "erro": str(ex)})
                    continue
                saida.append({"linha": n, "codigo": str(cod).strip(), "valor": valor, "erro": None})
            return saida
    raise ValueError("Não encontrei as colunas Código e Valor da folha. Use o modelo disponível no sistema.")


# ---- Relatório de conferência da apuração ----
ROXO = PatternFill("solid", fgColor="6024B6")
NEGRITO = Font(bold=True)
MOEDA = '#,##0.00'
TRIBUTOS = ["IRPJ", "CSLL", "COFINS", "PIS", "CPP", "ICMS", "IPI", "ISS"]
STATUS = {"ok": "OK", "atencao": "Atenção", "erro": "Erro"}


def _titulo(ws, colunas, larguras):
    ws.append(colunas)
    for i, _ in enumerate(colunas, 1):
        cel = ws.cell(row=ws.max_row, column=i)
        cel.fill, cel.font = ROXO, BRANCO
        ws.column_dimensions[get_column_letter(i)].width = larguras.get(i, 16)


def conferencia_apuracao(empresa, comp, calculo: dict, notas: list, auditoria: list, rba: str, anexo_base) -> bytes:
    """Planilha com o resumo da apuração, a tributação nota a nota, as notas fora do
    cálculo e o painel de auditoria."""
    from decimal import Decimal as D
    wb = Workbook()

    # Resumo
    ws = wb.active
    ws.title = "Resumo"
    ws.append(["Relatório de conferência da apuração do Simples Nacional"])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append([f"{empresa.razao_social} · CNPJ {empresa.cnpj} · competência {comp:%m/%Y}"])
    ws.append([])
    for rot, v in [("Receita bruta do mês", calculo["receita_mes"]), ("RBT12", calculo["rbt12"]), ("RBA (ano)", rba),
                   ("Valor do DAS", calculo["valor_das"])]:
        ws.append([rot, float(v)])
        ws.cell(row=ws.max_row, column=2).number_format = MOEDA
    rec = D(calculo["receita_mes"])
    ws.append(["% do DAS sobre a receita", float(D(calculo["valor_das"]) / rec * 100) if rec else 0])
    ws.cell(row=ws.max_row, column=2).number_format = '0.00"%"'
    ws.append([])
    _titulo(ws, ["Anexo", "ISS retido", "Faixa", "Receita", "Alíquota efetiva (%)", *TRIBUTOS, "DAS"],
            {1: 10, 2: 11, 3: 8, 4: 16, 5: 18})
    for p in calculo.get("parcelas", []):
        trib = p.get("tributos", {})
        ws.append([p["anexo"], "Sim" if p["iss_retido"] else "Não", p["faixa"], float(p["receita"]),
                   float(p["aliquota_efetiva"]), *[float(trib.get(t, 0)) for t in TRIBUTOS], float(p["valor"])])
        for c in range(4, 15):
            if c != 5:
                ws.cell(row=ws.max_row, column=c).number_format = MOEDA
    for i in range(6, 15):
        ws.column_dimensions[get_column_letter(i)].width = 12
    ws.column_dimensions["A"].width = 28

    # Notas apuradas, com o rateio dos tributos de cada parcela
    wn = wb.create_sheet("Notas apuradas")
    _titulo(wn, ["Número", "Emissão", "Competência", "Tomador", "CPF/CNPJ tomador", "Cód. serviço", "Anexo",
                 "ISS retido", "Valor do serviço", "Alíquota efetiva (%)", *TRIBUTOS, "DAS da nota"],
            {1: 10, 2: 12, 3: 12, 4: 36, 5: 18, 6: 12, 7: 8, 8: 10, 9: 16, 10: 16})
    parcelas = {(p["anexo"], bool(p["iss_retido"])): p for p in calculo.get("parcelas", [])}
    totais = [D(0)] * (len(TRIBUTOS) + 2)
    for n in notas:
        if n.cancelada:
            continue
        anexo = anexo_base(n) if callable(anexo_base) else (n.anexo or anexo_base)
        p = parcelas.get((anexo, bool(n.iss_retido)))
        prop = (n.valor_servico / D(p["receita"])) if p and D(p["receita"]) else D(0)
        trib = [(D(str(p["tributos"].get(t, 0))) * prop).quantize(D("0.01")) if p else D(0) for t in TRIBUTOS]
        das = sum(trib, D(0))
        wn.append([n.numero, n.data_emissao.strftime("%d/%m/%Y") if n.data_emissao else "",
                   n.competencia.strftime("%m/%Y") if n.competencia else "", n.tomador_nome, n.tomador_doc,
                   n.codigo_servico, anexo, "Sim" if n.iss_retido else "Não", float(n.valor_servico),
                   float(p["aliquota_efetiva"]) if p else 0, *[float(t) for t in trib], float(das)])
        for c in [9, *range(11, 20)]:
            wn.cell(row=wn.max_row, column=c).number_format = MOEDA
        totais[0] += n.valor_servico
        for i, t in enumerate(trib):
            totais[i + 1] += t
        totais[-1] += das
    wn.append(["Total", "", "", "", "", "", "", "", float(totais[0]), "", *[float(t) for t in totais[1:-1]], float(totais[-1])])
    for c in range(1, 20):
        wn.cell(row=wn.max_row, column=c).font = NEGRITO
        if c in [9, *range(11, 20)]:
            wn.cell(row=wn.max_row, column=c).number_format = MOEDA
    wn.freeze_panes = "A2"

    # Notas fora do cálculo
    wc = wb.create_sheet("Notas não apuradas")
    _titulo(wc, ["Número", "Emissão", "Tomador", "Valor", "Motivo"], {1: 10, 2: 12, 3: 36, 4: 16, 5: 30})
    for n in notas:
        if n.cancelada:
            wc.append([n.numero, n.data_emissao.strftime("%d/%m/%Y") if n.data_emissao else "", n.tomador_nome,
                       float(n.valor_servico), "Nota cancelada"])
            wc.cell(row=wc.max_row, column=4).number_format = MOEDA

    # Auditoria
    wa = wb.create_sheet("Auditoria")
    _titulo(wa, ["Verificação", "Situação", "Detalhe"], {1: 26, 2: 12, 3: 90})
    for a in auditoria:
        wa.append([a["titulo"], STATUS.get(a["status"], a["status"]), a["detalhe"]])

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
