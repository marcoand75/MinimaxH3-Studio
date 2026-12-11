"""Mutatore dinamico del grafo API MiniMax H3 (ref2va).

Parte dal template `app/templates/h3_ref2va_api.json` e inietta:
- loader UNet/CLIP con switch automatico Safetensors → GGUF (UnetLoaderGGUF/CLIPLoaderGGUF);
- VAE video/audio e Turbo LoRA (+ steps commutati dal nodo switch 146);
- risoluzione (115), durata (frame modulo 17, replica del nodo 131), seed, prompt (138);
- ottimizzazioni H3 (152 Memory, 153 VBAR Residency, 154 Sparse Attention);
- da 1 a 9 coppie LoadImage → ResizeImageMaskNode collegate al dict Autogrow `ref_images`
  del nodo 136 (chiavi espanse `ref_image_0..N`: il nodo vuole un dict, non kwargs top-level).
"""

import copy
import random
from pathlib import Path
from typing import Any, Dict, List

from app.config import AppConfig


def compute_h3_frame_length(duration_sec: float, fps: int = 24) -> int:
    """Replica esatta dell'espressione del nodo 131: frame validi modulo 17."""
    raw = max(5, round(duration_sec * fps))
    return raw + (5 - (raw % 17)) % 17


class H3WorkflowBuilder:
    def __init__(self, base_template: Dict[str, Any], cfg: AppConfig):
        self.base_template = base_template
        self.cfg = cfg

    def build(
        self,
        prompt: str,
        staged_image_filenames: List[str],
        overrides: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not (1 <= len(staged_image_filenames) <= 9):
            raise ValueError("MiniMax H3 richiede da 1 a 9 immagini di riferimento")

        wf = copy.deepcopy(self.base_template)
        defaults = self.cfg.defaults
        assets = self.cfg.model_assets

        # 0. Preimpostazioni da Profilo Qualità (se quality_preset != "")
        qpreset = str(overrides.get("quality_preset") or "").strip().lower()
        if qpreset in ("draft", "balanced", "hq", "cinema"):
            cat_path = Path(__file__).resolve().parent / "models_catalog.json"
            if cat_path.exists():
                cat_data = json.loads(cat_path.read_text(encoding="utf-8"))
                vram = getattr(self.cfg, "vram_override_gb", None) or 8
                tier_key = "6gb" if vram <= 6 else ("8gb" if vram <= 8 else "16gb")
                tier_spec = cat_data.get("tiers", {}).get(tier_key, {})
                p_spec = tier_spec.get("presets", {}).get(qpreset) or tier_spec.get("presets", {}).get("hq")
                if p_spec:
                    overrides = dict(overrides)
                    overrides["steps"] = int(p_spec["steps"])
                    overrides["use_turbo_lora"] = bool(p_spec.get("use_turbo"))
                    overrides["cfg"] = float(cat_data.get("global_rules", {}).get("cfg", 1.0))
                    turbo_tag = p_spec.get("use_turbo")
                    if turbo_tag == "4step":
                        overrides["sampler_name"] = "euler"
                        overrides["scheduler"] = "simple"
                    elif turbo_tag == "8step":
                        overrides["sampler_name"] = "res_multistep"
                        overrides["scheduler"] = "beta"
                    else:
                        overrides["sampler_name"] = "res_multistep"
                        overrides["scheduler"] = "simple"

        # 1. UNet Loader (switch automatico Safetensors vs GGUF)
        #    Profilo modello: 'standard' (int8_convrot, default), 'fast' (w6a8)
        #    o 'ultra' (NF4). Lo slot deriva da config.model_profiles.
        profile = str(overrides.get("model_profile", "standard")).lower()
        profiles = getattr(self.cfg, "model_profiles", {}) or {}
        if profile not in profiles:
            profile = "standard"
        slot_name = profiles[profile].slot if profile in profiles else "unet_model"
        unet_spec = getattr(assets, slot_name, assets.unet_model)
        unet_path = Path(overrides.get("unet_path") or unet_spec.path)

        # Le Turbo LoRA sono distillate sui build "pruned": su build diversi
        # (NF4 / bf16 full) i tensori adaln non corrispondono e l'applicazione
        # fallisce. In questi casi la LoRA viene disattivata automaticamente.
        build_family = unet_path.name.lower()
        incompatible_turbo = any(tag in build_family for tag in ("nf4", "bf16"))
        turbo_skipped = False
        if unet_path.suffix.lower() == ".gguf":
            wf["127"]["class_type"] = "UnetLoaderGGUF"
            wf["127"]["inputs"] = {"unet_name": unet_path.name}
        else:
            wf["127"]["class_type"] = "UNETLoader"
            wf["127"]["inputs"] = {"unet_name": unet_path.name, "weight_dtype": "default"}

        # 2. Text Encoder Loader (switch automatico Safetensors vs GGUF)
        #    Regola: Qwen3-VL-32B sempre su CPU/RAM (mai in VRAM).
        clip_path = Path(overrides.get("text_encoder_path") or assets.text_encoder.path)
        te_device = overrides.get("text_encoder_device") or getattr(
            getattr(self.cfg, "rules", None), "text_encoder_device", "cpu"
        )
        if clip_path.suffix.lower() == ".gguf":
            wf["128"]["class_type"] = "CLIPLoaderGGUF"
            wf["128"]["inputs"] = {"clip_name": clip_path.name, "type": "minimax"}
        else:
            wf["128"]["class_type"] = "CLIPLoader"
            wf["128"]["inputs"] = {
                "clip_name": clip_path.name,
                "type": "minimax",
                "device": te_device,
            }

        # 3. Video & Audio VAE
        wf["119"]["inputs"]["vae_name"] = Path(
            overrides.get("video_vae_path") or assets.video_vae.path
        ).name
        wf["120"]["inputs"]["vae_name"] = Path(
            overrides.get("audio_vae_path") or assets.audio_vae.path
        ).name

        # 4. Turbo LoRA & Steps (nodo switch 146 → 141/142)
        use_turbo = bool(overrides.get("use_turbo_lora", defaults.use_turbo_lora))
        if use_turbo and incompatible_turbo:
            use_turbo = False
            turbo_skipped = True
        wf["146"]["inputs"]["value"] = use_turbo
        wf["145"]["inputs"]["lora_name"] = Path(
            overrides.get("turbo_lora_path") or assets.turbo_lora.path
        ).name
        wf["145"]["inputs"]["strength_model"] = float(
            overrides.get("lora_strength", defaults.lora_strength)
        )

        steps = int(overrides.get("steps") or (defaults.steps_turbo if use_turbo else defaults.steps_full))
        wf["143"]["inputs"]["value"] = steps
        wf["144"]["inputs"]["value"] = steps

        # 5. Sampler, Scheduler & Seed
        wf["123"]["inputs"]["sampler_name"] = overrides.get("sampler_name", defaults.sampler_name)
        wf["124"]["inputs"]["scheduler"] = overrides.get("scheduler", defaults.scheduler)
        wf["124"]["inputs"]["denoise"] = float(overrides.get("denoise", defaults.denoise))

        seed = int(overrides.get("seed", -1))
        if seed < 0:
            seed = random.randint(1, 2**53 - 1)
        wf["129"]["inputs"]["noise_seed"] = seed

        # 6. Risoluzione, Durata & Prompt
        wf["115"]["inputs"]["aspect_ratio"] = overrides.get(
            "aspect_ratio", defaults.aspect_ratio
        )
        wf["115"]["inputs"]["megapixels"] = float(overrides.get("megapixels", defaults.megapixels))

        duration_sec = float(overrides.get("duration_sec", defaults.duration_sec))
        max_frames = int(overrides.get("max_frames") or 0)
        if max_frames > 0:
            # Limite per fascia VRAM: riduce la durata ai frame massimi consentiti
            while compute_h3_frame_length(duration_sec, defaults.fps) > max_frames and duration_sec > 1.0:
                duration_sec = round(duration_sec - 0.5, 2)
        wf["132"]["inputs"]["value"] = duration_sec
        wf["136"]["inputs"]["length"] = compute_h3_frame_length(duration_sec, defaults.fps)
        wf["136"]["inputs"]["ref_image_size"] = overrides.get(
            "ref_image_size", defaults.ref_image_size
        )
        wf["138"]["inputs"]["value"] = prompt

        # 7. Ottimizzazioni VRAM H3 (nodi 152, 153, 154)
        model_profile = str(overrides.get("model_profile") or "standard")
        opt = defaults.h3_optimizations.model_dump()
        opt.update(overrides.get("h3_optimizations") or {})
        wf["152"]["inputs"].update(
            {
                "fused_qkv": opt["fused_qkv"],
                "mlp_memory": opt["mlp_memory"],
                "chunk_rows": int(opt["chunk_rows"]),
                "preserve_precision": bool(opt["preserve_precision"]),
                "precision_mode": opt["precision_mode"],
                "qkv_streaming_mode": opt["qkv_streaming_mode"],
                "embedding_memory_mode": opt["embedding_memory_mode"],
                "kitchen_v_memory_mode": (
                    "Standard"
                    if use_turbo
                    or (opt["kitchen_v_memory_mode"] in ("Auto", "Lower VRAM (slower)") and model_profile not in ("standard", "fast"))
                    or opt["kitchen_v_memory_mode"] == "Auto"
                    else opt["kitchen_v_memory_mode"]
                ),
            }
        )
        wf["153"]["inputs"]["residency"] = opt["vbar_residency"]
        wf["154"]["inputs"]["video_budget"] = float(opt["video_attention_budget"])
        wf["154"]["inputs"]["denser_early_late_steps"] = bool(opt["denser_early_late_steps"])

        # 7a-bis. Catena LoRA Enhancer dal catalogo (con gating NSFW e regole prompt/sampler)
        enabled_enhancers = overrides.get("enabled_enhancers") or []
        last_model_ref = ["154", 0]
        if enabled_enhancers:
            cat_path = Path(__file__).resolve().parent / "models_catalog.json"
            if cat_path.exists():
                cat_data = json.loads(cat_path.read_text(encoding="utf-8"))
                enh_map = {e["id"]: e for e in cat_data.get("enhancer_loras", [])}
                active_specs = []
                for eid in enabled_enhancers:
                    spec = enh_map.get(eid)
                    if spec and not (spec.get("nsfw") and not config.enable_nsfw):
                        active_specs.append(spec)

                both_motion = ("physics_motion" in enabled_enhancers) and ("better_motion" in enabled_enhancers)
                prompt_text = str(wf.get("125", {}).get("inputs", {}).get("prompt") or "")
                trigger_only_word = None

                for idx, spec in enumerate(active_specs):
                    nid = str(200 + idx)
                    if both_motion and spec["id"] in ("physics_motion", "better_motion"):
                        strength = 0.35 if use_turbo else 0.45
                    else:
                        strength = float(spec.get("strength_turbo", 0.7) if use_turbo else spec.get("strength_full", 0.8))
                    wf[nid] = {
                        "class_type": "LoraLoaderModelOnly",
                        "inputs": {
                            "model": last_model_ref,
                            "lora_name": spec["filename"],
                            "strength_model": strength,
                        },
                    }
                    last_model_ref = [nid, 0]

                    if spec.get("prompt_override_mode") == "trigger_only" and spec.get("trigger_word"):
                        trigger_only_word = spec["trigger_word"]
                    elif spec.get("trigger_word"):
                        tw = spec["trigger_word"]
                        if tw.lower() not in prompt_text.lower():
                            prompt_text = f"{tw}, {prompt_text}" if prompt_text else tw
                        if tw == "HMPenis" and not any(k in prompt_text.lower() for k in ("front", "back", "side")):
                            prompt_text = f"{prompt_text}, front view"
                    if spec.get("prompt_append"):
                        pa = spec["prompt_append"]
                        if pa.lower() not in prompt_text.lower():
                            prompt_text = f"{prompt_text}, {pa}" if prompt_text else pa

                    if spec.get("sampler_override") and "129" in wf:
                        wf["129"]["inputs"]["sampler_name"] = spec["sampler_override"]
                    if spec.get("scheduler_override") and "128" in wf:
                        wf["128"]["inputs"]["scheduler"] = spec["scheduler_override"]

                if "125" in wf and "inputs" in wf["125"]:
                    wf["125"]["inputs"]["prompt"] = trigger_only_word if trigger_only_word else prompt_text
                if "126" in wf and "inputs" in wf["126"]:
                    wf["126"]["inputs"]["model"] = last_model_ref

        # 7b. Anteprima opzionale ModelPreviewOverrideKJ (come workflow originale)
        if bool(overrides.get("enable_kj_preview", False)):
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
                    "taesd": "taeh3.safetensors",
                    "custom_taesd": "",
                },
            }
            if "126" in wf and "inputs" in wf["126"]:
                wf["126"]["inputs"]["model"] = ["148", 0]

