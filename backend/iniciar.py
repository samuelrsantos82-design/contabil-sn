"""Ponto de entrada do aplicativo instalado: sobe o servidor e abre o navegador."""
import socket
import sys
import threading
import time
import webbrowser

from app.config import get_settings


def preparar_saida(pasta):
    """No .exe sem janela (PyInstaller --windowed) não existe console:
    sys.stdout/stderr são None e o uvicorn quebra ao configurar o log.
    Nesse caso as mensagens vão para o arquivo contabil.log na pasta de dados."""
    if sys.stdout is None or sys.stderr is None:
        log = open(pasta / "contabil.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = log
        if sys.stderr is None:
            sys.stderr = log


def porta_livre(host: str, porta: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex((host, porta)) != 0


def versao_em_execucao(porta: int) -> str | None:
    """Pergunta ao servidor que está na porta qual versão ele é."""
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{porta}/api/sistema/versao", timeout=3) as r:
            return json.loads(r.read()).get("versao")
    except (OSError, ValueError):
        return None


def encerrar_versao_antiga(host: str, porta: int) -> bool:
    """Fecha outro Contábil SN aberto (de outra versão) e espera a porta liberar."""
    import os
    import subprocess

    if os.name == "nt":
        subprocess.run(["taskkill", "/F", "/T", "/IM", "ContabilSN.exe", "/FI", f"PID ne {os.getpid()}"],
                       capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    for _ in range(20):
        if porta_livre(host, porta):
            return True
        time.sleep(0.5)
    return False


def main():
    from app import __version__

    s = get_settings()
    preparar_saida(s.data_dir)
    url = f"http://localhost:{s.port}"
    if not porta_livre(s.host, s.port):
        rodando = versao_em_execucao(s.port)
        if rodando == __version__:
            # A mesma versão já está aberta: só abre o navegador
            webbrowser.open(url)
            return
        # Outra versão (ex.: a antiga, antes de atualizar) ainda está aberta: fecha e sobe a nova
        print(f"Encerrando versão {rodando} para abrir a {__version__}")
        if not encerrar_versao_antiga(s.host, s.port):
            print(f"A porta {s.port} continua ocupada; abrindo o navegador mesmo assim")
            webbrowser.open(url)
            return
    threading.Thread(target=lambda: (time.sleep(1.5), webbrowser.open(url)), daemon=True).start()
    import uvicorn

    from app.main import app
    uvicorn.run(app, host=s.host, port=s.port, log_level="warning", use_colors=False)


if __name__ == "__main__":
    main()
