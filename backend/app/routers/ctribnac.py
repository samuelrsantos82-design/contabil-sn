"""v0.19.1: Cadastros > cTribNac da NFS-e (tabela oficial de códigos de tributação nacional)."""
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import CTribNac, NotaFiscal, Servico
from ..security import usuario_atual
from ..services import ctribnac
from ..services.servicos import sincronizar_descricoes

router = APIRouter(prefix="/api/ctribnac", tags=["ctribnac"], dependencies=[Depends(usuario_atual)])


@router.get("")
def listar(busca: str | None = None, db: Session = Depends(get_db)):
    q = select(CTribNac).order_by(CTribNac.codigo)
    b = " ".join((busca or "").split())
    if b:
        digitos = "".join(ch for ch in b if ch.isdigit())
        conds = [CTribNac.descricao.ilike(f"%{b}%")]
        if digitos and len(digitos) == len(b.replace(".", "").replace(" ", "")):
            conds.append(CTribNac.codigo.startswith(digitos))
        q = q.where(or_(*conds))
    em_uso = {c for c in db.scalars(select(Servico.codigo_tributacao))}
    notas: dict[str, int] = {}
    for cod, n in db.execute(select(NotaFiscal.codigo_servico, func.count(NotaFiscal.id))
                             .where(NotaFiscal.codigo_servico.is_not(None)).group_by(NotaFiscal.codigo_servico)):
        c = ctribnac.normalizar(cod)
        if c:
            notas[c] = notas.get(c, 0) + n
    itens = [ctribnac.publico(c) | {"servico_cadastrado": c.codigo in em_uso, "notas": notas.get(c.codigo, 0)}
             for c in db.scalars(q)]
    return {"itens": itens, "total": db.scalar(select(func.count(CTribNac.codigo))) or 0,
            "importados": db.scalar(select(func.count(CTribNac.codigo)).where(CTribNac.origem == "importada")) or 0}


@router.get("/{codigo}")
def consultar(codigo: str, db: Session = Depends(get_db)):
    cod = ctribnac.normalizar(codigo)
    c = db.get(CTribNac, cod) if cod else None
    if not c:
        raise HTTPException(404, "Código não encontrado na tabela cTribNac da NFS-e")
    return ctribnac.publico(c)


@router.post("/importar")
async def importar(arquivo: UploadFile = File(...), db: Session = Depends(get_db)):
    """Importa a planilha oficial (xlsx ou csv). Atualiza as descrições e cadastra os códigos novos."""
    conteudo = await arquivo.read()
    if len(conteudo) > 20_000_000:
        raise HTTPException(400, "Arquivo muito grande")
    try:
        itens = ctribnac.ler_planilha(arquivo.filename or "", conteudo)
    except Exception as e:  # planilha corrompida ou formato desconhecido
        raise HTTPException(400, f"Não foi possível ler a planilha: {e}") from e
    if not itens:
        raise HTTPException(400, "Nenhum código de 6 dígitos (ex.: 01.07.01) com descrição foi encontrado na planilha")
    r = ctribnac.importar(db, itens)
    r["servicos_atualizados"] = sincronizar_descricoes(db)
    db.commit()
    return r
