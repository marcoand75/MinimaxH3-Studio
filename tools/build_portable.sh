#!/usr/bin/env bash
# =====================================================================
#  Build del pacchetto PORTABLE Linux (equivalente di build_portable.ps1)
# =====================================================================
#  - copia l'albero dell'app escludendo i file generati (runtime, motore
#    installato, output, cache)
#  - opzionalmente scarica il wheelhouse (wheels/) per l'installazione
#    offline delle dipendenze (manylinux x86_64, Python 3.12)
#  - produce dist/MiniMaxH3-Studio-<versione>-linux.tar.gz
#    (tar.gz e non zip: conserva i permessi di start.sh / setup.sh e le
#    installazioni Windows esistenti non lo scelgono mai come aggiornamento)
#
#  Uso:
#     tools/build_portable.sh
#     tools/build_portable.sh --with-wheelhouse
# =====================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VERSION="$(tr -d '[:space:]' < "$ROOT/VERSION")"
WITH_WHEELHOUSE=0
for a in "$@"; do
    case "$a" in
        --with-wheelhouse) WITH_WHEELHOUSE=1 ;;
        --version=*) VERSION="${a#--version=}" ;;
        *) echo "Opzione sconosciuta: $a" >&2; exit 2 ;;
    esac
done

DIST="$ROOT/dist"
NAME="MiniMaxH3-Studio-$VERSION"
STAGE="$DIST/linux-stage/$NAME"
OUT="$DIST/$NAME-linux.tar.gz"
echo "[build] Versione: $VERSION"

rm -rf "$DIST/linux-stage"
mkdir -p "$STAGE"
(cd "$ROOT" && tar --exclude='./runtime' --exclude='./engine/ComfyUI' --exclude='./outputs' \
    --exclude='./temp_downloads' --exclude='./data' --exclude='./.git' --exclude='./dist' \
    --exclude='./site' --exclude='__pycache__' --exclude='*.pyc' -cf - .) | (cd "$STAGE" && tar -xf -)
chmod +x "$STAGE/start.sh" "$STAGE/setup/setup.sh" "$STAGE/tools/build_portable.sh"
echo "[build] staging completato: $STAGE"

if [ "$WITH_WHEELHOUSE" = "1" ]; then
    PY="$(command -v python3 || command -v python)"
    mkdir -p "$STAGE/wheels"
    "$PY" -m pip download -r "$ROOT/requirements.txt" -d "$STAGE/wheels" --only-binary=:all: \
        --platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 --python-version 3.12
    echo "[build] wheelhouse: $(ls "$STAGE/wheels" | wc -l) file in wheels/"
fi

rm -f "$OUT"
tar -C "$DIST/linux-stage" -czf "$OUT" "$NAME"
echo "[build] pacchetto: $OUT ($(du -h "$OUT" | cut -f1))"
