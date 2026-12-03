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

    Base.metadata.create_all(get_engine())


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
