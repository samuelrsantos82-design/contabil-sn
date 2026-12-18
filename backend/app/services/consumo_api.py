"""Consumo da API Integra Contador (v0.11.0).

O SERPRO cobra cada requisição ao gateway, pós-pago, por categoria:
- Consulta  (ação Consultar, e também Apoiar/Monitorar)
- Emissão   (ação Emitir: ex. GERARDAS12, o DAS)
- Declaração (ação Declarar: TRANSDECLARACAO11, calcular ou transmitir o PGDAS-D;
  TRANSDECLARACAO141, transmitir a DEFIS)

O preço unitário depende da faixa em que cai o consumo TOTAL do mês naquela categoria
("o pagamento é calculado direto na faixa do consumo"): todas as requisições do mês
saem pelo preço da faixa atingida. A autenticação não é cobrada, e o modo demonstração
(ambiente trial) não tem custo.

Tabela de preços publicada na Loja SERPRO (https://loja.serpro.gov.br/integracontador),
conferida em 17/12/2026. Pode mudar: a tabela fica editável em Sistemas > Consumo API.
"""
import json
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import configuracoes

CATEGORIAS = {"consulta": "Consulta", "emissao": "Emissão", "declaracao": "Declaração"}

# [até (inclusive), preço]; None = acima da última faixa
PRECOS_PADRAO: dict[str, list[list]] = {
    "consulta": [[300, 0.24], [1000, 0.21], [3000, 0.18], [7000, 0.16], [15000, 0.14], [23000, 0.11],
                 [30000, 0.09], [None, 0.06]],
    "emissao": [[500, 0.32], [5000, 0.29], [10000, 0.26], [15000, 0.22], [25000, 0.19], [35000, 0.16],
                [50000, 0.12], [None, 0.08]],
    "declaracao": [[100, 0.40], [500, 0.36], [1000, 0.32], [3000, 0.28], [5000, 0.24], [8000, 0.20],
                   [10000, 0.16], [None, 0.12]],
}
FONTE_PRECOS = "Loja SERPRO, tabela conferida em 17/12/2026"

NOMES_SERVICO = {
    "TRANSDECLARACAO11": "Calcular / transmitir PGDAS-D",
    "GERARDAS12": "Gerar DAS",
    "CONSDECLARACAO13": "Consultar declarações do ano",
    "CONSULTIMADECREC14": "Última declaração e recibo",
    "CONSDECREC15": "Declaração e recibo",
    "CONSEXTRATO16": "Extrato do DAS",
    "TRANSDECLARACAO141": "Transmitir DEFIS",
    "CONSDECLARACAO142": "DEFIS transmitidas",
    "CONSULTIMADECREC143": "Última DEFIS e recibo",
    "CONSDECREC144": "DEFIS e recibo (por número)",
    "GERARGUIA31": "DARF da DCTFWeb",
    "CONSRECIBO32": "Recibo da DCTFWeb",
}

_CHAVE_PRECOS = "consumo_api_precos"


def categoria_do_servico(id_servico: str) -> str:
    from .integra_contador import ACAO_POR_SERVICO
    acao = ACAO_POR_SERVICO.get(id_servico, "Consultar")
    return {"Declarar": "declaracao", "Emitir": "emissao"}.get(acao, "consulta")


def precos(db: Session) -> dict:
    bruto = configuracoes.ler(db, _CHAVE_PRECOS)
    if bruto:
        try:
            tab = json.loads(bruto)
            if all(isinstance(tab.get(c), list) and tab[c] for c in CATEGORIAS):
                return {"tabela": tab, "personalizada": True, "fonte": "Tabela editada no sistema"}
        except ValueError:
            pass
    return {"tabela": PRECOS_PADRAO, "personalizada": False, "fonte": FONTE_PRECOS}


