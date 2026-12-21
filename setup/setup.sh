#!/usr/bin/env bash
# =====================================================================
#  MiniMax H3 Studio & API Server — Setup portatile (Linux)
#  Equivalente di setup/Setup.ps1.
# =====================================================================
#  Crea l'ambiente indipendente (runtime/venv), installa le dipendenze
#  (anche offline dal wheelhouse), sincronizza i modelli di una libreria
#  ComfyUI esistente e provisiona il motore (ComfyUI + PyTorch CUDA +
#  custom node). Tutti i percorsi sono salvati in config.json.
#
#  Uso:
#     ./setup/setup.sh
#     ./setup/setup.sh --destination ~/Apps/MiniMaxH3 --models-dir ~/ComfyUI/models
#     ./setup/setup.sh --non-interactive --skip-engine
#     ./setup/setup.sh --desktop        # aggiunge la finestra nativa (pywebview + Qt)
#
#  Prerequisiti: Python 3.12/3.13 con venv, git, driver NVIDIA (nvidia-smi).
#  Facoltativi: ffmpeg/ffprobe (durata dei video sorgente), xdg-utils.
# =====================================================================
set -euo pipefail

SOURCE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DESTINATION=""
MODELS_DIR=""
CUSTOM_NODES_DIR=""
OUTPUT_DIR=""
TEMP_DIR=""
STAGING_DIR=""
NON_INTERACTIVE=0
WITH_DESKTOP=0
START_APP=0
EXTRA_ARGS=()

usage() {
    sed -n '2,20p' "${BASH_SOURCE[0]}" | sed 's/^#  \{0,1\}//'
    cat <<'EOF'
Opzioni:
  --destination DIR      cartella di installazione (default: ~/.local/share/MiniMaxH3-Studio,
                         con --non-interactive la cartella del pacchetto)
  --models-dir DIR       libreria modelli ComfyUI esistente
  --custom-nodes-dir DIR custom_nodes di un ComfyUI esistente
  --output-dir DIR       cartella output video
  --temp-dir DIR         cartella download temporanei
  --staging-dir DIR      cartella staging immagini reference
  --offline              dipendenze dal wheelhouse wheels/
  --force                reinstalla le dipendenze
  --no-backup            nessun backup di config.json in aggiornamento
  --skip-engine          non provisionare il motore
  --skip-torch           motore senza PyTorch
  --desktop              installa la finestra nativa (pywebview[qt])
  --start-app            avvia l'app al termine
  --non-interactive      nessuna domanda
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --destination) DESTINATION="$2"; shift 2 ;;
        --models-dir) MODELS_DIR="$2"; shift 2 ;;
        --custom-nodes-dir) CUSTOM_NODES_DIR="$2"; shift 2 ;;
        --output-dir) OUTPUT_DIR="$2"; shift 2 ;;
        --temp-dir) TEMP_DIR="$2"; shift 2 ;;
        --staging-dir) STAGING_DIR="$2"; shift 2 ;;
        --offline) EXTRA_ARGS+=("--offline"); shift ;;
        --force) EXTRA_ARGS+=("--force"); shift ;;
        --no-backup) EXTRA_ARGS+=("--no-backup"); shift ;;
        --skip-engine) EXTRA_ARGS+=("--skip-engine"); shift ;;
        --skip-torch) EXTRA_ARGS+=("--skip-torch"); shift ;;
        --desktop) WITH_DESKTOP=1; shift ;;
        --start-app) START_APP=1; shift ;;
        --non-interactive) NON_INTERACTIVE=1; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Opzione sconosciuta: $1"; usage; exit 2 ;;
    esac
done

step() { printf '\033[36m[setup]\033[0m %s\n' "$*"; }
warn() { printf '\033[33m[setup]\033[0m %s\n' "$*"; }
ask() {  # ask "domanda" "default" -> risposta su stdout
    local answer
    read -r -p " $1 [$2]: " answer || true
    echo "${answer:-$2}"
}

