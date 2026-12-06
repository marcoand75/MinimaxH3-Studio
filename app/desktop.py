"""App desktop nativa: finestra Windows reale che incapsula orchestratore + UI.

Avvia uvicorn in un thread su una porta libera (8000 -> 8001 -> ...), attende
che il server risponda su /health, poi apre una finestra nativa (WebView2) con
la Web UI. Nessun browser esterno, nessuna console.

Uso:
    python -m app.desktop
    pythonw -m app.desktop      (senza console)
"""

import socket
import sys
import threading
import time
from typing import Optional

import httpx
import uvicorn

from app.main import app


def find_free_port(start: int = 8000, span: int = 50) -> int:
    """Prima porta libera a partire da `start`."""
    for port in range(start, start + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


def wait_ready(port: int, timeout: float = 60.0) -> bool:
    url = f"http://127.0.0.1:{port}/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=1.0).status_code == 200:
                return True
        except Exception:
            time.sleep(0.4)
    return False


def main(argv: Optional[list] = None) -> int:
    port = find_free_port()
    print(f"[desktop] avvio orchestratore su 127.0.0.1:{port}", flush=True)

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    if not wait_ready(port):
        print("[desktop] server non raggiungibile", flush=True)
        return 1

    try:
        import webview  # pywebview
    except ImportError:
        print("[desktop] pywebview non installato: eseguire 'pip install pywebview'", flush=True)
        return 1

    webview.create_window(
        "MiniMax H3 Studio",
        f"http://127.0.0.1:{port}",
        width=1280,
        height=860,
        min_size=(1024, 700),
        background_color="#0f172a",
    )
    webview.start()
    return 0


if __name__ == "__main__":
    sys.exit(main())