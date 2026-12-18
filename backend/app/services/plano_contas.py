"""v0.21.0: Plano de Contas (Contábil): validação da hierarquia, plano padrão e Excel."""
import io
import re
import unicodedata
from datetime import date, datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import ContaContabil, LancamentoContabil, PlanoContas

VERDE = PatternFill("solid", fgColor="059669")
BRANCO = Font(bold=True, color="FFFFFF")
COLUNAS = ["Classificação", "Código reduzido", "Descrição", "Tipo", "Natureza"]

# Plano padrão criado na primeira vez (lista enviada pelo Samuel):
# (classificação, código reduzido, descrição, tipo S/A, natureza D/C).
PADRAO_CODIGO = "1"
PADRAO_NOME = "Plano de Contas Padrão"
PADRAO: list[tuple[str, int | None, str, str, str]] = [
    ('1', None, 'ATIVO', 'S', 'D'),
    ('1.1', None, 'ATIVO CIRCULANTE', 'S', 'D'),
    ('1.1.1', None, 'Caixa e Equivalentes de Caixa', 'S', 'D'),
    ('1.1.1.01', 1, 'Caixa', 'A', 'D'),
    ('1.1.1.02', 2, 'Bancos Conta Movimento', 'A', 'D'),
    ('1.1.1.03', 3, 'Aplicações Financeiras de Liquidez Imediata', 'A', 'D'),
    ('1.1.2', None, 'Contas a Receber', 'S', 'D'),
    ('1.1.2.01', 4, 'Clientes', 'A', 'D'),
    ('1.1.2.02', 5, '(-) Perdas Estimadas com Créditos de Liquidação Duvidosa', 'A', 'C'),
    ('1.1.3', None, 'Estoques', 'S', 'D'),
    ('1.1.3.01', 6, 'Mercadorias para Revenda', 'A', 'D'),
    ('1.1.3.02', 7, 'Produtos Acabados', 'A', 'D'),
    ('1.1.3.03', 8, 'Insumos / Matéria-Prima', 'A', 'D'),
    ('1.1.4', None, 'Outros Créditos', 'S', 'D'),
    ('1.1.4.01', 9, 'Tributos a Recuperar', 'A', 'D'),
    ('1.1.4.02', 10, 'Adiantamentos a Empregados / Fornecedores', 'A', 'D'),
    ('1.1.4.03', 11, 'Despesas Antecipadas', 'A', 'D'),
    ('1.2', None, 'ATIVO NÃO CIRCULANTE', 'S', 'D'),
    ('1.2.1', None, 'Realizável a Longo Prazo', 'S', 'D'),
    ('1.2.1.01', 12, 'Créditos e Depósitos Judiciais', 'A', 'D'),
    ('1.2.2', None, 'Investimentos', 'S', 'D'),
    ('1.2.2.01', 13, 'Participações Societárias', 'A', 'D'),
    ('1.2.3', None, 'Imobilizado', 'S', 'D'),
    ('1.2.3.01', 14, 'Terrenos', 'A', 'D'),
    ('1.2.3.02', 15, 'Edificações', 'A', 'D'),
    ('1.2.3.03', 16, 'Máquinas, Equipamentos e Móveis', 'A', 'D'),
    ('1.2.3.04', 17, 'Veículos', 'A', 'D'),
    ('1.2.3.05', 18, '(-) Depreciação Acumulada', 'A', 'C'),
    ('1.2.4', None, 'Intangível', 'S', 'D'),
    ('1.2.4.01', 19, 'Softwares e Marcas', 'A', 'D'),
    ('1.2.4.02', 20, '(-) Amortização Acumulada', 'A', 'C'),
    ('2', None, 'PASSIVO E PATRIMÔNIO LÍQUIDO', 'S', 'C'),
    ('2.1', None, 'PASSIVO CIRCULANTE', 'S', 'C'),
    ('2.1.1', None, 'Obrigações Trabalhistas e Previdenciárias', 'S', 'C'),
    ('2.1.1.01', 21, 'Salários a Pagar', 'A', 'C'),
    ('2.1.1.02', 22, 'INSS / FGTS a Recolher', 'A', 'C'),
    ('2.1.1.03', 23, 'Provisão de Férias e 13º Salário', 'A', 'C'),
    ('2.1.2', None, 'Fornecedores e Contas a Pagar', 'S', 'C'),
    ('2.1.2.01', 24, 'Fornecedores Nacionais', 'A', 'C'),
    ('2.1.2.02', 25, 'Contas e Serviços a Pagar', 'A', 'C'),
    ('2.1.3', None, 'Obrigações Fiscais', 'S', 'C'),
    ('2.1.3.01', 26, 'Simples Nacional (DAS) a Recolher', 'A', 'C'),
    ('2.1.3.02', 27, 'Outros Tributos a Recolher', 'A', 'C'),
    ('2.1.4', None, 'Empréstimos e Financiamentos', 'S', 'C'),
    ('2.1.4.01', 28, 'Empréstimos Bancários Curto Prazo', 'A', 'C'),
    ('2.1.5', None, 'Obrigações com Sócios', 'S', 'C'),
    ('2.1.5.01', 29, 'Lucros a Pagar', 'A', 'C'),
    ('2.2', None, 'PASSIVO NÃO CIRCULANTE', 'S', 'C'),
    ('2.2.1', None, 'Exigível a Longo Prazo', 'S', 'C'),
    ('2.2.1.01', 30, 'Empréstimos e Financiamentos Longo Prazo', 'A', 'C'),
    ('2.2.1.02', 31, 'Parcelamentos Fiscais Longo Prazo', 'A', 'C'),
    ('2.3', None, 'PATRIMÔNIO LÍQUIDO', 'S', 'C'),
    ('2.3.1', None, 'Capital Social', 'S', 'C'),
    ('2.3.1.01', 32, 'Capital Social Subscrito', 'A', 'C'),
    ('2.3.1.02', 33, '(-) Capital Social a Integralizar', 'A', 'D'),
    ('2.3.2', None, 'Reservas e Resultados', 'S', 'C'),
    ('2.3.2.01', 34, 'Reservas de Lucros', 'A', 'C'),
    ('2.3.2.02', 35, 'Lucros ou Prejuízos Acumulados', 'A', 'C'),
    ('3', None, 'CONTAS DE RESULTADO (RECEITAS, CUSTOS E DESPESAS)', 'S', 'C'),
    ('3.1', None, 'RECEITAS', 'S', 'C'),
    ('3.1.1', None, 'Receita Bruta', 'S', 'C'),
    ('3.1.1.01', 36, 'Receita de Venda de Mercadorias / Produtos', 'A', 'C'),
    ('3.1.1.02', 37, 'Receita de Prestação de Serviços', 'A', 'C'),
    ('3.1.2', None, 'Deduções da Receita Bruta', 'S', 'D'),
    ('3.1.2.01', 38, '(-) Devoluções e Abatimentos', 'A', 'D'),
    ('3.1.2.02', 39, '(-) Tributos sobre Vendas e Serviços (Simples Nacional)', 'A', 'D'),
    ('3.1.3', None, 'Outras Receitas Operacionais', 'S', 'C'),
    ('3.1.3.01', 40, 'Receitas Financeiras e Descontos Obtidos', 'A', 'C'),
    ('3.2', None, 'CUSTOS E DESPESAS', 'S', 'D'),
    ('3.2.1', None, 'Custos das Vendas e Serviços', 'S', 'D'),
    ('3.2.1.01', 41, 'Custo das Mercadorias Vendidas (CMV) / Produtos (CPV)', 'A', 'D'),
    ('3.2.1.02', 42, 'Custo dos Serviços Prestados (CSP)', 'A', 'D'),
    ('3.2.2', None, 'Despesas Operacionais', 'S', 'D'),
    ('3.2.2.01', 43, 'Despesas com Pessoal e Encargos', 'A', 'D'),
    ('3.2.2.02', 44, 'Despesas Administrativas e Gerais (Aluguel, Energia, Contabilidade)', 'A', 'D'),
    ('3.2.2.03', 45, 'Despesas Comerciais', 'A', 'D'),
    ('3.2.2.04', 46, 'Depreciação e Amortização', 'A', 'D'),
    ('3.2.2.05', 47, 'Despesas com Serviços Contratados', 'A', 'D'),
    ('3.2.3', None, 'Despesas Financeiras', 'S', 'D'),
    ('3.2.3.01', 48, 'Juros, Tarifas Bancárias e Descontos Concedidos', 'A', 'D'),
    ('3.2.4', None, 'Apuração do Resultado', 'S', 'D'),
    ('3.2.4.01', 49, 'Resultado do Exercício (Encerramento)', 'A', 'D'),
]

