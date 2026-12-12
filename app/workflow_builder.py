"""Mutatore dinamico del grafo API MiniMax H3 (Ref2VA e FL2VA).

Parte dal template ``app/templates/h3_ref2va_api.json`` e costruisce un grafo
ComfyUI valido e privo di incompatibilità:
- Risoluzione profilo qualità (draft / balanced / hq / cinema) da ``models_catalog.json``
  oppure parametri manuali se "Personalizzato";
- Switch architettura reale ``ref2va`` (``MiniMaxH3ReferenceToVideo``) vs ``fl2va``
  (``MiniMaxH3ImageToVideo``) con matching automatico UNet e Turbo LoRA (4/8 step);
- Loader UNet/CLIP automatico Safetensors vs GGUF (``UNETLoader``/``UnetLoaderGGUF``,
  ``CLIPLoader``/``CLIPLoaderGGUF``) e percorso relativo nella libreria utente;
- Catena ``LoraLoaderModelOnly`` per gli Enhancer applicata PRIMA delle
  ottimizzazioni VRAM, con gating NSFW, filtro architettura/nodo, risoluzione
  conflitti, trigger word, prompt append e override sampler/scheduler sui nodi 123/124;
- Ottimizzazioni VRAM: ``MiniMaxH3HeadGroupQKV`` automatico su GGUF (evita crash
  ``comfy_kitchen`` su Windows) oppure ``H3MemoryOptimization`` + ``H3AIMDOResidencyLimiter``
  + ``H3SparseAttention`` su checkpoint INT8/W6A8;
- Da 1 a 9 reference image per Ref2VA oppure 0/1/2 fotogrammi guida per FL2VA.
"""

