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
<svg width="88" height="88" viewBox="0 0 128 128" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="h3bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#0f131c"/>
      <stop offset="100%" stop-color="#161b28"/>
    </linearGradient>
    <linearGradient id="h3grad" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#6366f1"/>
      <stop offset="100%" stop-color="#06b6d4"/>
    </linearGradient>
  </defs>
  <rect x="6" y="6" width="116" height="116" rx="28" fill="url(#h3bg)" stroke="url(#h3grad)" stroke-width="5"/>
  <rect x="16" y="16" width="96" height="96" rx="20" fill="url(#h3grad)" opacity="0.14"/>
  <path d="M30 42 V86 M30 64 H56 M56 42 V86" stroke="#f1f5f9" stroke-width="10" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
  <path d="M70 44 H92 C98 44 100 54 92 59 L82 64 L93 69 C101 74 99 86 90 86 H70" stroke="url(#h3grad)" stroke-width="10" stroke-linecap="round" stroke-linejoin="round" fill="none"/>
  <circle cx="100" cy="28" r="6" fill="#06b6d4"/>
</svg>
"""

def _app_version() -> str:
    try:
        v = (Path(__file__).parent.parent / "VERSION").read_text(encoding="utf-8").strip()
        if v:
            return v
    except OSError:
        pass
    return "1.2.0"

_APP_VER = _app_version()
_ICON_ICO = Path(__file__).parent / "ui" / "static" / "icon.ico"

# Splash e menu: stessi token del design system dell'app (dark-first).
# Stringa semplice (non f-string): le graffe del CSS restano singole.
SPLASH_CSS = """
  :root {
    --bg-canvas:#0e121a; --bg-surface-1:#141a26; --bg-surface-2:#1a2130; --bg-surface-3:#232c40;
    --border-default:rgba(148,163,184,.26); --text-primary:#f1f5f9; --text-secondary:#94a3b8;
    --text-muted:#64748b; --accent-primary:#6366f1; --accent-cyan:#06b6d4;
    --accent-grad:linear-gradient(135deg,#6366f1 0%,#06b6d4 100%);
    --radius-lg:14px; --radius-pill:9999px; --shadow-card:0 6px 22px -6px rgba(0,0,0,.55);
    --text-on-accent:#ffffff; --shadow-glow:0 0 22px -4px rgba(99,102,241,.45);
    --accent-cyan-soft:rgba(6,182,212,.12); --accent-cyan-line:rgba(6,182,212,.22);
    --font-sans:"Inter","Segoe UI",system-ui,sans-serif;
    --font-mono:"JetBrains Mono","Fira Code",ui-monospace,monospace;
    --fs-scale:1;
    --fs-2xs:calc(10px * var(--fs-scale));
    --fs-xs:calc(11px * var(--fs-scale));
    --fs-sm:calc(12px * var(--fs-scale));
    --fs-md:calc(13px * var(--fs-scale));
    --fs-lg:calc(14.5px * var(--fs-scale));
    --fs-xl:calc(17px * var(--fs-scale));
  }
  [data-theme="light"] {
    --bg-canvas:#f4f6fa; --bg-surface-1:#ffffff; --bg-surface-2:#eef2f7; --bg-surface-3:#e2e8f0;
    --border-default:rgba(15,23,42,.16); --text-primary:#0f172a; --text-secondary:#475569;
    --text-muted:#64748b; --accent-primary:#4f46e5; --accent-cyan:#0891b2;
    --shadow-card:0 6px 22px -6px rgba(15,23,42,.18);
    --shadow-glow:0 8px 20px -6px rgba(79,70,229,.32);
    --accent-cyan-soft:rgba(8,145,178,.10); --accent-cyan-line:rgba(8,145,178,.20);
  }
  * { box-sizing:border-box; }
  html,body { height:100%; margin:0; display:flex; align-items:center; justify-content:center;
    font-family:var(--font-sans); background:var(--bg-canvas); color:var(--text-primary); }
  .box { text-align:center; padding:32px; }
  .title { font-size:var(--fs-xl); font-weight:800; margin-top:14px; letter-spacing:.01em; }
  .sub { font-size:var(--fs-sm); color:var(--text-secondary); margin-top:4px; }
  .ver { display:inline-block; margin-top:10px; padding:2px 9px; border-radius:var(--radius-pill);
    font-family:var(--font-mono); font-size:var(--fs-2xs); color:var(--accent-cyan);
    background:var(--accent-cyan-soft); border:1px solid var(--accent-cyan-line); }
  .bar { width:240px; height:4px; border-radius:99px; background:var(--bg-surface-3); margin:20px auto 0; overflow:hidden; }
  .bar > div { height:100%; width:38%; border-radius:99px; background:var(--accent-grad);
    animation:slide 1.1s ease-in-out infinite; }
  .status { font-size:var(--fs-2xs); color:var(--text-muted); margin-top:10px; font-family:var(--font-mono); }
  @keyframes slide { 0%{transform:translateX(-110%)} 100%{transform:translateX(300%)} }
  @media (prefers-reduced-motion: reduce) { .bar > div { animation:none; width:100%; } }
"""

SPLASH_HTML = f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8"><title>MiniMax H3 Studio</title>
<style>{SPLASH_CSS}</style></head>
<body><div class="box">
  {LOGO_SVG}
  <div class="title">MiniMax H3 Studio</div>
  <div class="sub">Reference-to-Video &middot; Audio Stereo</div>
  <div class="ver">v{_APP_VER}</div>
  <div class="bar"><div></div></div>
  <div class="status">Avvio servizi locali &amp; motore...</div>
</div>
<script>
(function(){{
  try {{
    var th = localStorage.getItem('h3-theme') || 'dark';
    document.documentElement.setAttribute('data-theme', th);
    if (localStorage.getItem('h3-lang') === 'en') {{
      document.documentElement.lang = 'en';
      var st = document.querySelector('.status');
      if (st) st.textContent = 'Starting local services & engine...';
    }}
  }} catch(e) {{}}
}})();
</script></body></html>"""

MENU_HTML = f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8"><title>MiniMax H3 Studio</title>
<link rel="icon" type="image/svg+xml" href="/static/icon.svg" />
<style>{SPLASH_CSS}
  .card {{ width:440px; max-width:92vw; background:var(--bg-surface-1);
    border:1px solid var(--border-default); border-radius:var(--radius-lg); padding:28px;
    box-shadow:var(--shadow-card); text-align:center; position:relative; overflow:hidden; }}
  .card::before {{ content:""; position:absolute; left:0; right:0; top:0; height:2px;
    background:var(--accent-grad); }}
  .actions {{ margin-top:20px; display:flex; flex-direction:column; gap:10px; }}
  .row {{ display:flex; align-items:center; justify-content:center; gap:10px; width:100%; height:44px;
    border-radius:10px; border:1px solid var(--border-default); background:var(--bg-surface-3);
    color:var(--text-primary); font-size:var(--fs-md); font-weight:700; cursor:pointer;
    transition:transform .12s ease, filter .15s, border-color .15s; text-decoration:none; }}
  .row:hover {{ filter:brightness(1.12); border-color:var(--accent-primary); transform:translateY(-1px); }}
  .row:active {{ transform:translateY(0); }}
  .row.primary {{ background:var(--accent-grad); border-color:transparent; color:var(--text-on-accent);
    box-shadow:var(--shadow-glow); }}
  .hint {{ font-size:var(--fs-xs); color:var(--text-secondary); margin-top:16px; line-height:1.55; }}
  @media (prefers-reduced-motion: reduce) {{
    .row {{ transition:none }} .row:hover {{ transform:none; filter:none }}
  }}
</style></head>
<body><div class="card">
  {LOGO_SVG}
  <div class="title">MiniMax H3 Studio</div>
  <div class="sub">Reference-to-Video &middot; Audio Stereo</div>
  <div class="ver">v{_APP_VER}</div>
  <div class="actions">
    <a class="row primary" id="btn-start" href="/menu/start">&#9654; <span id="lbl-start">Inizia</span></a>
    <a class="row" id="btn-library" href="/menu/library">&#128100; <span id="lbl-library">Gestione Avatar / Oggetti</span></a>
    <a class="row" id="btn-manage" href="/menu/manage">&#9881; <span id="lbl-manage">Configura / Gestisci</span></a>
  </div>
  <div class="hint" id="lbl-hint">Inizia: workflow guidato a 6 passaggi (Tier, Immagini, Modificatori, Parametri, Stile, Review).<br>
    Configura: motore, modelli, regole di generazione e setup.</div>
</div>
<script>
(function(){{
  try {{
    document.documentElement.setAttribute('data-theme', localStorage.getItem('h3-theme') || 'dark');
    if (localStorage.getItem('h3-lang') === 'en') {{
      document.documentElement.lang = 'en';
      document.getElementById('lbl-start').textContent = 'Start Studio';
      document.getElementById('lbl-library').textContent = 'Manage Avatars / Objects';
      document.getElementById('lbl-manage').textContent = 'Configure / Manage';
      document.getElementById('lbl-hint').innerHTML = 'Start Studio: 6-step guided workflow (Tier, Images, Modifiers, Parameters, Style, Review).<br>Configure: engine, models, generation rules and setup.';
    }}
  }} catch(e) {{}}
}})();
</script>
</body></html>"""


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
    from app.platform_utils import background_popen_kwargs

    # Windows: CREATE_NO_WINDOW + Job Object (sotto); Linux: gruppo di processi
    # dedicato e SIGTERM a uvicorn se il launcher muore.
    popen_kwargs = background_popen_kwargs()
    proc = subprocess.Popen(
        [str(py), "-m", "uvicorn", "app.main:app",
         "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
        cwd=str(root),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        **popen_kwargs,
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
    tray_proc = None
    try:
        port = find_free_port()
        print(f"[desktop] server su 127.0.0.1:{port}", flush=True)
        server_proc = _start_server_process(port)

        if not wait_ready(port):
            print("[desktop] server non raggiungibile entro 90 s", flush=True)
            return 1

        # Companion tray Windows (stessa icona/stato/menu di OmniMCP-Studio)
        if os.name == "nt":
            tray_script = Path(__file__).resolve().parent.parent / "tools" / "tray.ps1"
            if tray_script.exists():
                py_console = Path(sys.executable)
                if py_console.name.lower().startswith("pythonw"):
                    cand = py_console.with_name("python.exe")
                    if cand.exists():
                        py_console = cand
                from app.platform_utils import background_popen_kwargs
                try:
                    tray_proc = subprocess.Popen(
                        [
                            "powershell.exe", "-NoProfile", "-STA", "-WindowStyle", "Hidden",
                            "-ExecutionPolicy", "Bypass", "-File", str(tray_script),
                            "-Port", str(port),
                            "-UiPid", str(os.getpid()),
                            "-ServerPid", str(server_proc.pid),
                            "-RootDir", str(Path(__file__).resolve().parent.parent),
                            "-PythonExe", str(py_console),
                            "-Icon", str(_ICON_ICO) if _ICON_ICO.exists() else "",
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        **background_popen_kwargs(),
                    )
                    _kill_on_job_close(tray_proc)
                except Exception as exc:
                    print(f"[desktop] tray non avviato: {exc}", flush=True)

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
        # Lo splash e' servito via HTTP: con NavigateToString l'origine about:blank
        # non puo' leggere il localStorage, quindi il tema e la lingua salvati
        # dall'app non venivano applicati (splash sempre scuro).
        splash_url = f"http://127.0.0.1:{port}/splash"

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
            url=splash_url,
            width=1180,
            height=800,
            resizable=True,
            min_size=(960, 640),
            background_color="#0e121a",
            # Windows usa la MessageBox con il dettaglio dei lavori in corso
            # (handler _on_closing); su Linux/macOS la conferma nativa di pywebview.
            confirm_close=(os.name != "nt"),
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

        def _on_closing():
            reasons = []
            base_url = f"http://127.0.0.1:{port}"
            headers = {}
            try:
                from app.config import config_store
                ak = getattr(getattr(config_store.data, "network", None), "api_key", "") or ""
                if ak:
                    headers["X-API-Key"] = ak
            except Exception:
                pass
            try:
                r = httpx.get(f"{base_url}/api/v1/queue", headers=headers, timeout=0.8)
                if r.status_code == 200:
                    q = r.json().get("queue") or []
                    active = [j for j in q if j.get("status") in ("running", "queued", "upscaling")]
                    if active:
                        reasons.append(f"• {len(active)} lavori in coda o in esecuzione")
            except Exception:
                pass
            try:
                r = httpx.get(f"{base_url}/api/v1/system/tasks", headers=headers, timeout=0.8)
                if r.status_code == 200:
                    act_cnt = int(r.json().get("active_count") or 0)
                    if act_cnt > 0:
                        reasons.append(f"• {act_cnt} download o task in background in corso")
            except Exception:
                pass
            if sys.platform == "win32":
                import ctypes
                if reasons:
                    msg = "Attenzione prima di chiudere MiniMax H3 Studio:\n\n" + "\n".join(reasons) + "\n\nVuoi chiudere comunque? Eventuali modifiche non salvate o elaborazioni in corso andranno perse."
                    flags = 0x04 | 0x30 | 0x100
                else:
                    msg = "Vuoi davvero chiudere MiniMax H3 Studio?"
                    flags = 0x04 | 0x20 | 0x100
                res = ctypes.windll.user32.MessageBoxW(
                    0,
                    msg,
                    "Conferma chiusura",
                    flags,
                )
                if res != 6:  # 6 = IDYES
                    return False
            # Linux/macOS: la conferma la mostra pywebview stesso (confirm_close=True
            # in create_window); un dialogo aperto da questo handler bloccherebbe GTK/Qt.
            return True

        window.events.closing += _on_closing

        storage_dir = Path(__file__).resolve().parent.parent / "data" / "webview_profile"
        storage_dir.mkdir(parents=True, exist_ok=True)
        start_kwargs = {
            "private_mode": False,
            "storage_path": str(storage_dir),
        }
        if _ICON_ICO.exists():
            start_kwargs["icon"] = str(_ICON_ICO)
        webview.start(_open_menu, (window,), **start_kwargs)
        print("[desktop] arresto", flush=True)
        return 0
    finally:
        if tray_proc is not None and tray_proc.poll() is None:
            try:
                tray_proc.terminate()
            except Exception:
                pass
        if server_proc is not None and server_proc.poll() is None:
            from app.platform_utils import terminate_process_tree

            try:
                terminate_process_tree(server_proc)
                server_proc.wait(timeout=5)
            except Exception:
                try:
                    terminate_process_tree(server_proc, force=True)
                except Exception:
                    pass
        _release_lock()


if __name__ == "__main__":
    sys.exit(main())