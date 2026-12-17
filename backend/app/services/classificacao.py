"""Liga o cadastro de CNAEs às empresas (anexo padrão e Fator R automáticos)."""
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Cnae, Empresa, EmpresaCnae, EmpresaSocio
from .opencnpj import DadosCnpj


def garantir_cnae(db: Session, codigo: str, descricao: str | None) -> Cnae:
    c = db.get(Cnae, codigo)
    if c is None:
        c = Cnae(codigo=codigo, descricao=descricao or "(descrição não informada)")
        db.add(c)
        db.flush()
    elif descricao and c.descricao.startswith("(descrição"):
        c.descricao = descricao
    return c


def aplicar_em_empresa(db: Session, e: Empresa) -> None:
    """Se o anexo não foi fixado à mão, usa a classificação do CNAE principal."""
    if e.anexo_manual:
        return
    principal = next((c for c in e.cnaes if c.principal), None)
    if not principal:
        return
    cl = db.get(Cnae, principal.codigo)
    if cl and cl.anexo:
        e.anexo_padrao = cl.anexo
        e.fator_r = bool(cl.fator_r)


def aplicar_em_todas(db: Session, codigos: set[str] | None = None) -> int:
    q = select(Empresa).where(Empresa.anexo_manual.is_(False))
    if codigos:
        q = q.join(EmpresaCnae).where(EmpresaCnae.principal.is_(True), EmpresaCnae.codigo.in_(codigos))
    n = 0
    for e in db.scalars(q).unique():
        aplicar_em_empresa(db, e)
        n += 1
    return n


def socios_da_receita(d: DadosCnpj) -> list[dict]:
    """Sócios da consulta prontos para o Quadro Societário: o representante vem marcado
    como responsável legal e, se houver um único sócio, ele fica com todo o capital."""
    socios = [{"nome": s["nome"][:200], "cpf": s.get("cpf"), "qualificacao": (s.get("qualificacao") or "")[:120] or None,
               "responsavel_legal": s["nome"] == d.responsavel_legal, "valor_cotas": Decimal(0)}
              for s in d.socios if s.get("nome")]
    marcados = [s for s in socios if s["responsavel_legal"]]
    for s in marcados[1:]:  # nomes repetidos: só o primeiro é o responsável
        s["responsavel_legal"] = False
    if len(socios) == 1 and d.capital_social:
        socios[0]["valor_cotas"] = d.capital_social
    return socios


def preencher_empresa(db: Session, e: Empresa, d: DadosCnpj) -> None:
    e.razao_social = d.razao_social
    e.nome_fantasia = d.nome_fantasia or e.nome_fantasia
    e.data_abertura = d.data_inicio or e.data_abertura
    e.municipio = d.municipio or e.municipio
    e.uf = d.uf or e.uf
    for campo in ("logradouro", "numero", "complemento", "bairro", "cep"):
        setattr(e, campo, getattr(d, campo, None) or getattr(e, campo))
    for campo in ("telefone", "email", "natureza_juridica"):
        setattr(e, campo, getattr(d, campo, None) or getattr(e, campo))
    if getattr(d, "capital_social", None) is not None and not e.capital_social:
        e.capital_social = d.capital_social
    if not e.socios and getattr(d, "socios", None):
        # Só preenche o quadro societário se a empresa ainda não tem sócios (não sobrescreve o que foi digitado)
        for i, s in enumerate(socios_da_receita(d)):
            e.socios.append(EmpresaSocio(ordem=i, **s))
    if e.socios:
        resp = next((s for s in e.socios if s.responsavel_legal), None)
        e.responsavel_legal = resp.nome if resp else e.responsavel_legal
    elif not e.responsavel_legal and getattr(d, "responsavel_legal", None):
        e.responsavel_legal = d.responsavel_legal
    e.dados_cnpj_em = datetime.now(timezone.utc)
    if d.cnaes:
        e.cnaes.clear()
        db.flush()
        for cod, desc, principal in d.cnaes:
            cl = garantir_cnae(db, cod, desc)
            e.cnaes.append(EmpresaCnae(codigo=cod, descricao=desc or cl.descricao, principal=principal))
    aplicar_em_empresa(db, e)
