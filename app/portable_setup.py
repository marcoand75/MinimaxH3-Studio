"""Setup portabile: provisioning completo e aggiornamento in-place dell'ambiente.

Esegue tutti i passaggi previsti, a partire dalla cartella di installazione
portabile (`install_dir`):

1. **Rilevamento installazione esistente**: se la destinazione contiene già
   un'installazione, la versione corrente viene confrontata con quella del
   pacchetto (versioning semver) e l'operazione diventa un **aggiornamento**.
2. Backup di `config.json` (`config.json.bak-<timestamp>`) prima di qualsiasi
   modifica: le configurazioni e le preferenze utente sono sempre preservate.
3. Sincronizzazione **solo dei file realmente cambiati** (hash SHA256):
   aggiunge i nuovi file, aggiorna i diversi, rimuove quelli non più presenti
   nel pacchetto — escludendo sempre dati utente (`config.json`, `data/`, `models/`,
   `runtime/`, `engine/`, `outputs/`, `temp_downloads/`, `.git`).
4. Scrittura/aggiornamento di `config.json` con **tutti i path selezionabili**:
   install_dir, output_dir, temp_download_dir, input_staging_dir, models_dir.
   In aggiornamento il config esistente viene mantenuto (solo `app_version`).
5. Auto-rilevamento della libreria modelli esistente (default
   `M:\\ComfyUI_windows_portable\\ComfyUI\\models`) e prefill dei 5 slot.
6. Ambiente indipendente: creazione del venv isolato `runtime/venv` e
   installazione dipendenze (dal wheelhouse locale `wheels/` se presente:
   installazione **offline**); in aggiornamento le dipendenze vengono
   reinstallate solo se `requirements.txt` è cambiato.
7. Sincronizzazione asset (validazione header, link NTFS, extra_model_paths.yaml).
8. Provisioning motore Mini-ComfyUI + custom node se assente (mai rifatto se
   già presente e funzionante).
9. Riepilogo versione/file/ambiente e avvio opzionale dell'app.

Uso:
    python -m app.portable_setup --install-dir C:\\MiniMaxH3-Studio
    python -m app.portable_setup --install-dir C:\\MiniMaxH3-Studio --force
"""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.asset_manager import AssetLinker, validate_model_header
from app.bootstrap_engine import check_engine, install_mini_comfy_engine
from app.gpu_backend import BACKEND_CUDA, BACKEND_XPU, XpuRequirementError, backend_of
from app.config import AppConfig, BASE_DIR, ConfigStore, ModelAssetsConfig
from app.platform_utils import start_script_name, venv_python as platform_venv_python

# Nomi dei 5 file modello attesi (basename)
CORE_SLOTS = {"unet_model", "text_encoder", "video_vae", "audio_vae", "turbo_lora"}
SLOT_FILENAMES = {
    "unet_model": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
    "unet_model_fast": "minimax_h3_ref2va_pruned_w6a8.safetensors",
    "text_encoder": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "text_encoder_int4": "minimaxH3INT4Convrot_qwen3vl32bInt4.safetensors",
    "video_vae": "minimax_h3_video_vae_fp16.safetensors",
    "audio_vae": "minimax_h3_audio_vae_fp32.safetensors",
    "turbo_lora": "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors",
}

# File/cartelle utente mai toccati dall'aggiornamento
USER_DATA_EXCLUDES = {
    "config.json",
    ".git",
    "data",
    "models",
    "runtime",
    "engine",
    "outputs",
    "temp_downloads",
    "wheels",
    "__pycache__",
    "dist",
    "site",
}

# Cartelle candidate per l'auto-rilevamento della libreria modelli
if os.name == "nt":
    _MODELS_CANDIDATES = [
        os.environ.get("COMFYUI_MODELS_DIR", ""),
        "M:\\ComfyUI_windows_portable\\ComfyUI\\models",
        "E:\\ComfyUI_windows_portable\\ComfyUI\\models",
        "C:\\ComfyUI_windows_portable\\ComfyUI\\models",
        "D:\\ComfyUI_windows_portable\\ComfyUI\\models",
        "F:\\ComfyUI_windows_portable\\ComfyUI\\models",
        "G:\\ComfyUI_windows_portable\\ComfyUI\\models",
    ]

    _NODES_CANDIDATES = [
        os.environ.get("COMFYUI_CUSTOM_NODES", ""),
        "M:\\ComfyUI_windows_portable\\ComfyUI\\custom_nodes",
        "E:\\ComfyUI_windows_portable\\ComfyUI\\custom_nodes",
        "C:\\ComfyUI_windows_portable\\ComfyUI\\custom_nodes",
    ]
