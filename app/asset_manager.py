"""Gestione asset modello: validazione header, linking al motore, extra_model_paths.

Strategia di linking (ADR-001, `linking.mode` in config.json):

- ``registry`` — crea un link a livello di file nello staging
  ``engine/ComfyUI/models_registry/<categoria>/<nome>``:
  hardlink (stesso volume NTFS, zero privilegi) → symlink (fallback).
- ``direct`` — registra direttamente la cartella del file sorgente in
  ``engine/ComfyUI/extra_model_paths.yaml`` (``base_path`` = cartella del file,
  categoria → ``.``): zero scritture sui file modello, zero privilegi.

In entrambe le modalità il nome file passato ai loader ComfyUI è il basename,
quindi `workflow_builder.py` non richiede adattamenti.
"""

import hashlib
import logging
import os
import struct
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import yaml

from app.config import AppConfig

logger = logging.getLogger(__name__)

# Slot configurabili -> categoria ComfyUI (chiave di extra_model_paths.yaml)
SLOT_TO_COMFY_SUBDIR = {
    "unet_model": "diffusion_models",
    "unet_model_fast": "diffusion_models",
    "text_encoder": "text_encoders",
    "text_encoder_int4": "text_encoders",
    "video_vae": "vae",
    "audio_vae": "vae",
    "turbo_lora": "loras",
    "char_swap_unet": "diffusion_models",
    "char_swap_unet_int8": "diffusion_models",
    "upscale_fast_2x": "upscale_models",
}


def usable_profiles(cfg) -> List[str]:
    """Profili modello utilizzabili: slot configurato e file presente su disco."""
    out = []
    for pid, prof in (cfg.model_profiles or {}).items():
        spec = getattr(cfg.model_assets, prof.slot, None)
        if spec and Path(spec.path).is_file():
            out.append(pid)
    return out


def verified_profiles(cfg) -> List[str]:
    """Profili con file presente e verificati (GGUF con metadati corretti)."""
    return [p for p in usable_profiles(cfg) if getattr(cfg.model_profiles[p], "verified", True)]

REGISTRY_CATEGORIES = ("diffusion_models", "text_encoders", "vae", "vae_approx", "loras", "embeddings", "upscale_models")

_MODEL_EXTENSIONS = {".safetensors", ".gguf", ".sft", ".pt", ".pth", ".ckpt"}


