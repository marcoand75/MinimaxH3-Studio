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
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

import httpx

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
    <a class="row primary" href="/menu/start"><span class="ico">&#9654;</span> Inizia</a>
    <a class="row" href="/menu/manage"><span class="ico">&#9881;</span> Configura / Gestisci</a>
  </div>
  <div class="hint">Inizia: flusso guidato in 5 passaggi.<br>
    Configura: motore, modelli, regole di generazione e setup.</div>
</div></body></html>"""


def find_free_port(start: int = 8000, span: int = 50) -> int:
    """Prima porta libera reale su loopback.

    NB: senza SO_REUSEADDR — su Windows quell'opzione permette di "rubare"
    una porta già occupata da un altro socket SO_REUSEADDR (uvicorn), il che
    farebbe fallire il bind successivo con WinError 10048.
    """
    for port in range(start, start + span):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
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


def _ensure_streams() -> None:
    """pythonw (finestra nativa senza console) ha sys.stdout/stderr = None:
    senza questo, print() e il formatter di uvicorn (isatty()) crashano."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _single_instance(lock_path: Path):
    """Lock esclusivo: una sola finestra nativa per volta.

    Due istanze WebView2 condividono il profilo utente Edge e la seconda
    fallisce con E_ABORT (finestra nera/vuota). Ritorna il fd del lock,
    oppure None se un'istanza è già attiva (lock stantio recuperato).
    """
    for attempt in range(2):
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
            os.write(fd, str(os.getpid()).encode())
            return fd
        except FileExistsError:
            try:
                other = int(lock_path.read_text().strip() or "0")
            except (ValueError, OSError):
                other = 0
            if other and _pid_alive(other):
                return None
            try:
                lock_path.unlink()
            except OSError:
                return None
    return None


def _kill_on_job_close(proc: subprocess.Popen) -> None:
    """Job Object KILL_ON_JOB_CLOSE sul sottoprocesso: se il launcher muore
    (crash o kill), anche uvicorn termina — niente processi orfani sulle porte."""
    if os.name != "nt":
        return
    try:
        import ctypes

        from app.supervisor import (
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE,
            JobObjectExtendedLimitInformation,
            JOBOBJECT_EXTENDED_LIMIT_INFORMATION,
        )

        kernel32 = ctypes.windll.kernel32
        job = kernel32.CreateJobObjectW(None, None)
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        kernel32.AssignProcessToJobObject(job, int(proc._handle))
    except Exception:
        pass


def _start_server_process(port: int) -> subprocess.Popen:
    """Avvia uvicorn in un SOTTOPROCESSO separato.

    Nel thread del processo pywebview il server ascolta ma non risponde:
    il message loop COM/GUI blocca l'esecuzione del thread Python
    (verificato: stesso codice in thread senza pywebview -> health 200).
    """
    root = Path(__file__).parent.parent
    py = Path(sys.executable)
    if os.name == "nt" and py.name.lower().startswith("pythonw"):
        # pythonw è GUI subsystem: per il figlio usiamo il python console
        py = py.with_name("python.exe")
    if not py.exists():
        py = Path(sys.executable)
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    proc = subprocess.Popen(
        [str(py), "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(root),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        creationflags=creationflags,
    )
    _kill_on_job_close(proc)
    return proc


def main(argv: Optional[list] = None) -> int:
    _ensure_streams()

    # lock single-instance (evita conflitti WebView2 tra finestre)
    lock_path = Path(__file__).parent.parent / "runtime" / "desktop.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_fd = _single_instance(lock_path)
    if lock_fd is None:
        try:
            other = int(lock_path.read_text().strip() or "0")
        except (ValueError, OSError):
            other = 0
        print(f"[desktop] istanza già attiva (PID {other or '?'}): uscita", flush=True)
        return 0

    def _release_lock():
        try:
            os.close(lock_fd)
        except OSError:
            pass
        try:
            lock_path.unlink()
        except OSError:
            pass

    server_proc = None
    try:
        port = find_free_port()
        print(f"[desktop] server su 127.0.0.1:{port}", flush=True)
        server_proc = _start_server_process(port)

        if not wait_ready(port):
            print("[desktop] server non raggiungibile entro 90 s", flush=True)
            return 1

        try:
            import webview  # pywebview
        except ImportError:
            print("[desktop] pywebview non installato: pip install pywebview", flush=True)
            return 1

        # 1) Unica finestra: parte con lo splash HTML, poi carica il menu
        #    (route servite da app/main.py) e da lì la Web UI con ?mode=... .
        #    NB: distruggere/ricreare finestre rompe WebView2 (E_ABORT) e
        #    window.close() da JS è ignorato, quindi si riusa la stessa finestra.
        menu_url = f"http://127.0.0.1:{port}/menu"

        def _open_menu(win, delay: float = 2.2):
            time.sleep(delay)
            print("[desktop] splash chiusa: apertura menu", flush=True)
            try:
                # NB: da questo thread SOLO load_url — restore()/on_top manipolano
                # la finestra fuori dal message loop COM/GUI e bloccano pywebview
                # (finestra "Non risponde" e processo launcher che muore).
                win.load_url(menu_url)
            except Exception as e:
                print(f"[desktop] caricamento menu fallito: {e}", flush=True)

        window = webview.create_window(
            "MiniMax H3 Studio",
            html=SPLASH_HTML,
            width=1180,
            height=800,
            resizable=True,
            min_size=(960, 640),
            background_color="#0b1020",
        )

        def _log_shown():
            print("[desktop] finestra mostrata", flush=True)

        def _log_loaded():
            print("[desktop] pagina caricata", flush=True)

        def _log_closed():
            print("[desktop] finestra chiusa dall'utente", flush=True)

        try:
            window.events.shown += _log_shown
            window.events.loaded += _log_loaded
            window.events.closed += _log_closed
        except Exception:
            pass

        webview.start(_open_menu, (window,))
        print("[desktop] arresto", flush=True)
        return 0
    finally:
        if server_proc is not None and server_proc.poll() is None:
            try:
                server_proc.terminate()
                server_proc.wait(timeout=5)
            except Exception:
                try:
                    server_proc.kill()
                except Exception:
                    pass
        _release_lock()


if __name__ == "__main__":
    sys.exit(main())