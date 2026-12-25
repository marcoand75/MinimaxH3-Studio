"""Mutatore dinamico del grafo API MiniMax H3 (Ref2VA e FL2VA).

Parte dal template ``app/templates/h3_ref2va_api.json`` e costruisce un grafo
ComfyUI valido e privo di incompatibilità:
- Risoluzione profilo qualità (draft / balanced / hq / cinema) da ``models_catalog.json``
  oppure parametri manuali se "Personalizzato";
- Switch architettura reale ``ref2va`` (``MiniMaxH3ReferenceToVideo``) vs ``fl2va``
  (``MiniMaxH3ImageToVideo``) con matching automatico UNet e Turbo LoRA (4/8 step);
- Loader UNet/CLIP: ``UNETLoader`` (safetensors) e ``CLIPLoader`` / ``CLIPLoaderGGUF``
  con percorso relativo nella libreria utente;
- Catena ``LoraLoaderModelOnly`` per gli Enhancer applicata PRIMA delle
  ottimizzazioni VRAM, con gating NSFW, filtro architettura/nodo, risoluzione
  conflitti, trigger word, prompt append e override sampler/scheduler sui nodi 123/124;
- Ottimizzazioni VRAM: ``H3MemoryOptimization`` + ``H3AIMDOResidencyLimiter`` (omesso su
  ``16gb``) + ``H3SparseAttention`` (OFF su 4-step e ``cinema``) su checkpoint INT8/W6A8;
  i modelli UNet ``.gguf`` sono bloccati finché non si migra a ``molbal/ComfyUI-GGUF``;
- Alternative facoltative e spente per impostazione predefinita: CrispVAE (``video_vae_mode="crisp"``) e
  AnyFlow 2.0 a 4 step (``accelerator="anyflow2"``); se mancano nodo o file si torna alle scelte standard;
- Da 1 a 9 reference image per Ref2VA oppure 0/1/2 fotogrammi guida per FL2VA.
"""

import copy
import json
import random
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import AppConfig
from app.gpu_backend import BACKEND_XPU, backend_of, strip_h3_optimizations
from app.optional_nodes import comfy_at_least, node_installed
from app.platform_utils import native_path


def compute_h3_frame_length(duration_sec: float, fps: int = 24) -> int:
    """Replica esatta dell'espressione del nodo 131: frame validi modulo 17."""
    raw = max(5, round(duration_sec * fps))
    return raw + (5 - (raw % 17)) % 17


