"""Cadastro automático de tomadores a partir das notas fiscais."""
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import NotaFiscal, Tomador
from .nfse_parser import endereco_tomador

PADRAO = {"codigo": 1, "documento": "00000000000100", "nome": "Tomador Padrão", "cep": "00000000",
          "logradouro": "Rua Padrao", "municipio": "Uberlândia", "cod_municipio": "3170206", "uf": "MG",
          "pais": "Brasil", "origem": "padrao"}
CAMPOS_ENDERECO = ("cep", "logradouro", "cod_municipio", "municipio", "uf", "pais")


def proximo_codigo(db: Session) -> int:
    return (db.scalar(select(func.max(Tomador.codigo))) or 0) + 1


def garantir_padrao(db: Session) -> None:
    """O Tomador Padrão é sempre o código 1."""
    if db.scalar(select(Tomador).where(Tomador.codigo == 1)) is None:
        if db.scalar(select(Tomador).where(Tomador.documento == PADRAO["documento"])) is None:
            db.add(Tomador(**PADRAO))
            db.flush()


def registrar(db: Session, documento: str | None, nome: str | None, endereco: dict | None = None) -> Tomador | None:
    """Cadastra o tomador se o CNPJ/CPF ainda não existe. Se já existe, só completa os campos vazios
    (não sobrescreve o que o usuário editou)."""
    doc = "".join(c for c in (documento or "") if c.isdigit())
    if len(doc) not in (11, 14):
        return None
    endereco = {k: v for k, v in (endereco or {}).items() if k in CAMPOS_ENDERECO and v}
    t = db.scalar(select(Tomador).where(Tomador.documento == doc))
    if t is None:
        t = Tomador(codigo=proximo_codigo(db), documento=doc, nome=(nome or "").strip()[:200] or doc,
                    origem="nota", **endereco)
        db.add(t)
        db.flush()
        return t
    if nome and t.nome == t.documento:
        t.nome = nome.strip()[:200]
    for k, v in endereco.items():
        if not getattr(t, k):
            setattr(t, k, v)
    return t


def registrar_da_nota(db: Session, n: NotaFiscal) -> Tomador | None:
    """Só notas emitidas: nelas o tomador é o cliente da empresa."""
    if n.tipo != "emitida" or not n.tomador_doc:
        return None
    return registrar(db, n.tomador_doc, n.tomador_nome, endereco_tomador(n.xml) if n.xml else None)


def importar_das_notas(db: Session) -> int:
    """Cadastra os tomadores de todas as notas já importadas. Devolve quantos foram criados."""
    antes = db.scalar(select(func.count(Tomador.id))) or 0
    notas = db.scalars(select(NotaFiscal).where(NotaFiscal.tipo == "emitida", NotaFiscal.tomador_doc.is_not(None))
                       .order_by(NotaFiscal.data_emissao.desc()))
    vistos: set[str] = set()
    for n in notas:  # da mais recente para a mais antiga: o endereço mais novo vale
        if n.tomador_doc not in vistos:
            vistos.add(n.tomador_doc)
            registrar_da_nota(db, n)
    db.flush()
    return (db.scalar(select(func.count(Tomador.id))) or 0) - antes