def validar_tabela(tab: dict) -> dict:
    limpa = {}
    for c in CATEGORIAS:
        faixas = tab.get(c)
        if not isinstance(faixas, list) or not faixas:
            raise ValueError(f"Informe as faixas de {CATEGORIAS[c]}")
        saida, anterior = [], 0
        for i, f in enumerate(faixas):
            ate, preco = (f[0], f[1]) if isinstance(f, (list, tuple)) else (f.get("ate"), f.get("preco"))
            ultima = i == len(faixas) - 1
            if ultima:
                ate = None
            else:
                ate = int(ate)
                if ate <= anterior:
                    raise ValueError(f"{CATEGORIAS[c]}: o limite das faixas tem de ser crescente")
                anterior = ate
            preco = round(float(preco), 4)
            if preco < 0:
                raise ValueError(f"{CATEGORIAS[c]}: preço não pode ser negativo")
            saida.append([ate, preco])
        limpa[c] = saida
    return limpa


def gravar_precos(db: Session, tab: dict | None):
    configuracoes.gravar(db, _CHAVE_PRECOS, json.dumps(validar_tabela(tab)) if tab else None)


def faixa(tabela: list[list], quantidade: int) -> tuple[int, float]:
    """(número da faixa, preço unitário) para o consumo do mês."""
    for i, (ate, preco) in enumerate(tabela, start=1):
        if ate is None or quantidade <= ate:
            return i, float(preco)
    return len(tabela), float(tabela[-1][1])


def custo(tab: dict, quantidades: dict[str, int]) -> dict:
    """Valor estimado: cada categoria pelo preço da faixa do consumo total do mês."""
    linhas, total = {}, 0.0
    for c in CATEGORIAS:
        q = int(quantidades.get(c) or 0)
        n, p = faixa(tab[c], q) if q else (1, float(tab[c][0][1]))
        v = round(q * p, 2)
        linhas[c] = {"quantidade": q, "faixa": n, "preco": p, "valor": v}
        total += v
    return {"categorias": linhas, "total": round(total, 2)}


def registrador(db_externa: Session):
    """Função entregue ao ClienteIntegra para gravar cada requisição.

    Grava numa sessão própria, para o registro ficar salvo mesmo se a operação que
    chamou der erro. Se o banco estiver ocupado pela própria operação (SQLite permite
    um escritor por vez), o registro vai junto com a sessão da operação."""
    engine = db_externa.get_bind()

    def registrar(r: dict):
        from ..models import ConsumoApi, Empresa
        dados = dict(data_hora=datetime.now(timezone.utc), cnpj_contribuinte=r["cnpj"],
                     sistema=r["sistema"], servico=r["servico"], categoria=categoria_do_servico(r["servico"]),
                     ok=bool(r.get("ok")), status_http=r.get("status_http"), mensagem=r.get("mensagem"),
                     demonstracao=bool(r.get("demonstracao")))
        sqlite = engine.dialect.name == "sqlite"
        try:
            with engine.connect() as conn:
                if sqlite:
                    conn.exec_driver_sql("PRAGMA busy_timeout = 300")
                    conn.commit()
                try:
                    with Session(bind=conn) as db:
                        eid = db.scalar(select(Empresa.id).where(Empresa.cnpj == r["cnpj"]))
                        db.add(ConsumoApi(empresa_id=eid, **dados))
                        db.commit()
                    conn.commit()
                finally:
                    if sqlite:
                        conn.exec_driver_sql("PRAGMA busy_timeout = 5000")
                        conn.commit()
        except Exception:  # noqa: BLE001
            with db_externa.no_autoflush:
                eid = db_externa.scalar(select(Empresa.id).where(Empresa.cnpj == r["cnpj"]))
            db_externa.add(ConsumoApi(empresa_id=eid, **dados))
    return registrar


def intervalo_mes(comp: str) -> tuple[datetime, datetime]:
    try:
        ini = date.fromisoformat(comp + "-01")
    except ValueError:
        raise ValueError("Mês deve estar no formato AAAA-MM")
    fim = date(ini.year + (ini.month == 12), ini.month % 12 + 1, 1)
    # O mês da fatura segue o horário de Brasília (UTC-3)
    return (datetime(ini.year, ini.month, 1, 3, tzinfo=timezone.utc),
            datetime(fim.year, fim.month, 1, 3, tzinfo=timezone.utc))