else:
    # Linux: installazioni ComfyUI tipiche (clone git nella home o in /opt).
    _HOME = os.path.expanduser("~")
    _MODELS_CANDIDATES = [
        os.environ.get("COMFYUI_MODELS_DIR", ""),
        os.path.join(_HOME, "ComfyUI", "models"),
        os.path.join(_HOME, "comfyui", "models"),
        os.path.join(_HOME, "AI", "ComfyUI", "models"),
        "/opt/ComfyUI/models",
        "/srv/ComfyUI/models",
    ]

    _NODES_CANDIDATES = [
        os.environ.get("COMFYUI_CUSTOM_NODES", ""),
        os.path.join(_HOME, "ComfyUI", "custom_nodes"),
        os.path.join(_HOME, "comfyui", "custom_nodes"),
        "/opt/ComfyUI/custom_nodes",
    ]


# ------------------------------------------------------------------ utilità

def _log(step: str, message: str) -> None:
    print(f"[{step}] {message}", flush=True)


def _read_version_file(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def compare_versions(a: str, b: str) -> int:
    """Confronto semver (numeric core) tra due stringhe di versione.

    Ritorna 1 se a > b, -1 se a < b, 0 se uguali. I suffissi (es. -rc1)
    sono confrontati lessicograficamente dopo il core numerico.
    """

    def parse(v: str) -> Tuple[Tuple[int, ...], str]:
        v = (v or "").strip().lstrip("vV")
        if "-" in v:
            core, suffix = v.split("-", 1)
        else:
            core, suffix = v, ""
        parts: List[int] = []
        for chunk in core.split("."):
            try:
                parts.append(int(chunk))
            except ValueError:
                parts.append(0)
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts), suffix

    (core_a, suf_a), (core_b, suf_b) = parse(a), parse(b)
    if core_a != core_b:
        return 1 if core_a > core_b else -1
    if suf_a == suf_b:
        return 0
    # releases stabili (nessun suffisso) > prerelease
    if not suf_a and suf_b:
        return 1
    if suf_a and not suf_b:
        return -1
    return 1 if suf_a > suf_b else -1


