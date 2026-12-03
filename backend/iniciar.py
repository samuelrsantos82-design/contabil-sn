"""Ponto de entrada do aplicativo instalado: sobe o servidor e abre o navegador."""
import socket
import threading
import time
import webbrowser

import uvicorn

from app.config import get_settings


def porta_livre(host: str, porta: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex((host, porta)) != 0


def main():
    s = get_settings()
    url = f"http://localhost:{s.port}"
    if not porta_livre(s.host, s.port):
        # Já está rodando: só abre o navegador
        webbrowser.open(url)
        return
    threading.Thread(target=lambda: (time.sleep(1.5), webbrowser.open(url)), daemon=True).start()
    from app.main import app
    uvicorn.run(app, host=s.host, port=s.port, log_level="warning")


if __name__ == "__main__":
    main()