def validate_model_header(file_path: Path) -> Tuple[bool, str]:
    """Verifica rapida senza caricare il file in RAM: magic bytes, header e integrità offset."""
    if not file_path.exists() or not file_path.is_file():
        return False, "File non trovato su disco"
    size = file_path.stat().st_size
    if size < 1024:
        return False, f"File troppo piccolo ({size} bytes), probabilmente troncato"

    suffix = file_path.suffix.lower()
    if suffix in {".part", ".tmp", ".incomplete"}:
        suffix = Path(file_path.stem).suffix.lower()
    try:
        with open(file_path, "rb") as f:
            if suffix == ".gguf":
                magic = f.read(4)
                if magic != b"GGUF":
                    return False, f"Header GGUF non valido (magic={magic!r})"
                version = struct.unpack("<I", f.read(4))[0]
                if version not in (1, 2, 3):
                    return False, f"Versione GGUF non supportata: {version}"
                if version in (2, 3) and size >= 24:
                    tensor_count = struct.unpack("<Q", f.read(8))[0]
                    if tensor_count == 0:
                        return False, "File GGUF senza tensori (header vuoto o troncato)"
                    return True, f"GGUF v{version} valido ({tensor_count} tensori, {size / (1024**3):.2f} GB)"
                return True, f"GGUF v{version} valido ({size / (1024**3):.2f} GB)"

            elif suffix == ".safetensors":
                header_len_bytes = f.read(8)
                if len(header_len_bytes) < 8:
                    return False, "Header safetensors incompleto"
                header_len = struct.unpack("<Q", header_len_bytes)[0]
                if header_len == 0 or header_len > 100 * 1024 * 1024 or header_len + 8 > size:
                    return False, f"Lunghezza header safetensors anomala: {header_len}"
                import json

                header_json = json.loads(f.read(header_len).decode("utf-8"))
                if not isinstance(header_json, dict) or len(header_json) == 0:
                    return False, "Metadata tensori safetensors vuoti"
                max_end = 0
                for key, meta in header_json.items():
                    if key == "__metadata__" or not isinstance(meta, dict):
                        continue
                    offs = meta.get("data_offsets")
                    if isinstance(offs, list) and len(offs) == 2:
                        end_off = int(offs[1])
                        if end_off > max_end:
                            max_end = end_off
                expected_size = 8 + header_len + max_end
                if size < expected_size:
                    return (
                        False,
                        f"File safetensors troncato o incompleto ({size / (1024**3):.2f} / {expected_size / (1024**3):.2f} GB)",
                    )
                return True, f"Safetensors valido ({len(header_json)} tensori, {size / (1024**3):.2f} GB)"

            elif suffix in {".pth", ".pt", ".ckpt"}:
                magic = f.read(4)
                if magic[:2] == b"PK" or magic[:1] == b"\x80":
                    return True, f"PyTorch checkpoint valido ({size / (1024**2):.1f} MB)"
                return False, f"Header PyTorch non valido (magic={magic!r})"

            else:
                return False, f"Estensione non supportata: {suffix}"
    except Exception as exc:
        return False, f"Errore lettura header: {exc}"


def compute_sha256(file_path: Path, block_size: int = 4 * 1024 * 1024) -> str:
    """SHA256 completo di un file (usato raramente: file da decine di GB)."""
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        while block := f.read(block_size):
            h.update(block)
    return h.hexdigest()


