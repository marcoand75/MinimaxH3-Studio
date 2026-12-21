#!/usr/bin/env bash
# ============================================================================
#  MiniMax H3 Studio & API Server — avvio Linux (equivalente di start.bat)
#
#  1. crea il venv isolato runtime/venv se manca (python3 -m venv)
#  2. installa le dipendenze dell'orchestratore (marker .orchestrator_ready)
#  3. avvia la finestra desktop (pywebview GTK/Qt) oppure, se non disponibile
#     o con H3_NO_DESKTOP=1, il server con apertura automatica del browser.
#
#  Uso:  ./start.sh            (oppure: bash start.sh)
#        H3_NO_DESKTOP=1 ./start.sh   -> sempre modalità browser
#        H3_NO_BROWSER=1 ./start.sh   -> solo server (headless / remoto)
# ============================================================================
set -euo pipefail

INSTALL_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RUNTIME_DIR="$INSTALL_DIR/runtime"
VENV_DIR="$RUNTIME_DIR/venv"
APP_DIR="$INSTALL_DIR/app"
VENV_PY="$VENV_DIR/bin/python"
cd "$INSTALL_DIR"

echo "============================================================================"
echo " MiniMax H3 Studio & API Server"
echo "============================================================================"

if [ ! -d "$APP_DIR" ]; then
    echo "[ERRORE] Cartella app non trovata in $APP_DIR."
    echo "         Esegui prima setup/setup.sh."
    exit 1
fi
mkdir -p "$RUNTIME_DIR" "$INSTALL_DIR/data/inputs"

# 1. Ambiente Python isolato (venv)
if [ ! -x "$VENV_PY" ]; then
    echo "[1/3] Ambiente isolato non trovato: creazione di runtime/venv..."
    SYS_PY=""
    for cand in python3.13 python3.12 python3; do
        if command -v "$cand" >/dev/null 2>&1; then SYS_PY="$cand"; break; fi
    done
    if [ -z "$SYS_PY" ]; then
        echo "      Python 3 non trovato: installa Python 3.12/3.13 (es. sudo apt install python3 python3-venv)"
        echo "      oppure esegui setup/setup.sh."
        exit 1
    fi
    "$SYS_PY" -m venv "$VENV_DIR" || true
    if [ ! -x "$VENV_PY" ]; then
        echo "[ERRORE] Creazione ambiente fallita (manca il pacchetto python3-venv?)."
        exit 1
    fi
fi

# 2. Dipendenze orchestratore
if [ ! -f "$VENV_DIR/.orchestrator_ready" ]; then
    echo "[2/3] Installazione dipendenze orchestratore..."
    "$VENV_PY" -m pip install --upgrade pip
    if ! "$VENV_PY" -m pip install -r "$INSTALL_DIR/requirements.txt"; then
        echo "      Installazione dipendenze fallita."
        exit 1
    fi
    echo ready > "$VENV_DIR/.orchestrator_ready"
fi

# 3. Avvio applicazione
echo "[3/3] Avvio MiniMax H3 Studio..."
use_desktop=1
if [ -n "${H3_NO_DESKTOP:-}" ]; then
    echo "      H3_NO_DESKTOP impostata: avvio in modalità browser."
    use_desktop=0
elif [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then
    echo "      Nessun ambiente grafico (DISPLAY/WAYLAND_DISPLAY): avvio in modalità server."
    use_desktop=0
elif ! "$VENV_PY" -c "import importlib.util as u, sys; sys.exit(0 if u.find_spec('webview') and (u.find_spec('gi') or u.find_spec('qtpy')) else 1)" >/dev/null 2>&1; then
    echo "      pywebview con GTK o Qt non disponibile: avvio in modalità browser."
    echo "      (per la finestra nativa: setup/setup.sh --desktop)"
    use_desktop=0
fi

if [ "$use_desktop" = "1" ]; then
    echo "      Apertura finestra applicazione (splash + menu Inizia/Configura)..."
    exec "$VENV_PY" -m app.desktop
fi

# 3b. Porta TCP: 8000 se libera, altrimenti una porta casuale libera.
PORT="$("$VENV_PY" - <<'PY'
import random, socket
def free(p):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("0.0.0.0", p)); return True
        except OSError:
            return False
if free(8000):
    print(8000)
else:
    for _ in range(40):
        c = random.randint(8001, 65535)
        if free(c):
            print(c); break
    else:
        print(8000)
PY
)"
if [ "$PORT" = "8000" ]; then
    echo "      Porta 8000 libera: avvio MiniMax H3 Server..."
else
    echo "      Porta 8000 occupata: proseguo sulla porta nuova casuale $PORT..."
    echo "$PORT" > "$RUNTIME_DIR/last_port.txt"
fi

# 4. Apertura browser quando il server risponde su /health
if [ -z "${H3_NO_BROWSER:-}" ] && command -v xdg-open >/dev/null 2>&1 && { [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; }; then
    (
        for _ in $(seq 1 120); do
            if "$VENV_PY" -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:$PORT/health', timeout=2).status == 200 else 1)" >/dev/null 2>&1; then
                xdg-open "http://127.0.0.1:$PORT/" >/dev/null 2>&1 || true
                break
            fi
            sleep 0.5
        done
    ) &
fi

# 5. Server in foreground (CTRL+C termina)
echo "      Avvio MiniMax H3 Server sulla porta $PORT ..."
exec "$VENV_PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --log-level info