# ---------------------------------------------------------------------
# 0. Prerequisiti di sistema
# ---------------------------------------------------------------------
SYS_PY=""
for cand in python3.13 python3.12 python3; do
    if command -v "$cand" >/dev/null 2>&1 && "$cand" -c 'import sys; sys.exit(0 if (3, 12) <= sys.version_info[:2] <= (3, 13) else 1)' 2>/dev/null; then
        SYS_PY="$(command -v "$cand")"; break
    fi
done
if [ -z "$SYS_PY" ]; then
    echo " Python 3.12/3.13 non trovato. Su Ubuntu/Debian: sudo apt install python3 python3-venv" >&2
    exit 1
fi
if ! "$SYS_PY" -c 'import venv, ensurepip' 2>/dev/null; then
    echo " Modulo venv/ensurepip mancante. Su Ubuntu/Debian: sudo apt install python3-venv" >&2
    exit 1
fi
step "Interprete: $SYS_PY ($("$SYS_PY" --version 2>&1))"
command -v git >/dev/null 2>&1 || warn "git non trovato: serve per il motore (sudo apt install git)."
command -v nvidia-smi >/dev/null 2>&1 || warn "nvidia-smi non trovato: driver NVIDIA assente? La generazione richiede una GPU CUDA."
command -v ffprobe >/dev/null 2>&1 || warn "ffprobe non trovato: consigliato per i video sorgente (sudo apt install ffmpeg)."

# ---------------------------------------------------------------------
# 1. Destinazione
# ---------------------------------------------------------------------
if [ -z "$DESTINATION" ]; then
    if [ "$NON_INTERACTIVE" = "1" ]; then
        DESTINATION="$SOURCE_ROOT"
    else
        DESTINATION="$(ask "Cartella di installazione portabile" "${XDG_DATA_HOME:-$HOME/.local/share}/MiniMaxH3-Studio")"
    fi
fi
DESTINATION="${DESTINATION/#\~/$HOME}"
mkdir -p "$DESTINATION"
DESTINATION="$(cd "$DESTINATION" && pwd)"
step "Installazione portabile in: $DESTINATION"

if [ "$DESTINATION" != "$SOURCE_ROOT" ]; then
    step "Copia dei file dell'app nella destinazione..."
    if command -v rsync >/dev/null 2>&1; then
        rsync -a --exclude '/runtime' --exclude '/engine/ComfyUI' --exclude '/outputs' \
            --exclude '/temp_downloads' --exclude '/data' --exclude '/.git' --exclude '__pycache__' \
            "$SOURCE_ROOT/" "$DESTINATION/"
    else
        (cd "$SOURCE_ROOT" && tar --exclude='./runtime' --exclude='./engine/ComfyUI' --exclude='./outputs' \
            --exclude='./temp_downloads' --exclude='./data' --exclude='./.git' --exclude='__pycache__' -cf - .) \
            | (cd "$DESTINATION" && tar -xf -)
    fi
    step "Copia completata."
fi
chmod +x "$DESTINATION/start.sh" "$DESTINATION/setup/setup.sh" 2>/dev/null || true

# ---------------------------------------------------------------------
# 2. Percorsi selezionabili
# ---------------------------------------------------------------------
if [ "$NON_INTERACTIVE" != "1" ]; then
    if [ -z "$MODELS_DIR" ]; then
        auto="${COMFYUI_MODELS_DIR:-}"
        for c in "$HOME/ComfyUI/models" "$HOME/comfyui/models" "/opt/ComfyUI/models"; do
            if [ -z "$auto" ] && [ -d "$c" ]; then auto="$c"; fi
        done
        MODELS_DIR="$(ask "Cartella libreria modelli ComfyUI (vuoto = nessuna)" "$auto")"
    fi
    [ -n "$CUSTOM_NODES_DIR" ] || CUSTOM_NODES_DIR="$(ask "custom_nodes di un ComfyUI esistente (vuoto = auto)" "")"
    [ -n "$OUTPUT_DIR" ] || OUTPUT_DIR="$(ask "Cartella output video (vuoto = <install>/outputs)" "")"