class AssetLinker:
    """Collega ogni singolo file modello al motore Mini-ComfyUI senza duplicarlo."""

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.comfy_dir = Path(cfg.paths.install_dir) / "engine" / "ComfyUI"
        self.registry_dir = self.comfy_dir / "models_registry"
        self.link_mode = cfg.linking.mode
        self._last_results: Dict[str, dict] = {}

    # ------------------------------------------------------------------ API

    def sync_all_assets(self) -> Dict[str, dict]:
        """Valida tutti gli slot, aggiorna i link e riscrive extra_model_paths.yaml."""
        for subdir in REGISTRY_CATEGORIES:
            (self.registry_dir / subdir).mkdir(parents=True, exist_ok=True)

        linked: List[Tuple[str, str]] = []          # (categoria, nome file)
        direct: Dict[str, Dict[str, str]] = {}     # entry extra_model_paths
        results: Dict[str, dict] = {}

        assets = self.cfg.model_assets
        for slot, subdir in SLOT_TO_COMFY_SUBDIR.items():
            spec = getattr(assets, slot)
            src = Path(spec.path)
            valid, msg = validate_model_header(src)
            link_mode = "missing"
            if valid:
                link_mode = self._link_asset(slot, subdir, src, linked, direct)
            results[slot] = {
                "path": str(src),
                "filename": src.name,
                "format": spec.detected_format(),
                "valid": valid,
                "link_mode": link_mode,
                "message": msg,
                "size_gb": round(src.stat().st_size / (1024**3), 2) if src.is_file() else None,
            }

        self._sync_extra_catalog(linked, direct)
        self._sync_optional_variants(linked, direct)
        self._write_extra_model_paths_yaml(linked, direct)
        self._last_results = results
        return results

    def loader_name(self, slot: str) -> str:
        """Nome file visibile ai loader ComfyUI per lo slot (basename in tutte le modalità)."""
        spec = getattr(self.cfg.model_assets, slot)
        return Path(spec.path).name

    def loader_names(self) -> Dict[str, str]:
        return {slot: self.loader_name(slot) for slot in SLOT_TO_COMFY_SUBDIR}

    def extra_model_paths_path(self) -> Path:
        return self.comfy_dir / "extra_model_paths.yaml"

    # ------------------------------------------------------------- internals

    def _link_asset(
        self,
        slot: str,
        subdir: str,
        src: Path,
        linked: List[Tuple[str, str]],
        direct: Dict[str, Dict[str, str]],
    ) -> str:
        """Collega un singolo asset: staging (registry) o registrazione diretta."""
        if self.link_mode == "direct":
            self._register_direct(subdir, src, direct)
            return "direct"

        dst = self.registry_dir / subdir / src.name
        try:
            self._link_single_file(src, dst)
            linked.append((subdir, src.name))
            return "registry"
        except OSError as exc:
            if self.link_mode == "registry":
                raise
            logger.info(
                "[assets] %s: link non possibile (%s), uso registrazione diretta della cartella",
                slot,
                exc,
            )
            self._register_direct(subdir, src, direct)
            return "direct"

    @staticmethod
    def _link_single_file(src: Path, dst: Path) -> None:
        """Crea (o aggiorna) il link di staging src -> dst."""
        if dst.is_symlink() or dst.exists():
            try:
                if os.path.samefile(src, dst):
                    return
            except OSError:
                pass
            dst.unlink()

        dst.parent.mkdir(parents=True, exist_ok=True)
        try:
            # Hardlink: stesso volume NTFS, zero privilegi amministrativi
            os.link(src, dst)
        except OSError:
            # Fallback symlink cross-volume (Windows Developer Mode o privilegi)
            os.symlink(src, dst)

    @staticmethod
    def _register_direct(
        subdir: str, src: Path, direct: Dict[str, Dict[str, str]]
    ) -> None:
        """Registra la cartella del file in extra_model_paths.yaml (nessuna scrittura sui modelli)."""
        key = "minimax_h3_src_" + hashlib.sha1(
            f"{src.parent}|{subdir}".encode("utf-8")
        ).hexdigest()[:8]
        direct[key] = {"base_path": str(src.parent), subdir: "."}

    def _sync_extra_catalog(
        self,
        linked: List[Tuple[str, str]],
        direct: Dict[str, Dict[str, str]],
    ) -> Dict[str, int]:
        """Collega anche le voci del catalogo extra (es. embeddings)."""
        summary = {"total": 0, "ok": 0}
        for entry in self.cfg.model_assets.extra_models_catalog or []:
            path = entry.get("path", "")
            subdir = entry.get("category", "embeddings")
            if not path or subdir not in REGISTRY_CATEGORIES:
                continue
            summary["total"] += 1
            src = Path(path)
            valid, _ = validate_model_header(src)
            if not valid:
                continue
            if self.link_mode == "direct":
                self._register_direct(subdir, src, direct)
            else:
                try:
                    self._link_single_file(src, self.registry_dir / subdir / src.name)
                    linked.append((subdir, src.name))
                except OSError:
                    self._register_direct(subdir, src, direct)
            summary["ok"] += 1
        return summary

    def _sync_optional_variants(
        self,
        linked: List[Tuple[str, str]],
        direct: Dict[str, Dict[str, str]],
    ) -> None:
        """Collega varianti opzionali presenti nella stessa cartella (es. Video VAE INT8 e LoRA 4-step)."""
        assets = self.cfg.model_assets
        candidates = [
            ("vae", assets.video_vae.path, (
                "minimax_h3_video_vae_int8_convrot.safetensors",
                "minimax_h3_video_vae_fp16.safetensors",
            )),
            ("loras", assets.turbo_lora.path, (
                "minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors",
                "minimax_h3_ref2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors",
                "minimax_h3_fl2v_turbo_8step_v1.2_768p_comfyui_bf16.safetensors",
                "minimax_h3_fl2v_turbo_4step_v1.3_768p_comfyui_bf16.safetensors",
            )),
            ("text_encoders", assets.text_encoder.path, (
                "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
                "minimaxH3INT4Convrot_qwen3vl32bInt4.safetensors",
            )),
        ]
        already_linked = set(linked)
        for subdir, ref_path, names in candidates:
            parent = Path(ref_path).parent
            if not parent.is_dir():
                continue
            for fname in names:
                if (subdir, fname) in already_linked:
                    continue
                cand = parent / fname
                if not cand.is_file():
                    continue
                valid, _ = validate_model_header(cand)
                if not valid:
                    continue
                self._link_asset(f"opt_{subdir}", subdir, cand, linked, direct)
                already_linked.add((subdir, fname))

        # Decoder TAESD per l'anteprima live (vae_approx): stessa libreria, nessuna copia
        models_root = Path(assets.video_vae.path).parent.parent
        taeh3 = models_root / "vae_approx" / "taeh3.safetensors"
        if taeh3.is_file() and ("vae_approx", taeh3.name) not in already_linked:
            valid, _ = validate_model_header(taeh3)
            if valid:
                self._link_asset("opt_vae_approx", "vae_approx", taeh3, linked, direct)

    def _write_extra_model_paths_yaml(
        self,
        linked: List[Tuple[str, str]],
        direct: Dict[str, Dict[str, str]],
    ) -> None:
        """Genera engine/ComfyUI/extra_model_paths.yaml (registry + cartelle dirette)."""
        if not self.comfy_dir.exists():
            return

        data: Dict[str, dict] = {}
        # Anche le categorie con file collegati in precedenza: se il percorso nel config non e' piu' valido
        # il file resta nel registry e i workflow lo cercano per nome.
        categories = sorted({cat for cat, _ in linked} | {
            cat for cat in REGISTRY_CATEGORIES
            if (self.registry_dir / cat).is_dir()
            and any(p.is_file() and p.suffix.lower() in _MODEL_EXTENSIONS for p in (self.registry_dir / cat).iterdir())
        })
        if categories:
            entry: Dict[str, str] = {"base_path": str(self.registry_dir)}
            for cat in categories:
                entry[cat] = f"{cat}/"
            data["minimax_h3_registry"] = entry

        # Espone anche la libreria modelli utente completa (senza copiare file),
        # così tutte le LoRA, Enhancer e checkpoint FL2VA/Ref2VA scaricati sono
        # subito visibili a ComfyUI anche se in sottocartelle.
        user_root = Path(self.cfg.model_assets.video_vae.path).parent.parent
        if user_root.is_dir() and user_root.resolve() != self.registry_dir.resolve():
            lib_entry: Dict[str, str] = {"base_path": str(user_root)}
            for cat in REGISTRY_CATEGORIES:
                if (user_root / cat).is_dir():
                    lib_entry[cat] = f"{cat}/"
            if len(lib_entry) > 1:
                data["minimax_h3_user_library"] = lib_entry

        data.update(direct)

        yaml_path = self.extra_model_paths_path()
        yaml_path.write_text(
            yaml.safe_dump(data, sort_keys=False, allow_unicode=True),
            encoding="utf-8",
        )
        logger.info("[assets] extra_model_paths.yaml aggiornato (%d entry)", len(data))


def list_available_files(directory: Path, extensions: Optional[set] = None) -> List[dict]:
    """Elenca i file modello in una cartella (per il file-picker della UI)."""
    exts = extensions or _MODEL_EXTENSIONS
    out: List[dict] = []
    if not directory.is_dir():
        return out
    for item in sorted(directory.iterdir(), key=lambda p: p.name.lower()):
        if item.is_file() and item.suffix.lower() in exts:
            try:
                size_gb = round(item.stat().st_size / (1024**3), 2)
            except OSError:
                size_gb = None
            out.append(
                {"name": item.name, "path": str(item), "size_gb": size_gb}
            )
    return out