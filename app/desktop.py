"""App desktop nativa: splash screen + menu (Inizia / Configura) + finestra Studio.

Flusso:
  1. avvia uvicorn in un thread su una porta libera (8000 -> 8001 -> ...);
  2. attende la readiness su /health;
  3. splash screen con logo + nome app (finestra dedicata);
  4. menu principale: "Inizia" (Studio) o "Configura/Gestisci" (pannelli
     motore, modelli, setup);
  5. la finestra principale carica la Web UI con il parametro ?mode=start|manage.

Uso:
    pythonw -m app.desktop      (senza console)
"""

import os
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Optional

import httpx
import uvicorn

from app.main import app

LOGO_SVG = """
<svg width="96" height="96" viewBox="0 0 96 96" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#4f46e5"/>
      <stop offset="100%" stop-color="#7c3aed"/>
    </linearGradient>
  </defs>
  <rect x="8" y="8" width="80" height="80" rx="20" fill="url(#g)"/>
  <rect x="26" y="26" width="44" height="44" rx="10" fill="#ffffff" opacity="0.92"/>
  <path d="M38 62 L48 34 L58 62" stroke="#4f46e5" stroke-width="5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>
  <circle cx="48" cy="66" r="3.5" fill="#ec4899"/>
</svg>
"""

SPLASH_HTML = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>MiniMax H3 Studio</title>
<style>
  html,body {{ height:100%; margin:0; display:flex; align-items:center; justify-content:center;
    font-family:"Segoe UI",system-ui,sans-serif; background:#0b1020; color:#eef1fa; }}
  .box {{ text-align:center; }}
  .title {{ font-size:22px; font-weight:700; margin-top:18px; letter-spacing:.2px; }}
  .sub {{ font-size:12px; color:#8a92b8; margin-top:6px; }}
  .bar {{ width:220px; height:4px; border-radius:99px; background:#1a2138; margin:22px auto 0; overflow:hidden; }}
  .bar > div {{ height:100%; width:35%; border-radius:99px;
    background:linear-gradient(90deg,#4f46e5,#7c3aed,#38bdf8); animation:slide 1.1s ease-in-out infinite; }}
  @keyframes slide {{ 0%{{transform:translateX(-100%)}} 100%{{transform:translateX(320%)}} }}
  @media (prefers-reduced-motion: reduce) {{ .bar > div {{ animation:none; width:100%; }} }}
</style></head>
<body><div class="box">
  {LOGO_SVG}
  <div class="title">MiniMax H3 Studio</div>
  <div class="sub">Reference-to-Video &middot; Audio Stereo</div>
  <div class="bar"><div></div></div>
</div></body></html>"""

MENU_HTML = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>MiniMax H3 Studio</title>
<style>
  html,body {{ height:100%; margin:0; display:flex; align-items:center; justify-content:center;
    font-family:"Segoe UI",system-ui,sans-serif; background:#0b1020; color:#eef1fa; }}
  .card {{ width:420px; background:#121830; border:1px solid #2a3352; border-radius:18px;
    padding:28px; box-shadow:0 20px 60px -20px rgba(0,0,0,.8); text-align:center; }}
  .row {{ display:flex; align-items:center; gap:10px; width:100%; padding:12px 14px; margin-top:10px;
    border-radius:12px; border:1px solid #2a3352; background:#1a2138; color:#eef1fa;
    font-size:14px; font-weight:600; cursor:pointer; transition:filter .15s; }}
  .row:hover {{ filter:brightness(1.12); }}
  .row.primary {{ background:linear-gradient(135deg,#4f46e5,#7c3aed); border-color:transparent; }}
  .row .ico {{ font-size:18px; }}
  .hint {{ font-size:11px; color:#8a92b8; margin-top:14px; line-height:1.5; }}
  a {{ color:inherit; text-decoration:none; }}
</style></head>
<body><div class="card">
  {LOGO_SVG}
  <div style="font-size:20px;font-weight:700;margin-top:14px;">MiniMax H3 Studio</div>
  <div style="font-size:12px;color:#8a92b8;margin-top:4px;">Reference-to-Video &middot; Audio Stereo</div>
  <div style="margin-top:20px;">
    <a class="row primary" href="START"><span class="ico">&#9654;</span> Inizia</a>
    <a class="row" href="MANAGE"><span class="ico">&#9881;</span> Configura / Gestisci</a>
  </div>
  <div class="hint">Inizia: flusso guidato in 5 passaggi.<br>
    Configura: motore, modelli, regole di generazione e setup.</div>
</div></body></html>"""


def find_free_port(start: int = 8000, span: int = 50) -> int:
    for port in range(start, start + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return start


def wait_ready(port: int, timeout: float = 90.0) -> bool:
    url = f"http://127.0.0.1:{port}/health"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=1.0).status_code == 200:
                return True
        except Exception:
            time.sleep(0.3)
    return False


def _menu_router(port: int):
    """Reindirizza le scelte del menu alla Web UI con il parametro mode."""
    import asyncio

    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse, RedirectResponse

    menu_app = FastAPI()

    @menu_app.get("/menu", response_class=HTMLResponse)
    async def menu() -> HTMLResponse:
        return HTMLResponse(MENU_HTML)

    @menu_app.get("/menu/start")
    async def menu_start():
        return RedirectResponse(f"http://127.0.0.1:{port}/?mode=start")

    @menu_app.get("/menu/manage")
    async def menu_manage():
        return RedirectResponse(f"http://127.0.0.1:{port}/?mode=manage")

    return menu_app


def main(argv: Optional[list] = None) -> int:
    port = find_free_port()
    print(f"[desktop] orchestratore su 127.0.0.1:{port}", flush=True)

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()

    if not wait_ready(port):
        print("[desktop] server non raggiungibile", flush=True)
        return 1

    try:
        import webview  # pywebview
    except ImportError:
        print("[desktop] pywebview non installato: pip install pywebview", flush=True)
        return 1

    # 1) Splash
    splash = webview.create_window(
        "MiniMax H3 Studio", html=SPLASH_HTML, width=460, height=380, resizable=False, frameless=True
    )
    webview.start()
    menu_url = f"http://127.0.0.1:{port}/menu"

    # 2) Menu Inizia / Configura
    webview.create_window(
        "MiniMax H3 Studio", menu_url, width=520, height=520, resizable=False, background_color="#0b1020"
    )
    webview.start()
    return 0


if __name__ == "__main__":
    sys.exit(main())