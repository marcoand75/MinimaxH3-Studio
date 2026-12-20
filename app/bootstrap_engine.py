"""Provisioning automatico del motore Mini-ComfyUI + custom node essenziali.

Uso:
    python -m app.bootstrap_engine            # provisioning completo
    python -m app.bootstrap_engine --check    # solo verifica componenti
    python -m app.bootstrap_engine --skip-torch

Comportamento (ADR-003):
- ComfyUI core: clone `--depth 1` da Comfy-Org/ComfyUI (nodo nativo
  MiniMaxH3ReferenceToVideo già incluso).
- `H3-Optimizations` e `ComfyUI-GGUF`: copiati da `engine.local_custom_nodes_source`
  (default: la libreria custom_nodes di M:\\ComfyUI_windows_portable\\ComfyUI) se
  presenti, altrimenti git clone dagli URL di riferimento (da verificare).
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional

from app.config import (
    COMFYUI_GGUF_REPO,
    COMFYUI_REPO,
    H3_MODALITY_LORA_LOADER_REPO,
    H3_OPTIMIZATIONS_REPO,
    ConfigStore,
)


def _store() -> ConfigStore:
    """Store della configurazione attiva (onora MINIMAX_CONFIG: setup portatile)."""
    env_path = os.environ.get("MINIMAX_CONFIG")
    return ConfigStore(Path(env_path)) if env_path else ConfigStore()

# Sotto-cartelle della libreria custom_nodes da NON copiare nel mini-engine
_EXCLUDE_DIRS = {".git", "__pycache__", "tests", "example_workflows", ".github"}


def run_cmd(cmd: List[str], cwd: Optional[Path] = None, log: Optional[Callable[[str], None]] = None):
    msg = f"[EXEC] {' '.join(cmd)}"
    print(msg)
    if log:
        log(msg)
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=True)


def _copy_custom_node(src: Path, dst: Path, log: Optional[Callable[[str], None]] = None) -> bool:
    """Copia un custom node dalla libreria locale escludendo sviluppo/test."""
    if dst.exists():
        print(f"[SKIP] {dst.name} già presente")
        return True
    if not src.is_dir():
        return False
    msg = f"[COPY] {src} -> {dst}"
    print(msg)
    if log:
        log(msg)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns(*_EXCLUDE_DIRS, "*.pyc"),
        dirs_exist_ok=True,
    )
    return True


def install_mini_comfy_engine(
    skip_torch: bool = False,
    log: Optional[Callable[[str], None]] = None,
) -> None:
    cfg = _store().data
    install_dir = Path(cfg.paths.install_dir)
    py_exe = str(install_dir / "runtime" / "venv" / "Scripts" / "python.exe")
    engine_root = install_dir / "engine"
    comfy_dir = engine_root / "ComfyUI"
    custom_nodes = comfy_dir / "custom_nodes"
    local_source = Path(cfg.engine.local_custom_nodes_source) if cfg.engine.local_custom_nodes_source else None

    engine_root.mkdir(parents=True, exist_ok=True)
    custom_nodes.mkdir(parents=True, exist_ok=True)

    # 1. Clone minimale ComfyUI core.
    #    La cartella engine/ComfyUI esiste già nel repository (placeholder
    #    .gitkeep, models_registry, custom_nodes, extra_model_paths.yaml):
    #    git clone richiede una cartella vuota, quindi i contenuti generati
    #    vengono spostati in engine/.pre-clone e ripristinati dopo il clone.
    if not (comfy_dir / "main.py").exists():
        if comfy_dir.exists() and any(comfy_dir.iterdir()):
            backup_dir = engine_root / ".pre-clone"
            backup_dir.mkdir(parents=True, exist_ok=True)
            for item in comfy_dir.iterdir():
                target = backup_dir / item.name
                if target.exists():
                    if target.is_dir():
                        shutil.rmtree(target, ignore_errors=True)
                    else:
                        target.unlink()
                shutil.move(str(item), str(target))
            print("[SETUP] contenuti esistenti spostati in engine\\.pre-clone")
            if log:
                log("[SETUP] contenuti esistenti spostati in engine\\.pre-clone")
        run_cmd(["git", "clone", "--depth", "1", COMFYUI_REPO, str(comfy_dir)], log=log)
        # Ripristina sopra il clone le cartelle generate (non presenti nel repo).
        # Se il clone ha creato una cartella con lo stesso nome (es. custom_nodes
        # vuota), i contenuti del backup vengono spostati dentro (merge), così
        # i placeholder versionati (.gitkeep) non vengono persi.
        backup_dir = engine_root / ".pre-clone"
        if backup_dir.exists():
            for item in backup_dir.iterdir():
                target = comfy_dir / item.name
                if not target.exists():
                    shutil.move(str(item), str(target))
                elif item.is_dir() and target.is_dir():
                    for inner in item.iterdir():
                        dest_inner = target / inner.name
                        if not dest_inner.exists():
                            shutil.move(str(inner), str(dest_inner))
                elif item.is_file():
                    shutil.copy2(item, target)
            print("[SETUP] models_registry/custom_nodes/extra_model_paths ripristinati")

    # 2. PyTorch CUDA + dipendenze core ComfyUI.
    #    Il core ComfyUI attuale (comfy-kitchen/comfy-aimdo) richiede un torch
    #    recente: la stable cu124 (torch 2.6) non è compatibile con
    #    comfy_kitchen.backends.eager (infer_schema rifiuta list[int]).
    #    Si installa la stable cu130 (torch 2.9.x, wheel win_amd64 disponibili),
    #    coerente con la direzione CUDA 13 della libreria M:.
    if not skip_torch:
        run_cmd([py_exe, "-m", "pip", "install", "--upgrade", "pip"], log=log)
        run_cmd(
            [
                py_exe, "-m", "pip", "install",
                "torch", "torchvision", "torchaudio",
                "--index-url", "https://download.pytorch.org/whl/cu130",
            ],
            log=log,
        )
        run_cmd([py_exe, "-m", "pip", "install", "-r", str(comfy_dir / "requirements.txt")], log=log)

    # 3. Custom node obbligatori: copia locale (default) o clone git
    h3_opt_dir = custom_nodes / "h3-optimizations"
    if not h3_opt_dir.exists():
        copied = False
        if local_source:
            copied = _copy_custom_node(local_source / "H3-Optimizations", h3_opt_dir, log=log)
        if not copied:
            run_cmd(
                ["git", "clone", "--depth", "1", H3_OPTIMIZATIONS_REPO, str(h3_opt_dir)], log=log
            )
        req = h3_opt_dir / "requirements.txt"
        if req.exists():
            run_cmd([py_exe, "-m", "pip", "install", "-r", str(req)], log=log)

    gguf_dir = custom_nodes / "ComfyUI-GGUF"
    if not gguf_dir.exists():
        copied = False
        if local_source:
            copied = _copy_custom_node(local_source / "ComfyUI-GGUF", gguf_dir, log=log)
        if not copied:
            run_cmd(["git", "clone", "--depth", "1", COMFYUI_GGUF_REPO, str(gguf_dir)], log=log)
        req = gguf_dir / "requirements.txt"
        if req.exists():
            run_cmd([py_exe, "-m", "pip", "install", "-r", str(req)], log=log)

    # 4. Anteprima di generazione: VideoHelperSuite (VHS latent preview)
    vhs_dir = custom_nodes / "ComfyUI-VideoHelperSuite"
    if not vhs_dir.exists():
        copied = local_source and _copy_custom_node(local_source / "ComfyUI-VideoHelperSuite", vhs_dir, log=log)
        if not copied:
            run_cmd(["git", "clone", "--depth", "1", "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git", str(vhs_dir)], log=log)

    # 4-bis. Character Swap (ComfyUI-Viggle-Remake) e Post-Processing RIFE (ComfyUI-Frame-Interpolation)
    viggle_dir = custom_nodes / "ComfyUI-Viggle-Remake"
    if not viggle_dir.exists():
        copied = local_source and _copy_custom_node(local_source / "ComfyUI-Viggle-Remake", viggle_dir, log=log)
        if not copied:
            import urllib.request
            viggle_dir.mkdir(parents=True, exist_ok=True)
            for fn in ("__init__.py", "nodes.py"):
                urllib.request.urlretrieve(
                    f"https://huggingface.co/Viggle/Viggle-Remake/resolve/main/comfyui/ComfyUI-Viggle-Remake/{fn}",
                    viggle_dir / fn,
                )

    rife_dir = custom_nodes / "ComfyUI-Frame-Interpolation"
    if not rife_dir.exists():
        copied = local_source and _copy_custom_node(local_source / "ComfyUI-Frame-Interpolation", rife_dir, log=log)
        if not copied:
            run_cmd(["git", "clone", "--depth", "1", "https://github.com/Fannovel16/ComfyUI-Frame-Interpolation.git", str(rife_dir)], log=log)
        rife_req = rife_dir / "requirements-no-cupy.txt"
        if rife_req.exists():
            run_cmd([py_exe, "-m", "pip", "install", "-r", str(rife_req)], log=log)

    # 4-ter. H3 Modality LoRA Loader (MIT, nessuna dipendenza pip extra)
    mod_lora_dir = custom_nodes / "ComfyUI-H3-Modality-Lora-Loader"
    if not mod_lora_dir.exists():
        copied = local_source and _copy_custom_node(local_source / "ComfyUI-H3-Modality-Lora-Loader", mod_lora_dir, log=log)
        if not copied:
            run_cmd(["git", "clone", "--depth", "1", H3_MODALITY_LORA_LOADER_REPO, str(mod_lora_dir)], log=log)

    # 5. Custom node interni gestiti dal repository (es. h3_audio_fix)
    sync_bundled_custom_nodes(comfy_dir, log=log)

    print("[OK] Motore Mini-ComfyUI + h3-optimizations + ComfyUI-GGUF pronti.")


def sync_bundled_custom_nodes(
    comfy_dir: Path,
    log: Optional[Callable[[str], None]] = None,
) -> List[str]:
    """Sincronizza i custom node tracciati in app/custom_nodes/ verso engine/ComfyUI/custom_nodes/."""
    bundled_root = Path(__file__).resolve().parent / "custom_nodes"
    if not bundled_root.is_dir():
        return []
    dst_custom_nodes = comfy_dir / "custom_nodes"
    dst_custom_nodes.mkdir(parents=True, exist_ok=True)
    synced: List[str] = []
    for node_dir in sorted(p for p in bundled_root.iterdir() if p.is_dir()):
        dst_node = dst_custom_nodes / node_dir.name
        dst_node.mkdir(parents=True, exist_ok=True)
        for src_file in node_dir.rglob("*"):
            if not src_file.is_file() or "__pycache__" in src_file.parts:
                continue
            rel = src_file.relative_to(node_dir)
            dst_file = dst_node / rel
            dst_file.parent.mkdir(parents=True, exist_ok=True)
            src_bytes = src_file.read_bytes()
            if not dst_file.exists() or dst_file.read_bytes() != src_bytes:
                shutil.copy2(src_file, dst_file)
                synced.append(f"{node_dir.name}/{rel.as_posix()}")
    if synced and log:
        log(f"[SETUP] custom_nodes sincronizzati: {', '.join(synced)}")
    return synced


def check_engine(log: Optional[Callable[[str], None]] = None) -> dict:
    """Verifica la presenza delle componenti del motore (nessuna installazione)."""
    cfg = _store().data
    comfy_dir = Path(cfg.paths.install_dir) / "engine" / "ComfyUI"
    custom_nodes = comfy_dir / "custom_nodes"
    status = {
        "comfy_core": (comfy_dir / "main.py").exists(),
        "h3_optimizations": (custom_nodes / "h3-optimizations").is_dir(),
        "comfyui_gguf": (custom_nodes / "ComfyUI-GGUF").is_dir(),
        "extra_model_paths": (comfy_dir / "extra_model_paths.yaml").exists(),
        "runtime_venv": (Path(cfg.paths.install_dir) / "runtime" / "venv" / "Scripts" / "python.exe").exists(),
    }
    for key, ok in status.items():
        print(f"[{'OK' if ok else 'MISSING'}] {key}")
        if log:
            log(f"[{'OK' if ok else 'MISSING'}] {key}")
    return status


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Bootstrap motore Mini-ComfyUI")
    parser.add_argument("--check", action="store_true", help="solo verifica componenti")
    parser.add_argument("--skip-torch", action="store_true", help="salta installazione PyTorch")
    args = parser.parse_args(argv)

    if args.check:
        status = check_engine()
        return 0 if all(status.values()) else 1

    install_mini_comfy_engine(skip_torch=args.skip_torch)
    return 0


if __name__ == "__main__":
    sys.exit(main())