"""v0.22.0: Pagamentos e-CAC > Consulta Pagamentos (Integra Contador, PAGTOWEB)."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Empresa, PagamentoEcac
from ..security import usuario_atual
from ..services import contabilizacao as cont
from ..services import pagamentos_ecac as svc
from ..services.integra_contador import ErroIntegra

router = APIRouter(prefix="/api/pagamentos-ecac", tags=["pagamentos e-CAC"], dependencies=[Depends(usuario_atual)])
MAX_DIAS = 366


def _data(v: str) -> date:
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, "Data inválida (use AAAA-MM-DD)")


def _pub(db: Session, pg: PagamentoEcac, e: Empresa) -> dict:
    return {
        "id": pg.id, "empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
        "numero_documento": pg.numero_documento, "tipo": pg.tipo, "tipo_descricao": pg.tipo_descricao,
        "periodo_apuracao": pg.periodo_apuracao and pg.periodo_apuracao.isoformat(),
        "data_arrecadacao": pg.data_arrecadacao and pg.data_arrecadacao.isoformat(),
        "data_vencimento": pg.data_vencimento and pg.data_vencimento.isoformat(),
        "codigo_receita": pg.codigo_receita, "descricao_receita": pg.descricao_receita,
        "valor_total": str(pg.valor_total), "valor_principal": str(pg.valor_principal),
        "valor_multa": str(pg.valor_multa), "valor_juros": str(pg.valor_juros), "valor_saldo": str(pg.valor_saldo),
        "partes": [{"codigo_receita": p.codigo_receita, "descricao_receita": p.descricao_receita,
                    "periodo_apuracao": p.periodo_apuracao and p.periodo_apuracao.isoformat(),
                    "valor_total": str(p.valor_total), "valor_principal": str(p.valor_principal),
                    "valor_multa": str(p.valor_multa), "valor_juros": str(p.valor_juros)} for p in pg.partes],
        "vinculo": svc.vinculo(db, pg), "contabilizado": cont.pagamento_contabilizado(db, pg),
        "comprovante": pg.comprovante is not None,
        "atrasado": bool(pg.data_vencimento and pg.data_arrecadacao and pg.data_arrecadacao > pg.data_vencimento),
        "consultado_em": pg.consultado_em.isoformat() if pg.consultado_em else None,
    }


@router.get("")
def listar(inicio: str, fim: str, empresa_ids: str = "", db: Session = Depends(get_db)):
    ini, ate = _data(inicio), _data(fim)
    q = select(PagamentoEcac, Empresa).join(Empresa, Empresa.id == PagamentoEcac.empresa_id).where(
        PagamentoEcac.data_arrecadacao >= ini, PagamentoEcac.data_arrecadacao <= ate
    ).order_by(PagamentoEcac.data_arrecadacao, Empresa.razao_social)
    ids = [int(x) for x in empresa_ids.split(",") if x.strip().isdigit()]
    if ids:
        q = q.where(PagamentoEcac.empresa_id.in_(ids))
    return [_pub(db, pg, e) for pg, e in db.execute(q)]


class PedidoConsulta(BaseModel):
    empresa_ids: list[int]
    inicio: str
    fim: str


@router.post("/consultar")
def consultar(p: PedidoConsulta, db: Session = Depends(get_db)):
    """Consulta na Receita (PAGAMENTOS71) os pagamentos das empresas no período de arrecadação."""
    ini, ate = _data(p.inicio), _data(p.fim)
    if ate < ini:
        raise HTTPException(400, "A data final é anterior à inicial")
    if (ate - ini).days > MAX_DIAS:
        raise HTTPException(400, "Consulte no máximo um ano por vez")
    if not p.empresa_ids:
        raise HTTPException(400, "Escolha ao menos uma empresa")
    from .apuracao import cliente_integra
    cli = cliente_integra(db)
    resultados = []
    for eid in p.empresa_ids:
        e = db.get(Empresa, eid)
        if not e:
            continue
        try:
            docs = svc.consultar(cli, e, ini, ate)
            r = svc.gravar(db, e, docs)
            db.commit()
            resultados.append({"empresa_id": e.id, "razao_social": e.razao_social, "ok": True, **r})
        except ErroIntegra as ex:
            db.rollback()
            msg = str(ex)
            # Sem pagamento no período a Receita responde com mensagem, não com lista vazia
            if "nenhum" in msg.lower() or "não encontrad" in msg.lower() or "nao encontrad" in msg.lower():
                resultados.append({"empresa_id": e.id, "razao_social": e.razao_social, "ok": True, "novos": 0, "atualizados": 0})
            else:
                resultados.append({"empresa_id": e.id, "razao_social": e.razao_social, "ok": False, "erro": msg})
    return {"resultados": resultados}


@router.get("/{pid}/comprovante")
def comprovante(pid: int, db: Session = Depends(get_db)):
    """Comprovante de arrecadação (COMPARRECADACAO72). É emitido uma vez e fica guardado."""
    pg = db.get(PagamentoEcac, pid)
    if not pg:
        raise HTTPException(404, "Pagamento não encontrado")
    if pg.comprovante is None:
        from .apuracao import cliente_integra
        from .folha import _pdf_base64
        e = db.get(Empresa, pg.empresa_id)
        try:
            resp = cliente_integra(db).chamar(e.cnpj, "PAGTOWEB", "COMPARRECADACAO72", {"numeroDocumento": pg.numero_documento})
        except ErroIntegra as ex:
            raise HTTPException(502, str(ex))
        dados = resp.get("dados")
        pdf = _pdf_base64(dados)
        if not pdf and isinstance(dados, dict):  # o campo do comprovante não tem "pdf" no nome
            pdf = next((b for v in dados.values() if isinstance(v, str) and (b := _pdf_base64(v))), None)
        if not pdf:
            raise HTTPException(502, "A Receita não devolveu o PDF do comprovante")
        pg.comprovante = pdf
        db.commit()
    nome = f"comprovante-{pg.numero_documento}.pdf"
    return Response(pg.comprovante, media_type="application/pdf", headers={"Content-Disposition": f'inline; filename="{nome}"'})
