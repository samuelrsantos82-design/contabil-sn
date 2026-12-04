import io
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import ConfigIntegra, Empresa, NotaFiscal, utc
from ..security import decifra, usuario_atual
from ..services.certificados import contexto_ssl
from ..services.nfse_adn import ClienteADN
from ..services.nfse_parser import chave_cancelada, ler_nfse

router = APIRouter(prefix="/api", tags=["notas"], dependencies=[Depends(usuario_atual)])


def _empresa(db: Session, eid: int) -> Empresa:
    e = db.get(Empresa, eid)
    if not e:
        raise HTTPException(404, "Empresa não encontrada")
    return e


def gravar_xml(db: Session, e: Empresa, xml: str, nsu: int | None = None) -> str:
    """Grava uma NFS-e ou aplica um evento de cancelamento. Devolve o que aconteceu."""
    cancel = chave_cancelada(xml)
    if cancel:
        n = db.scalar(select(NotaFiscal).where(NotaFiscal.empresa_id == e.id, NotaFiscal.chave_acesso == cancel))
        if n:
            n.cancelada = True
            return "cancelada"
        return "ignorado"
    try:
        d = ler_nfse(xml)
    except ValueError:
        return "ignorado"
    if d.prestador_doc == e.cnpj:
        tipo = "emitida"
    elif d.tomador_doc == e.cnpj:
        tipo = "recebida"
    else:
        return "ignorado"
    existe = db.scalar(select(NotaFiscal).where(NotaFiscal.empresa_id == e.id,
                                                NotaFiscal.chave_acesso == d.chave_acesso))
    if existe:
        return "repetida"
    db.add(NotaFiscal(empresa_id=e.id, nsu=nsu, tipo=tipo, xml=xml, **d.__dict__))
    return "nova"


@router.post("/empresas/{eid}/importar-nfse")
def importar_portal(eid: int, db: Session = Depends(get_db)):
    """Busca no Portal Nacional (ADN) todos os documentos novos desde o último NSU."""
    e = _empresa(db, eid)
    # Usa o certificado da própria empresa, se houver; senão o do escritório (procuração)
    cert = e.certificado
    if cert is None:
        cfg = db.scalar(select(ConfigIntegra))
        cert = cfg.certificado if cfg else None
    if cert is None:
        raise HTTPException(400, "Cadastre o certificado do escritório em Configurações > Escritório")
    if utc(cert.validade) < datetime.now(timezone.utc):
        raise HTTPException(400, f"O certificado {cert.descricao} está vencido")
    ctx = contexto_ssl(decifra(cert.pfx_cripto), decifra(cert.senha_cripto).decode())
    cli = ClienteADN(ctx, get_settings().ambiente)
    try:
        docs, ultimo = cli.baixar_tudo(e.cnpj, e.ultimo_nsu)
    except Exception as ex:  # noqa: BLE001 - mostramos a mensagem ao usuário
        raise HTTPException(502, f"Não foi possível consultar o Portal Nacional: {ex}")
    finally:
        cli.close()
    resumo = {"nova": 0, "repetida": 0, "cancelada": 0, "ignorado": 0}
    for d in sorted(docs, key=lambda x: x.nsu):
        resumo[gravar_xml(db, e, d.xml, d.nsu)] += 1
    e.ultimo_nsu = ultimo
    e.ultima_importacao = datetime.now(timezone.utc)
    db.commit()
    return {"documentos": len(docs), "ultimo_nsu": ultimo, **resumo}


@router.post("/empresas/{eid}/importar-xml")
async def importar_arquivos(eid: int, arquivos: list[UploadFile] = File(...), db: Session = Depends(get_db)):
    """Importa XMLs de NFS-e enviados manualmente (arquivos .xml ou .zip)."""
    e = _empresa(db, eid)
    resumo = {"nova": 0, "repetida": 0, "cancelada": 0, "ignorado": 0}
    for arq in arquivos:
        conteudo = await arq.read()
        if (arq.filename or "").lower().endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
                for nome in z.namelist():
                    if nome.lower().endswith(".xml") and z.getinfo(nome).file_size < 5_000_000:
                        resumo[gravar_xml(db, e, z.read(nome).decode("utf-8", "ignore"))] += 1
        else:
            resumo[gravar_xml(db, e, conteudo.decode("utf-8", "ignore"))] += 1
    db.commit()
    return resumo


def _publica(n: NotaFiscal):
    return {c: getattr(n, c) for c in ("id", "chave_acesso", "tipo", "numero", "data_emissao", "competencia",
                                       "prestador_doc", "prestador_nome", "tomador_doc", "tomador_nome",
                                       "codigo_servico", "descricao_servico", "valor_servico", "valor_iss",
                                       "iss_retido", "valor_liquido", "cancelada", "anexo")}


@router.get("/empresas/{eid}/notas")
def listar(eid: int, competencia: str | None = None, tipo: str | None = None, db: Session = Depends(get_db)):
    q = select(NotaFiscal).where(NotaFiscal.empresa_id == eid)
    if competencia:
        ano, mes = map(int, competencia.split("-"))
        q = q.where(extract("year", NotaFiscal.competencia) == ano, extract("month", NotaFiscal.competencia) == mes)
    if tipo:
        q = q.where(NotaFiscal.tipo == tipo)
    notas = list(db.scalars(q.order_by(NotaFiscal.data_emissao.desc())))
    validas = [n for n in notas if not n.cancelada]
    return {
        "notas": [_publica(n) for n in notas],
        "totais": {
            "quantidade": len(notas),
            "canceladas": len(notas) - len(validas),
            "valor_servico": str(sum((n.valor_servico for n in validas), Decimal(0))),
            "valor_iss": str(sum((n.valor_iss for n in validas), Decimal(0))),
        },
    }


@router.get("/empresas/{eid}/competencias")
def competencias(eid: int, db: Session = Depends(get_db)):
    """Meses que têm notas, para preencher os filtros."""
    linhas = db.execute(select(NotaFiscal.competencia).where(NotaFiscal.empresa_id == eid).distinct())
    meses = sorted({c.strftime("%Y-%m") for (c,) in linhas if c}, reverse=True)
    return meses


class AlteraNota(BaseModel):
    anexo: str | None = None


@router.patch("/notas/{nid}")
def alterar_nota(nid: int, dados: AlteraNota, db: Session = Depends(get_db)):
    n = db.get(NotaFiscal, nid)
    if not n:
        raise HTTPException(404, "Nota não encontrada")
    if dados.anexo not in (None, "I", "II", "III", "IV", "V"):
        raise HTTPException(400, "Anexo inválido")
    n.anexo = dados.anexo
    db.commit()
    return _publica(n)


@router.get("/notas/{nid}/xml")
def baixar_xml(nid: int, db: Session = Depends(get_db)):
    n = db.get(NotaFiscal, nid)
    if not n:
        raise HTTPException(404, "Nota não encontrada")
    return Response(n.xml, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="NFSe_{n.chave_acesso}.xml"'})