fi

# ---------------------------------------------------------------------
# 3. Ambiente indipendente: venv + dipendenze dell'orchestratore
#    (il setup Python gira nel venv: il Python di sistema resta pulito)
# ---------------------------------------------------------------------
VENV_PY="$DESTINATION/runtime/venv/bin/python"
if [ ! -x "$VENV_PY" ]; then
    step "Creazione ambiente isolato runtime/venv..."
    mkdir -p "$DESTINATION/runtime"
    "$SYS_PY" -m venv "$DESTINATION/runtime/venv"
fi
OFFLINE=0
for a in "${EXTRA_ARGS[@]:-}"; do [ "$a" = "--offline" ] && OFFLINE=1; done
"$VENV_PY" -m pip install --upgrade pip >/dev/null
if [ "$OFFLINE" = "1" ] && [ -d "$DESTINATION/wheels" ]; then
    "$VENV_PY" -m pip install --no-index --find-links "$DESTINATION/wheels" -r "$DESTINATION/requirements.txt"
else
    "$VENV_PY" -m pip install -r "$DESTINATION/requirements.txt"
fi
echo ready > "$DESTINATION/runtime/venv/.orchestrator_ready"

if [ "$WITH_DESKTOP" = "1" ]; then
    step "Installazione finestra nativa (pywebview + Qt WebEngine)..."
    "$VENV_PY" -m pip install "pywebview[qt]" || warn "pywebview[qt] non installato: l'app userà il browser."
fi

# ---------------------------------------------------------------------
# 4. Setup completo (percorsi, modelli, motore)
# ---------------------------------------------------------------------
SETUP_ARGS=(-m app.portable_setup --install-dir "$DESTINATION" --non-interactive)
[ -n "$MODELS_DIR" ] && SETUP_ARGS+=(--models-dir "$MODELS_DIR")
[ -n "$CUSTOM_NODES_DIR" ] && SETUP_ARGS+=(--comfy-nodes-dir "$CUSTOM_NODES_DIR")
[ -n "$OUTPUT_DIR" ] && SETUP_ARGS+=(--output-dir "$OUTPUT_DIR")
[ -n "$TEMP_DIR" ] && SETUP_ARGS+=(--temp-dir "$TEMP_DIR")
[ -n "$STAGING_DIR" ] && SETUP_ARGS+=(--staging-dir "$STAGING_DIR")
for a in "${EXTRA_ARGS[@]:-}"; do [ -n "$a" ] && SETUP_ARGS+=("$a"); done

step "Avvio setup ambiente (percorsi, modelli, motore)..."
(cd "$DESTINATION" && "$VENV_PY" "${SETUP_ARGS[@]}")

# ---------------------------------------------------------------------
# 5. Lanciatore nel menu applicazioni
# ---------------------------------------------------------------------
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
if [ -d "$HOME" ] && mkdir -p "$APPS_DIR" 2>/dev/null; then
    sed -e "s|@INSTALL_DIR@|$DESTINATION|g" "$DESTINATION/packaging/linux/minimax-h3-studio.desktop" \
        > "$APPS_DIR/minimax-h3-studio.desktop" 2>/dev/null && \
        step "Lanciatore aggiunto al menu applicazioni: $APPS_DIR/minimax-h3-studio.desktop" || true
fi

echo
step "Setup completato."
step "  Configurazione: $DESTINATION/config.json"
step "  Output video:   ${OUTPUT_DIR:-$DESTINATION/outputs}"
step "  Avvio:          $DESTINATION/start.sh"
if [ "$START_APP" = "1" ]; then
    exec "$DESTINATION/start.sh"
elif [ "$NON_INTERACTIVE" != "1" ]; then
    answer="$(ask "Avviare ora MiniMax H3 Studio? [S/n]" "S")"
    if [ "$answer" != "n" ] && [ "$answer" != "N" ]; then exec "$DESTINATION/start.sh"; fi
fi
