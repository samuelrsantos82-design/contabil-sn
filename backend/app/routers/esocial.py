"""Menu eSocial: folha de salários de cada empresa por competência.

A folha gravada aqui é a mesma usada no RBT12/Fator R e enviada ao PGDAS-D.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import ConfigIntegra, Empresa, ReceitaHistorica, na_competencia, utc
from ..security import decifra, usuario_atual
from ..services import configuracoes, planilhas
from ..services.certificados import contexto_ssl, pem_chave_e_cert
from ..services.esocial import LIMITE_DIARIO, ClienteEsocial, ErroEsocial, bloqueio_calendario
from .empresas import gravar_historico

router = APIRouter(prefix="/api/esocial", tags=["esocial"], dependencies=[Depends(usuario_atual)])


def _comp(competencia: str) -> date:
    try:
        return date.fromisoformat(competencia + "-01")
    except ValueError:
        raise HTTPException(400, "Competência deve estar no formato AAAA-MM")


@router.get("")
def listar(competencia: str, db: Session = Depends(get_db)):
    comp = _comp(competencia)
    hist = {r.empresa_id: r for r in db.scalars(select(ReceitaHistorica).where(ReceitaHistorica.competencia == comp))}
    saida = []
    for e in db.scalars(select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp)).order_by(Empresa.razao_social)):
        h = hist.get(e.id)
        tem = bool(h and h.tem_folha)
        saida.append({"empresa_id": e.id, "codigo": e.codigo, "razao_social": e.razao_social, "cnpj": e.cnpj,
                      "fator_r": e.fator_r, "folha": str(h.folha) if tem else None,
                      "origem": (h.folha_origem or "manual") if tem else None,
                      "atualizado_em": utc(h.folha_atualizada_em) if tem and h.folha_atualizada_em else None})
    hoje = date.today()
    return {"competencia": competencia, "empresas": saida, "bloqueio_esocial": bloqueio_calendario(hoje),
            "consultas_hoje": _usadas(db, hoje), "limite_diario": LIMITE_DIARIO}


class Valor(BaseModel):
    folha: Decimal | None = None


@router.put("/{eid}")
def salvar(eid: int, competencia: str, dados: Valor, db: Session = Depends(get_db)):
    if not db.get(Empresa, eid):
        raise HTTPException(404, "Empresa não encontrada")
    if dados.folha is not None and dados.folha < 0:
        raise HTTPException(400, "A folha não pode ser negativa")
    gravar_historico(db, eid, _comp(competencia), {"folha": dados.folha}, "manual")
    db.commit()
    return {"ok": True}


@router.get("/planilha")
def planilha(competencia: str, db: Session = Depends(get_db)):
    comp = _comp(competencia)
    emp = list(db.scalars(select(Empresa).where(Empresa.ativa.is_(True), na_competencia(comp)).order_by(Empresa.codigo, Empresa.razao_social)))
    return Response(planilhas.modelo_folha(emp, competencia),
                    media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f'attachment; filename="folha_{competencia}.xlsx"'})


@router.post("/importar")
async def importar(competencia: str, arquivo: UploadFile = File(...), db: Session = Depends(get_db)):
    comp = _comp(competencia)
    try:
        linhas = planilhas.ler_folha(await arquivo.read())
    except ValueError as ex:
        raise HTTPException(400, str(ex))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Não consegui ler o arquivo. Envie uma planilha .xlsx.")
    por_codigo: dict[str, list[Empresa]] = {}
    for e in db.scalars(select(Empresa)):
        if e.codigo:
            por_codigo.setdefault(str(e.codigo).strip().lstrip("0") or "0", []).append(e)
    gravadas, erros = 0, []
    for ln in linhas:
        if ln["erro"]:
            erros.append(f"Linha {ln['linha']}: {ln['erro']}")
            continue
        if ln["valor"] < 0:
            erros.append(f"Linha {ln['linha']}: valor negativo")
            continue
        alvo = por_codigo.get(ln["codigo"].lstrip("0") or "0", [])
        if len(alvo) != 1:
            erros.append(f"Linha {ln['linha']}: código {ln['codigo']} "
                         + ("não encontrado" if not alvo else "repetido em mais de uma empresa"))
            continue
        gravar_historico(db, alvo[0].id, comp, {"folha": ln["valor"]}, "planilha")
        gravadas += 1
    db.commit()
    return {"gravadas": gravadas, "erros": erros}


# ---- Consulta ao eSocial ----
def _chave_uso(dia: date) -> str:
    return f"esocial_consultas_{dia.isoformat()}"


def _usadas(db: Session, dia: date) -> int:
    try:
        return int(configuracoes.ler(db, _chave_uso(dia)) or 0)
    except ValueError:
        return 0


def _registrar_uso(db: Session, dia: date, n: int):
    configuracoes.gravar(db, _chave_uso(dia), str(_usadas(db, dia) + n))


@router.post("/{eid}/consultar")
def consultar(eid: int, competencia: str, db: Session = Depends(get_db)):
    """Busca no eSocial os totalizadores da folha do mês (S-5011 e S-5013) e grava a folha."""
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    comp = _comp(competencia)
    hoje = date.today()
    if comp >= date(hoje.year, hoje.month, 1):
        raise HTTPException(400, "Escolha um mês que já terminou.")
    bloqueio = bloqueio_calendario(hoje)
    if bloqueio:
        raise HTTPException(400, bloqueio)
    cert = e.certificado
    if cert is None:
        cfg = db.scalar(select(ConfigIntegra))
        cert = cfg.certificado if cfg else None
    if cert is None:
        raise HTTPException(400, "Cadastre o certificado do escritório em Configurações > Escritório")
    if utc(cert.validade) < datetime.now(timezone.utc):
        raise HTTPException(400, f"O certificado {cert.descricao} está vencido")
    pfx, senha = decifra(cert.pfx_cripto), decifra(cert.senha_cripto).decode()
    chave, cert_pem = pem_chave_e_cert(pfx, senha)
    cli = ClienteEsocial(contexto_ssl(pfx, senha), chave, cert_pem, get_settings().ambiente)
    try:
        f = cli.folha(e.cnpj, comp)
    except ErroEsocial as ex:
        _registrar_uso(db, hoje, 1)
        db.commit()
        raise HTTPException(502, str(ex))
    finally:
        cli.close()
    _registrar_uso(db, hoje, 2)
    gravar_historico(db, e.id, comp, {"folha": f.total.quantize(Decimal("0.01"))}, "esocial")
    db.commit()
    return {"folha": str(f.total.quantize(Decimal("0.01"))), "remuneracao": str(f.remuneracao),
            "fgts": str(f.fgts), "eventos": sorted(set(f.eventos))}
