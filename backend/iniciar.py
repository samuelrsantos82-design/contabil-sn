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


def main():
    s = get_settings()
    preparar_saida(s.data_dir)
    url = f"http://localhost:{s.port}"
    if not porta_livre(s.host, s.port):
        # Já está rodando: só abre o navegador
        webbrowser.open(url)
        return
    threading.Thread(target=lambda: (time.sleep(1.5), webbrowser.open(url)), daemon=True).start()
    import uvicorn

    from app.main import app
    uvicorn.run(app, host=s.host, port=s.port, log_level="warning", use_colors=False)


if __name__ == "__main__":
    main()
