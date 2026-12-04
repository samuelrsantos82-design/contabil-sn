from sqlalchemy.orm import Session

from ..models import Configuracao
from ..security import cifra, decifra


def ler(db: Session, chave: str) -> str | None:
    c = db.get(Configuracao, chave)
    return decifra(c.valor).decode() if c else None


def gravar(db: Session, chave: str, valor: str | None):
    c = db.get(Configuracao, chave)
    if not valor:
        if c:
            db.delete(c)
        return
    if c is None:
        c = Configuracao(chave=chave, valor=b"")
        db.add(c)
    c.valor = cifra(valor)