_RE_CLASS = re.compile(r"\d+(\.\d+)*")


def normalizar_classificacao(v) -> str:
    v = re.sub(r"\s", "", str(v or "")).strip(".")
    if not _RE_CLASS.fullmatch(v):
        raise ValueError("Classificação inválida: use números separados por ponto (ex.: 1.1.01.001)")
    return v


def pai_de(classificacao: str) -> str | None:
    return classificacao.rsplit(".", 1)[0] if "." in classificacao else None


def nivel(classificacao: str) -> int:
    return classificacao.count(".") + 1


def _chave(classificacao: str):
    return [int(p) for p in classificacao.split(".")]


def contas_com_lancamento(db: Session, ids: list[int]) -> set[int]:
    if not ids:
        return set()
    usados = set()
    for d, c in db.execute(select(LancamentoContabil.conta_debito_id, LancamentoContabil.conta_credito_id).where(
            or_(LancamentoContabil.conta_debito_id.in_(ids), LancamentoContabil.conta_credito_id.in_(ids)))):
        usados.update((d, c))
    return usados & set(ids)


def lancamentos_por_conta(db: Session, plano_id: int) -> dict[int, int]:
    ids = select(ContaContabil.id).where(ContaContabil.plano_id == plano_id)
    total: dict[int, int] = {}
    for col in (LancamentoContabil.conta_debito_id, LancamentoContabil.conta_credito_id):
        for cid, n in db.execute(select(col, func.count(LancamentoContabil.id)).where(col.in_(ids)).group_by(col)):
            total[cid] = total.get(cid, 0) + n
    return total


