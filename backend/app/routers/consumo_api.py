"""Sistemas > Consumo API (v0.11.0): quanto o escritório consome do Integra Contador
(SERPRO), por empresa, serviço e dia, com o valor estimado pela tabela de faixas."""
import io
from collections import defaultdict
from datetime import date, timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import ConfigIntegra, ConsumoApi, Empresa, utc
from ..security import somente_admin, usuario_atual
from ..services import consumo_api as ca

router = APIRouter(prefix="/api/consumo-api", tags=["consumo-api"], dependencies=[Depends(usuario_atual)])

BRASILIA = timezone(timedelta(hours=-3))


def _cobravel(c: ConsumoApi) -> bool:
    """Conta na fatura: chamada de produção que chegou ao gateway do SERPRO."""
    return not c.demonstracao and c.status_http is not None


def _chamadas(db: Session, mes: str) -> list[ConsumoApi]:
    try:
        ini, fim = ca.intervalo_mes(mes)
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    return list(db.scalars(select(ConsumoApi).where(ConsumoApi.data_hora >= ini, ConsumoApi.data_hora < fim)
                           .order_by(ConsumoApi.data_hora.desc())))


def _mes_anterior(mes: str, n: int) -> str:
    a, m = int(mes[:4]), int(mes[5:7]) - n
    while m < 1:
        a, m = a - 1, m + 12
    return f"{a}-{m:02d}"


def _conta(lista) -> dict[str, int]:
    q = {c: 0 for c in ca.CATEGORIAS}
    for c in lista:
        q[c.categoria] = q.get(c.categoria, 0) + 1
    return q


@router.get("")
def resumo(mes: str, db: Session = Depends(get_db)):
    tab = ca.precos(db)
    chamadas = _chamadas(db, mes)
    cobraveis = [c for c in chamadas if _cobravel(c)]
    custo = ca.custo(tab["tabela"], _conta(cobraveis))
    preco = {c: v["preco"] for c, v in custo["categorias"].items()}
    empresas = {e.id: e for e in db.scalars(select(Empresa))}

    por_emp: dict = {}
    for c in chamadas:
        chave = c.empresa_id or f"cnpj:{c.cnpj_contribuinte}"
        e = empresas.get(c.empresa_id)
        l = por_emp.setdefault(chave, {
            "empresa_id": c.empresa_id, "codigo": e.codigo if e else None,
            "razao_social": e.razao_social if e else "CNPJ sem cadastro", "cnpj": c.cnpj_contribuinte,
            "consulta": 0, "emissao": 0, "declaracao": 0, "total": 0, "erros": 0, "demonstracao": 0,
            "valor": 0.0, "ultima": None})
        if c.demonstracao:
            l["demonstracao"] += 1
        elif _cobravel(c):
            l[c.categoria] += 1
            l["total"] += 1
            l["valor"] += preco[c.categoria]
        if not c.ok:
            l["erros"] += 1
        dt = utc(c.data_hora).isoformat()
        if not l["ultima"] or dt > l["ultima"]:
            l["ultima"] = dt
    for l in por_emp.values():
        l["valor"] = round(l["valor"], 2)

    por_serv: dict = {}
    for c in chamadas:
        s = por_serv.setdefault(c.servico, {"servico": c.servico, "nome": ca.NOMES_SERVICO.get(c.servico, c.servico),
                                            "categoria": c.categoria, "quantidade": 0, "erros": 0, "demonstracao": 0})
        if c.demonstracao:
            s["demonstracao"] += 1
        elif _cobravel(c):
            s["quantidade"] += 1
        if not c.ok:
            s["erros"] += 1

    dias: dict[str, int] = defaultdict(int)
    for c in cobraveis:
        dias[utc(c.data_hora).astimezone(BRASILIA).date().isoformat()] += 1

    historico = []
    for n in range(5, -1, -1):
        m = _mes_anterior(mes, n)
        cs = [c for c in (chamadas if m == mes else _chamadas(db, m)) if _cobravel(c)]
        h = ca.custo(tab["tabela"], _conta(cs))
        historico.append({"mes": m, **{k: v["quantidade"] for k, v in h["categorias"].items()}, "valor": h["total"]})

    cfg = db.scalar(select(ConfigIntegra))
    return {
        "mes": mes, "precos": tab, "custo": custo, "modo_teste": bool(cfg.modo_teste) if cfg else None,
        "totais": {"chamadas": len(chamadas), "cobraveis": len(cobraveis),
                   "demonstracao": sum(c.demonstracao for c in chamadas),
                   "erros": sum(not c.ok for c in chamadas),
                   "empresas": len({c.cnpj_contribuinte for c in cobraveis})},
        "por_empresa": sorted(por_emp.values(), key=lambda l: (-l["valor"], -l["total"], l["razao_social"])),
        "por_servico": sorted(por_serv.values(), key=lambda s: -(s["quantidade"] + s["demonstracao"])),
        "por_dia": [{"dia": d, "quantidade": q} for d, q in sorted(dias.items())],
        "historico": historico,
    }