class H3WorkflowBuilder:
    def __init__(self, base_template: Dict[str, Any], cfg: AppConfig):
        self.base_template = base_template
        self.cfg = cfg

    def _models_root(self) -> Path:
        try:
            cand = native_path(self.cfg.model_assets.video_vae.path).parent.parent
            if cand.is_dir():
                return cand
        except Exception:
            pass
        return native_path(self.cfg.paths.default_models_dir)

    def _comfy_registry_dir(self) -> Path:
        return native_path(self.cfg.paths.install_dir) / "engine" / "ComfyUI" / "models_registry"

    def _custom_nodes_dir(self) -> Path:
        return native_path(self.cfg.paths.install_dir) / "engine" / "ComfyUI" / "custom_nodes"

    def _resolve_model_ref(
        self, subdirs: List[str], candidates: List[str]
    ) -> Optional[Tuple[Path, str]]:
        """Cerca il primo file esistente tra `candidates` restituendo (Path, comfy_name)."""
        reg_dir = self._comfy_registry_dir()
        m_root = self._models_root()
        for name in candidates:
            if not name:
                continue
            cand_p = native_path(name)
            if cand_p.is_absolute() and cand_p.is_file():
                resolved_cand = cand_p.resolve()
                for root in (reg_dir, m_root):
                    for sd in subdirs:
                        base = root / sd
                        if base.is_dir():
                            try:
                                return cand_p, str(resolved_cand.relative_to(base.resolve()))
                            except ValueError:
                                pass
                return cand_p, cand_p.name
            leaf = cand_p.name
            for sd in subdirs:
                reg_file = reg_dir / sd / name
                if reg_file.exists():
                    return reg_file, str(native_path(name))
            for sd in subdirs:
                base = m_root / sd
                if not base.is_dir():
                    continue
                direct = base / name
                if direct.is_file():
                    return direct, str(native_path(name))
                for p in base.rglob(leaf):
                    if p.is_file():
                        # ComfyUI su Windows indica i percorsi relativi con separatore OS ('\\'),
                        # mai '/' POSIX, altrimenti la validazione lista nodi fallisce.
                        return p, str(p.relative_to(base))
        return None

    def _load_catalog(self) -> Dict[str, Any]:
        cat_path = native_path(__file__).resolve().parent / "models_catalog.json"
        if cat_path.is_file():
            return json.loads(cat_path.read_text(encoding="utf-8"))
        return {}

    def _resolve_addon(
        self, cat_data: Dict[str, Any], addon_id: str, arch: str = ""
    ) -> Tuple[Optional[str], str]:
        """(nome del file per ComfyUI, "") se il componente facoltativo è utilizzabile, altrimenti (None, motivo)."""
        spec = next((a for a in cat_data.get("optional_addons", []) if a["id"] == addon_id), None)
        if not spec:
            return None, "non presente nel catalogo"
        if backend_of(self.cfg) == BACKEND_XPU:
            return None, "non provato su Intel Arc"
        if not node_installed(self._custom_nodes_dir(), spec["node"]):
            return None, f"nodo '{spec['node']['dir']}' mancante"
        minimum = spec.get("min_comfyui") or ""
        if not comfy_at_least(self._custom_nodes_dir().parent, minimum):
            return None, f"serve ComfyUI {minimum} o successivo"
        for f in spec["files"]:
            if arch and f.get("arch") != arch:
                continue
            hit = self._resolve_model_ref([f["category"]], [f["filename"]] + list(f.get("alt_filenames") or []))
            if hit:
                return hit[1], ""
        return None, "file del modello non trovato su disco"

    def build(
        self,
        prompt: str,
        staged_image_filenames: List[str],
        overrides: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Costruisce il grafo; con backend Intel Arc toglie le parti solo NVIDIA."""
        if backend_of(self.cfg) != BACKEND_XPU:
            return self._build_graph(prompt, staged_image_filenames, overrides)

        notes: List[str] = []
        overrides = dict(overrides)
        if str(overrides.get("arch_mode") or "").strip().lower() == "char_swap" and not overrides.get("char_swap_use_int8"):
            overrides["char_swap_use_int8"] = True
            notes.append("Intel Arc: Character Swap usa il modello INT8 al posto del GGUF.")
        wf = self._build_graph(prompt, staged_image_filenames, overrides)
        if strip_h3_optimizations(wf):
            notes.append("Intel Arc: ottimizzazioni H3 per NVIDIA disattivate.")
        if notes:
            wf["_warnings"] = list(wf.get("_warnings") or []) + notes
        return wf

    def _build_graph(
        self,
        prompt: str,
        staged_image_filenames: List[str],
        overrides: Dict[str, Any],
    ) -> Dict[str, Any]:
        arch_mode_early = str(overrides.get("arch_mode") or "auto").strip().lower()
        if arch_mode_early == "char_swap":
            tpl_path = native_path(__file__).resolve().parent / "templates" / "h3_char_swap_api.json"
            cs_tpl = json.loads(tpl_path.read_text(encoding="utf-8"))
            src_video = str(overrides.get("source_video") or "").strip()
            if not src_video:
                raise ValueError("Modalità Character Swap richiede un video sorgente.")
            use_int8 = bool(overrides.get("char_swap_use_int8", False))
            duration_mode = str(overrides.get("duration_mode") or "").strip().lower()
            if overrides.get("frames"):
                frames = int(overrides["frames"])
                if overrides.get("video_frames_24fps") and frames > int(overrides["video_frames_24fps"]):
                    # Mai oltre la lunghezza reale del sorgente (assert in RemakeConditioning).
                    frames = compute_h3_char_swap_frames(
                        int(overrides["video_frames_24fps"]),
                        int(overrides.get("max_vram_frames") or 345),
                    )
            elif duration_mode == "source" and overrides.get("video_frames_24fps"):
                # "Durata originale": massimo 17n+5 <= frame del video sorgente (cap 345).
                frames = compute_h3_char_swap_frames(
                    int(overrides["video_frames_24fps"]),
                    int(overrides.get("max_vram_frames") or 345),
                )
            elif overrides.get("duration_sec"):
                want_raw = max(90, compute_h3_frame_length(float(overrides["duration_sec"])))
                max_vram = int(overrides.get("max_vram_frames") or 345)
                src_lim = int(overrides["video_frames_24fps"]) if overrides.get("video_frames_24fps") else max_vram
                frames = compute_h3_char_swap_frames(min(want_raw, src_lim), max_vram)
            else:
                frames = compute_h3_char_swap_frames(
                    int(overrides.get("video_frames_24fps") or 124),
                    int(overrides.get("max_vram_frames") or 345),
                )
            cs_warnings: List[str] = []
            short_edge = snap_char_swap_short_edge(overrides.get("short_edge") or 480)
            if str(overrides.get("short_edge") or 480) != str(short_edge):
                cs_warnings.append(
                    f"short_edge {overrides.get('short_edge')} non valido per Viggle Remake "
                    f"(480–736 a passi di 32): usato {short_edge}."
                )
            seed = int(overrides.get("seed") if overrides.get("seed") is not None else -1)
            pins, pin_warn = sanitize_char_swap_pins(
                str(overrides.get("pins") or ""), len([x for x in staged_image_filenames if x][:3]), frames
            )
            if pin_warn:
                cs_warnings.append(pin_warn)
            wf_cs = build_char_swap_graph(
                cs_tpl,
                prompt=prompt,
                source_video_filename=src_video,
                ref_images=staged_image_filenames,
                frames=frames,
                short_edge=short_edge,
                seed=seed,
                use_int8=use_int8,
                pins=pins,
            )
            # Risolvi nomi file reali dagli slot configurati
            slot_unet = "char_swap_unet_int8" if use_int8 else "char_swap_unet"
            unet_spec = getattr(self.cfg.model_assets, slot_unet, None)
            if unet_spec and unet_spec.path:
                hit = self._resolve_model_ref(["diffusion_models", "unet"], [unet_spec.path, native_path(unet_spec.path).name])
                if hit:
                    wf_cs["100"]["inputs"]["unet_name" if not use_int8 else "unet_name"] = hit[1]
            clip_spec = getattr(self.cfg.model_assets, "text_encoder", None)
            if clip_spec and clip_spec.path:
                hit_clip = self._resolve_model_ref(["text_encoders", "clip"], [clip_spec.path, native_path(clip_spec.path).name])
                if hit_clip:
                    wf_cs["101"]["inputs"]["clip_name"] = hit_clip[1]
                    if not str(hit_clip[1]).lower().endswith(".gguf"):
                        # Regola H3: text encoder (Qwen3-VL 32B) sempre su CPU/RAM, come nel Ref2VA.
                        te_device = overrides.get("text_encoder_device") or getattr(
                            getattr(self.cfg, "rules", None), "text_encoder_device", "cpu"
                        )
                        wf_cs["101"]["class_type"] = "CLIPLoader"
                        wf_cs["101"]["inputs"] = {
                            "clip_name": hit_clip[1],
                            "type": "minimax",
                            "device": te_device,
                        }
                    else:
                        wf_cs["101"]["class_type"] = "CLIPLoaderGGUF"
                        wf_cs["101"]["inputs"] = {"clip_name": hit_clip[1], "type": "minimax"}
            v_vae = getattr(self.cfg.model_assets, "video_vae", None)
            if v_vae and v_vae.path:
                hit_v = self._resolve_model_ref(["vae"], [v_vae.path, native_path(v_vae.path).name])
                if hit_v:
                    wf_cs["102"]["inputs"]["vae_name"] = hit_v[1]
            if str(overrides.get("video_vae_mode") or "").strip().lower() == "crisp":
                # Solo la decodifica: Remake codifica il video sorgente con il VAE standard.
                crisp_name, why = self._resolve_addon(self._load_catalog(), "crispvae")
                if crisp_name:
                    wf_cs["122"] = {"class_type": "MiniMaxH3CrispVAELoader", "inputs": {"vae_name": crisp_name}}
                    wf_cs["118"]["inputs"]["vae"] = ["122", 0]
                else:
                    cs_warnings.append(f"CrispVAE non utilizzabile ({why}): usato il VAE standard.")
            a_vae = getattr(self.cfg.model_assets, "audio_vae", None)
            if a_vae and a_vae.path:
                hit_a = self._resolve_model_ref(["vae"], [a_vae.path, native_path(a_vae.path).name])
                if hit_a:
                    wf_cs["103"]["inputs"]["vae_name"] = hit_a[1]
            if cs_warnings:
                wf_cs["_warnings"] = cs_warnings
            return wf_cs

        wf = copy.deepcopy(self.base_template)
        defaults = self.cfg.defaults
        assets = self.cfg.model_assets
        cat_data = self._load_catalog()

        vram = getattr(self.cfg, "vram_override_gb", None) or overrides.get("effective_vram_gb")
        if not vram:
            try:
                from app.hardware import detect_hardware_profile
                hw = detect_hardware_profile() or {}
                vram = hw.get("effective_vram_gb") or hw.get("vram_gb") or 8
            except Exception:
                vram = 8
        vram = float(vram)
        tier_key = "6gb" if vram <= 6.5 else ("8gb" if vram <= 11.5 else "16gb")
        tier_spec = cat_data.get("tiers", {}).get(tier_key, {})
        warnings: List[str] = []

        # 0. Preimpostazioni da Profilo Qualità (se quality_preset != "")
        qpreset = str(overrides.get("quality_preset") or "").strip().lower()
        overrides = dict(overrides)
        turbo_steps_hint: Optional[int] = None
        if qpreset in ("draft", "balanced", "hq", "cinema"):
            presets = tier_spec.get("presets", {})
            p_spec = presets.get(qpreset) or (presets.get("hq") if qpreset == "cinema" else presets.get("balanced"))
            if p_spec:
                overrides["steps"] = 28 if qpreset == "cinema" else int(p_spec["steps"])
                turbo_tag = p_spec.get("use_turbo")
                overrides["use_turbo_lora"] = bool(turbo_tag)
                if p_spec.get("megapixels"):
                    overrides["megapixels"] = float(p_spec["megapixels"])
                if turbo_tag == "4step":
                    turbo_steps_hint = 4
                    overrides["sampler_name"] = p_spec.get("sampler", "euler")
                    overrides["scheduler"] = p_spec.get("scheduler", "simple")
                elif turbo_tag == "8step":
                    turbo_steps_hint = 8
                    overrides["sampler_name"] = p_spec.get("sampler", "res_multistep")
                    overrides["scheduler"] = p_spec.get("scheduler", "beta")
                else:
                    overrides["sampler_name"] = p_spec.get("sampler", "res_multistep")
                    overrides["scheduler"] = p_spec.get("scheduler", "simple")
            if qpreset == "cinema" and tier_key in ("6gb", "8gb"):
                warnings.append(f"Preset 'cinema' (28 step) su tier {tier_key}: tempi di generazione molto elevati.")

        # 0-bis. Determinazione architettura effettiva: "ref2va" vs "fl2va"
        arch_mode = str(overrides.get("arch_mode") or "auto").strip().lower()
        enh_map = {e["id"]: e for e in cat_data.get("enhancer_loras", [])}
        req_enhancers: List[str] = [str(x) for x in (overrides.get("enabled_enhancers") or [])]
        nsfw_enabled = bool(getattr(self.cfg, "enable_nsfw", False))

        if arch_mode in ("fl2va", "ref2va"):
            effective_arch = arch_mode
        else:
            # Auto: con 0 immagini o (<= 2 immagini e almeno una LoRA ammessa esclusiva fl2va) usa fl2va;
            # con >= 3 immagini resta ref2va per non perdere le reference aggiuntive.
            needs_fl2va = len(staged_image_filenames) <= 2 and any(
                (spec := enh_map.get(eid))
                and spec.get("enabled", True) is not False
                and not (spec.get("nsfw") and not nsfw_enabled)
                and spec.get("compatible_arch") == ["fl2va"]
                for eid in req_enhancers
            )
            if len(staged_image_filenames) == 0 or needs_fl2va:
                effective_arch = "fl2va"
            else:
                effective_arch = "ref2va"

        if effective_arch == "ref2va" and not (1 <= len(staged_image_filenames) <= 9):
            raise ValueError("Modalità Avatar / Multi-Riferimento richiede da 1 a 9 immagini.")

        # 1. Risoluzione UNet coerente con effective_arch (fix D3: legato al profilo)
        raw_profile = str(overrides.get("model_profile") or "standard").lower()
        profile = "compact_w6a8" if raw_profile == "fast" else raw_profile
        profiles = getattr(self.cfg, "model_profiles", {}) or {}
        if profile not in profiles:
            if raw_profile not in ("standard", "fast"):
                warnings.append(f"Profilo modello '{raw_profile}' deprecato/sconosciuto: usato 'standard'.")
            profile = "standard"
        prof_spec = profiles.get(profile)
        slot_name = prof_spec.slot if prof_spec else "unet_model"
        unet_spec = getattr(assets, slot_name, assets.unet_model)
        unet_path = native_path(overrides.get("unet_path") or unet_spec.path)
        unet_comfy_name = unet_path.name

        if effective_arch == "fl2va" and "fl2v" not in unet_path.name.lower():
            fl2_candidates: List[str] = []
            if prof_spec and getattr(prof_spec, "fl2va_asset", ""):
                fl2_candidates.append(prof_spec.fl2va_asset)
            std_spec = profiles.get("standard")
            if std_spec and getattr(std_spec, "fl2va_asset", "") and std_spec.fl2va_asset not in fl2_candidates:
                fl2_candidates.append(std_spec.fl2va_asset)
            hit = self._resolve_model_ref(["diffusion_models", "unet"], fl2_candidates)
            if hit:
                if prof_spec and getattr(prof_spec, "fl2va_asset", "") and hit[0].name != native_path(prof_spec.fl2va_asset).name:
                    warnings.append(f"FL2VA non presente per profilo '{profile}': fallback esplicito su '{hit[0].name}'.")
                unet_path, unet_comfy_name = hit
            elif arch_mode == "fl2va" or len(staged_image_filenames) == 0:
                raise ValueError(
                    "Nessun modello FL2VA trovato su disco (richiesto per modalità FL2VA o Text-to-Video con 0 immagini)."
                )
            else:
                warnings.append("Nessun modello FL2VA su disco: mantenuta architettura Ref2VA.")
                effective_arch = "ref2va"

        hit = self._resolve_model_ref(["diffusion_models", "unet"], [str(unet_path), unet_path.name])
        if hit:
            unet_path, unet_comfy_name = hit

        build_family = unet_path.name.lower()
        incompatible_turbo = "nf4" in build_family
        turbo_skipped = False
        if unet_path.suffix.lower() == ".gguf":
            raise ValueError(
                f"Modello UNet GGUF '{unet_path.name}' non supportato con city96/ComfyUI-GGUF: "
                "usare un checkpoint safetensors (pruned_int8_convrot / w6a8) oppure migrare a molbal/ComfyUI-GGUF."
            )
        else:
            wf["127"]["class_type"] = "UNETLoader"
            wf["127"]["inputs"] = {"unet_name": unet_comfy_name, "weight_dtype": "default"}

        # 2. Text Encoder Loader (Qwen3-VL su CPU/RAM) — fix D5/M2: rispetta text_encoder_mode
        te_mode = str(overrides.get("text_encoder_mode") or "nvfp4").strip().lower()
        int4_path = getattr(getattr(assets, "text_encoder_int4", None), "path", None)
        if te_mode == "int4_convrot":
            int4_hit = (
                self._resolve_model_ref(["text_encoders", "clip"], [str(int4_path), native_path(int4_path).name])
                if int4_path
                else None
            )
            if int4_hit:
                default_te_path = str(int4_hit[0])
            else:
                default_te_path = assets.text_encoder.path
                warnings.append("Text Encoder INT4 ConvRot non trovato su disco: fallback su NVFP4.")
        else:
            default_te_path = assets.text_encoder.path
        clip_path = native_path(overrides.get("text_encoder_path") or default_te_path)
        te_device = overrides.get("text_encoder_device") or getattr(
            getattr(self.cfg, "rules", None), "text_encoder_device", "cpu"
        )
        clip_comfy_name = clip_path.name
        clip_hit = self._resolve_model_ref(["text_encoders", "clip"], [str(clip_path), clip_path.name])
        if clip_hit:
            clip_path, clip_comfy_name = clip_hit
        if clip_path.suffix.lower() == ".gguf":
            if any(x in clip_path.name.lower() for x in ("minimax_h3-q2_k_m", "minimax_h3-q4_k_m")):
                warnings.append(f"Text Encoder GGUF '{clip_path.name}' noto come incompatibile con llama.cpp in ComfyUI.")
            wf["128"]["class_type"] = "CLIPLoaderGGUF"
            wf["128"]["inputs"] = {"clip_name": clip_comfy_name, "type": "minimax"}
        else:
            wf["128"]["class_type"] = "CLIPLoader"
            wf["128"]["inputs"] = {
                "clip_name": clip_comfy_name,
                "type": "minimax",
                "device": te_device,
            }

        # 3. Video & Audio VAE — fix B2/D5: centralizzato su video_vae_path -> video_vae_mode -> tier auto
        v_vae_mode = str(overrides.get("video_vae_mode") or "").strip().lower()
        if overrides.get("video_vae_path"):
            v_vae_path = native_path(str(overrides["video_vae_path"]))
        elif v_vae_mode == "int8":
            v_vae_path = native_path("minimax_h3_video_vae_int8_convrot.safetensors")
        elif v_vae_mode == "fp16":
            v_vae_path = native_path("minimax_h3_video_vae_fp16.safetensors")
        else:
            auto_vae = "minimax_h3_video_vae_fp16.safetensors" if (tier_key == "16gb" and qpreset in ("hq", "cinema")) else "minimax_h3_video_vae_int8_convrot.safetensors"
            v_vae_path = native_path(auto_vae)
        a_vae_path = native_path(overrides.get("audio_vae_path") or assets.audio_vae.path)
        v_hit = self._resolve_model_ref(["vae"], [str(v_vae_path), v_vae_path.name, native_path(assets.video_vae.path).name])
        a_hit = self._resolve_model_ref(["vae"], [a_vae_path.name])
        wf["119"]["inputs"]["vae_name"] = v_hit[1] if v_hit else v_vae_path.name
        wf["120"]["inputs"]["vae_name"] = a_hit[1] if a_hit else a_vae_path.name
        crisp_vae = False
        if v_vae_mode == "crisp" and not overrides.get("video_vae_path"):
            crisp_name, why = self._resolve_addon(cat_data, "crispvae")
            if crisp_name:
                crisp_vae = True
                wf["119"] = {"class_type": "MiniMaxH3CrispVAELoader", "inputs": {"vae_name": crisp_name}}
                if tier_key == "6gb":
                    warnings.append("CrispVAE usa più VRAM del VAE INT8: con 6 GB, se la memoria non basta, scegli INT8.")
            else:
                warnings.append(f"CrispVAE non utilizzabile ({why}): usato il VAE standard.")

        # 3-bis. AnyFlow 2.0: alternativa alla Turbo LoRA, sempre a 4 step
        anyflow_name: Optional[str] = None
        if str(overrides.get("accelerator") or "").strip().lower() == "anyflow2":
            if incompatible_turbo:
                why = "modello NF4"
            else:
                anyflow_name, why = self._resolve_addon(cat_data, "anyflow2", effective_arch)
            overrides.update(use_turbo_lora=True, steps=4, sampler_name="euler", scheduler="simple")
            turbo_steps_hint = 4
            if not anyflow_name:
                warnings.append(f"AnyFlow 2.0 non utilizzabile ({why}): usata la Turbo LoRA a 4 step.")
            elif effective_arch == "fl2va" and staged_image_filenames:
                warnings.append(
                    "AnyFlow 2.0 per FL2VA è addestrato solo da testo: con immagini di inizio o fine il risultato può variare."
                )

        # 4. Turbo LoRA (coerente con architettura fl2va vs ref2va e 4/8 step) & Steps
        use_turbo = bool(overrides.get("use_turbo_lora", defaults.use_turbo_lora))
        steps = int(overrides.get("steps") or (defaults.steps_turbo if use_turbo else defaults.steps_full))
        if use_turbo and incompatible_turbo:
            use_turbo = False
            turbo_skipped = True
            if steps < 15:
                steps = int(defaults.steps_full)
                overrides["sampler_name"] = "res_multistep"
                overrides["scheduler"] = "simple"
                warnings.append(f"Turbo LoRA disattivata su build NF4: impostati {steps} step (res_multistep/simple).")
            else:
                warnings.append("Turbo LoRA disattivata su build NF4.")

        if turbo_steps_hint is None:
            turbo_steps_hint = 4 if steps <= 5 else 8

        turbo_spec = cat_data.get("turbo_loras", {}).get(f"{effective_arch}_{turbo_steps_hint}step") or {}
        turbo_candidates: List[str] = []
        if overrides.get("turbo_lora_path"):
            turbo_candidates.append(native_path(str(overrides["turbo_lora_path"])).name)
        if turbo_spec.get("filename"):
            turbo_candidates.append(turbo_spec["filename"])
        turbo_candidates.extend(turbo_spec.get("alt_filenames") or [])
        if effective_arch == "ref2va" and native_path(assets.turbo_lora.path).name not in turbo_candidates:
            turbo_candidates.append(native_path(assets.turbo_lora.path).name)

        turbo_hit = (None, anyflow_name) if anyflow_name else self._resolve_model_ref(["loras"], turbo_candidates)
        if use_turbo and not turbo_hit:
            # Fix D6: mai eseguire 4/8 step senza Turbo LoRA -> fallback esplicito a 20 step
            use_turbo = False
            turbo_skipped = True
            steps = int(defaults.steps_full)
            overrides["sampler_name"] = "res_multistep"
            overrides["scheduler"] = "simple"
            warnings.append(f"Turbo LoRA non trovata su disco: eseguito fallback sicuro a {steps} step (res_multistep/simple).")

        if turbo_hit:
            wf["146"]["inputs"]["value"] = bool(use_turbo)
            wf["145"]["inputs"]["lora_name"] = turbo_hit[1]
            wf["145"]["inputs"]["strength_model"] = float(
                overrides.get("lora_strength", defaults.lora_strength)
            )
            if anyflow_name:
                wf["145"] = {
                    "class_type": "AnyFlow2LoraLoader",
                    "inputs": {"model": ["127", 0], "lora_name": anyflow_name, "strength": 1.0},
                }
            model_after_loras = ["141", 0]
        else:
            # Fix R1: mantenere nodo 146=False per non lasciare link pendente su nodo 142
            wf["146"]["inputs"]["value"] = False
            wf.pop("145", None)
            wf.pop("141", None)
            model_after_loras = ["127", 0]
        wf["143"]["inputs"]["value"] = steps
        wf["144"]["inputs"]["value"] = steps

        # 5. Sampler (123), Scheduler (124), CFG (126) & Seed (129)
        default_sampler = (
            turbo_spec.get("sampler", "euler")
            if (use_turbo and turbo_steps_hint == 4)
            else defaults.sampler_name
        )
        wf["123"]["inputs"]["sampler_name"] = overrides.get("sampler_name") or default_sampler
        wf["124"]["inputs"]["scheduler"] = overrides.get("scheduler") or defaults.scheduler
        wf["124"]["inputs"]["denoise"] = float(overrides.get("denoise", defaults.denoise))
        if anyflow_name:
            # Griglia su cui è stata addestrata la LoRA (ultimo passo accorciato).
            wf["124"] = {
                "class_type": "AnyFlow2Sigmas",
                "inputs": {"steps": 4, "mode": "ref2va" if effective_arch == "ref2va" else "t2va"},
            }

        seed = int(overrides.get("seed", -1))
        if seed < 0:
            seed = random.randint(1, 2**53 - 1)
        wf["129"]["inputs"]["noise_seed"] = seed

        # 6. Catena LoRA Enhancer dal catalogo (gating NSFW + architettura + conflitti)
        custom_nodes_dir = self._custom_nodes_dir()

        valid_specs: List[Tuple[Dict[str, Any], str]] = []
        blocked_ids: set[str] = set()
        for eid in req_enhancers:
            if eid in blocked_ids:
                warnings.append(f"LoRA '{eid}' scartata per conflitto con un'altra LoRA selezionata.")
                continue
            spec = enh_map.get(eid)
            if not spec:
                warnings.append(f"LoRA '{eid}' non presente nel catalogo.")
                continue
            if spec.get("enabled", True) is False:
                warnings.append(f"LoRA '{eid}' disabilitata ({spec.get('requires_pipeline', 'non supportata')}).")
                continue
            if spec.get("nsfw") and not nsfw_enabled:
                warnings.append(f"LoRA '{eid}' scartata: NSFW disabilitato.")
                continue
            if effective_arch not in (spec.get("compatible_arch") or []):
                warnings.append(f"LoRA '{eid}' scartata: incompatibile con architettura '{effective_arch}'.")
                continue
            req_node = spec.get("requires_node")
            if req_node and not (custom_nodes_dir / req_node).exists():
                warnings.append(f"LoRA '{eid}' scartata: nodo '{req_node}' mancante.")
                continue
            cands = [spec.get("filename"), spec.get("download_filename")] + list(spec.get("alt_filenames") or [])
            lora_hit = self._resolve_model_ref(["loras"], [c for c in cands if c])
            if not lora_hit:
                warnings.append(f"LoRA '{eid}' scartata: file non trovato su disco.")
                continue
            valid_specs.append((spec, lora_hit[1]))
            for inc in spec.get("incompatible_with") or []:
                blocked_ids.add(inc)

        valid_specs.sort(key=lambda item: int(item[0].get("priority", 50)))

        prompt_text = str(prompt or "")
        used_modality_loader = False
        if valid_specs:
            active_ids = {s["id"] for s, _ in valid_specs}
            if len(valid_specs) > 3 or (use_turbo and len(valid_specs) > 2):
                suffix = " con Turbo" if use_turbo else ""
                warnings.append(f"Attive {len(valid_specs)} Enhancer LoRA contemporanee: possibile degrado qualità{suffix}.")
            if "avatar_realism" in active_ids:
                warnings.append("LoRA 'avatar_realism' attiva (trigger 'r34l1sm' iniettato): in scene con dialogo H3 può pronunciarlo ad alta voce.")
            both_motion = ("physics_motion" in active_ids) and ("better_motion" in active_ids)
            trigger_only_word: Optional[str] = None
            next_nid = 200
            modality_groups: Dict[Tuple[float, float, bool], List[Tuple[str, float]]] = {}

            for spec, lora_name in valid_specs:
                if both_motion and spec["id"] in ("physics_motion", "better_motion"):
                    strength = 0.35 if use_turbo else 0.45
                else:
                    strength = float(spec.get("strength_turbo", 0.7) if use_turbo else spec.get("strength_full", 0.8))

                use_modality = False
                if spec.get("preferred_loader") == "H3ModalityLoraLoader":
                    mod_dir_name = str(spec.get("modality_node") or "ComfyUI-H3-Modality-Lora-Loader")
                    if (custom_nodes_dir / mod_dir_name).exists():
                        use_modality = True
                    else:
                        warnings.append(
                            f"LoRA '{spec['id']}': nodo '{mod_dir_name}' mancante, "
                            "caricata con fallback LoraLoaderModelOnly (senza isolamento audio)."
                        )

                if use_modality:
                    mod_audio = float(spec.get("modality_audio", 0.0))
                    mod_text = float(spec.get("modality_text", 0.0))
                    evict = bool(spec.get("evict_model", True))
                    gkey = (mod_audio, mod_text, evict)
                    modality_groups.setdefault(gkey, []).append((lora_name, strength))
                else:
                    nid = str(next_nid)
                    next_nid += 1
                    wf[nid] = {
                        "class_type": "LoraLoaderModelOnly",
                        "inputs": {
                            "model": model_after_loras,
                            "lora_name": lora_name,
                            "strength_model": strength,
                        },
                    }
                    model_after_loras = [nid, 0]

                if spec.get("prompt_override_mode") == "trigger_only" and spec.get("trigger_word"):
                    trigger_only_word = spec["trigger_word"]
                elif spec.get("trigger_word"):
                    tw = spec["trigger_word"]
                    if not re.search(rf"\b{re.escape(tw)}\b", prompt_text or "", re.IGNORECASE):
                        prompt_text = f"{tw}, {prompt_text}" if prompt_text else tw
                    if tw == "HMPenis" and not re.search(r"\b(front|back|side)\b", prompt_text or "", re.IGNORECASE):
                        prompt_text = f"{prompt_text}, front view"

                if spec.get("prompt_append"):
                    pa = spec["prompt_append"]
                    if pa.lower() not in prompt_text.lower():
                        prompt_text = f"{prompt_text}, {pa}" if prompt_text else pa

                # Fix D11: mai sovrascrivere sampler/scheduler in 4-step draft
                if not (use_turbo and steps <= 4):
                    if spec.get("sampler_override") and "123" in wf:
                        wf["123"]["inputs"]["sampler_name"] = spec["sampler_override"]
                    if spec.get("scheduler_override") and "124" in wf:
                        wf["124"]["inputs"]["scheduler"] = spec["scheduler_override"]

            for (mod_audio, mod_text, evict), group_items in modality_groups.items():
                nid = str(next_nid)
                next_nid += 1
                if len(group_items) == 1:
                    video_str = group_items[0][1]
                    stack = [{"lora": group_items[0][0], "str": 1.0}]
                else:
                    video_str = 1.0
                    stack = [{"lora": ln, "str": st} for ln, st in group_items]
                wf[nid] = {
                    "class_type": "H3ModalityLoraLoader",
                    "inputs": {
                        "model": model_after_loras,
                        "stack_data": json.dumps(stack, ensure_ascii=False),
                        "audio": mod_audio,
                        "video": video_str,
                        "text": mod_text,
                        "evict_model": evict,
                    },
                }
                model_after_loras = [nid, 0]
                used_modality_loader = True

            if trigger_only_word:
                prompt_text = trigger_only_word

        # 7. Risoluzione, Durata & Prompt (nodo 138)
        wf["115"]["inputs"]["aspect_ratio"] = overrides.get("aspect_ratio") or defaults.aspect_ratio
        wf["115"]["inputs"]["megapixels"] = float(overrides.get("megapixels", defaults.megapixels))

        duration_sec = float(overrides.get("duration_sec", defaults.duration_sec))
        vram_tiers_cfg = getattr(self.cfg, "vram_tiers", {}) or {}
        tier_limits = vram_tiers_cfg.get(tier_key)
        raw_max_frames = int(overrides.get("max_frames") or (getattr(tier_limits, "max_frames", 0) if tier_limits else 0) or 0)
        max_frames = min(raw_max_frames, 362) if raw_max_frames > 0 else 362
        orig_dur = duration_sec
        while compute_h3_frame_length(duration_sec, defaults.fps) > max_frames and duration_sec > 0.5:
            duration_sec = round(duration_sec - 0.5, 2)
        if duration_sec < orig_dur:
            warnings.append(f"Durata ridotta da {orig_dur}s a {duration_sec}s per limite max {max_frames} frame ({tier_key}).")
        target_frames = compute_h3_frame_length(duration_sec, defaults.fps)
        wf["132"]["inputs"]["value"] = duration_sec
        wf["138"]["inputs"]["value"] = prompt_text

        # 8. Ottimizzazioni VRAM H3 (matrice §5.2, rispettando overrides espliciti B11/M1)
        manual_h3 = bool(overrides.get("h3_optimizations_manual", False)) or (qpreset == "")
        user_h3_opt = (
            {k: v for k, v in (overrides.get("h3_optimizations") or {}).items() if v not in (None, "")}
            if manual_h3
            else {}
        )
        opt = defaults.h3_optimizations.model_dump()
        opt.update(user_h3_opt)
        tier_chunk_rows = 2048 if tier_key == "6gb" else 4096
        if use_turbo or tier_key == "16gb":
            tier_kitchen = "Standard"
        elif tier_key == "6gb" or (tier_key == "8gb" and target_frames > 158):
            tier_kitchen = "Lower VRAM (slower)"
        else:
            tier_kitchen = "Standard"

        chunk_rows = int(overrides.get("chunk_rows") or user_h3_opt.get("chunk_rows") or tier_chunk_rows)
        if anyflow_name:
            # Senza questo nodo H3MemoryOptimization scavalcherebbe le teste di AnyFlow.
            wf["155"] = {
                "class_type": "H3AnyFlowBridge",
                "inputs": {"model": model_after_loras, "chunk_rows": chunk_rows},
            }
            model_after_loras = ["155", 0]
        wf["152"]["inputs"].update(
            {
                "model": model_after_loras,
                "fused_qkv": opt["fused_qkv"],
                "mlp_memory": opt["mlp_memory"],
                "chunk_rows": chunk_rows,
                "precision_mode": opt["precision_mode"],
                "qkv_streaming_mode": opt["qkv_streaming_mode"],
                "kitchen_v_memory_mode": user_h3_opt.get("kitchen_v_memory_mode") or tier_kitchen,
            }
        )
        if used_modality_loader and "152" in wf:
            # H3ModalityLoraLoader usa object_patches sui forward di qkv_proj/fc1/fc2:
            # QKV streaming e MLP memory di H3-Optimizations leggono i pesi grezzi
            # saltando quei wrapper. Disattivarli garantisce l'isolamento video/audio/testo.
            wf["152"]["inputs"]["qkv_streaming_mode"] = "Off"
            wf["152"]["inputs"]["mlp_memory"] = "off"
            warnings.append(
                "H3ModalityLoraLoader attiva: qkv_streaming_mode='Off' e mlp_memory='off' "
                "impostati su H3MemoryOptimization per evitare il bypass dei wrapper LoRA."
            )
        last_model_ref = ["152", 0]

        u_res = user_h3_opt.get("vbar_residency")
        if tier_key == "16gb" and not u_res:
            wf.pop("153", None)
        else:
            if tier_key == "6gb":
                tier_residency = "0 blocks" if target_frames > 124 else "2 blocks"
            elif tier_key == "8gb":
                tier_residency = "2 blocks" if target_frames > 158 else "stock"
            else:
                tier_residency = "stock"
            wf["153"]["inputs"]["model"] = last_model_ref
            wf["153"]["inputs"]["residency"] = u_res or tier_residency
            last_model_ref = ["153", 0]

        u_bud = user_h3_opt.get("video_attention_budget")
        sparse_off = (use_turbo and steps <= 4) or qpreset == "cinema" or steps >= 28
        if anyflow_name or (sparse_off and u_bud is None):
            wf.pop("154", None)
        else:
            tier_budget = 0.35 if use_turbo else (0.25 if tier_key == "6gb" else 0.20)
            wf["154"]["inputs"]["model"] = last_model_ref
            wf["154"]["inputs"]["video_budget"] = float(u_bud if u_bud is not None else tier_budget)
            wf["154"]["inputs"]["denser_early_late_steps"] = bool(user_h3_opt.get("denser_early_late_steps", True))
            last_model_ref = ["154", 0]

        if "126" in wf and "inputs" in wf["126"]:
            wf["126"]["inputs"]["model"] = last_model_ref

        # 8b. Anteprima opzionale ModelPreviewOverrideKJ (se abilitata e taeh3 presente)
        if bool(overrides.get("enable_kj_preview", False)):
            tae_hit = self._resolve_model_ref(["vae_approx"], ["taeh3.safetensors"])
            if not tae_hit:
                warnings.append("Anteprima KJ disabilitata: 'taeh3.safetensors' non trovato in vae_approx.")
            else:
                pframes = max(1, min(60, int(overrides.get("preview_frames") or 20)))
                wf["148"] = {
                    "class_type": "ModelPreviewOverrideKJ",
                    "inputs": {
                        "model": last_model_ref,
                        "max_resolution": 480,
                        "jpeg_quality": 80,
                        "suppress_default_preview": True,
                        "preview_frames": pframes,
                        "preview_fps": 2,
                        "tiny_vae": tae_hit[1],
                    },
                }
                if "126" in wf and "inputs" in wf["126"]:
                    wf["126"]["inputs"]["model"] = ["148", 0]

        # 9. Condizionamento visivo (nodo 136): Ref2VA vs FL2VA
        resize_mp = float(overrides.get("ref_resize_mp", tier_spec.get("max_ref_megapixels", 1.0)))
        rules = getattr(self.cfg, "rules", None)
        rr = getattr(rules, "ref_resize", None) if rules is not None else None
        if rr is not None and getattr(rr, "enabled", False):
            resize_mp = min(resize_mp, float(getattr(rr, "max_megapixels", 1.0)))

        for i in range(9):
            wf.pop(f"90{i}", None)
            wf.pop(f"91{i}", None)

        refs_to_load = staged_image_filenames[:2] if effective_arch == "fl2va" else staged_image_filenames
        if effective_arch == "fl2va" and len(staged_image_filenames) > 2:
            warnings.append("Modalità FL2VA supporta max 2 immagini (first/last frame): le altre sono state ignorate.")

        for idx, filename in enumerate(refs_to_load):
            load_id = f"90{idx}"
            resize_id = f"91{idx}"
            wf[load_id] = {
                "class_type": "LoadImage",
                "inputs": {"image": filename, "upload": "image"},
            }
            if effective_arch == "fl2va":
                wf[resize_id] = {
                    "class_type": "ImageScale",
                    "inputs": {
                        "image": [load_id, 0],
                        "upscale_method": "lanczos",
                        "width": ["115", 0],
                        "height": ["115", 1],
                        "crop": "center",
                    },
                }
            else:
                wf[resize_id] = {
                    "class_type": "ResizeImageMaskNode",
                    "inputs": {
                        "input": [load_id, 0],
                        "resize_type": "scale total pixels",
                        "resize_type.megapixels": resize_mp,
                        "scale_method": "area",
                    },
                }

        if effective_arch == "fl2va":
            fl2_inputs: Dict[str, Any] = {
                "clip": ["128", 0],
                "vae": ["119", 0],
                "prompt": ["138", 0],
                "width": ["115", 0],
                "height": ["115", 1],
                "length": target_frames,
            }
            m1_fl = str(((overrides.get("modifiers") or {}) if isinstance(overrides.get("modifiers"), dict) else {}).get("m1") or "none")
            if len(refs_to_load) == 1 and m1_fl == "last_frame":
                # M1 "ultimo fotogramma" con una sola immagine: ancorata alla fine, non all'inizio.
                fl2_inputs["last_frame"] = ["910", 0]
            else:
                if len(refs_to_load) >= 1:
                    fl2_inputs["first_frame"] = ["910", 0]
                if len(refs_to_load) >= 2:
                    fl2_inputs["last_frame"] = ["911", 0]
            wf["136"] = {
                "class_type": "MiniMaxH3ImageToVideo",
                "inputs": fl2_inputs,
            }
        else:
            max_refs = int(overrides.get("max_refs") or (getattr(tier_limits, "max_refs", 0) if tier_limits else 0) or 0)
            if max_refs > 0 and len(staged_image_filenames) > max_refs:
                raise ValueError(
                    f"Il profilo selezionato consente max {max_refs} immagini di riferimento "
                    f"(ne hai caricate {len(staged_image_filenames)})"
                )
            wf["136"]["inputs"].pop("ref_images", None)
            for old_k in [k for k in wf["136"]["inputs"] if k.startswith("ref_images.")]:
                wf["136"]["inputs"].pop(old_k, None)
            wf["136"]["inputs"]["length"] = target_frames
            default_ref_size = "match" if (use_turbo and steps <= 4) else "max"
            wf["136"]["inputs"]["ref_image_size"] = overrides.get("ref_image_size") or default_ref_size
            ref_inputs = {
                f"ref_images.ref_image_{idx}": [f"91{idx}", 0]
                for idx in range(len(refs_to_load))
            }
            wf["136"]["inputs"].update(ref_inputs)

            # M3: video/audio di riferimento reali (Autogrow ref_videos / ref_audios del nodo 136).
            # I video entrano senza colonna sonora (solo motion/visivo): i tag restano <Video k> e
            # gli audio standalone <Audio j>, numerati per tipo come nella presentazione del nodo.
            m3 = ((overrides.get("modifiers") or {}).get("m3") or {}) if isinstance(overrides.get("modifiers"), dict) else {}
            vids = [str(v.get("file")) for v in (m3.get("video_refs") or []) if isinstance(v, dict) and v.get("file")][:3]
            auds = [str(a.get("file")) for a in (m3.get("audio_refs") or []) if isinstance(a, dict) and a.get("file")][:3]
            for k, vname in enumerate(vids):
                vid_id = f"95{k}"
                wf[vid_id] = {
                    "class_type": "VHS_LoadVideo",
                    "inputs": {
                        "video": vname,
                        "force_rate": 24,
                        "force_size": "Disabled",
                        "custom_width": 0,
                        "custom_height": 0,
                        # Il nodo accetta reference video da 2 a 15 s a 24 fps.
                        "frame_load_cap": 360,
                        "skip_first_frames": 0,
                        "select_every_nth": 1,
                    },
                }
                wf["136"]["inputs"][f"ref_videos.ref_video_{k}"] = [vid_id, 0]
            for k, aname in enumerate(auds):
                aud_id = f"96{k}"
                wf[aud_id] = {"class_type": "LoadAudio", "inputs": {"audio": aname}}
                wf["136"]["inputs"][f"ref_audios.ref_audio_{k}"] = [aud_id, 0]

            # M1: ancoraggio temporale reale con MiniMaxH3AddGuide (prima era solo testo nel prompt).
            m1 = str(((overrides.get("modifiers") or {}) if isinstance(overrides.get("modifiers"), dict) else {}).get("m1") or "none")
            guides: List[Tuple[str, int]] = []
            if m1 == "first_frame" and refs_to_load:
                guides.append(("900", 0))
            elif m1 == "last_frame" and refs_to_load:
                guides.append(("900", -1))
            elif m1 == "first_and_last":
                if len(refs_to_load) >= 2:
                    guides = [("900", 0), ("901", -1)]
                else:
                    warnings.append("M1 primo+ultimo fotogramma richiede 2 immagini: keyframe ignorato.")
            cond_ref: List[Any] = ["136", 0]
            for gi, (img_node, fidx) in enumerate(guides):
                gid = f"97{gi}"
                wf[gid] = {
                    "class_type": "MiniMaxH3AddGuide",
                    "inputs": {
                        "positive": cond_ref,
                        "vae": ["119", 0],
                        "latent": ["136", 1],
                        "image": [img_node, 0],
                        "frame_idx": fidx,
                    },
                }
                cond_ref = [gid, 0]
            if guides and "126" in wf:
                wf["126"]["inputs"]["conditioning"] = cond_ref

        # VAEDecodeTiled automatico su tier 6GB/8GB o su 16GB > 243 frame (fix B3)
        use_tiled = overrides.get("vae_tiled")
        if use_tiled is None:
            use_tiled = bool(tier_spec.get("vae_tiled", False)) or (tier_key == "16gb" and target_frames > 243)
        # CrispVAE decodifica già a blocchi e ignora le impostazioni di tiling.
        if bool(use_tiled) and not crisp_vae:
            tile_size = int(tier_spec.get("vae_tile_size", 512) if tier_key != "16gb" else 512)
            overlap = int(tier_spec.get("vae_overlap", 64))
            wf["122"] = {
                "class_type": "VAEDecodeTiled",
                "inputs": {
                    "samples": ["125", 0],
                    "vae": ["119", 0],
                    "tile_size": tile_size,
                    "overlap": overlap,
                    "temporal_size": 64,
                    "temporal_overlap": 8,
                },
            }

        if turbo_skipped:
            wf["_turbo_skipped"] = True
        if warnings:
            wf["_warnings"] = warnings
        return wf



CHAR_SWAP_SHORT_EDGES = list(range(480, 737, 32))


def snap_char_swap_short_edge(value: Any) -> int:
    """short_edge valido per RemakeConditioning: 480..736 a passi di 32 (480 e 736 documentati)."""
    try:
        v = int(float(value))
    except (TypeError, ValueError):
        return 480
    return min(CHAR_SWAP_SHORT_EDGES, key=lambda x: (abs(x - v), -x))


def sanitize_char_swap_pins(pins: str, n_refs: int, frames: int) -> Tuple[str, Optional[str]]:
    """RemakeConditioning vuole 0 pin oppure esattamente un pin per reference, in [0, frames)."""
    raw = [p for p in (pins or "").replace(",", " ").split() if p]
    if not raw:
        return "", None
    try:
        vals = [int(p) for p in raw]
    except ValueError:
        return "", f"Pins '{pins}' non numerici: ancoraggio disattivato."
    if any(v < 0 or v >= int(frames) for v in vals):
        return "", f"Pins '{pins}' fuori dall'intervallo [0, {int(frames)}): ancoraggio disattivato."
    if len(vals) != n_refs:
        return "", (
            f"Pins '{pins}': Viggle Remake richiede un pin per ciascuna delle {n_refs} immagini "
            "(oppure nessuno): ancoraggio disattivato, le immagini restano reference."
        )
    return ", ".join(str(v) for v in vals), None


def compute_h3_char_swap_frames(video_frames_at_24fps: int, max_vram_frames: int = 345) -> int:
    """Calcola il massimo numero di frame 17n+5 in [90, 345] <= min(video_frames, max_vram_frames)."""
    limit = min(int(video_frames_at_24fps), int(max_vram_frames), 345)
    if limit < 90:
        raise ValueError("Il video sorgente per Character Swap deve durare almeno 3.75 secondi (90 frame a 24 fps).")
    n = (limit - 5) // 17
    return max(90, 17 * n + 5)


def build_char_swap_graph(
    base_template: Dict[str, Any],
    prompt: str,
    source_video_filename: str,
    ref_images: List[str],
    frames: int = 124,
    short_edge: int = 480,
    seed: int = -1,
    use_int8: bool = False,
    pins: str = "",
) -> Dict[str, Any]:
    """Costruisce il grafo API per Character Swap (Viggle Remake GGUF/INT8)."""
    if not ref_images:
        raise ValueError("Character Swap richiede almeno 1 immagine di riferimento (Persona da sostituire).")
    wf = copy.deepcopy(base_template)
    if use_int8:
        wf["100"]["class_type"] = "UNETLoader"
        wf["100"]["inputs"] = {
            "unet_name": "viggle_remake_swap_pruned_int8_convrot.safetensors",
            "weight_dtype": "default",
        }
    wf["104"]["inputs"]["video"] = source_video_filename
    wf["104"]["inputs"]["frame_load_cap"] = int(frames)
    wf["110"]["inputs"]["prompt"] = prompt or ""
    wf["110"]["inputs"]["pins"] = pins or ""
    wf["110"]["inputs"]["frames"] = max(90, int(frames))
    wf["110"]["inputs"]["short_edge"] = int(short_edge)
    wf["113"]["inputs"]["seed"] = random.randint(0, 2**31 - 1) if seed < 0 else int(seed)

    wf["105"]["inputs"]["image"] = ref_images[0]
    if len(ref_images) >= 2 and ref_images[1]:
        wf["106"]["inputs"]["image"] = ref_images[1]
    else:
        wf.pop("106", None)
        wf["110"]["inputs"].pop("ref_2", None)

    if len(ref_images) >= 3 and ref_images[2]:
        wf["107"]["inputs"]["image"] = ref_images[2]
    else:
        wf.pop("107", None)
        wf["110"]["inputs"].pop("ref_3", None)
    return wf


def build_postprocess_graph(
    base_template: Dict[str, Any],
    input_video_filename: str,
    upscale_mode: str = "none",
    rife_mode: str = "none",
    source_fps: int = 24,
    filename_prefix: str = "h3_postprocessed",
) -> Dict[str, Any]:
    """Costruisce il grafo API globale Pass 2 (Upscale + RIFE)."""
    wf = copy.deepcopy(base_template)
    wf["200"]["inputs"]["video"] = input_video_filename
    wf["204"]["inputs"]["filename_prefix"] = filename_prefix

    frames_ref: List[Any] = ["200", 0]
    if upscale_mode in ("fast_2x", "relayvsr_2x"):
        wf["201"]["inputs"]["model_name"] = "RealESRGAN_x2plus.pth"
        wf["202"]["inputs"]["image"] = frames_ref
        frames_ref = ["202", 0]
    else:
        wf.pop("201", None)
        wf.pop("202", None)

    if rife_mode == "2x_48fps":
        wf["203"]["inputs"]["multiplier"] = 2
        wf["203"]["inputs"]["frames"] = frames_ref
        frames_ref = ["203", 0]
        out_fps = source_fps * 2
    elif rife_mode == "60fps":
        # 24 fps x5 = 120 fps, poi 1 frame su 2 = 60 fps esatti: durata e sincronia audio invariate.
        # (multiplier 3 dava 72 fps salvati a 60 fps: video +20% e audio fuori sincrono.)
        mult = 5 if int(source_fps) == 24 else max(2, round(120 / max(1, int(source_fps))))
        wf["203"]["inputs"]["multiplier"] = mult
        wf["203"]["inputs"]["frames"] = frames_ref
        frames_ref = ["203", 0]
        produced = int(source_fps) * mult
        if produced % 60 == 0 and produced > 60:
            wf["205"] = {
                "class_type": "VHS_SelectEveryNthImage",
                "inputs": {"images": frames_ref, "select_every_nth": produced // 60, "skip_first_images": 0},
            }
            frames_ref = ["205", 0]
            out_fps = 60
        else:
            out_fps = produced
    else:
        wf.pop("203", None)
        out_fps = source_fps

    wf["204"]["inputs"]["images"] = frames_ref
    wf["204"]["inputs"]["frame_rate"] = out_fps
    return wf
