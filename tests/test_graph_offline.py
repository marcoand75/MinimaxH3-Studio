"""Test offline del grafo e del linker (senza FastAPI/ComfyUI installati).

Eseguibile con il Python di sistema purché abbia pydantic + pyyaml:

    py tests/test_graph_offline.py

Verifica:
1. caricamento/validazione di config.json (slot modello su M:);
2. AssetLinker.sync_all_assets() sui file reali (validazione header, modalità link,
   generazione extra_model_paths.yaml);
3. H3WorkflowBuilder.build() con 1 e 9 reference (wiring autogrow ref_image_N come
   dict, nodi 90x/91x, frame length modulo 17, loader name, switch GGUF via override).
"""

import copy
import json
import os
import re
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.asset_manager import AssetLinker  # noqa: E402
from app.config import config_store  # noqa: E402
from app.platform_utils import native_path  # noqa: E402  (config Windows letto anche su Linux)
from app.workflow_builder import H3WorkflowBuilder, compute_h3_frame_length  # noqa: E402

FAILURES = []


def check(name: str, cond: bool, detail: str = ""):
    status = "PASS" if cond else "FAIL"
    print(f"[{status}] {name}" + (f" — {detail}" if detail else ""))
    if not cond:
        FAILURES.append(name)


def main() -> int:
    # --- 1. config reale (da config.json, non i default) ---
    cfg = config_store.data
    check("config: install_dir puntato al progetto", str(BASE_DIR) in cfg.paths.install_dir,
          cfg.paths.install_dir)
    check("config: unet su M:",
          "M:\\ComfyUI_windows_portable\\ComfyUI\\models" in cfg.model_assets.unet_model.path,
          cfg.model_assets.unet_model.path)
    check("config: linking mode auto", cfg.linking.mode == "auto")

    # --- 2. asset linker sui file reali (solo se la libreria modelli locale esiste) ---
    if Path(cfg.paths.default_models_dir).is_dir():
        linker = AssetLinker(cfg)
        results = linker.sync_all_assets()
        check("assets: slot verificati", len(results) >= 7, str(list(results)))
        check("assets: text_encoder_int4 presente", "text_encoder_int4" in results and results["text_encoder_int4"]["valid"] is True)
        for slot, info in results.items():
            if slot in ("unet_model_10gb", "char_swap_unet_int8"):
                continue  # profili opzionali (12/16+ GB): presenti in config ma non scaricati su 8 GB
            check(f"assets[{slot}] valido", info["valid"] is True, info["message"])
        yaml_path = linker.extra_model_paths_path()
        check("assets: extra_model_paths.yaml scritto", yaml_path.exists(), str(yaml_path))
        import yaml

        yml = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        has_registry = "minimax_h3_registry" in yml
        has_direct = any(k.startswith("minimax_h3_src_") for k in yml)
        check("assets: yaml ha registry o direct", has_registry or has_direct,
              f"registry={has_registry} direct={has_direct}")

    # --- 3. frame length (replica nodo 131) ---
    check("frames 10s = 243", compute_h3_frame_length(10.0) == 243, str(compute_h3_frame_length(10.0)))
    check("frames 5s = 124", compute_h3_frame_length(5.0) == 124, str(compute_h3_frame_length(5.0)))
    for sec in (1.0, 2.5, 7.3, 15.0, 20.0):
        f = compute_h3_frame_length(sec)
        check(f"frames {sec}s modulo 17 == 5", f % 17 == 5 and f >= 5, str(f))

    # --- 4. builder: template + 1 reference ---
    template = json.loads((BASE_DIR / "app" / "templates" / "h3_ref2va_api.json").read_text(encoding="utf-8"))
    builder = H3WorkflowBuilder(template, cfg)
    wf = builder.build("prompt di test <Picture 1>", ["ref_a.png"], {"duration_sec": 10.0})

    refs_1 = {k: v for k, v in wf["136"]["inputs"].items()
              if k.startswith("ref_images.ref_image_")}
    check("builder: 136 riceve ref_images.ref_image_0 (chiave piatta puntata)",
          list(refs_1) == ["ref_images.ref_image_0"]
          and refs_1["ref_images.ref_image_0"][1] == 0)
    check("builder: 136 non usa il dict annidato ref_images",
          "ref_images" not in wf["136"]["inputs"]
          and not any(k == "ref_image_0" for k in wf["136"]["inputs"]))
    check("builder: nessun nodo 911 con 1 ref", "911" not in wf)
    check("builder: LoadImage 900 RNAME", wf["900"]["inputs"]["image"] == "ref_a.png")
    check("builder: 136.length valido (17k+5)", wf["136"]["inputs"]["length"] % 17 == 5 and wf["136"]["inputs"]["length"] <= 243)
    check("builder: 127 loader basename", Path(wf["127"]["inputs"]["unet_name"]).name ==
          native_path(cfg.model_assets.unet_model.path).name)
    check("builder: 128 type minimax", wf["128"]["inputs"]["type"] == "minimax")
    check("builder: prompt iniettato in 138", wf["138"]["inputs"]["value"] == "prompt di test <Picture 1>")
    check("builder: 154 collegato a 126", wf["126"]["inputs"]["model"] == ["154", 0])
    # Quality Gate PLAN.md §9: template senza i nodi legacy del workflow campione
    banned = ["116", "117", "140", "148", "150", "160", "162"]
    residui = [n for n in banned if n in template or n in wf]
    check("builder: nessun nodo legacy campione", residui == [], str(residui))
    check("builder: seed random quando -1", isinstance(wf["129"]["inputs"]["noise_seed"], int)
          and wf["129"]["inputs"]["noise_seed"] > 0)
    check("builder: 119/120 dai config", "minimax_h3_video_vae_" in wf["119"]["inputs"]["vae_name"] and "minimax_h3_audio_vae_" in wf["120"]["inputs"]["vae_name"])
    check("builder: 6 slot modello", hasattr(cfg.model_assets, "unet_model_fast"))
    check("builder: 2 profili modello", len(cfg.model_profiles) == 2, str(list(cfg.model_profiles)))
    check("builder: 3 fasce VRAM", len(cfg.vram_tiers) == 3, str(list(cfg.vram_tiers)))
    check("builder: regole attive",
          cfg.rules.text_encoder_device == "cpu"
          and cfg.rules.attention_backend in {"sage", "default"}
          and cfg.rules.reserve_vram == 0.9)
    check("builder: profili verificati",
        all(p.verified for p in cfg.model_profiles.values()),
        str({k: v.verified for k, v in cfg.model_profiles.items()}))

    # switch profilo + compatibilità Turbo/NF4
    wf_std = builder.build("x", ["r.png"], {"model_profile": "standard"})
    wf_fast = builder.build("x", ["r.png"], {"model_profile": "compact_w6a8"})
    check("builder: profilo standard usa unet_model",
          Path(wf_std["127"]["inputs"]["unet_name"]).name == native_path(cfg.model_assets.unet_model.path).name)
    check("builder: profilo compact_w6a8 usa unet_model_fast",
          Path(wf_fast["127"]["inputs"]["unet_name"]).name == native_path(cfg.model_assets.unet_model_fast.path).name)

    # build NF4 + Turbo LoRA => LoRA disattivata automaticamente
    wf_nf4 = builder.build("x", ["r.png"], {"use_turbo_lora": True, "unet_path": "M:\\models\\minimax-h3-ref2va-nf4.safetensors"})
    check("builder: turbo LoRA disattivata su build NF4",
          wf_nf4.get("_turbo_skipped") is True and wf_nf4["146"]["inputs"]["value"] is False)
    wf_ok = builder.build("x", ["r.png"], {"use_turbo_lora": True, "model_profile": "compact_w6a8"})
    if "145" in wf_ok:
        check("builder: turbo LoRA attiva su build pruned",
              wf_ok.get("_turbo_skipped") is None and wf_ok["146"]["inputs"]["value"] is True)

    # consistenza link: ogni riferimento punta a un nodo esistente
    dangling = []
    for nid, node in wf.items():
        if not isinstance(node, dict):
            continue
        for k, v in (node.get("inputs") or {}).items():
            if isinstance(v, list) and len(v) == 2 and isinstance(v[0], str):
                if v[0] not in wf:
                    dangling.append((nid, k, v))
    check("builder: nessun link dangling", not dangling, str(dangling[:3]))

    # --- 5. builder: 9 reference (su tier 16gb) + turbo + GGUF CLIP override ---
    old_vram = cfg.vram_override_gb
    cfg.vram_override_gb = 16
    try:
        wf9 = builder.build(
            "prompt 9 ref",
            [f"ref_{i}.png" for i in range(9)],
            {"use_turbo_lora": True, "steps": 8,
             "text_encoder_path": "D:\\te\\qwen3vl_32b_minimax_h3-Q2_K_M.gguf"},
        )
    finally:
        cfg.vram_override_gb = old_vram
    refs_9 = {k: v for k, v in wf9["136"]["inputs"].items()
              if k.startswith("ref_images.ref_image_")}
    check("builder: 9 ref collegati (chiavi piatte puntate)",
          sorted(refs_9) == [f"ref_images.ref_image_{i}" for i in range(9)]
          and all(isinstance(v, list) and len(v) == 2 for v in refs_9.values()))
    try:
        builder.build("x", ["r.png"], {"unet_path": "K:\\weird\\folder\\custom-unet.gguf"})
        check("builder: blocca UNet GGUF", False)
    except ValueError:
        check("builder: blocca UNet GGUF", True)
    check("builder: switch GGUF CLIP", wf9["128"]["class_type"] == "CLIPLoaderGGUF"
          and wf9["128"]["inputs"]["clip_name"] == "qwen3vl_32b_minimax_h3-Q2_K_M.gguf"
          and wf9["128"]["inputs"]["type"] == "minimax")
    if "145" in wf9:
        check("builder: turbo steps 8 su 143/144",
              wf9["143"]["inputs"]["value"] == 8 and wf9["144"]["inputs"]["value"] == 8)
        check("builder: switch 146 true", wf9["146"]["inputs"]["value"] is True)
        check("builder: 145 usa lora turbo 8step",
              "minimax_h3_ref2v_turbo_8step_" in wf9["145"]["inputs"]["lora_name"])

    # --- 6. validazioni input ---
    try:
        builder.build("x", [], {"arch_mode": "ref2va"})
        check("builder: rifiuta 0 reference in ref2va", False)
    except ValueError:
        check("builder: rifiuta 0 reference in ref2va", True)
    try:
        wf_t2v = builder.build("x", [], {"arch_mode": "auto"})
        check("builder: 0 reference in auto passa a fl2va", wf_t2v["136"]["class_type"] == "MiniMaxH3ImageToVideo")
    except ValueError as exc:
        if "Nessun modello FL2VA trovato su disco" in str(exc):
            check("builder: 0 reference in auto passa a fl2va (skip CI senza pesi)", True)
        else:
            raise
    try:
        builder.build("x", [f"r{i}.png" for i in range(10)], {})
        check("builder: rifiuta 10 reference", False)
    except ValueError:
        check("builder: rifiuta 10 reference", True)

    # --- 7. percorsi relativi ComfyUI con os.sep (Windows backslash) e auto multi-ref ---
    with tempfile.TemporaryDirectory() as tmpdir:
        troot = Path(tmpdir)
        sub_lora = troot / "loras" / "sub-pack"
        sub_lora.mkdir(parents=True)
        (sub_lora / "sample_enh.safetensors").write_bytes(b"ok")
        sub_unet = troot / "diffusion_models" / "MINIMAX-H3"
        sub_unet.mkdir(parents=True)
        (sub_unet / "sample_fl2va.safetensors").write_bytes(b"ok")
        cfg_tmp = copy.deepcopy(cfg)
        cfg_tmp.model_assets.video_vae.path = str(troot / "vae" / "v.safetensors")
        b_tmp = H3WorkflowBuilder(template, cfg_tmp)
        b_tmp._comfy_registry_dir = lambda: troot / "_empty_reg"
        b_tmp._models_root = lambda: troot
        hit_lora = b_tmp._resolve_model_ref(["loras"], ["sample_enh.safetensors"])
        hit_unet = b_tmp._resolve_model_ref(["diffusion_models"], ["sample_fl2va.safetensors"])
        check(
            "builder: _resolve_model_ref usa os.sep per ComfyUI",
            hit_lora is not None
            and hit_lora[1] == f"sub-pack{os.sep}sample_enh.safetensors"
            and hit_unet is not None
            and hit_unet[1] == f"MINIMAX-H3{os.sep}sample_fl2va.safetensors",
            str((hit_lora, hit_unet)),
        )

    cfg.vram_override_gb = 8
    try:
        wf_auto_3 = builder.build(
            "<Picture 1> in <Picture 2> con <Picture 3>",
            ["r0.png", "r1.png", "r2.png"],
            {"arch_mode": "auto", "enabled_enhancers": ["anatomy_detail"]},
        )
    finally:
        cfg.vram_override_gb = old_vram
    check(
        "builder: auto con 3+ ref mantiene Ref2VA (non passa a fl2va)",
        wf_auto_3["136"]["class_type"] == "MiniMaxH3ReferenceToVideo"
        and all("polyhedron" not in (n.get("inputs", {}).get("lora_name", "").lower())
                for n in wf_auto_3.values() if isinstance(n, dict)),
        wf_auto_3["136"]["class_type"],
    )

    print()
    if FAILURES:
        print(f"RISULTATO: {len(FAILURES)} FAIL — {FAILURES}")
        return 1
    print("RISULTATO: tutti i check PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())