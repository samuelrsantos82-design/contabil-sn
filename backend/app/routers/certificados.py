from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Certificado, utc
from ..security import cifra, usuario_atual
from ..services.certificados import info_pfx

router = APIRouter(prefix="/api/certificados", tags=["certificados"], dependencies=[Depends(usuario_atual)])


def _publico(c: Certificado):
    return {"id": c.id, "descricao": c.descricao, "titular": c.titular, "documento": c.documento,
            "validade": utc(c.validade).isoformat()}


@router.get("")
def listar(db: Session = Depends(get_db)):
    return [_publico(c) for c in db.scalars(select(Certificado).order_by(Certificado.descricao))]


@router.post("")
async def enviar(arquivo: UploadFile = File(...), senha: str = Form(...), descricao: str = Form(""),
                 db: Session = Depends(get_db)):
    pfx = await arquivo.read()
    if len(pfx) > 50_000:
        raise HTTPException(400, "Arquivo grande demais para um certificado A1")
    try:
        info = info_pfx(pfx, senha)
    except ValueError as e:
        raise HTTPException(400, str(e))
    c = Certificado(descricao=descricao or info.titular, titular=info.titular, documento=info.documento,
                    validade=info.validade, pfx_cripto=cifra(pfx), senha_cripto=cifra(senha))
    db.add(c)
    db.commit()
    return _publico(c)


@router.delete("/{cid}")
def remover(cid: int, db: Session = Depends(get_db)):
    c = db.get(Certificado, cid)
    if not c:
        raise HTTPException(404, "Certificado não encontrado")
    db.delete(c)
    db.commit()
    return {"ok": True}
