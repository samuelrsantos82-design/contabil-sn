import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .db import init_db
from .routers import analise, apuracao, auth, contadores, certificados, cnae, empresas, esteira, notas, sistema, esocial, tomadores, radar_pgdas, consumo_api, trabalhista, defis, tabelas_calculo, folha, servicos, ctribnac, apuracao_automatica, plano_contas, contabil, pagamentos_ecac


def pasta_static() -> Path:
    # Quando empacotado com PyInstaller os arquivos ficam em sys._MEIPASS
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    for p in (base / "static", base / "app" / "static"):
        if p.exists():
            return p
    return Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    from .config import get_settings
    from .services import apuracao_automatica as robo
    if get_settings().agendador:
        robo.iniciar_agendador()
    yield
    robo.parar_agendador()


app = FastAPI(title="Contábil SN", version=__version__, lifespan=lifespan)
for r in (auth.router, auth.usuarios, certificados.router, empresas.router, notas.router,
          apuracao.router, esteira.router, cnae.router, sistema.router, esocial.router, analise.router, contadores.router,
          tomadores.router, radar_pgdas.router, consumo_api.router, folha.router, trabalhista.router, defis.router, tabelas_calculo.router, servicos.router, ctribnac.router,
          apuracao_automatica.router, plano_contas.router, contabil.router, pagamentos_ecac.router):
    app.include_router(r)


@app.exception_handler(ValueError)
async def erro_valor(_: Request, exc: ValueError):
    return JSONResponse({"detail": str(exc)}, status_code=400)


STATIC = pasta_static()
if (STATIC / "assets").exists():
    app.mount("/assets", StaticFiles(directory=STATIC / "assets"), name="assets")


@app.get("/{caminho:path}", include_in_schema=False)
def spa(caminho: str):
    """Entrega a interface (React). Qualquer rota que não seja /api cai no index.html."""
    if caminho.startswith("api/"):
        return JSONResponse({"detail": "Não encontrado"}, status_code=404)
    arquivo = STATIC / caminho
    if caminho and arquivo.is_file() and STATIC in arquivo.resolve().parents:
        return FileResponse(arquivo)
    index = STATIC / "index.html"
    if index.exists():
        # Sem cache: depois de atualizar, o navegador sempre pega a tela nova
        return FileResponse(index, headers={"Cache-Control": "no-cache, no-store, must-revalidate"})
    return JSONResponse({"detail": "Interface não compilada. Rode o build do frontend."}, status_code=503)