def _sha256(path: Path, block_size: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(block_size):
            h.update(block)
    return h.hexdigest()


def detect_existing_install(install_dir: Path) -> dict:
    """Rileva un'installazione precedente nella cartella di destinazione."""
    config_path = install_dir / "config.json"
    has_app = (install_dir / "app" / "main.py").exists()
    current_version = ""
    if config_path.exists():
        try:
            raw = json.loads(config_path.read_text(encoding="utf-8"))
            current_version = raw.get("app_version") or ""
        except Exception:
            current_version = ""
    if not current_version:
        current_version = _read_version_file(install_dir / "VERSION")
    return {
        "exists": has_app,
        "current_version": current_version,
        "config_path": config_path,
        "config_exists": config_path.exists(),
    }


def sync_changed_files(source_root: Path, dest_root: Path, excludes: set) -> Dict[str, List[str]]:
    """Copia SOLO i file realmente cambiati (hash), rimuove gli oblò.

    `exclude` contiene nomi (file o cartelle di primo livello) mai toccati.
    Ritorna {added, updated, unchanged, removed}.
    """
    result: Dict[str, List[str]] = {"added": [], "updated": [], "unchanged": [], "removed": []}
    source_files: Dict[str, Path] = {}
    for path in source_root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(source_root)
        parts = rel.parts
        if any(p in excludes for p in parts):
            continue
        # I backup della configurazione (config.json.bak-<timestamp>) e i file
        # temporanei dello stesso gruppo non sono mai toccati dal sync.
        if rel.name.startswith("config.json.bak"):
            continue
        source_files[rel.as_posix()] = path

    for rel_posix, src in sorted(source_files.items()):
        dst = dest_root / rel_posix
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            result["added"].append(rel_posix)
            continue
        if _sha256(src) == _sha256(dst):
            result["unchanged"].append(rel_posix)
            continue
        shutil.copy2(src, dst)
        result["updated"].append(rel_posix)

    # File nella destinazione non più presenti nel pacchetto (mai nelle esclusioni)
    if dest_root.exists():
        for path in dest_root.rglob("*"):
            if not path.is_file():
                continue
            rel = path.relative_to(dest_root)
            if any(p in excludes for p in rel.parts):
                continue
            if rel.name.startswith("config.json.bak"):
                continue
            if rel.as_posix() not in source_files:
                try:
                    path.unlink()
                    result["removed"].append(rel.as_posix())
                except OSError:
                    pass
    return result


def find_file_in_tree(root: Path, filename: str, max_depth: int = 3) -> Optional[Path]:
    """Cerca un file per nome (case-insensitive) fino a max_depth livelli."""
    if not root.is_dir():
        return None
    root = root.resolve()
    current_level = [root]
    for _ in range(max_depth):
        next_level: List[Path] = []
        for directory in current_level:
            try:
                entries = list(directory.iterdir())
            except OSError:
                continue
            for entry in entries:
                if entry.is_dir():
                    next_level.append(entry)
                elif entry.name.lower() == filename.lower():
                    return entry
        current_level = next_level
    return None


def detect_models_dir() -> Optional[Path]:
    for candidate in _MODELS_CANDIDATES:
        if candidate and Path(candidate).is_dir():
            return Path(candidate)
    return None


def detect_custom_nodes_dir() -> Optional[Path]:
    for candidate in _NODES_CANDIDATES:
        if candidate and Path(candidate).is_dir():
            return Path(candidate)
    return None


def backup_config(config_path: Path) -> Optional[Path]:
    """Copia di sicurezza del config utente prima di un aggiornamento."""
    if not config_path.exists():
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = config_path.with_name(f"config.json.bak-{stamp}")
    shutil.copy2(config_path, backup)
    return backup


# ------------------------------------------------------------------ ambiente

def create_venv(install_dir: Path) -> Path:
    """Crea il venv isolato con il Python corrente se assente."""
    venv_python = platform_venv_python(install_dir)
    if venv_python.exists():
        _log("venv", f"già presente: {venv_python}")
        return venv_python
    _log("venv", f"creazione ambiente isolato {Path('runtime') / 'venv'} ...")
    subprocess.run([sys.executable, "-m", "venv", str(install_dir / "runtime" / "venv")], check=True)
    return venv_python


def install_dependencies(
    install_dir: Path,
    venv_python: Path,
    offline: bool = False,
    force: bool = False,
) -> bool:
    """Installa le dipendenze dal wheelhouse locale (offline) o da PyPI.

    Salta l'installazione se `requirements.txt` non è cambiato dall'ultima
    eseguita (aggiornamento incrementale dell'ambiente). Ritorna True se ha
    (re)installato.
    """
    requirements = install_dir / "requirements.txt"
    wheelhouse = install_dir / "wheels"
    marker = install_dir / "runtime" / ".requirements.sha256"
    if offline and not (wheelhouse.is_dir() and any(wheelhouse.glob("*.whl"))):
        _log("deps", "wheelhouse assente: fallback a PyPI")
        offline = False

    current_hash = _sha256(requirements) if requirements.exists() else ""
    if not force and marker.exists():
        try:
            if marker.read_text(encoding="utf-8").strip() == current_hash:
                _log("deps", "dipendenze già allineate a requirements.txt (skip)")
                return False
        except OSError:
            pass

    _log("deps", "aggiornamento pip ...")
    subprocess.run([str(venv_python), "-m", "pip", "install", "--upgrade", "pip"], check=True)

    cmd = [str(venv_python), "-m", "pip", "install", "-r", str(requirements)]
    if offline:
        cmd += ["--no-index", f"--find-links={wheelhouse}"]
    _log("deps", "installazione dipendenze orchestratore ...")
    subprocess.run(cmd, check=True)
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(current_hash, encoding="utf-8")
    return True


def sync_assets(install_dir: Path) -> Dict[str, dict]:
    store = ConfigStore(install_dir / "config.json")
    linker = AssetLinker(store.data)
    results = linker.sync_all_assets()
    valid = sum(1 for r in results.values() if r["valid"])
    _log("assets", f"{valid}/{len(results)} file modello validati e collegati al motore")
    for slot, info in results.items():
        if not info["valid"]:
            _log("assets", f"  ATTENZIONE {slot}: {info['message']} ({info['path']})")
    return results


# ------------------------------------------------------------------ config

def build_fresh_config(
    install_dir: Path,
    models_dir: Optional[Path],
    custom_nodes_dir: Optional[Path],
    output_dir: Optional[Path] = None,
    temp_dir: Optional[Path] = None,
    staging_dir: Optional[Path] = None,
) -> AppConfig:
    """Compone la configurazione completa per una installazione nuova."""
    cfg = AppConfig()
    install_dir = install_dir.resolve()

    cfg.paths.install_dir = str(install_dir)
    cfg.paths.default_models_dir = str(install_dir / "models")
    cfg.paths.temp_download_dir = str((temp_dir or install_dir / "temp_downloads").resolve())
    cfg.paths.output_dir = str((output_dir or install_dir / "outputs").resolve())
    cfg.paths.input_staging_dir = str((staging_dir or install_dir / "data" / "inputs").resolve())

    if custom_nodes_dir:
        cfg.engine.local_custom_nodes_source = str(custom_nodes_dir)

    if models_dir:
        assets_dict = cfg.model_assets.model_dump()
        found_count = 0
        for slot, filename in SLOT_FILENAMES.items():
            found = find_file_in_tree(models_dir, filename)
            if found:
                assets_dict[slot]["path"] = str(found)
                found_count += 1
        if found_count:
            _log("models", f"{found_count}/{len(SLOT_FILENAMES)} file modello rilevati in {models_dir}")
        cfg.model_assets = ModelAssetsConfig.model_validate(assets_dict)
    return cfg


# ------------------------------------------------------------------ flusso

def run_setup(args: argparse.Namespace) -> int:
    source_root = BASE_DIR.resolve()
    install_dir = Path(args.install_dir).resolve() if args.install_dir else source_root
    source_version = _read_version_file(source_root / "VERSION") or "0.0.0"

    _log("setup", f"MiniMax H3 Studio — setup in {install_dir}")
    for sub in ("data/inputs", "outputs", "temp_downloads", "runtime", "engine/ComfyUI"):
        (install_dir / sub).mkdir(parents=True, exist_ok=True)

    # --- 1. rilevamento installazione esistente (versioning) ---
    existing = detect_existing_install(install_dir)
    is_update = existing["exists"] and install_dir != source_root
    mode = "aggiornamento" if is_update else "installazione"
    if existing["exists"] and install_dir == source_root:
        _log("setup", "esecuzione in-place sul pacchetto: nessuna copia di file")

    if is_update:
        current = existing["current_version"] or "(sconosciuta)"
        cmp = compare_versions(source_version, current) if existing["current_version"] else 1
        _log("setup", f"installazione esistente rilevata: versione {current}")
        _log("setup", f"versione del pacchetto: {source_version}")
        if cmp < 0:
            _log("setup", "ATTENZIONE: downgrade — il pacchetto è più vecchio dell'installazione")
        elif cmp == 0 and not args.force:
            _log("setup", "stessa versione: sincronizzo comunque file e ambiente (idempotente)")

    # --- 2. backup configurazione utente ---
    backup_path: Optional[Path] = None
    if is_update and not args.no_backup:
        backup_path = backup_config(existing["config_path"])
        if backup_path:
            _log("backup", f"config utente salvato in {backup_path}")

    # --- 3. sincronizzazione file (solo le modifiche reali) ---
    if install_dir != source_root:
        _log("sync", "confronto file pacchetto/installazione (hash SHA256) ...")
        delta = sync_changed_files(source_root, install_dir, USER_DATA_EXCLUDES)
        _log("sync", f"nuovi: {len(delta['added'])}, aggiornati: {len(delta['updated'])}, "
                     f"invariati: {len(delta['unchanged'])}, rimossi: {len(delta['removed'])}")
        for rel in delta["updated"][:15]:
            _log("sync", f"  aggiornato: {rel}")
        for rel in delta["removed"][:15]:
            _log("sync", f"  rimosso:   {rel}")
        # VERSION della cartella destinazione: copia raw del sorgente (hash identico,
        # così il successivo confronto non lo rileva come modificato)
        shutil.copy2(source_root / "VERSION", install_dir / "VERSION")

    # --- 4. percorsi selezionabili + configurazione ---
    models_dir: Optional[Path] = None
    if args.models_dir:
        models_dir = Path(args.models_dir)
    elif not args.non_interactive and not is_update:
        models_dir = detect_models_dir()
        if not models_dir:
            answer = input(
                "Cartella modelli non rilevata. Percorso della libreria modelli ComfyUI "
                "(invio per saltare): "
            ).strip()
            if answer:
                models_dir = Path(answer)
    else:
        models_dir = detect_models_dir()

    custom_nodes_dir = (
        Path(args.comfy_nodes_dir) if args.comfy_nodes_dir else detect_custom_nodes_dir()
    )

    dest_config = install_dir / "config.json"
    if existing["config_exists"]:
        # Aggiornamento: preserva la configurazione utente, aggiorna solo
        # app_version (e i percorsi base se mancanti/obsoleti).
        store = ConfigStore(dest_config)
        store.patch({"app_version": source_version})
        if models_dir and not args.no_autofill:
            assets_dict = store.data.model_assets.model_dump()
            filled = 0
            for slot, filename in SLOT_FILENAMES.items():
                current_path = assets_dict[slot].get("path", "")
                if not (current_path and Path(current_path).exists()):
                    found = find_file_in_tree(models_dir, filename)
                    if found:
                        assets_dict[slot]["path"] = str(found)
                        filled += 1
            if filled:
                _log("models", f"{filled} slot modello ricompattati sui file rilevati")
                store.patch({"model_assets": assets_dict})
        _log("config", f"configurazione utente preservata: {dest_config}")
    else:
        cfg = build_fresh_config(
            install_dir=install_dir,
            models_dir=models_dir,
            custom_nodes_dir=custom_nodes_dir,
            output_dir=Path(args.output_dir) if args.output_dir else None,
            temp_dir=Path(args.temp_dir) if args.temp_dir else None,
            staging_dir=Path(args.staging_dir) if args.staging_dir else None,
        )
        store = ConfigStore(dest_config)
        store.save(cfg)
        _log("config", f"config.json creato in {dest_config}")
    cfg_final = store.data
    cfg_final.app_version = source_version
    store.save(cfg_final)
    _log("config", f"  install_dir    = {cfg_final.paths.install_dir}")
    _log("config", f"  output_dir     = {cfg_final.paths.output_dir}")
    _log("config", f"  temp_download  = {cfg_final.paths.temp_download_dir}")
    _log("config", f"  input_staging  = {cfg_final.paths.input_staging_dir}")
    for slot in SLOT_FILENAMES:
        _log("config", f"  {slot:13} = {getattr(cfg_final.model_assets, slot).path}")

    # --- 5. ambiente indipendente (venv + dipendenze incrementali) ---
    if not args.skip_venv:
        venv_python = create_venv(install_dir)
        if not args.skip_deps:
            install_dependencies(
                install_dir,
                venv_python,
                offline=args.offline,
                force=args.force,
            )
    else:
        _log("venv", "saltato (--skip-venv)")

    # --- 6. asset modello (validazione + link + extra_model_paths) ---
    if not args.skip_assets:
        asset_results = sync_assets(install_dir)
        if asset_results and all(asset_results.get(s, {}).get("valid") for s in CORE_SLOTS):
            if not store.data.setup_completed:
                store.patch({"setup_completed": True})
                _log("config", "setup_completed = true (tutti i file modello rilevati)")
    else:
        _log("assets", "saltato (--skip-assets)")

    # --- 7. motore Mini-ComfyUI (solo se assente) ---
    if not args.skip_engine:
        os.environ["MINIMAX_CONFIG"] = str(dest_config)
        from app import config as _config_module

        _config_module.config_store = store
        import app.bootstrap_engine as _bootstrap

        _bootstrap._store = lambda: store
        engine_status = _bootstrap.check_engine()
        gpu_change = bool(args.gpu) and args.gpu != backend_of(store.data)
        if all(engine_status.values()) and not gpu_change:
            _log("engine", "motore già installato e completo: nessuna azione")
        else:
            _log("engine", "provisioning motore (può richiedere diversi minuti: clone + PyTorch CUDA) ...")
            if args.gpu:
                try:
                    _bootstrap.install_mini_comfy_engine(skip_torch=args.skip_torch, gpu=args.gpu)
                except XpuRequirementError as exc:
                    _log("engine", f"ERRORE: {exc}")
                    return 2
            else:
                _bootstrap.install_mini_comfy_engine(skip_torch=args.skip_torch)
            status = check_engine()
            if not all(status.values()):
                _log("engine", "ATTENZIONE: alcuni componenti del motore risultano mancanti")
    else:
        _launcher = "py" if os.name == "nt" else "runtime/venv/bin/python"
        _log("engine", f"saltato (--skip-engine): eseguire '{_launcher} -m app.bootstrap_engine' al primo avvio")

    # --- 8. riepilogo ---
    final = detect_existing_install(install_dir)
    _log("setup", f"{mode} completata — versione installata: {final['current_version']}")
    if backup_path:
        _log("setup", f"backup configurazione precedente: {backup_path}")
    _log("setup", f"Avvio con {start_script_name()} (o --start-app).")

    if args.start_app:
        start_script = install_dir / start_script_name()
        if start_script.exists():
            _log("setup", "avvio applicazione ...")
            if os.name == "nt":
                subprocess.Popen(["cmd", "/c", "start", "", str(start_script)])
            else:
                subprocess.Popen(["bash", str(start_script)], cwd=str(install_dir), start_new_session=True)
        else:
            _log("setup", f"{start_script_name()} non trovato nella cartella di installazione")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Setup portatile MiniMax H3 Studio (installazione e aggiornamento)",
    )
    parser.add_argument("--install-dir", default="", help="cartella di installazione portabile (destinazione)")
    parser.add_argument("--models-dir", default="", help="cartella della libreria modelli ComfyUI")
    parser.add_argument("--comfy-nodes-dir", default="", help="cartella custom_nodes di un ComfyUI esistente")
    parser.add_argument("--output-dir", default="", help="cartella output video")
    parser.add_argument("--temp-dir", default="", help="cartella download temporanei")
    parser.add_argument("--staging-dir", default="", help="cartella staging immagini reference")
    parser.add_argument("--offline", action="store_true", help="installa le dipendenze dal wheelhouse locale wheels/")
    parser.add_argument("--force", action="store_true", help="forza reinstallazione dipendenze anche se invariate")
    parser.add_argument("--no-backup", action="store_true", help="non salvare il backup di config.json in aggiornamento")
    parser.add_argument("--no-autofill", action="store_true", help="non ricompattare gli slot modello mancanti")
    parser.add_argument("--skip-venv", action="store_true", help="non creare il venv")
    parser.add_argument("--skip-deps", action="store_true", help="non installare dipendenze")
    parser.add_argument("--skip-assets", action="store_true", help="non sincronizzare i modelli")
    parser.add_argument("--skip-engine", action="store_true", help="non provisionare il motore Mini-ComfyUI")
    parser.add_argument("--skip-torch", action="store_true", help="provisiona il motore senza installare PyTorch")
    parser.add_argument(
        "--gpu", choices=[BACKEND_CUDA, BACKEND_XPU], default=None,
        help="backend GPU: cuda (NVIDIA) o xpu (Intel Arc serie B, sperimentale)",
    )
    parser.add_argument("--start-app", action="store_true", help="avvia l'app al termine")
    parser.add_argument("--non-interactive", action="store_true", help="nessuna richiesta interattiva")
    args = parser.parse_args(argv)
    return run_setup(args)


if __name__ == "__main__":
    sys.exit(main())