import copy
import json
import random
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from app.config import AppConfig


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
            cand = Path(self.cfg.model_assets.video_vae.path).parent.parent
            if cand.is_dir():
                return cand
        except Exception:
            pass
        return Path(self.cfg.paths.default_models_dir)

    def _comfy_registry_dir(self) -> Path:
        return Path(self.cfg.paths.install_dir) / "engine" / "ComfyUI" / "models_registry"

    def _custom_nodes_dir(self) -> Path:
        return Path(self.cfg.paths.install_dir) / "engine" / "ComfyUI" / "custom_nodes"

    def _resolve_model_ref(
        self, subdirs: List[str], candidates: List[str]
    ) -> Optional[Tuple[Path, str]]:
        """Cerca il primo file esistente tra `candidates` restituendo (Path, comfy_name)."""
        reg_dir = self._comfy_registry_dir()
        m_root = self._models_root()
        for name in candidates:
            if not name:
                continue
            for sd in subdirs:
                reg_file = reg_dir / sd / name
                if reg_file.exists():
                    return reg_file, str(Path(name))
            for sd in subdirs:
                base = m_root / sd
                if not base.is_dir():
                    continue
                direct = base / name
                if direct.is_file():
                    return direct, str(Path(name))
                for p in base.rglob(name):
                    if p.is_file():
                        # ComfyUI su Windows indica i percorsi relativi con separatore OS ('\\'),
                        # mai '/' POSIX, altrimenti la validazione lista nodi fallisce.
                        return p, str(p.relative_to(base))
        return None

    def _load_catalog(self) -> Dict[str, Any]:
        cat_path = Path(__file__).resolve().parent / "models_catalog.json"
        if cat_path.is_file():
            return json.loads(cat_path.read_text(encoding="utf-8"))
        return {}

    def build(
        self,
        prompt: str,
        staged_image_filenames: List[str],
        overrides: Dict[str, Any],
    ) -> Dict[str, Any]:
        wf = copy.deepcopy(self.base_template)
        defaults = self.cfg.defaults
        assets = self.cfg.model_assets
        cat_data = self._load_catalog()

        vram = getattr(self.cfg, "vram_override_gb", None) or 8
        tier_key = "6gb" if vram <= 6.5 else ("8gb" if vram <= 11.5 else "16gb")
        tier_spec = cat_data.get("tiers", {}).get(tier_key, {})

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
                overrides["cfg"] = float(cat_data.get("global_rules", {}).get("cfg", 1.0))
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
            if "video_vae_path" not in overrides:
                if vram <= 8.5:
                    vae_hit = self._resolve_model_ref(["vae"], ["minimax_h3_video_vae_int8_convrot.safetensors"])
                    if vae_hit:
                        overrides["video_vae_path"] = str(vae_hit[0])
                else:
                    vae_hit = self._resolve_model_ref(["vae"], ["minimax_h3_video_vae_fp16.safetensors"])
                    if vae_hit:
                        overrides["video_vae_path"] = str(vae_hit[0])

        # 0-bis. Determinazione architettura effettiva: "ref2va" vs "fl2va"
        arch_mode = str(overrides.get("arch_mode") or "auto").strip().lower()
        enh_map = {e["id"]: e for e in cat_data.get("enhancer_loras", [])}
        req_enhancers: List[str] = [str(x) for x in (overrides.get("enabled_enhancers") or [])]
        nsfw_enabled = bool(getattr(self.cfg, "enable_nsfw", False))

        if arch_mode in ("fl2va", "ref2va"):
            effective_arch = arch_mode
        else:
            # Auto: solo con <= 2 immagini e una LoRA ammessa esclusiva fl2va switcha a fl2va;
            # con >= 3 immagini resta ref2va per non perdere le reference aggiuntive.
            needs_fl2va = len(staged_image_filenames) <= 2 and any(
                (spec := enh_map.get(eid))
                and not (spec.get("nsfw") and not nsfw_enabled)
                and spec.get("compatible_arch") == ["fl2va"]
                for eid in req_enhancers
            )
            if needs_fl2va:
                effective_arch = "fl2va"
            else:
                effective_arch = "ref2va"

        if effective_arch == "ref2va" and not (1 <= len(staged_image_filenames) <= 9):
            raise ValueError("Modalità Avatar / Multi-Riferimento richiede da 1 a 9 immagini.")

        # 1. Risoluzione UNet coerente con effective_arch
        profile = str(overrides.get("model_profile", "standard")).lower()
        profiles = getattr(self.cfg, "model_profiles", {}) or {}
        if profile not in profiles:
            profile = "standard"
        slot_name = profiles[profile].slot if profile in profiles else "unet_model"
        unet_spec = getattr(assets, slot_name, assets.unet_model)
        unet_path = Path(overrides.get("unet_path") or unet_spec.path)
        unet_comfy_name = unet_path.name

        if effective_arch == "fl2va" and "fl2v" not in unet_path.name.lower():
            # Cerca il modello FL2VA del tier attivo o qualsiasi variante FL2VA su disco
            fl2_candidates: List[str] = []
            for tk in (tier_key, "16gb", "8gb", "6gb"):
                m = cat_data.get("tiers", {}).get(tk, {}).get("models", {}).get("fl2va") or {}
                if m.get("filename"):
                    fl2_candidates.append(m["filename"])
                fl2_candidates.extend(m.get("alt_filenames") or [])
            fl2_candidates.extend([
                "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
                "minimax_h3_fl2va_pruned_w6a8.safetensors",
                "MiniMax-H3-FL2VA-Q4_K_M.gguf",
                "minimax_h3_fl2va_pruned-UD-Q2_K_XL.gguf",
            ])
            hit = self._resolve_model_ref(["diffusion_models", "unet"], fl2_candidates)
            if hit:
                unet_path, unet_comfy_name = hit
            elif arch_mode == "fl2va":
                raise ValueError(
                    "Nessun modello FL2VA trovato su disco. Scarica il modello FL2VA dalla scheda Setup."
                )
            else:
                effective_arch = "ref2va"

        if not unet_path.exists():
            hit = self._resolve_model_ref(["diffusion_models", "unet"], [unet_path.name])
            if hit:
                unet_path, unet_comfy_name = hit

        build_family = unet_path.name.lower()
        incompatible_turbo = any(tag in build_family for tag in ("nf4", "bf16"))
        turbo_skipped = False
        if unet_path.suffix.lower() == ".gguf":
            wf["127"]["class_type"] = "UnetLoaderGGUF"
            wf["127"]["inputs"] = {"unet_name": unet_comfy_name}
        else:
            wf["127"]["class_type"] = "UNETLoader"
            wf["127"]["inputs"] = {"unet_name": unet_comfy_name, "weight_dtype": "default"}

        # 2. Text Encoder Loader (Qwen3-VL su CPU/RAM)
        clip_path = Path(overrides.get("text_encoder_path") or assets.text_encoder.path)
        te_device = overrides.get("text_encoder_device") or getattr(
            getattr(self.cfg, "rules", None), "text_encoder_device", "cpu"
        )
        clip_comfy_name = clip_path.name
        clip_hit = self._resolve_model_ref(["text_encoders", "clip"], [clip_path.name])
        if clip_hit:
            clip_path, clip_comfy_name = clip_hit
        if clip_path.suffix.lower() == ".gguf":
            wf["128"]["class_type"] = "CLIPLoaderGGUF"
            wf["128"]["inputs"] = {"clip_name": clip_comfy_name, "type": "minimax"}
        else:
            wf["128"]["class_type"] = "CLIPLoader"
            wf["128"]["inputs"] = {
                "clip_name": clip_comfy_name,
                "type": "minimax",
                "device": te_device,
            }

        # 3. Video & Audio VAE
        v_vae_path = Path(overrides.get("video_vae_path") or assets.video_vae.path)
        a_vae_path = Path(overrides.get("audio_vae_path") or assets.audio_vae.path)
        v_hit = self._resolve_model_ref(["vae"], [v_vae_path.name])
        a_hit = self._resolve_model_ref(["vae"], [a_vae_path.name])
        wf["119"]["inputs"]["vae_name"] = v_hit[1] if v_hit else v_vae_path.name
        wf["120"]["inputs"]["vae_name"] = a_hit[1] if a_hit else a_vae_path.name

        # 4. Turbo LoRA (coerente con architettura fl2va vs ref2va e 4/8 step) & Steps
        use_turbo = bool(overrides.get("use_turbo_lora", defaults.use_turbo_lora))
        if use_turbo and incompatible_turbo:
            use_turbo = False
            turbo_skipped = True

        steps = int(overrides.get("steps") or (defaults.steps_turbo if use_turbo else defaults.steps_full))
        if turbo_steps_hint is None:
            turbo_steps_hint = 4 if steps <= 5 else 8

        turbo_spec = cat_data.get("turbo_loras", {}).get(f"{effective_arch}_{turbo_steps_hint}step") or {}
        turbo_candidates: List[str] = []
        if overrides.get("turbo_lora_path"):
            turbo_candidates.append(Path(str(overrides["turbo_lora_path"])).name)
        if not qpreset and effective_arch == "ref2va":
            turbo_candidates.append(Path(assets.turbo_lora.path).name)
        if turbo_spec.get("filename"):
            turbo_candidates.append(turbo_spec["filename"])
        turbo_candidates.extend(turbo_spec.get("alt_filenames") or [])
        if effective_arch == "ref2va" and Path(assets.turbo_lora.path).name not in turbo_candidates:
            turbo_candidates.append(Path(assets.turbo_lora.path).name)

        turbo_hit = self._resolve_model_ref(["loras"], turbo_candidates)
        wf["146"]["inputs"]["value"] = bool(use_turbo and turbo_hit)
        wf["145"]["inputs"]["lora_name"] = turbo_hit[1] if turbo_hit else Path(assets.turbo_lora.path).name
        wf["145"]["inputs"]["strength_model"] = float(
            overrides.get("lora_strength", defaults.lora_strength)
        )
        wf["143"]["inputs"]["value"] = steps
        wf["144"]["inputs"]["value"] = steps

        # 5. Sampler (123), Scheduler (124), CFG (126) & Seed (129)
        wf["123"]["inputs"]["sampler_name"] = overrides.get("sampler_name", defaults.sampler_name)
        wf["124"]["inputs"]["scheduler"] = overrides.get("scheduler", defaults.scheduler)
        wf["124"]["inputs"]["denoise"] = float(overrides.get("denoise", defaults.denoise))

        seed = int(overrides.get("seed", -1))
        if seed < 0:
            seed = random.randint(1, 2**53 - 1)
        wf["129"]["inputs"]["noise_seed"] = seed

        # 6. Catena LoRA Enhancer dal catalogo (gating NSFW + architettura + conflitti)
        #    Importante: collegate SUBITO DOPO 141 (Base/Turbo Switch) e PRIMA delle
        #    ottimizzazioni memoria/attention (152).
        model_after_loras = ["141", 0]
        custom_nodes_dir = self._custom_nodes_dir()
        nsfw_enabled = bool(getattr(self.cfg, "enable_nsfw", False))

        valid_specs: List[Tuple[Dict[str, Any], str]] = []
        blocked_ids: set[str] = set()
        for eid in req_enhancers:
            if eid in blocked_ids:
                continue
            spec = enh_map.get(eid)
            if not spec:
                continue
            if spec.get("nsfw") and not nsfw_enabled:
                continue
            if effective_arch not in (spec.get("compatible_arch") or []):
                continue
            req_node = spec.get("requires_node")
            if req_node and not (custom_nodes_dir / req_node).exists():
                continue
            cands = [spec.get("filename"), spec.get("download_filename")] + list(spec.get("alt_filenames") or [])
            lora_hit = self._resolve_model_ref(["loras"], [c for c in cands if c])
            if not lora_hit:
                continue
            valid_specs.append((spec, lora_hit[1]))
            for inc in spec.get("incompatible_with") or []:
                blocked_ids.add(inc)

        prompt_text = prompt
        if valid_specs:
            active_ids = {s["id"] for s, _ in valid_specs}
            both_motion = ("physics_motion" in active_ids) and ("better_motion" in active_ids)
            trigger_only_word: Optional[str] = None

            for idx, (spec, lora_name) in enumerate(valid_specs):
                nid = str(200 + idx)
                if both_motion and spec["id"] in ("physics_motion", "better_motion"):
                    strength = 0.35 if use_turbo else 0.45
                else:
                    strength = float(spec.get("strength_turbo", 0.7) if use_turbo else spec.get("strength_full", 0.8))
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
                    if tw.lower() not in prompt_text.lower():
                        prompt_text = f"{tw}, {prompt_text}" if prompt_text else tw
                    if tw == "HMPenis" and not any(k in prompt_text.lower() for k in ("front", "back", "side")):
                        prompt_text = f"{prompt_text}, front view"

                if spec.get("prompt_append"):
                    pa = spec["prompt_append"]
                    if pa.lower() not in prompt_text.lower():
                        prompt_text = f"{prompt_text}, {pa}" if prompt_text else pa

                if spec.get("sampler_override") and "123" in wf:
                    wf["123"]["inputs"]["sampler_name"] = spec["sampler_override"]
                if spec.get("scheduler_override") and "124" in wf:
                    wf["124"]["inputs"]["scheduler"] = spec["scheduler_override"]

            if trigger_only_word:
                prompt_text = trigger_only_word

        # 7. Risoluzione, Durata & Prompt (nodo 138)
        wf["115"]["inputs"]["aspect_ratio"] = overrides.get(
            "aspect_ratio", defaults.aspect_ratio
        )
        wf["115"]["inputs"]["megapixels"] = float(overrides.get("megapixels", defaults.megapixels))

        duration_sec = float(overrides.get("duration_sec", defaults.duration_sec))
        max_frames = int(overrides.get("max_frames") or 0)
        if max_frames > 0:
            while compute_h3_frame_length(duration_sec, defaults.fps) > max_frames and duration_sec > 1.0:
                duration_sec = round(duration_sec - 0.5, 2)
        target_frames = compute_h3_frame_length(duration_sec, defaults.fps)
        wf["132"]["inputs"]["value"] = duration_sec
        wf["138"]["inputs"]["value"] = prompt_text

        # 8. Ottimizzazioni VRAM H3:
        #    - Su GGUF usa MiniMaxH3HeadGroupQKV se installato (evita crash comfy_kitchen su Windows).
        #    - Su safetensors INT8/W6A8 usa la catena 152 -> 153 -> 154.
        use_headgroup = (
            unet_path.suffix.lower() == ".gguf"
            and (custom_nodes_dir / "ComfyUI-H3-HeadGroupQKV").is_dir()
        )
        opt = defaults.h3_optimizations.model_dump()
        opt.update(overrides.get("h3_optimizations") or {})
        if use_headgroup:
            wf["152"] = {
                "class_type": "MiniMaxH3HeadGroupQKV",
                "inputs": {
                    "model": model_after_loras,
                    "head_groups": int(tier_spec.get("head_groups", 14)),
                    "block_input": "recompute (lowest VRAM)",
                    "chunk_feed_forward": True,
                    "chunk_tokens": int(tier_spec.get("ffn_chunk_size", 4096)),
                    "verify": False,
                    "final_layer": "chunked norm (bit-exact)",
                },
            }
            wf.pop("153", None)
            wf.pop("154", None)
            last_model_ref = ["152", 0]
        else:
            wf["152"]["inputs"].update(
                {
                    "model": model_after_loras,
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
                        or (opt["kitchen_v_memory_mode"] in ("Auto", "Lower VRAM (slower)") and profile not in ("standard", "fast"))
                        or opt["kitchen_v_memory_mode"] == "Auto"
                        else opt["kitchen_v_memory_mode"]
                    ),
                }
            )
            wf["153"]["inputs"]["residency"] = opt["vbar_residency"]
            wf["154"]["inputs"]["video_budget"] = float(opt["video_attention_budget"])
            wf["154"]["inputs"]["denser_early_late_steps"] = bool(opt["denser_early_late_steps"])
            last_model_ref = ["154", 0]

        if "126" in wf and "inputs" in wf["126"]:
            wf["126"]["inputs"]["model"] = last_model_ref

        # 8b. Anteprima opzionale ModelPreviewOverrideKJ (se abilitata e taeh3 presente)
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

        # 9. Condizionamento visivo (nodo 136): Ref2VA vs FL2VA
        resize_mp = float(overrides.get("ref_resize_mp", tier_spec.get("max_ref_megapixels", 1.0)))
        rules = getattr(self.cfg, "rules", None)
        rr = getattr(rules, "ref_resize", None) if rules is not None else None
        if rr is not None and getattr(rr, "enabled", False):
            resize_mp = min(resize_mp, float(getattr(rr, "max_megapixels", 1.0)))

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

        if effective_arch == "fl2va":
            fl2_inputs: Dict[str, Any] = {
                "clip": ["128", 0],
                "vae": ["119", 0],
                "prompt": ["138", 0],
                "width": ["115", 0],
                "height": ["115", 1],
                "length": target_frames,
            }
            if len(staged_image_filenames) >= 1:
                fl2_inputs["first_frame"] = ["910", 0]
            if len(staged_image_filenames) >= 2:
                fl2_inputs["last_frame"] = ["911", 0]
            wf["136"] = {
                "class_type": "MiniMaxH3ImageToVideo",
                "inputs": fl2_inputs,
            }
        else:
            max_refs = int(overrides.get("max_refs") or 0)
            if max_refs > 0 and len(staged_image_filenames) > max_refs:
                raise ValueError(
                    f"Il profilo selezionato consente max {max_refs} immagini di riferimento "
                    f"(ne hai caricate {len(staged_image_filenames)})"
                )
            wf["136"]["inputs"].pop("ref_images", None)
            wf["136"]["inputs"]["length"] = target_frames
            wf["136"]["inputs"]["ref_image_size"] = overrides.get(
                "ref_image_size", defaults.ref_image_size
            )
            ref_inputs = {
                f"ref_images.ref_image_{idx}": [f"91{idx}", 0]
                for idx in range(len(staged_image_filenames))
            }
            wf["136"]["inputs"].update(ref_inputs)

        # VAEDecodeTiled automatico su tier 6GB/8GB se richiesto
        if bool(tier_spec.get("vae_tiled", False)) and qpreset in ("draft", "balanced", "hq"):
            tile_size = int(tier_spec.get("vae_tile_size", 512))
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
        return wf
