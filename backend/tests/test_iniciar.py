import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CODIGO = """
import sys
sys.stdout = None
sys.stderr = None
import iniciar
iniciar.main()
"""


def test_inicia_sem_console(tmp_path):
    """Simula o .exe sem janela (stdout/stderr = None), que quebrava o uvicorn."""
    env = {"CONTABIL_DATA_DIR": str(tmp_path), "CONTABIL_PORT": "8791", "PATH": "", "BROWSER": "true"}
    backend = Path(__file__).resolve().parents[1]
    p = subprocess.Popen([sys.executable, "-c", CODIGO], cwd=backend, env=env)
    try:
        for _ in range(40):
            time.sleep(0.25)
            assert p.poll() is None, "o servidor encerrou com erro"
            try:
                r = urllib.request.urlopen("http://127.0.0.1:8791/api/sistema/versao", timeout=1)
                assert r.status == 200
                return
            except OSError:
                pass
        raise AssertionError("servidor não respondeu")
    finally:
        p.terminate()
        p.wait()


def test_abre_navegador_se_mesma_versao_e_troca_se_diferente(monkeypatch):
    import iniciar
    from app import __version__

    abertos, encerrou = [], []
    monkeypatch.setattr(iniciar, "porta_livre", lambda h, p: False)
    monkeypatch.setattr(iniciar.webbrowser, "open", lambda u: abertos.append(u))
    monkeypatch.setattr(iniciar, "preparar_saida", lambda pasta: None)

    monkeypatch.setattr(iniciar, "versao_em_execucao", lambda p: __version__)
    iniciar.main()
    assert abertos and not encerrou

    # versão antiga rodando: tenta encerrar; se a porta não liberar, só abre o navegador
    monkeypatch.setattr(iniciar, "versao_em_execucao", lambda p: "0.1.2")
    monkeypatch.setattr(iniciar, "encerrar_versao_antiga", lambda h, p: encerrou.append(p) or False)
    iniciar.main()
    assert encerrou and len(abertos) == 2


def test_index_sem_cache(client):
    r = client.get("/")
    if r.status_code == 200:
        assert "no-cache" in r.headers["cache-control"]
