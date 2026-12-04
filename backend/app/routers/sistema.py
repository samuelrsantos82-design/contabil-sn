import re

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__
from ..config import get_settings
from ..db import get_db
from ..models import Certificado, ConfigIntegra
from ..security import cifra, somente_admin, usuario_atual

router = APIRouter(prefix="/api/sistema", tags=["sistema"])


@router.get("/versao")
def versao():
    return {"versao": __version__, "ambiente": get_settings().ambiente}


def _tupla(v: str):
    return tuple(int(x) for x in re.findall(r"\d+", v)[:3])


@router.get("/atualizacao", dependencies=[Depends(usuario_atual)])
def verificar_atualizacao():
    """Consulta a última versão publicada (GitHub Releases) e diz se há atualização."""
    url = get_settings().update_url
    if not url:
        return {"disponivel": False, "versao_atual": __version__, "motivo": "Atualização automática não configurada"}
    try:
        r = httpx.get(url, timeout=10, headers={"Accept": "application/vnd.github+json"})
        r.raise_for_status()
        js = r.json()
    except Exception as ex:  # noqa: BLE001
        return {"disponivel": False, "versao_atual": __version__, "motivo": f"Sem conexão: {ex}"}
    ultima = js.get("tag_name", "").lstrip("v")
    instalador = next((a["browser_download_url"] for a in js.get("assets", [])
                       if a.get("name", "").lower().endswith(".exe")), js.get("html_url"))
    return {"disponivel": _tupla(ultima) > _tupla(__version__), "versao_atual": __version__,
            "versao_nova": ultima, "notas": js.get("body", ""), "download": instalador}


class DadosIntegra(BaseModel):
    cnpj_contratante: str
    consumer_key: str | None = None
    consumer_secret: str | None = None
    certificado_id: int | None = None
    modo_teste: bool = True


@router.get("/integra-contador", dependencies=[Depends(somente_admin)])
def ver_integra(db: Session = Depends(get_db)):
    cfg = db.scalar(select(ConfigIntegra))
    if not cfg:
        return None
    return {"cnpj_contratante": cfg.cnpj_contratante, "certificado_id": cfg.certificado_id,
            "modo_teste": cfg.modo_teste, "credenciais_salvas": bool(cfg.consumer_key_cripto)}


@router.put("/integra-contador", dependencies=[Depends(somente_admin)])
def salvar_integra(dados: DadosIntegra, db: Session = Depends(get_db)):
    cnpj = re.sub(r"\D", "", dados.cnpj_contratante)
    if len(cnpj) != 14:
        raise HTTPException(400, "CNPJ do contratante inválido")
    if dados.certificado_id and not db.get(Certificado, dados.certificado_id):
        raise HTTPException(400, "Certificado não encontrado")
    cfg = db.scalar(select(ConfigIntegra))
    if not cfg:
        cfg = ConfigIntegra(cnpj_contratante=cnpj, consumer_key_cripto=b"", consumer_secret_cripto=b"")
        db.add(cfg)
    cfg.cnpj_contratante = cnpj
    cfg.certificado_id = dados.certificado_id
    cfg.modo_teste = dados.modo_teste
    # Os segredos só são trocados quando informados (a tela nunca os exibe de volta)
    from ..services.integra_contador import limpa_credencial
    if limpa_credencial(dados.consumer_key):
        cfg.consumer_key_cripto = cifra(limpa_credencial(dados.consumer_key))
    if limpa_credencial(dados.consumer_secret):
        cfg.consumer_secret_cripto = cifra(limpa_credencial(dados.consumer_secret))
    db.commit()
    return ver_integra(db)


@router.post("/integra-contador/testar", dependencies=[Depends(somente_admin)])
def testar_integra(db: Session = Depends(get_db)):
    """Testa só a autenticação no SERPRO (não tem custo de consulta)."""
    from .apuracao import cliente_integra
    from ..services.integra_contador import ErroIntegra
    cli = cliente_integra(db)
    try:
        cli.autenticar()
    except ErroIntegra as ex:
        raise HTTPException(400, str(ex))
    except Exception as ex:  # noqa: BLE001
        raise HTTPException(502, f"Não foi possível conectar ao SERPRO: {ex}")
    return {"ok": True, "modo_teste": cli.modo_teste}


# ---- Analista (IA) - Google Gemini ----
class DadosAnalista(BaseModel):
    api_key: str | None = None
    modelo: str | None = None
    remover: bool = False


@router.get("/analista", dependencies=[Depends(somente_admin)])
def ver_analista(db: Session = Depends(get_db)):
    from ..services import analista, configuracoes
    chave = configuracoes.ler(db, "gemini_api_key")
    return {"configurado": bool(chave), "final": chave[-4:] if chave else None,
            "modelo": configuracoes.ler(db, "gemini_modelo") or analista.MODELO_PADRAO,
            "modelo_padrao": analista.MODELO_PADRAO}


@router.put("/analista", dependencies=[Depends(somente_admin)])
def salvar_analista(dados: DadosAnalista, db: Session = Depends(get_db)):
    from ..services import analista, configuracoes
    if dados.remover:
        configuracoes.gravar(db, "gemini_api_key", None)
    elif dados.api_key:
        configuracoes.gravar(db, "gemini_api_key", dados.api_key.strip())
    if dados.modelo is not None:
        m = dados.modelo.strip()
        configuracoes.gravar(db, "gemini_modelo", None if m in ("", analista.MODELO_PADRAO) else m)
    db.commit()
    return ver_analista(db)