# 8. Iniezione dinamica 1..9 immagini di riferimento.
        #    Nel core ComfyUI `ref_images` è un input Autogrow (TemplatePrefix
        #    "ref_image_"): in formato API va passato come DICT con le chiavi
        #    espanse ref_image_0..N, ciascuna con il link al nodo immagine.
        #    (passare "ref_images" come lista viene ignorato: il framework
        #    ricade sul default {} e le reference non arrivano al modello)
        wf["136"]["inputs"].pop("ref_images", None)
        ref_inputs: Dict[str, Any] = {}
        # Nel prompt API gli input Autogrow (TemplatePrefix) vanno passati come
        # chiavi PIATTE puntate "<base>.<name>" (es. "ref_images.ref_image_0"):
        # execution.py (_io.build_nested_inputs) le raggruppa nel dict che
        # execute() riceve come parametro "ref_images". Passare un dict annidato
        # (o "ref_image_0" top-level) perde tutte le reference in silenzio.

        resize_mp = float(overrides.get("ref_resize_mp", 1.0))
        # Regola resize reference: mai oltre il limite del profilo (default 1 MP)
        rules = getattr(self.cfg, "rules", None)
        rr = getattr(rules, "ref_resize", None) if rules is not None else None
        if rr is not None and getattr(rr, "enabled", False):
            resize_mp = min(resize_mp, float(getattr(rr, "max_megapixels", 1.0)))
        max_refs = int(overrides.get("max_refs") or 0)
        if max_refs > 0 and len(staged_image_filenames) > max_refs:
            raise ValueError(
                f"Il profilo selezionato consente max {max_refs} immagini di riferimento "
                f"(ne hai caricate {len(staged_image_filenames)})"
            )
        for idx, filename in enumerate(staged_image_filenames):
            load_id = f"90{idx}"
            resize_id = f"91{idx}"
            wf[load_id] = {
                "class_type": "LoadImage",
                "inputs": {"image": filename, "upload": "image"},
            }
            wf[resize_id] = {
                "class_type": "ResizeImageMaskNode",
                "inputs": {
                    "input": [load_id, 0],
                    "resize_type": "scale total pixels",
                    "resize_type.megapixels": resize_mp,
                    "scale_method": "area",
                },
            }
            ref_inputs[f"ref_images.ref_image_{idx}"] = [resize_id, 0]

        wf["136"]["inputs"].update(ref_inputs)

        if turbo_skipped:
            wf["_turbo_skipped"] = True
        return wf