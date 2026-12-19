"""v0.22.0: Contábil > Configuração Contábil, Lançamento Despesa e Balancete."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (ContaContabil, Despesa, Empresa, FechamentoContabil, LancamentoContabil, PlanoContas,
                      RegraContabil, RegraDespesa, RegraReceitaFederal, Usuario)
from ..security import usuario_atual
from ..services import configuracoes
from ..services import contabilizacao as svc

router = APIRouter(prefix="/api/contabil", tags=["contábil"], dependencies=[Depends(usuario_atual)])
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_ANEXO = 5 * 1024 * 1024


def _mes(v: str) -> date:
    try:
        return date.fromisoformat(v[:7] + "-01")
    except ValueError:
        raise HTTPException(400, "Competência inválida (use AAAA-MM)")


def _data(v: str) -> date:
    try:
        return date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, "Data inválida (use AAAA-MM-DD)")


def _plano(db: Session, pid: int) -> PlanoContas:
    p = db.get(PlanoContas, pid)
    if not p:
        raise HTTPException(404, "Plano de contas não encontrado")
    return p


def _empresa(db: Session, eid: int) -> Empresa:
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return e


def _conta_pub(c: ContaContabil | None) -> dict | None:
    return c and {"id": c.id, "codigo": c.codigo, "classificacao": c.classificacao, "nome": c.nome}


def _valida_conta(db: Session, plano_id: int, cid: int | None, rotulo: str) -> int | None:
    if cid is None:
        return None
    c = db.get(ContaContabil, cid)
    if not c or c.plano_id != plano_id:
        raise HTTPException(400, f"{rotulo}: conta não pertence ao plano de contas")
    if c.tipo != "A" or not c.ativa:
        raise HTTPException(400, f"{rotulo}: escolha uma conta analítica ({c.classificacao} {c.nome} é sintética)")
    return c.id


# ---------------------------------------------------------------- Configuração Contábil

@router.get("/config/{pid}")
def config(pid: int, empresa_id: int | None = None, db: Session = Depends(get_db)):
    plano = _plano(db, pid)
    novas = svc.garantir_contas_novas(db, plano)
    svc.garantir_config(db, plano)
    db.commit()
    contas = {c.id: c for c in db.scalars(select(ContaContabil).where(ContaContabil.plano_id == plano.id))}
    regras = {(r.empresa_id, r.evento): r for r in db.scalars(select(RegraContabil).where(RegraContabil.plano_id == plano.id))}
    eventos = []
    for ev in svc.EVENTOS:
        base = regras.get((None, ev.chave))
        exc = regras.get((empresa_id, ev.chave)) if empresa_id else None
        r = exc or base
        eventos.append({"evento": ev.chave, "rotulo": ev.rotulo, "grupo": ev.grupo, "nota": ev.nota,
                        "debito_fixo": ev.debito is None, "excecao": bool(exc),
                        "debito": _conta_pub(contas.get(r.conta_debito_id)) if r else None,
                        "credito": _conta_pub(contas.get(r.conta_credito_id)) if r else None,
                        "historico": (r.historico if r else None) or ev.historico})
    despesas = [{"id": r.id, "empresa_id": r.empresa_id, "documento": r.documento, "codigo_servico": r.codigo_servico,
                 "conta": _conta_pub(contas.get(r.conta_id))}
                for r in db.scalars(select(RegraDespesa).where(RegraDespesa.plano_id == plano.id).order_by(RegraDespesa.id))]
    receitas = [{"id": r.id, "codigo": r.codigo, "descricao": r.descricao, "conta": _conta_pub(contas.get(r.conta_id))}
                for r in db.scalars(select(RegraReceitaFederal).where(RegraReceitaFederal.plano_id == plano.id)
                                    .order_by(RegraReceitaFederal.codigo))]
    empresas = db.scalars(select(Empresa).where(Empresa.plano_contas_id == plano.id)).all()
    excecoes = {r.empresa_id for r in regras.values() if r.empresa_id}
    return {"plano": {"id": plano.id, "codigo": plano.codigo, "nome": plano.nome, "empresas": len(empresas)},
            "eventos": eventos, "despesas": despesas, "receitas": receitas, "contas_criadas": novas,
            "baixa_automatica": svc.baixa_automatica(db),
            "empresas_com_excecao": [{"id": e.id, "codigo": e.codigo, "razao_social": e.razao_social}
                                     for e in empresas if e.id in excecoes]}


class DadosRegra(BaseModel):
    evento: str
    conta_debito_id: int | None = None
    conta_credito_id: int | None = None
    historico: str | None = None
    empresa_id: int | None = None


@router.put("/config/{pid}/regras")
def salvar_regras(pid: int, regras: list[DadosRegra], db: Session = Depends(get_db)):
    plano = _plano(db, pid)
    for d in regras:
        ev = svc.EVENTO.get(d.evento)
        if not ev:
            raise HTTPException(400, f"Evento desconhecido: {d.evento}")
        if d.empresa_id:
            e = _empresa(db, d.empresa_id)
            if e.plano_contas_id != plano.id:
                raise HTTPException(400, f"{e.razao_social} usa outro plano de contas")
        deb = None if ev.debito is None else _valida_conta(db, plano.id, d.conta_debito_id, f"{ev.rotulo} (débito)")
        cred = _valida_conta(db, plano.id, d.conta_credito_id, f"{ev.rotulo} (crédito)")
        r = db.scalar(select(RegraContabil).where(RegraContabil.plano_id == plano.id, RegraContabil.evento == d.evento,
                                                  RegraContabil.empresa_id.is_(None) if not d.empresa_id else
                                                  RegraContabil.empresa_id == d.empresa_id))
        if not r:
            r = RegraContabil(plano_id=plano.id, empresa_id=d.empresa_id, evento=d.evento)
            db.add(r)
        r.conta_debito_id, r.conta_credito_id = deb, cred
        r.historico = (" ".join((d.historico or "").split()) or ev.historico)[:200]
    db.commit()
    return {"ok": True}


@router.delete("/config/{pid}/regras/{evento}/empresa/{eid}")
def remover_excecao(pid: int, evento: str, eid: int, db: Session = Depends(get_db)):
    r = db.scalar(select(RegraContabil).where(RegraContabil.plano_id == pid, RegraContabil.evento == evento,
                                              RegraContabil.empresa_id == eid))
    if r:
        db.delete(r)
        db.commit()
    return {"ok": True}


class DadosRegraDespesa(BaseModel):
    documento: str | None = None
    codigo_servico: str | None = None
    conta_id: int
    empresa_id: int | None = None

    @field_validator("documento", "codigo_servico")
    @classmethod
    def _dig(cls, v):
        v = "".join(ch for ch in (v or "") if ch.isdigit())
        return v or None


@router.post("/config/{pid}/despesas")
def criar_regra_despesa(pid: int, d: DadosRegraDespesa, db: Session = Depends(get_db)):
    plano = _plano(db, pid)
    if not d.documento and not d.codigo_servico:
        raise HTTPException(400, "Informe o CNPJ/CPF do fornecedor ou o código de serviço (cTribNac)")
    if d.documento and len(d.documento) not in (11, 14):
        raise HTTPException(400, "CNPJ (14 dígitos) ou CPF (11 dígitos) do fornecedor")
    r = RegraDespesa(plano_id=plano.id, empresa_id=d.empresa_id, documento=d.documento, codigo_servico=d.codigo_servico,
                     conta_id=_valida_conta(db, plano.id, d.conta_id, "Conta de despesa"))
    db.add(r)
    db.commit()
    return {"id": r.id}


@router.delete("/config/{pid}/despesas/{rid}")
def remover_regra_despesa(pid: int, rid: int, db: Session = Depends(get_db)):
    r = db.get(RegraDespesa, rid)
    if r and r.plano_id == pid:
        db.delete(r)
        db.commit()
    return {"ok": True}


class DadosReceita(BaseModel):
    codigo: str
    descricao: str | None = None
    conta_id: int

    @field_validator("codigo")
    @classmethod
    def _cod(cls, v):
        v = "".join(ch for ch in v if ch.isdigit())
        if len(v) != 4:
            raise ValueError("Código de receita com 4 dígitos (ex.: 1099)")
        return v


@router.post("/config/{pid}/receitas")
def salvar_receita(pid: int, d: DadosReceita, db: Session = Depends(get_db)):
    plano = _plano(db, pid)
    conta = _valida_conta(db, plano.id, d.conta_id, "Conta do código de receita")
    r = db.scalar(select(RegraReceitaFederal).where(RegraReceitaFederal.plano_id == plano.id, RegraReceitaFederal.codigo == d.codigo))
    if not r:
        r = RegraReceitaFederal(plano_id=plano.id, codigo=d.codigo)
        db.add(r)
    r.descricao, r.conta_id = (d.descricao or "").strip()[:160] or None, conta
    db.commit()
    return {"id": r.id}


@router.delete("/config/{pid}/receitas/{rid}")
def remover_receita(pid: int, rid: int, db: Session = Depends(get_db)):
    r = db.get(RegraReceitaFederal, rid)
    if r and r.plano_id == pid:
        db.delete(r)
        db.commit()
    return {"ok": True}


class DadosOpcoes(BaseModel):
    baixa_automatica: bool


@router.put("/opcoes")
def salvar_opcoes(d: DadosOpcoes, db: Session = Depends(get_db)):
    configuracoes.gravar(db, svc.CHAVE_BAIXA, "1" if d.baixa_automatica else "0")
    db.commit()
    return {"ok": True}


@router.get("/contas/{pid}")
def contas_analiticas(pid: int, db: Session = Depends(get_db)):
    """Contas analíticas ativas do plano, para os seletores das telas."""
    _plano(db, pid)
    return [_conta_pub(c) | {"natureza": c.natureza} for c in sorted(
        db.scalars(select(ContaContabil).where(ContaContabil.plano_id == pid, ContaContabil.tipo == "A",
                                               ContaContabil.ativa.is_(True))),
        key=lambda c: svc._chave(c.classificacao))]


# ---------------------------------------------------------------- Contabilizar e fechar

class PedidoContabilizar(BaseModel):
    empresa_ids: list[int]
    competencia: str


@router.post("/contabilizar")
def contabilizar(d: PedidoContabilizar, db: Session = Depends(get_db)):
    comp = _mes(d.competencia)
    resultados = []
    for eid in d.empresa_ids:
        e = _empresa(db, eid)
        try:
            r = svc.contabilizar(db, e, comp)
            db.commit()
            resultados.append({"empresa_id": e.id, "razao_social": e.razao_social, "ok": True, **r})
        except ValueError as ex:
            db.rollback()
            resultados.append({"empresa_id": e.id, "razao_social": e.razao_social, "ok": False, "erro": str(ex),
                               "lancamentos": 0, "pendencias": []})
    return {"resultados": resultados}


class PedidoFechar(BaseModel):
    empresa_id: int
    competencia: str
    fechar: bool = True


@router.post("/fechamento")
def fechar(d: PedidoFechar, db: Session = Depends(get_db), u: Usuario = Depends(usuario_atual)):
    comp = _mes(d.competencia)
    e = _empresa(db, d.empresa_id)
    f = db.scalar(select(FechamentoContabil).where(FechamentoContabil.empresa_id == e.id, FechamentoContabil.competencia == comp))
    if d.fechar and not f:
        db.add(FechamentoContabil(empresa_id=e.id, competencia=comp, fechado_por=getattr(u, "nome", None)))
    elif not d.fechar and f:
        db.delete(f)
    db.commit()
    return {"fechada": d.fechar}


# ---------------------------------------------------------------- Balancete

@router.get("/balancete")
def balancete(empresa_id: int, inicio: str, fim: str, nivel: int | None = None, zeradas: bool = False,
              db: Session = Depends(get_db)):
    ini, ate = _data(inicio), _data(fim)
    if ate < ini:
        raise HTTPException(400, "A data final é anterior à inicial")
    try:
        return svc.balancete(db, _empresa(db, empresa_id), ini, ate, nivel, zeradas)
    except ValueError as ex:
        raise HTTPException(400, str(ex))


@router.get("/balancete/excel")
def balancete_excel(empresa_id: int, inicio: str, fim: str, nivel: int | None = None, zeradas: bool = False,
                    db: Session = Depends(get_db)):
    b = balancete(empresa_id, inicio, fim, nivel, zeradas, db)
    nome = f"balancete-{b['empresa']['codigo'] or b['empresa']['cnpj']}-{inicio}-a-{fim}.xlsx"
    return Response(svc.exportar_balancete(b), media_type=XLSX,
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


@router.get("/razao")
def razao(empresa_id: int, conta_id: int, inicio: str, fim: str, db: Session = Depends(get_db)):
    e = _empresa(db, empresa_id)
    c = db.get(ContaContabil, conta_id)
    if not c or c.plano_id != e.plano_contas_id:
        raise HTTPException(404, "Conta não encontrada no plano da empresa")
    return svc.razao(db, e, c, _data(inicio), _data(fim))


# ---------------------------------------------------------------- Lançamento Despesa

@router.get("/despesas/modelos/{pid}")
def modelos(pid: int, db: Session = Depends(get_db)):
    contas = svc.contas_do_plano(db, pid)
    return [{"modelo": m, "conta": _conta_pub(svc._analitica(contas.get(cl)))} for m, cl in svc.MODELOS_DESPESA]


def _pub_despesa(d: Despesa, contas: dict[int, ContaContabil]) -> dict:
    return {"id": d.id, "empresa_id": d.empresa_id, "tipo": d.tipo, "data": d.data.isoformat(), "modelo": d.modelo,
            "historico": d.historico, "valor": str(d.valor), "data_pagamento": d.data_pagamento and d.data_pagamento.isoformat(),
            "recorrente": d.recorrente, "anexo_nome": d.anexo_nome,
            "conta": _conta_pub(contas.get(d.conta_id)), "conta_credito": _conta_pub(contas.get(d.conta_credito_id)),
            "situacao": "livre" if d.tipo == "livre" else ("paga" if d.data_pagamento else "a_pagar")}


@router.get("/despesas")
def listar_despesas(competencia: str, empresa_ids: str = "", db: Session = Depends(get_db)):
    comp = _mes(competencia)
    q = select(Despesa).where(Despesa.data >= comp, Despesa.data < svc.prox_mes(comp)).order_by(Despesa.data, Despesa.id)
    ids = [int(x) for x in empresa_ids.split(",") if x.strip().isdigit()]
    if ids:
        q = q.where(Despesa.empresa_id.in_(ids))
    lista = db.scalars(q).all()
    contas = {c.id: c for c in db.scalars(select(ContaContabil).where(
        ContaContabil.id.in_({x for d in lista for x in (d.conta_id, d.conta_credito_id) if x})))}
    return [_pub_despesa(d, contas) for d in lista]


def _checa_aberto(db: Session, eid: int, *datas: date | None):
    for d in datas:
        if d and svc.competencia_fechada(db, eid, d):
            raise HTTPException(400, f"Competência {svc.fmt_comp(d)} fechada na contabilidade: abra o período no Balancete")


def _salvar_despesa(db: Session, d: Despesa, empresa_id: int, tipo: str, data: str, historico: str, conta_id: int,
                    valor: str, data_pagamento: str | None, conta_credito_id: int | None, modelo: str | None,
                    recorrente: bool, anexo: UploadFile | None, remover_anexo: bool):
    e = _empresa(db, empresa_id)
    if not e.plano_contas_id:
        raise HTTPException(400, "Empresa sem plano de contas: escolha o plano no cadastro da empresa")
    if tipo not in ("despesa", "livre"):
        raise HTTPException(400, "Tipo inválido")
    try:
        v = Decimal(str(valor).replace(".", "").replace(",", ".") if "," in str(valor) else str(valor)).quantize(Decimal("0.01"))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Valor inválido")
    if v <= 0:
        raise HTTPException(400, "Informe um valor maior que zero")
    hist = " ".join((historico or "").split())
    if not hist:
        raise HTTPException(400, "Informe o histórico")
    dt = _data(data)
    pag = _data(data_pagamento) if data_pagamento else None
    if pag and pag < dt:
        raise HTTPException(400, "A data de pagamento é anterior à data da despesa")
    if tipo == "livre":
        pag = None
        if not conta_credito_id:
            raise HTTPException(400, "Escolha a conta de crédito")
        if conta_credito_id == conta_id:
            raise HTTPException(400, "Débito e crédito na mesma conta")
    _checa_aberto(db, e.id, d.data if d.id else None, d.data_pagamento if d.id else None, dt, pag)
    d.empresa_id, d.tipo, d.data, d.historico, d.valor, d.data_pagamento = e.id, tipo, dt, hist[:300], v, pag
    d.conta_id = _valida_conta(db, e.plano_contas_id, conta_id, "Conta de débito")
    d.conta_credito_id = _valida_conta(db, e.plano_contas_id, conta_credito_id, "Conta de crédito") if tipo == "livre" else None
    d.modelo, d.recorrente = (modelo or None), bool(recorrente) and tipo == "despesa"
    if remover_anexo:
        d.anexo, d.anexo_nome = None, None
    if anexo and anexo.filename:
        conteudo = anexo.file.read()
        if len(conteudo) > MAX_ANEXO:
            raise HTTPException(400, "Comprovante maior que 5 MB")
        d.anexo, d.anexo_nome = conteudo, anexo.filename[:200]
    if not d.id:
        db.add(d)
    db.flush()
    try:
        svc.lancar_despesa(db, e, d)
    except ValueError as ex:
        db.rollback()
        raise HTTPException(400, str(ex))
    db.commit()
    contas = {c.id: c for c in db.scalars(select(ContaContabil).where(ContaContabil.id.in_([d.conta_id, d.conta_credito_id or 0])))}
    return _pub_despesa(d, contas)


@router.post("/despesas")
def criar_despesa(empresa_id: int = Form(...), tipo: str = Form("despesa"), data: str = Form(...), historico: str = Form(...),
                  conta_id: int = Form(...), valor: str = Form(...), data_pagamento: str | None = Form(None),
                  conta_credito_id: int | None = Form(None), modelo: str | None = Form(None), recorrente: bool = Form(False),
                  anexo: UploadFile | None = File(None), db: Session = Depends(get_db)):
    return _salvar_despesa(db, Despesa(), empresa_id, tipo, data, historico, conta_id, valor, data_pagamento,
                           conta_credito_id, modelo, recorrente, anexo, False)


@router.put("/despesas/{did}")
def alterar_despesa(did: int, empresa_id: int = Form(...), tipo: str = Form("despesa"), data: str = Form(...),
                    historico: str = Form(...), conta_id: int = Form(...), valor: str = Form(...),
                    data_pagamento: str | None = Form(None), conta_credito_id: int | None = Form(None),
                    modelo: str | None = Form(None), recorrente: bool = Form(False), remover_anexo: bool = Form(False),
                    anexo: UploadFile | None = File(None), db: Session = Depends(get_db)):
    d = db.get(Despesa, did)
    if not d:
        raise HTTPException(404, "Despesa não encontrada")
    return _salvar_despesa(db, d, empresa_id, tipo, data, historico, conta_id, valor, data_pagamento,
                           conta_credito_id, modelo, recorrente, anexo, remover_anexo)


class PedidoBaixa(BaseModel):
    data_pagamento: str


@router.post("/despesas/{did}/baixar")
def baixar_despesa(did: int, p: PedidoBaixa, db: Session = Depends(get_db)):
    d = db.get(Despesa, did)
    if not d:
        raise HTTPException(404, "Despesa não encontrada")
    if d.tipo != "despesa" or d.data_pagamento:
        raise HTTPException(400, "Só despesa a pagar pode ser baixada")
    pag = _data(p.data_pagamento)
    if pag < d.data:
        raise HTTPException(400, "A data de pagamento é anterior à data da despesa")
    _checa_aberto(db, d.empresa_id, pag)
    d.data_pagamento = pag
    try:
        svc.lancar_despesa(db, d.empresa_id and db.get(Empresa, d.empresa_id), d)
    except ValueError as ex:
        db.rollback()
        raise HTTPException(400, str(ex))
    db.commit()
    return {"ok": True}


@router.delete("/despesas/{did}")
def excluir_despesa(did: int, db: Session = Depends(get_db)):
    d = db.get(Despesa, did)
    if not d:
        raise HTTPException(404, "Despesa não encontrada")
    _checa_aberto(db, d.empresa_id, d.data, d.data_pagamento)
    db.query(LancamentoContabil).filter(LancamentoContabil.origem == "despesa", LancamentoContabil.origem_id == d.id).delete()
    db.delete(d)
    db.commit()
    return {"ok": True}


@router.get("/despesas/{did}/anexo")
def anexo_despesa(did: int, db: Session = Depends(get_db)):
    d = db.get(Despesa, did)
    if not d or not d.anexo:
        raise HTTPException(404, "Despesa sem comprovante")
    tipo = "application/pdf" if (d.anexo_nome or "").lower().endswith(".pdf") else "application/octet-stream"
    return Response(d.anexo, media_type=tipo, headers={"Content-Disposition": f'inline; filename="{d.anexo_nome}"'})


class PedidoRepetir(BaseModel):
    competencia: str
    empresa_ids: list[int]


@router.post("/despesas/repetir")
def repetir_despesas(p: PedidoRepetir, db: Session = Depends(get_db)):
    """Copia para a competência as despesas recorrentes do mês anterior (que ainda não foram copiadas)."""
    comp = _mes(p.competencia)
    ant = date(comp.year - (comp.month == 1), 12 if comp.month == 1 else comp.month - 1, 1)
    criadas, erros = 0, []
    for eid in p.empresa_ids:
        e = _empresa(db, eid)
        if svc.competencia_fechada(db, e.id, comp):
            erros.append(f"{e.razao_social}: competência fechada")
            continue
        ja = {(d.historico, d.conta_id) for d in db.scalars(select(Despesa).where(
            Despesa.empresa_id == e.id, Despesa.data >= comp, Despesa.data < svc.prox_mes(comp)))}
        for d in db.scalars(select(Despesa).where(Despesa.empresa_id == e.id, Despesa.recorrente.is_(True),
                                                  Despesa.data >= ant, Despesa.data < comp)):
            if (d.historico, d.conta_id) in ja:
                continue
            dia = min(d.data.day, svc.fim_mes(comp).day)
            nova = Despesa(empresa_id=e.id, tipo="despesa", data=comp.replace(day=dia), modelo=d.modelo,
                           historico=d.historico, conta_id=d.conta_id, valor=d.valor, recorrente=True,
                           data_pagamento=comp.replace(day=dia) if d.data_pagamento == d.data else None)
            db.add(nova)
            db.flush()
            try:
                svc.lancar_despesa(db, e, nova)
                criadas += 1
            except ValueError as ex:
                erros.append(f"{e.razao_social}: {ex}")
                db.delete(nova)
    db.commit()
    return {"criadas": criadas, "erros": erros}
