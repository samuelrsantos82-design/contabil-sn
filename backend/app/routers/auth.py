from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import Usuario
from ..security import COOKIE, confere_senha, cria_token, hash_senha, somente_admin, usuario_atual

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Login(BaseModel):
    email: str
    senha: str


class NovoUsuario(BaseModel):
    nome: str = Field(min_length=2)
    email: str = Field(min_length=5)
    senha: str = Field(min_length=8)
    admin: bool = False


def _publico(u: Usuario):
    return {"id": u.id, "nome": u.nome, "email": u.email, "admin": u.admin, "ativo": u.ativo}


def _set_cookie(resp: Response, u: Usuario):
    s = get_settings()
    resp.set_cookie(COOKIE, cria_token(u.id), httponly=True, samesite="lax",
                    secure=s.cookie_secure, max_age=s.token_horas * 3600)


@router.get("/estado")
def estado(db: Session = Depends(get_db)):
    """Diz se já existe algum usuário (senão, a tela inicial é de primeiro cadastro)."""
    if not get_settings().login:
        return {"precisa_configurar": False, "login": False}
    total = db.scalar(select(func.count(Usuario.id)))
    return {"precisa_configurar": total == 0, "login": True}


@router.post("/primeiro-acesso")
def primeiro_acesso(dados: NovoUsuario, resp: Response, db: Session = Depends(get_db)):
    if db.scalar(select(func.count(Usuario.id))):
        raise HTTPException(400, "O sistema já foi configurado")
    u = Usuario(nome=dados.nome, email=dados.email.lower().strip(), senha_hash=hash_senha(dados.senha), admin=True)
    db.add(u)
    db.commit()
    _set_cookie(resp, u)
    return _publico(u)


@router.post("/login")
def login(dados: Login, resp: Response, db: Session = Depends(get_db)):
    u = db.scalar(select(Usuario).where(Usuario.email == dados.email.lower().strip()))
    if not u or not u.ativo or not confere_senha(dados.senha, u.senha_hash):
        raise HTTPException(401, "E-mail ou senha incorretos")
    _set_cookie(resp, u)
    return _publico(u)


@router.post("/logout")
def logout(resp: Response):
    resp.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/eu")
def eu(u: Usuario = Depends(usuario_atual)):
    return {**_publico(u), "login": get_settings().login}


class TrocaSenha(BaseModel):
    senha_atual: str
    nova_senha: str = Field(min_length=8)


@router.post("/trocar-senha")
def trocar_senha(dados: TrocaSenha, u: Usuario = Depends(usuario_atual), db: Session = Depends(get_db)):
    if not confere_senha(dados.senha_atual, u.senha_hash):
        raise HTTPException(400, "Senha atual incorreta")
    u.senha_hash = hash_senha(dados.nova_senha)
    db.merge(u)
    db.commit()
    return {"ok": True}


# ---- Gestão de usuários (admin) ----
usuarios = APIRouter(prefix="/api/usuarios", tags=["usuarios"])


@usuarios.get("")
def listar(_: Usuario = Depends(somente_admin), db: Session = Depends(get_db)):
    return [_publico(u) for u in db.scalars(select(Usuario).order_by(Usuario.nome))]


@usuarios.post("")
def criar(dados: NovoUsuario, _: Usuario = Depends(somente_admin), db: Session = Depends(get_db)):
    email = dados.email.lower().strip()
    if db.scalar(select(Usuario).where(Usuario.email == email)):
        raise HTTPException(400, "Já existe um usuário com este e-mail")
    u = Usuario(nome=dados.nome, email=email, senha_hash=hash_senha(dados.senha), admin=dados.admin)
    db.add(u)
    db.commit()
    return _publico(u)


class AlteraUsuario(BaseModel):
    nome: str | None = None
    admin: bool | None = None
    ativo: bool | None = None
    senha: str | None = Field(default=None, min_length=8)


@usuarios.patch("/{uid}")
def alterar(uid: int, dados: AlteraUsuario, eu_: Usuario = Depends(somente_admin), db: Session = Depends(get_db)):
    u = db.get(Usuario, uid)
    if not u:
        raise HTTPException(404, "Usuário não encontrado")
    if uid == eu_.id and (dados.ativo is False or dados.admin is False):
        raise HTTPException(400, "Você não pode desativar ou rebaixar a si mesmo")
    for campo in ("nome", "admin", "ativo"):
        v = getattr(dados, campo)
        if v is not None:
            setattr(u, campo, v)
    if dados.senha:
        u.senha_hash = hash_senha(dados.senha)
    db.commit()
    return _publico(u)
