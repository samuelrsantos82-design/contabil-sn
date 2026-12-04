from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import get_settings

_engine = None
_Session = None


class Base(DeclarativeBase):
    pass


def get_engine():
    global _engine, _Session
    if _engine is None:
        url = get_settings().db_url
        kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {}
        _engine = create_engine(url, **kw)
        if url.startswith("sqlite"):
            @event.listens_for(_engine, "connect")
            def _fk(conn, _):
                conn.execute("PRAGMA foreign_keys=ON")
        _Session = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def init_db():
    from . import models  # noqa: F401

    engine = get_engine()
    Base.metadata.create_all(engine)
    _adicionar_colunas_novas(engine)


def _adicionar_colunas_novas(engine):
    """Migração simples: cria colunas que surgiram em versões novas, sem apagar dados.
    (create_all só cria tabelas que não existem.)"""
    from sqlalchemy import inspect, text

    insp = inspect(engine)
    with engine.begin() as conn:
        for tabela in Base.metadata.sorted_tables:
            if not insp.has_table(tabela.name):
                continue
            existentes = {c["name"] for c in insp.get_columns(tabela.name)}
            for col in tabela.columns:
                if col.name in existentes:
                    continue
                tipo = col.type.compile(dialect=engine.dialect)
                padrao = ""
                if col.default is not None and getattr(col.default, "is_scalar", False):
                    v = col.default.arg
                    padrao = f" DEFAULT {int(v) if isinstance(v, bool) else repr(v)}"
                conn.execute(text(f'ALTER TABLE {tabela.name} ADD COLUMN {col.name} {tipo}{padrao}'))


def get_db():
    get_engine()
    db = _Session()
    try:
        yield db
    finally:
        db.close()


def reset_engine():
    """Usado nos testes."""
    global _engine, _Session
    _engine = None
    _Session = None
