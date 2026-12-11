"""Rilevamento hardware, consigli modelli e scanner cartella modelli utente."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil

logger = logging.getLogger("minimax.hardware")

ROOT_DIR = Path(__file__).resolve().parent.parent


def _detect_gpu_info() -> Dict[str, Any]:
    """Rileva nome GPU e VRAM totale (GB) tramite torch o nvidia-smi."""
    try:
        import torch

        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            vram_gb = round(props.total_memory / (1024**3), 2)
            return {"gpu_name": props.name, "vram_gb": vram_gb, "cuda_available": True}
    except Exception:
        pass

    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            timeout=3,
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if out:
            line = out.splitlines()[0]
            name, mem_mb = [x.strip() for x in line.split(",", 1)]
            return {
                "gpu_name": name,
                "vram_gb": round(float(mem_mb) / 1024.0, 2),
                "cuda_available": True,
            }
    except Exception:
        pass

    return {"gpu_name": "Nessuna GPU NVIDIA rilevata", "vram_gb": 0.0, "cuda_available": False}


def detect_hardware_profile() -> Dict[str, Any]:
    """Restituisce specifiche hardware e profilo MiniMax H3 consigliato."""
    gpu = _detect_gpu_info()
    ram_gb = round(psutil.virtual_memory().total / (1024**3), 1)
    disk = shutil.disk_usage(ROOT_DIR)
    disk_free_gb = round(disk.free / (1024**3), 1)

    vram = gpu["vram_gb"]
    if vram <= 0:
        tier = "cpu_or_unknown"
        rec_unet = "ultra"
        rec_vae = "int8"
        low_vram = True
        summary = "GPU CUDA non rilevata: usa profilo Ultra (Q4_K_M) + Video VAE INT8."
    elif vram <= 8.5:
        tier = "low_vram"
        rec_unet = "fast"
        rec_vae = "int8"
        low_vram = True
        summary = f"GPU {vram} GB (≤ 8 GB): consigliato Fast w6a8 o Ultra Q4_K_M + Video VAE INT8 + Turbo 8-step + Lower VRAM."
    elif vram <= 16.5:
        tier = "mid_vram"
        rec_unet = "fast"
        rec_vae = "fp16"
        low_vram = False
        summary = f"GPU {vram} GB (12–16 GB): consigliato Fast w6a8 + Video VAE FP16 + Turbo 8-step."
    else:
        tier = "high_vram"
        rec_unet = "standard"
        rec_vae = "fp16"
        low_vram = False
        summary = f"GPU {vram} GB (≥ 24 GB): puoi usare Standard Q8_0 o BF16 con Video VAE FP16."

    return {
        "gpu_name": gpu["gpu_name"],
        "vram_gb": vram,
        "cuda_available": gpu["cuda_available"],
        "ram_gb": ram_gb,
        "disk_free_gb": disk_free_gb,
        "portable_models_dir": str(ROOT_DIR / "models"),
        "recommendation": {
            "tier": tier,
            "unet_profile": rec_unet,
            "video_vae": rec_vae,
            "low_vram_mode": low_vram,
            "summary": summary,
        },
    }


def _classify_model_file(filename: str) -> Optional[str]:
    """Classifica un file modello (.safetensors / .gguf) nello slot MiniMax H3."""
    low = filename.lower()
    if "taeh3" in low:
        return "taeh3"
    if "audio_vae" in low or ("audio" in low and "vae" in low):
        return "audio_vae"
    if "video_vae" in low or ("video" in low and "vae" in low):
        return "video_vae"
    if "lora" in low or "turbo" in low:
        return "lora"
    if "qwen" in low or "text_encoder" in low or "clip" in low:
        return "text_encoder"
    if "minimax" in low or "h3" in low or "unet" in low or low.endswith(".gguf"):
        return "unet"
    return None


def scan_models_folder(folder: str, max_depth: int = 4) -> Dict[str, Any]:
    """Scansiona una cartella utente alla ricerca di pesi MiniMax H3 senza copiarli."""
    base = Path(folder).expanduser()
    if not base.exists() or not base.is_dir():
        raise ValueError(f"Cartella non valida o inesistente: {folder}")

    found: List[Dict[str, Any]] = []
    base_parts = len(base.resolve().parts)

    for root, dirs, files in os.walk(base):
        depth = len(Path(root).resolve().parts) - base_parts
        if depth >= max_depth:
            dirs[:] = []
        for fname in files:
            ext = Path(fname).suffix.lower()
            if ext not in {".safetensors", ".gguf"}:
                continue
            slot = _classify_model_file(fname)
            if not slot:
                continue
            fpath = Path(root) / fname
            try:
                size_gb = round(fpath.stat().st_size / (1024**3), 2)
            except OSError:
                size_gb = 0.0
            found.append(
                {
                    "slot": slot,
                    "filename": fname,
                    "path": str(fpath.resolve()),
                    "size_gb": size_gb,
                }
            )

    found.sort(key=lambda x: (x["slot"], x["filename"]))
    return {
        "folder": str(base.resolve()),
        "count": len(found),
        "models": found,
    }