def proximo_codigo(db: Session, plano_id: int) -> int:
    return (db.scalar(select(func.max(ContaContabil.codigo)).where(ContaContabil.plano_id == plano_id)) or 0) + 1


def criar_padrao(db: Session) -> PlanoContas:
    plano = PlanoContas(codigo=PADRAO_CODIGO, nome=PADRAO_NOME)
    db.add(plano)
    db.flush()
    for classif, cod, nome, tipo, nat in PADRAO:
        db.add(ContaContabil(plano_id=plano.id, classificacao=classif, nome=nome, natureza=nat, tipo=tipo, codigo=cod))
    db.flush()
    return plano


def garantir_padrao(db: Session):
    if not db.scalar(select(func.count(PlanoContas.id))):
        criar_padrao(db)


# ---------------------------------------------------------------- Excel

def exportar(plano: PlanoContas) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Plano de Contas"
    ws.append([f"{plano.codigo} - {plano.nome}"])
    ws["A1"].font = Font(bold=True, size=12)
    ws.append(COLUNAS)
    larg = {1: 18, 2: 16, 3: 60, 4: 12, 5: 12}
    for i in range(1, len(COLUNAS) + 1):
        cel = ws.cell(row=2, column=i)
        cel.fill, cel.font = VERDE, BRANCO
        cel.alignment = Alignment(vertical="center")
        ws.column_dimensions[get_column_letter(i)].width = larg[i]
    ws.freeze_panes = "A3"
    for c in sorted(plano.contas, key=lambda x: _chave(x.classificacao)):
        ws.append([c.classificacao, c.codigo, ("   " * (nivel(c.classificacao) - 1)) + c.nome,
                   "Sintética" if c.tipo == "S" else "Analítica", "Devedora" if c.natureza == "D" else "Credora"])
        if c.tipo == "S":
            for cel in ws[ws.max_row]:
                cel.font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _norm(v) -> str:
    v = unicodedata.normalize("NFKD", str(v or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", v.lower())


def ler_planilha(conteudo: bytes) -> list[dict]:
    """Lê as linhas (classificação, código, descrição, tipo, natureza). Aceita o arquivo exportado
    pelo sistema ou qualquer planilha com esses títulos de coluna. ValueError com a linha do problema."""
    wb = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    ws = wb.worksheets[0]
    linhas = list(ws.iter_rows(values_only=True))
    idx = None
    for n, row in enumerate(linhas[:20]):
        nomes = [_norm(x) for x in row]
        if any(x.startswith("classificacao") for x in nomes) and any(x.startswith(("descricao", "nome", "conta")) for x in nomes):
            idx = n
            break
    if idx is None:
        raise ValueError("Não encontrei o cabeçalho: a planilha precisa das colunas Classificação e Descrição")
    cab = [_norm(x) for x in linhas[idx]]

    def col(*nomes):
        for nm in nomes:
            if nm in cab:
                return cab.index(nm)
        for nm in nomes:
            for i, c in enumerate(cab):
                if c.startswith(nm):
                    return i
        return None

    ic, icod = col("classificacao"), col("codigoreduzido", "codigo", "reduzido")
    idesc, itipo, inat = col("descricao", "nome", "conta"), col("tipo"), col("natureza")
    # O Excel transforma "1.1" e "1.1.1" em datas; guardamos as duas leituras possíveis e
    # escolhemos depois pela hierarquia (a que é conta superior de outra linha).
    brutas = [row[ic] if ic < len(row) else None for row in linhas[idx + 1:]]
    textos = {str(v).strip() for v in brutas if isinstance(v, str)}

    def classif_celula(v):
        if isinstance(v, float) and v.is_integer() or isinstance(v, int) and not isinstance(v, bool):
            return str(int(v))
        if isinstance(v, (datetime, date)):
            dois, tres = f"{v.day}.{v.month}", f"{v.day}.{v.month}.{v.year % 100}"
            filho = lambda c: any(t.startswith(c + ".") for t in textos)  # noqa: E731
            if filho(tres) and not filho(dois):
                return tres
            if filho(dois) and not filho(tres):
                return dois
            return dois if v.year >= date.today().year - 1 or v.year < 2000 else tres
        return v

    itens, vistos = [], set()
    for n, row in enumerate(linhas[idx + 1:], start=idx + 2):
        get = lambda i: row[i] if i is not None and i < len(row) else None  # noqa: E731
        if all(v in (None, "") for v in row):
            continue
        try:
            classif = normalizar_classificacao(classif_celula(get(ic)))
        except ValueError as e:
            raise ValueError(f"Linha {n}: {e}") from None
        nome = " ".join(str(get(idesc) or "").split())
        if not nome:
            raise ValueError(f"Linha {n}: informe a descrição da conta {classif}")
        if classif in vistos:
            raise ValueError(f"Linha {n}: a classificação {classif} aparece mais de uma vez")
        vistos.add(classif)
        cod = get(icod)
        cod = None if isinstance(cod, str) and not re.search(r"\d", cod) else cod
        try:
            cod = int(float(str(cod).strip())) if cod not in (None, "") else None
        except ValueError:
            raise ValueError(f"Linha {n}: código reduzido inválido ({cod})") from None
        tipo = _norm(get(itipo))[:1].upper() or None
        if tipo and tipo not in ("S", "A"):
            raise ValueError(f"Linha {n}: tipo deve ser Sintética ou Analítica")
        nat = _norm(get(inat))[:1].upper() or None
        if nat and nat not in ("D", "C"):
            raise ValueError(f"Linha {n}: natureza deve ser Devedora ou Credora")
        itens.append({"classificacao": classif, "codigo": cod, "nome": nome[:200], "tipo": tipo, "natureza": nat, "linha": n})
    if not itens:
        raise ValueError("A planilha não tem contas")
    return itens


def importar(db: Session, plano: PlanoContas, itens: list[dict]) -> dict:
    """Inclui as contas novas e atualiza as que já existem (pela classificação). Não exclui nada."""
    existentes = {c.classificacao: c for c in plano.contas}
    todas = set(existentes) | {i["classificacao"] for i in itens}
    com_filhos = {pai_de(c) for c in todas}
    for i in itens:
        p = pai_de(i["classificacao"])
        if p and p not in todas:
            raise ValueError(f"Linha {i['linha']}: a conta superior {p} de {i['classificacao']} não existe")
        tipo = i["tipo"] or ("S" if i["classificacao"] in com_filhos else "A")
        if tipo == "A" and i["classificacao"] in com_filhos:
            raise ValueError(f"Linha {i['linha']}: {i['classificacao']} tem subcontas e precisa ser Sintética")
        i["tipo"] = tipo
    for i in itens:
        p = pai_de(i["classificacao"])
        if p:
            pai = next((x for x in itens if x["classificacao"] == p), None)
            tipo_pai = pai["tipo"] if pai else existentes[p].tipo
            if tipo_pai != "S" and p in existentes and contas_com_lancamento(db, [existentes[p].id]):
                raise ValueError(f"Linha {i['linha']}: a conta {p} tem lançamentos e não pode ganhar subcontas")
    codigos = {c.codigo: c.classificacao for c in plano.contas if c.codigo is not None}
    for i in itens:
        if i["codigo"] is not None:
            outro = codigos.get(i["codigo"])
            if outro and outro != i["classificacao"]:
                raise ValueError(f"Linha {i['linha']}: o código reduzido {i['codigo']} já é da conta {outro}")
            codigos[i["codigo"]] = i["classificacao"]
    prox = max(codigos, default=0) + 1
    novas = alteradas = 0
    for i in sorted(itens, key=lambda x: _chave(x["classificacao"])):
        c = existentes.get(i["classificacao"])
        cod = i["codigo"]
        if cod is None and i["tipo"] == "A":
            cod = c.codigo if c and c.codigo is not None else prox
            if cod == prox:
                prox += 1
        if i["tipo"] == "S":
            cod = i["codigo"]
        nat = i["natureza"] or (c.natureza if c else None) or _natureza_herdada(i["classificacao"], existentes, itens)
        if c:
            if c.tipo == "A" and i["tipo"] == "S" and contas_com_lancamento(db, [c.id]):
                raise ValueError(f"Linha {i['linha']}: a conta {c.classificacao} tem lançamentos e não pode virar sintética")
            if (c.nome, c.codigo, c.tipo, c.natureza) != (i["nome"], cod, i["tipo"], nat):
                c.nome, c.codigo, c.tipo, c.natureza = i["nome"], cod, i["tipo"], nat
                alteradas += 1
        else:
            db.add(ContaContabil(plano_id=plano.id, classificacao=i["classificacao"], nome=i["nome"],
                                 codigo=cod, tipo=i["tipo"], natureza=nat))
            novas += 1
    # contas que já existiam e passaram a ter subcontas viram sintéticas
    for classif, c in existentes.items():
        if classif in com_filhos and c.tipo != "S":
            if contas_com_lancamento(db, [c.id]):
                raise ValueError(f"A conta {classif} tem lançamentos e não pode ganhar subcontas")
            c.tipo, c.codigo = "S", None
    db.flush()
    return {"lidas": len(itens), "novas": novas, "alteradas": alteradas}


def _natureza_herdada(classif: str, existentes: dict, itens: list[dict]) -> str:
    p = pai_de(classif)
    while p:
        if p in existentes:
            return existentes[p].natureza
        it = next((x for x in itens if x["classificacao"] == p), None)
        if it and it["natureza"]:
            return it["natureza"]
        p = pai_de(p)
    return "C" if classif.split(".")[0] in ("2", "3") else "D"
