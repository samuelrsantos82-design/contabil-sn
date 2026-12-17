"""Liga o cadastro de CNAEs às empresas (anexo padrão e Fator R automáticos)."""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Cnae, Empresa, EmpresaCnae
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


def preencher_empresa(db: Session, e: Empresa, d: DadosCnpj) -> None:
    e.razao_social = d.razao_social
    e.nome_fantasia = d.nome_fantasia or e.nome_fantasia
    e.data_abertura = d.data_inicio or e.data_abertura
    e.municipio = d.municipio or e.municipio
    e.uf = d.uf or e.uf
    for campo in ("logradouro", "numero", "complemento", "bairro", "cep"):
        setattr(e, campo, getattr(d, campo, None) or getattr(e, campo))
    if not e.responsavel_legal and getattr(d, "responsavel_legal", None):
        e.responsavel_legal = d.responsavel_legal
    e.dados_cnpj_em = datetime.now(timezone.utc)
    if d.cnaes:
        e.cnaes.clear()
        db.flush()
        for cod, desc, principal in d.cnaes:
            cl = garantir_cnae(db, cod, desc)
            e.cnaes.append(EmpresaCnae(codigo=cod, descricao=desc or cl.descricao, principal=principal))
    aplicar_em_empresa(db, e)
