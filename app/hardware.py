"""Rilevamento hardware, consigli modelli e scanner cartella modelli utente."""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

import psutil

from app.gpu_backend import BACKEND_XPU, backend_of, conservative_vram_gb, detect_intel_arc

logger = logging.getLogger("minimax.hardware")

ROOT_DIR = Path(__file__).resolve().parent.parent


def _configured_backend() -> str:
    from app.config import config_store

    return backend_of(config_store.data)


def _detect_gpu_info() -> Dict[str, Any]:
    """Rileva nome GPU e VRAM totale (GB) tramite torch o nvidia-smi.

    Le Intel Arc vengono cercate solo se manca una GPU NVIDIA, oppure per
    prime quando il motore è configurato per Intel.
    """
    if _configured_backend() == BACKEND_XPU:
        arc = detect_intel_arc()
        if arc:
            return arc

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

    arc = detect_intel_arc()
    if arc:
        return arc

    return {"gpu_name": "Nessuna GPU NVIDIA rilevata", "gpu_name_en": "No NVIDIA GPU detected", "vram_gb": 0.0, "cuda_available": False}


def detect_hardware_profile() -> Dict[str, Any]:
    """Restituisce specifiche hardware e profilo MiniMax H3 consigliato."""
    gpu = _detect_gpu_info()
    ram_gb = round(psutil.virtual_memory().total / (1024**3), 1)
    disk = shutil.disk_usage(ROOT_DIR)
    disk_free_gb = round(disk.free / (1024**3), 1)

    vram = gpu["vram_gb"]
    is_arc = gpu.get("gpu_backend") == BACKEND_XPU
    if is_arc:
        eff = conservative_vram_gb(vram)
        tier = "8gb" if eff <= 11.5 else "16gb"
        rec_unet = "standard"
        rec_vae = "int8" if tier == "8gb" else "fp16"
        low_vram = False
        if _configured_backend() == BACKEND_XPU:
            summary = f"Intel Arc {vram} GB (sperimentale): limiti della fascia {'8' if tier == '8gb' else '16+'} GB."
            summary_en = f"Intel Arc {vram} GB (experimental): {'8' if tier == '8gb' else '16+'} GB tier limits."
        else:
            summary = (
                f"Intel Arc {vram} GB rilevata: supporto sperimentale non attivo. "
                "Per attivarlo vedere docs/INTEL_ARC.md."
            )
            summary_en = (
                f"Intel Arc {vram} GB detected: experimental support is not enabled. "
                "See docs/INTEL_ARC.md to enable it."
            )
    elif vram <= 0:
        tier = "cpu_or_unknown"
        rec_unet = "standard"
        rec_vae = "int8"
        low_vram = False
        summary = "GPU CUDA non rilevata: verificare driver/PyTorch CUDA."
        summary_en = "CUDA GPU not detected: verify NVIDIA driver / CUDA PyTorch."
    elif vram <= 6.5:
        tier = "6gb"
        rec_unet = "standard"
        rec_vae = "int8"
        low_vram = False
        summary = f"GPU {vram} GB (tier 6 GB): Standard INT8 ConvRot + DynamicVRAM + VAE INT8 Tiled + Turbo 8-step."
        summary_en = f"GPU {vram} GB (6 GB tier): Standard INT8 ConvRot + DynamicVRAM + INT8 Tiled VAE + 8-step Turbo."
    elif vram <= 11.5:
        tier = "8gb"
        rec_unet = "standard"
        rec_vae = "int8"
        low_vram = False
        summary = f"GPU {vram} GB (tier 8 GB): Standard INT8 ConvRot + DynamicVRAM + VAE INT8 Tiled + Turbo 8-step."
        summary_en = f"GPU {vram} GB (8 GB tier): Standard INT8 ConvRot + DynamicVRAM + INT8 Tiled VAE + 8-step Turbo."
    else:
        tier = "16gb"
        rec_unet = "standard"
        rec_vae = "fp16"
        low_vram = False
        summary = f"GPU {vram} GB (tier 16+ GB): Standard INT8 ConvRot + VAE INT8/FP16 fino a 1344x768."
        summary_en = f"GPU {vram} GB (16+ GB tier): Standard INT8 ConvRot + INT8/FP16 VAE up to 1344x768."

    profile = {
        "gpu_name": gpu["gpu_name"],
        "gpu_name_en": gpu.get("gpu_name_en") or gpu["gpu_name"],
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
            "summary_en": summary_en,
        },
    }
    if is_arc:
        profile["gpu_backend"] = BACKEND_XPU
        profile["effective_vram_gb"] = eff
    return profile


def _classify_model_file(filename: str) -> Optional[str]:
    """Classifica un file modello (.safetensors) nello slot MiniMax H3."""
    low = filename.lower()
    if low.endswith(".gguf") or "nf4" in low or "taeh3" in low:
        return None
    is_h3 = ("minimax" in low or "h3" in low)
    if not is_h3:
        return None
    if "audio" in low and "vae" in low:
        return "audio_vae"
    if "minimax_h3_video_vae_fp16" in low or "minimax_h3_video_vae_int8_convrot" in low:
        return "video_vae"
    if "ref2v_turbo_8step" in low and "comfyui_bf16" in low:
        return "turbo_lora"
    if "qwen3vl" in low and "nvfp4" in low:
        return "text_encoder"
    if "qwen3vl" in low and "int4" in low:
        return "text_encoder_int4"
    if "ref2va" in low and "int8_convrot" in low:
        return "unet_model"
    if "ref2va" in low and "w6a8" in low:
        return "unet_model_fast"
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
