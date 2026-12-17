"""v0.15.0: configurações do e-Social (Configurações > e-Social).

- ambiente: 1 Produção | 2 Produção restrita (testes, os dados não valem). Vai no tpAmb
  dos eventos e escolhe os endereços do webservice.
- certificado_id: certificado A1 do escritório usado para transmitir (procurador com
  procuração eletrônica para o e-Social). Sem escolha, usa o do Integra Contador.
- usar_cert_empresa: quando a empresa tem certificado próprio, transmite com ele.

O transmissor (ideTransmissor do lote) é sempre o titular do certificado da conexão.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import Certificado, ConfigIntegra, Empresa, utc
from . import configuracoes

CHAVE_AMBIENTE = "esocial_ambiente"
CHAVE_CERTIFICADO = "esocial_certificado_id"
CHAVE_CERT_EMPRESA = "esocial_usar_cert_empresa"


def ambiente(db: Session) -> int:
    v = configuracoes.ler(db, CHAVE_AMBIENTE)
    if v in ("1", "2"):
        return int(v)
    return 2 if get_settings().ambiente == "homologacao" else 1


def ambiente_nome(amb: int) -> str:
    return "Produção restrita" if amb == 2 else "Produção"


def certificado_escritorio(db: Session) -> Certificado | None:
    v = configuracoes.ler(db, CHAVE_CERTIFICADO)
    if v and v.isdigit():
        c = db.get(Certificado, int(v))
        if c:
            return c
    cfg = db.scalar(select(ConfigIntegra))
    return cfg.certificado if cfg else None


def usar_cert_empresa(db: Session) -> bool:
    return configuracoes.ler(db, CHAVE_CERT_EMPRESA) != "0"


def certificado(db: Session, e: Empresa) -> Certificado | None:
    """Certificado que assina e transmite os eventos da empresa."""
    if e.certificado is not None and usar_cert_empresa(db):
        return e.certificado
    return certificado_escritorio(db)


def certificado_valido(c: Certificado | None) -> bool:
    return c is not None and utc(c.validade) >= datetime.now(timezone.utc)


def ler(db: Session) -> dict:
    c = certificado_escritorio(db)
    return {"ambiente": ambiente(db), "ambiente_nome": ambiente_nome(ambiente(db)),
            "certificado_id": c.id if c else None, "certificado": c.descricao if c else None,
            "transmissor": c.documento if c else None, "transmissor_nome": c.titular if c else None,
            "certificado_validade": utc(c.validade) if c else None,
            "usar_cert_empresa": usar_cert_empresa(db)}


def gravar(db: Session, amb: int, certificado_id: int | None, usar_empresa: bool):
    configuracoes.gravar(db, CHAVE_AMBIENTE, str(2 if amb == 2 else 1))
    configuracoes.gravar(db, CHAVE_CERTIFICADO, str(certificado_id) if certificado_id else None)
    configuracoes.gravar(db, CHAVE_CERT_EMPRESA, "1" if usar_empresa else "0")
