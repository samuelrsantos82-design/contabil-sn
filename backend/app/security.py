from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from cryptography.fernet import Fernet
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import Usuario

COOKIE = "contabil_sessao"


def hash_senha(senha: str) -> str:
    return bcrypt.hashpw(senha.encode(), bcrypt.gensalt()).decode()


def confere_senha(senha: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(senha.encode(), hashed.encode())
    except ValueError:
        return False


def cria_token(usuario_id: int) -> str:
    s = get_settings()
    exp = datetime.now(timezone.utc) + timedelta(hours=s.token_horas)
    return jwt.encode({"sub": str(usuario_id), "exp": exp}, s.jwt_secret, algorithm="HS256")


def usuario_atual(request: Request, db: Session = Depends(get_db)) -> Usuario:
    token = request.cookies.get(COOKIE)
    if not token:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:]
    if not get_settings().login:
        return usuario_padrao(db)
    if not token:
        raise HTTPException(401, "Faça login para continuar")
    try:
        dados = jwt.decode(token, get_settings().jwt_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Sessão expirada, faça login novamente")
    u = db.get(Usuario, int(dados["sub"]))
    if not u or not u.ativo:
        raise HTTPException(401, "Usuário inativo")
    return u


def usuario_padrao(db: Session) -> Usuario:
    """Com o login desligado, todos entram como o primeiro administrador ativo.
    Se ainda não houver usuário, cria um "Administrador" (a senha é aleatória e
    pode ser trocada quando o login for religado)."""
    from sqlalchemy import select
    u = db.scalar(select(Usuario).where(Usuario.admin.is_(True), Usuario.ativo.is_(True)).order_by(Usuario.id))
    if u is None:
        import secrets
        u = Usuario(nome="Administrador", email="admin@local", senha_hash=hash_senha(secrets.token_urlsafe(24)),
                    admin=True)
        db.add(u)
        db.commit()
    return u


def somente_admin(u: Usuario = Depends(usuario_atual)) -> Usuario:
    if not u.admin:
        raise HTTPException(403, "Apenas administradores")
    return u


def _fernet() -> Fernet:
    return Fernet(get_settings().fernet_key)


def cifra(dado: bytes | str) -> bytes:
    if isinstance(dado, str):
        dado = dado.encode()
    return _fernet().encrypt(dado)


def decifra(dado: bytes) -> bytes:
    return _fernet().decrypt(dado)
