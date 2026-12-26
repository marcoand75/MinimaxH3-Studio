"""Test unitari per Character Swap (Viggle Remake) e Post-Processing Globale (Pass 2)."""

import json
import unittest
from pathlib import Path

from app.workflow_builder import (
    build_char_swap_graph,
    build_postprocess_graph,
    compute_h3_char_swap_frames,
)

BASE_DIR = Path(__file__).resolve().parent.parent


class CharSwapAndPostprocessTest(unittest.TestCase):
    def test_compute_char_swap_frames(self):
        self.assertEqual(compute_h3_char_swap_frames(200, 124), 124)
        self.assertEqual(compute_h3_char_swap_frames(300), 294)
        self.assertEqual(compute_h3_char_swap_frames(264), 260)
        self.assertEqual(compute_h3_char_swap_frames(100, 124), 90)
        self.assertEqual(compute_h3_char_swap_frames(90, 124), 90)
        with self.assertRaises(ValueError):
            compute_h3_char_swap_frames(80, 124)

    def test_builder_char_swap_respects_duration_sec_and_frames(self):
        from app.config import AppConfig
        from app.workflow_builder import H3WorkflowBuilder

        ref_tpl = json.loads((BASE_DIR / "app" / "templates" / "h3_ref2va_api.json").read_text(encoding="utf-8"))
        builder = H3WorkflowBuilder(ref_tpl, AppConfig())
        wf_10s = builder.build(
            "swap test",
            ["p1.png"],
            {"arch_mode": "char_swap", "source_video": "src.mp4", "duration_sec": 10.0, "video_frames_24fps": 264},
        )
        self.assertEqual(wf_10s["110"]["inputs"]["frames"], 243)
        wf_explicit = builder.build(
            "swap test",
            ["p1.png"],
            {"arch_mode": "char_swap", "source_video": "src.mp4", "duration_sec": 10.0, "frames": 158},
        )
        self.assertEqual(wf_explicit["110"]["inputs"]["frames"], 158)

    def test_builder_char_swap_source_duration_and_clamp(self):
        from app.config import AppConfig
        from app.workflow_builder import H3WorkflowBuilder

        ref_tpl = json.loads((BASE_DIR / "app" / "templates" / "h3_ref2va_api.json").read_text(encoding="utf-8"))
        builder = H3WorkflowBuilder(ref_tpl, AppConfig())
        # "Durata originale": 11 s di sorgente (264 frame) -> 260 frame (17n+5 per difetto)
        wf_src = builder.build(
            "swap test",
            ["p1.png"],
            {"arch_mode": "char_swap", "source_video": "src.mp4", "duration_mode": "source",
             "duration_sec": 5.0, "video_frames_24fps": 264},
        )
        self.assertEqual(wf_src["110"]["inputs"]["frames"], 260)
        # Sorgente piu' lungo del massimo modello -> cap 345
        wf_long = builder.build(
            "swap test",
            ["p1.png"],
            {"arch_mode": "char_swap", "source_video": "src.mp4", "duration_mode": "source", "video_frames_24fps": 900},
        )
        self.assertEqual(wf_long["110"]["inputs"]["frames"], 345)
        # frames espliciti oltre la lunghezza del sorgente -> riportati entro il sorgente
        wf_clamp = builder.build(
            "swap test",
            ["p1.png"],
            {"arch_mode": "char_swap", "source_video": "src.mp4", "frames": 345, "video_frames_24fps": 200},
        )
        self.assertEqual(wf_clamp["110"]["inputs"]["frames"], 192)
        self.assertEqual(wf_clamp["104"]["inputs"]["frame_load_cap"], 192)

    def test_char_swap_short_edge_and_pins_sanitized(self):
        from app.workflow_builder import sanitize_char_swap_pins, snap_char_swap_short_edge

        self.assertEqual(snap_char_swap_short_edge(720), 736)
        self.assertEqual(snap_char_swap_short_edge(480), 480)
        self.assertEqual(snap_char_swap_short_edge(9999), 736)
        self.assertEqual(snap_char_swap_short_edge(100), 480)
        self.assertEqual(sanitize_char_swap_pins("0", 1, 124)[0], "0")
        self.assertFalse(sanitize_char_swap_pins("0", 1, 124)[1])
        pins, warn = sanitize_char_swap_pins("0", 2, 124)
        self.assertEqual(pins, "")
        self.assertTrue(warn)
        pins, warn = sanitize_char_swap_pins("0,200", 2, 124)
        self.assertEqual(pins, "")
        self.assertTrue(warn)
        self.assertEqual(sanitize_char_swap_pins("0,60", 2, 124)[0].replace(" ", ""), "0,60")
        self.assertEqual(sanitize_char_swap_pins("", 3, 124)[0], "")

    def test_char_swap_gguf_reserves_memory(self):
        tpl = json.loads((BASE_DIR / "app" / "templates" / "h3_char_swap_api.json").read_text(encoding="utf-8"))
        gguf = build_char_swap_graph(tpl, "x", "src.mp4", ["p1.png"])
        self.assertEqual(gguf["122"], {"class_type": "H3SwapMemory", "inputs": {"model": ["112", 0]}})
        self.assertEqual(gguf["116"]["inputs"]["model"], ["122", 0])
        int8 = build_char_swap_graph(tpl, "x", "src.mp4", ["p1.png"], use_int8=True)
        self.assertNotIn("122", int8)
        self.assertEqual(int8["116"]["inputs"]["model"], ["112", 0])

    def test_builder_char_swap_warns_and_fixes_invalid_inputs(self):
        from app.config import AppConfig
        from app.workflow_builder import H3WorkflowBuilder

        ref_tpl = json.loads((BASE_DIR / "app" / "templates" / "h3_ref2va_api.json").read_text(encoding="utf-8"))
        builder = H3WorkflowBuilder(ref_tpl, AppConfig())
        wf = builder.build(
            "swap test",
            ["p1.png", "p2.png"],
            {"arch_mode": "char_swap", "source_video": "src.mp4", "frames": 124, "short_edge": 720, "pins": "0"},
        )
        remake = [n for n in wf.values() if isinstance(n, dict) and n.get("class_type") == "RemakeConditioning"][0]
        self.assertEqual(remake["inputs"]["short_edge"], 736)
        self.assertEqual(remake["inputs"]["pins"], "")
        self.assertEqual(len(wf["_warnings"]), 2)

    def test_builder_ref2va_m3_media_and_m1_guides(self):
        from app.config import AppConfig
        from app.workflow_builder import H3WorkflowBuilder

        ref_tpl = json.loads((BASE_DIR / "app" / "templates" / "h3_ref2va_api.json").read_text(encoding="utf-8"))
        builder = H3WorkflowBuilder(ref_tpl, AppConfig())
        mods = {
            "m1": "first_and_last",
            "m3": {
                "video_refs": [{"name": "walk.mp4", "file": "m3v_abc.mp4", "retention": "partially_preserved"}],
                "audio_refs": [{"name": "voice.wav", "file": "m3a_def.wav", "retention": "reference"}],
            },
        }
        wf = builder.build("test", ["p1.png", "p2.png"], {"arch_mode": "ref2va", "duration_sec": 5.0, "modifiers": mods})
        self.assertEqual(wf["950"]["class_type"], "VHS_LoadVideo")
        self.assertEqual(wf["950"]["inputs"]["video"], "m3v_abc.mp4")
        self.assertEqual(wf["136"]["inputs"]["ref_videos.ref_video_0"], ["950", 0])
        self.assertEqual(wf["960"]["inputs"]["audio"], "m3a_def.wav")
        self.assertEqual(wf["136"]["inputs"]["ref_audios.ref_audio_0"], ["960", 0])
        self.assertEqual(wf["970"]["inputs"]["frame_idx"], 0)
        self.assertEqual(wf["971"]["inputs"]["frame_idx"], -1)
        self.assertEqual(wf["971"]["inputs"]["positive"], ["970", 0])
        self.assertEqual(wf["126"]["inputs"]["conditioning"], ["971", 0])
        # Senza modificatori il grafo resta quello di prima.
        wf_plain = builder.build("test", ["p1.png"], {"arch_mode": "ref2va", "duration_sec": 5.0})
        self.assertNotIn("950", wf_plain)
        self.assertNotIn("970", wf_plain)
        self.assertEqual(wf_plain["126"]["inputs"]["conditioning"], ["136", 0])

    def test_build_char_swap_graph_refs(self):
        tpl = json.loads((BASE_DIR / "app" / "templates" / "h3_char_swap_api.json").read_text(encoding="utf-8"))
        wf1 = build_char_swap_graph(tpl, "swap test", "src.mp4", ["p1.png"], frames=90, use_int8=False)
        self.assertEqual(wf1["100"]["class_type"], "UnetLoaderGGUF")
        self.assertNotIn("106", wf1)
        self.assertNotIn("107", wf1)
        self.assertNotIn("ref_2", wf1["110"]["inputs"])

        wf3 = build_char_swap_graph(
            tpl, "swap test", "src.mp4", ["p1.png", "p2.png", "p3.png"], frames=124, use_int8=True, pins="0"
        )
        self.assertEqual(wf3["100"]["class_type"], "UNETLoader")
        self.assertEqual(wf3["110"]["inputs"]["pins"], "0")
        self.assertEqual(wf3["115"]["inputs"]["sigmas"], "1.0, 0.990476, 0.965243, 0.923077, 0.8, 0.631579, 0.0")
        self.assertIn("106", wf3)
        self.assertIn("107", wf3)
        self.assertEqual(wf3["106"]["inputs"]["image"], "p2.png")
        self.assertEqual(wf3["107"]["inputs"]["image"], "p3.png")

    def test_build_postprocess_graph(self):
        tpl = json.loads((BASE_DIR / "app" / "templates" / "h3_postprocess_api.json").read_text(encoding="utf-8"))
        wf_fast = build_postprocess_graph(tpl, "orig.mp4", upscale_mode="fast_2x", rife_mode="2x_48fps")
        self.assertEqual(wf_fast["201"]["inputs"]["model_name"], "RealESRGAN_x2plus.pth")
        self.assertEqual(wf_fast["203"]["inputs"]["batch_size"], 1)
        self.assertEqual(wf_fast["203"]["inputs"]["dtype"], "float32")
        self.assertIs(wf_fast["203"]["inputs"]["torch_compile"], False)
        self.assertEqual(wf_fast["204"]["inputs"]["frame_rate"], 48)
        wf_fb = build_postprocess_graph(tpl, "orig.mp4", upscale_mode="relayvsr_2x", rife_mode="60fps")
        self.assertEqual(wf_fb["201"]["class_type"], "UpscaleModelLoader")
        self.assertEqual(wf_fb["204"]["inputs"]["frame_rate"], 60)
        # 60 fps: RIFE x5 (24 -> 120) e poi un frame ogni 2 -> 60 fps reali, senza desincronizzare l'audio
        self.assertEqual(wf_fb["203"]["inputs"]["multiplier"], 5)
        self.assertEqual(wf_fb["205"]["class_type"], "VHS_SelectEveryNthImage")
        self.assertEqual(wf_fb["205"]["inputs"]["select_every_nth"], 2)
        self.assertEqual(wf_fb["204"]["inputs"]["images"], ["205", 0])

        wf_none = build_postprocess_graph(tpl, "orig.mp4", upscale_mode="none", rife_mode="none")
        self.assertNotIn("201", wf_none)
        self.assertNotIn("202", wf_none)
        self.assertNotIn("203", wf_none)
        self.assertEqual(wf_none["204"]["inputs"]["frame_rate"], 24)

    def test_config_and_asset_manager_new_slots(self):
        import tempfile
        from app.asset_manager import SLOT_TO_COMFY_SUBDIR, validate_model_header
        from app.config import ModelAssetsConfig

        assets = ModelAssetsConfig()
        self.assertTrue(hasattr(assets, "char_swap_unet"))
        self.assertTrue(hasattr(assets, "char_swap_unet_int8"))
        self.assertTrue(hasattr(assets, "upscale_fast_2x"))
        self.assertIn("char_swap_unet", SLOT_TO_COMFY_SUBDIR)
        self.assertEqual(SLOT_TO_COMFY_SUBDIR["upscale_fast_2x"], "upscale_models")

        with tempfile.TemporaryDirectory() as td:
            pth = Path(td) / "RealESRGAN_x2plus.pth"
            pth.write_bytes(b"PK\x03\x04" + b"\x00" * 2048)
            ok, msg = validate_model_header(pth)
            self.assertTrue(ok, msg)

    def test_project_persists_source_video(self):
        import tempfile
        from app.projects import ProjectStore

        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            staged = td_path / "srcvid_demo.mp4"
            staged.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 128)
            store = ProjectStore(td_path / "projects")
            saved = store.save_project({
                "name": "Swap Demo",
                "studio": {"tier": "T11_character_swap", "genForm": {"arch_mode": "char_swap"}},
                "source_video": {
                    "filename": "srcvid_demo.mp4",
                    "staged_path": str(staged),
                    "fps": 24.0,
                    "duration_sec": 5.2,
                    "recommended_frames": 124,
                },
            })
            self.assertIsNotNone(saved.get("source_video"))
            self.assertTrue(saved["source_video"]["rel_path"].startswith("assets/"))
            loaded = store.get_project(saved["id"])
            self.assertIn("/api/v1/projects/", loaded["source_video"]["url"])
            # Salvataggio successivo preserva il file senza staged_path
            resaved = store.save_project({
                "id": saved["id"],
                "name": "Swap Demo",
                "studio": {"tier": "T11_character_swap"},
                "source_video": loaded["source_video"],
            })
            old_rel = resaved["source_video"]["rel_path"]
            self.assertTrue(store.resolve_asset(saved["id"], old_rel).is_file())

            # Sostituzione con un nuovo video: il vecchio file deve essere eliminato da assets/
            staged2 = td_path / "srcvid_new.mp4"
            staged2.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x01" * 128)
            replaced = store.save_project({
                "id": saved["id"],
                "name": "Swap Demo",
                "studio": {"tier": "T11_character_swap"},
                "source_video": {
                    "filename": "srcvid_new.mp4",
                    "staged_path": str(staged2),
                    "fps": 24.0,
                    "duration_sec": 4.5,
                    "recommended_frames": 107,
                },
            })
            new_rel = replaced["source_video"]["rel_path"]
            self.assertNotEqual(old_rel, new_rel)
            self.assertTrue(store.resolve_asset(saved["id"], new_rel).is_file())
            assets_files = list((td_path / "projects" / saved["id"] / "assets").iterdir())
            self.assertEqual(len(assets_files), 1)
            self.assertEqual(assets_files[0].name, Path(new_rel).name)


if __name__ == "__main__":
    unittest.main()