@router.get("/chamadas")
def chamadas(mes: str, empresa_id: int | None = None, limite: int = 500, db: Session = Depends(get_db)):
    empresas = {e.id: e for e in db.scalars(select(Empresa))}
    lista = [c for c in _chamadas(db, mes) if empresa_id is None or c.empresa_id == empresa_id][:max(1, min(limite, 5000))]
    return [{
        "id": c.id, "data_hora": utc(c.data_hora).isoformat(), "empresa_id": c.empresa_id,
        "codigo": empresas[c.empresa_id].codigo if c.empresa_id in empresas else None,
        "razao_social": empresas[c.empresa_id].razao_social if c.empresa_id in empresas else "CNPJ sem cadastro",
        "cnpj": c.cnpj_contribuinte, "servico": c.servico, "nome_servico": ca.NOMES_SERVICO.get(c.servico, c.servico),
        "categoria": c.categoria, "ok": c.ok, "status_http": c.status_http, "mensagem": c.mensagem,
        "demonstracao": c.demonstracao, "cobravel": _cobravel(c),
    } for c in lista]


@router.get("/precos")
def ver_precos(db: Session = Depends(get_db)):
    return ca.precos(db)


class Precos(BaseModel):
    tabela: dict | None = None  # None volta para a tabela oficial


@router.put("/precos", dependencies=[Depends(somente_admin)])
def gravar_precos(dados: Precos, db: Session = Depends(get_db)):
    try:
        ca.gravar_precos(db, dados.tabela)
    except (ValueError, TypeError, IndexError) as ex:
        raise HTTPException(400, str(ex) or "Tabela de preços inválida")
    db.commit()
    return ca.precos(db)


class Simulacao(BaseModel):
    consulta: int = 0
    emissao: int = 0
    declaracao: int = 0


@router.post("/simular")
def simular(q: Simulacao, db: Session = Depends(get_db)):
    return ca.custo(ca.precos(db)["tabela"], q.model_dump())


@router.get("/planilha")
def planilha(mes: str, db: Session = Depends(get_db)):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    r = resumo(mes, db)
    wb = Workbook()
    ws = wb.active
    ws.title = "Por empresa"
    ws.append(["Código", "Razão social", "CNPJ", "Consultas", "Emissões", "Declarações", "Total cobrável",
               "Com erro", "Demonstração", "Valor estimado (R$)"])
    for l in r["por_empresa"]:
        ws.append([l["codigo"], l["razao_social"], l["cnpj"], l["consulta"], l["emissao"], l["declaracao"],
                   l["total"], l["erros"], l["demonstracao"], l["valor"]])
    ws2 = wb.create_sheet("Faixas")
    ws2.append(["Categoria", "Quantidade no mês", "Faixa", "Preço unitário (R$)", "Valor (R$)"])
    for c, v in r["custo"]["categorias"].items():
        ws2.append([ca.CATEGORIAS[c], v["quantidade"], v["faixa"], v["preco"], v["valor"]])
    ws2.append(["Total", None, None, None, r["custo"]["total"]])
    ws3 = wb.create_sheet("Chamadas")
    ws3.append(["Data e hora", "Código", "Razão social", "CNPJ", "Serviço", "Categoria", "Resultado", "Cobrável"])
    for c in chamadas(mes, None, 5000, db):
        ws3.append([utc_txt(c["data_hora"]), c["codigo"], c["razao_social"], c["cnpj"], c["nome_servico"],
                    ca.CATEGORIAS[c["categoria"]], "OK" if c["ok"] else (c["mensagem"] or "Erro"),
                    "Sim" if c["cobravel"] else "Não"])
    for w in wb.worksheets:
        for cel in w[1]:
            cel.font = Font(bold=True)
        for col in w.columns:
            w.column_dimensions[col[0].column_letter].width = max(12, min(50, max(len(str(x.value or "")) for x in col) + 2))
    buf = io.BytesIO()
    wb.save(buf)
    nome = f"consumo_api_{mes}.xlsx"
    return Response(buf.getvalue(), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(nome)}"})


def utc_txt(iso: str) -> str:
    from datetime import datetime
    return datetime.fromisoformat(iso).astimezone(BRASILIA).strftime("%d/%m/%Y %H:%M:%S")
