"""CrispVAE e AnyFlow 2.0: componenti facoltativi, spenti per impostazione predefinita.

Senza motore: grafi, ripieghi e installazione dei nodi. Con ``H3_COMFY_DIR`` (e facoltativamente ``H3_ADDON_DIR``,
una cartella con ``AnyFlow2`` e ``H3-Optimizations``) esegue anche i nodi reali su un modello H3 minuscolo, su CPU.
Esecuzione: ``python tests/test_optional_addons.py``.
"""

import copy
import importlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import optional_nodes as on  # noqa: E402
from app.config import AppConfig  # noqa: E402
from app.workflow_builder import H3WorkflowBuilder  # noqa: E402

TPL = json.loads((ROOT / "app/templates/h3_ref2va_api.json").read_text(encoding="utf-8"))
CATALOG = json.loads((ROOT / "app/models_catalog.json").read_text(encoding="utf-8"))
ADDONS = {a["id"]: a for a in CATALOG["optional_addons"]}
CRISP = "minimax_h3_crispvae_enc_int8_convrot.safetensors"
UNETS = ("minimax_h3_ref2va_pruned_int8_convrot.safetensors", "minimax_h3_fl2va_pruned_int8_convrot.safetensors")


def dangling(graph):
    return [(k, i, v) for k, n in graph.items() if isinstance(n, dict)
            for i, v in n["inputs"].items() if isinstance(v, list) and len(v) == 2 and str(v[0]) not in graph]


class GraphTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.models = root / "models"
        self.comfy = root / "engine" / "ComfyUI"
        self.cfg = AppConfig()
        self.cfg.paths.install_dir = str(root)
        self.cfg.paths.default_models_dir = str(self.models)
        self.cfg.vram_override_gb = 8
        for slot in type(self.cfg.model_assets).model_fields:
            spec = getattr(self.cfg.model_assets, slot)
            if getattr(spec, "path", None):
                spec.path = str(self.models / "x" / Path(spec.path.replace("\\", "/")).name)
        self.touch("diffusion_models", *UNETS)
        for t in CATALOG["turbo_loras"].values():
            self.touch("loras", t["filename"])

    def touch(self, sub, *names):
        for n in names:
            p = self.models / sub / n
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x")

    def install(self, *ids, version="0.47.0"):
        self.comfy.mkdir(parents=True, exist_ok=True)
        (self.comfy / "comfyui_version.py").write_text(f'__version__ = "{version}"\n')
        for i in ids:
            d = self.comfy / "custom_nodes" / ADDONS[i]["node"]["dir"]
            d.mkdir(parents=True)
            (d / "__init__.py").write_text("")
            for f in ADDONS[i]["files"]:
                self.touch(f["category"], str(Path(f["subfolder"]) / f["filename"]))

    def build(self, images=("a.png",), **ov):
        base = {"duration_sec": 5.0, "seed": 7, "quality_preset": "", "model_profile": "standard"}
        g = H3WorkflowBuilder(TPL, self.cfg).build("prova", list(images), {**base, **ov})
        self.assertEqual(dangling(g), [])
        return g

    def test_off_is_identical_even_when_installed(self):
        cases = [{}, {"use_turbo_lora": True, "steps": 4}, {"quality_preset": "balanced"},
                 {"quality_preset": "draft"}, {"video_vae_mode": "fp16"}]
        before = [self.build(**c) for c in cases]
        self.install("crispvae", "anyflow2")
        self.assertEqual([self.build(**c, accelerator="") for c in cases], before)

    def test_crisp_vae(self):
        self.install("crispvae")
        g = self.build(video_vae_mode="crisp")
        ref = self.build(video_vae_mode="int8")
        self.assertEqual(g["119"], {"class_type": "MiniMaxH3CrispVAELoader", "inputs": {"vae_name": CRISP}})
        self.assertEqual(g["122"]["class_type"], "VAEDecode")
        self.assertEqual({k for k in g if g[k] != ref.get(k)}, {"119", "122"})
        self.assertNotIn("119", [k for k in ref if ref[k]["class_type"] == "MiniMaxH3CrispVAELoader"])

    def test_crisp_vae_fallback(self):
        for prepare in (lambda: None, lambda: self.touch("vae", CRISP)):
            prepare()
            g = self.build(video_vae_mode="crisp")
            self.assertEqual(g["119"]["class_type"], "VAELoader")
            self.assertTrue(any("CrispVAE non utilizzabile" in w for w in g["_warnings"]))

    def test_crisp_vae_char_swap_decodes_only(self):
        self.install("crispvae")
        g = self.build(arch_mode="char_swap", source_video="v.mp4", video_frames_24fps=124, video_vae_mode="crisp")
        self.assertEqual(g["118"]["inputs"]["vae"], ["122", 0])
        self.assertEqual(g["110"]["inputs"]["vae"], ["102", 0])
        self.assertEqual(g["102"]["class_type"], "VAELoader")

    def test_anyflow(self):
        self.install("anyflow2")
        for images, mode, name in ((("a.png",), "ref2va", "Ref2VA"), ((), "t2va", "T2VA")):
            g = self.build(images, accelerator="anyflow2", steps=20, sampler_name="res_multistep", scheduler="beta")
            self.assertEqual(g["145"]["class_type"], "AnyFlow2LoraLoader")
            self.assertIn(f"AnyFlow2-H3-{name}-33B-4step.pt", g["145"]["inputs"]["lora_name"])
            self.assertEqual(g["124"], {"class_type": "AnyFlow2Sigmas", "inputs": {"steps": 4, "mode": mode}})
            self.assertEqual(g["123"]["inputs"]["sampler_name"], "euler")
            self.assertTrue(g["146"]["inputs"]["value"])
            self.assertEqual(g["155"]["inputs"]["model"], ["141", 0])
            self.assertEqual(g["152"]["inputs"]["model"], ["155", 0])
            self.assertEqual(g["155"]["inputs"]["chunk_rows"], g["152"]["inputs"]["chunk_rows"])
            self.assertNotIn("154", g)
            self.assertNotIn("_warnings", g)

    def test_anyflow_first_frame_is_flagged(self):
        self.install("anyflow2")
        g = self.build(arch_mode="fl2va", accelerator="anyflow2")
        self.assertTrue(any("addestrato solo da testo" in w for w in g["_warnings"]))

    def test_anyflow_fallback_is_the_four_step_turbo(self):
        want = self.build(use_turbo_lora=True, steps=4, sampler_name="euler", scheduler="simple")
        for prepare in (lambda: None, lambda: self.install("anyflow2", version="0.46.4")):
            prepare()
            g = self.build(accelerator="anyflow2")
            self.assertTrue(any("AnyFlow 2.0 non utilizzabile" in w for w in g.pop("_warnings")))
            self.assertEqual(g, want)

    def test_intel_never_uses_addons(self):
        self.install("crispvae", "anyflow2")
        self.cfg.engine.gpu_backend = "xpu"
        g = self.build(accelerator="anyflow2", video_vae_mode="crisp")
        kinds = {n["class_type"] for n in g.values() if isinstance(n, dict)}
        self.assertFalse(kinds & {"AnyFlow2LoraLoader", "AnyFlow2Sigmas", "H3AnyFlowBridge", "MiniMaxH3CrispVAELoader"})


class InstallTest(unittest.TestCase):
    NODE = {"dir": "Nodo", "repo": "a/b", "commit": "c" * 40}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def run_with(self, files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for name, text in files.items():
                zf.writestr(name, text)
        with mock.patch.object(on.urllib.request, "urlopen", return_value=io.BytesIO(buf.getvalue())) as op:
            return on.install_node(self.dir, self.NODE), op

    def test_install_once(self):
        added, op = self.run_with({"b-c/__init__.py": "x=1", "b-c/sub/m.py": "y=2"})
        self.assertTrue(added)
        self.assertEqual(op.call_args.args[0], f"https://codeload.github.com/a/b/zip/{'c' * 40}")
        self.assertEqual((self.dir / "Nodo/sub/m.py").read_text(), "y=2")
        self.assertEqual([p.name for p in self.dir.iterdir()], ["Nodo"])
        added, op = self.run_with({})
        self.assertFalse(added)
        op.assert_not_called()

    def test_bad_archives_leave_nothing(self):
        for files in ({"b-c/readme": ""}, {"b-c/../../x.py": "", "b-c/__init__.py": ""}):
            with self.assertRaises(ValueError):
                self.run_with(files)
            self.assertEqual(list(self.dir.iterdir()), [])

    def test_commits_are_pinned(self):
        for a in ADDONS.values():
            self.assertRegex(a["node"]["commit"], r"^[0-9a-f]{40}$")


COMFY = Path(os.environ.get("H3_COMFY_DIR") or ROOT / "engine" / "ComfyUI")
ADDON_DIR = Path(os.environ.get("H3_ADDON_DIR") or COMFY / "custom_nodes")
READY, REASON = False, f"servono ComfyUI in {COMFY} e AnyFlow2 in {ADDON_DIR}"


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path / "__init__.py", submodule_search_locations=[str(path)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


_argv = sys.argv
if (COMFY / "comfy" / "ldm" / "minimax").is_dir() and (ADDON_DIR / "AnyFlow2" / "__init__.py").is_file():
    try:
        sys.path.insert(0, str(COMFY))
        sys.argv = [sys.argv[0], "--cpu"]
        import comfy.options
        comfy.options.enable_args_parsing()
        import torch
        import comfy.ldm.minimax.model as h3
        import comfy.model_patcher
        import comfy.ops
        anyflow = load("AnyFlow2", ADDON_DIR / "AnyFlow2")
        basis = importlib.import_module("AnyFlow2.anyflow2.basis")
        patch = importlib.import_module("AnyFlow2.anyflow2.patch")
        bridge = load("h3_anyflow_bridge", ROOT / "app/custom_nodes/h3_anyflow_bridge")
        READY = True
    except Exception as exc:
        REASON = f"nodi non importabili: {exc!r}"
    finally:
        sys.argv = _argv


@unittest.skipUnless(READY, REASON)
class RealBridgeTest(unittest.TestCase):
    """Le teste di AnyFlow devono dare lo stesso risultato con e senza H3-Optimizations."""

    def setUp(self):
        patch.install()
        torch.manual_seed(0)
        dm = h3.MiniMaxH3Model(hidden_size=64, num_layers=1, token_refiner_num_layers=1, num_attention_heads=2,
                               attention_head_dim=32, ffn_hidden_size=128, text_dim=48, time_embed_hidden_size=64,
                               time_embed_dim=32, dtype=torch.float32, device="cpu", operations=comfy.ops.disable_weight_init)
        for p in dm.parameters():
            torch.nn.init.normal_(p, std=0.05)

        class Wrap(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.diffusion_model = dm

        self.dm = dm
        self.patcher = comfy.model_patcher.ModelPatcher(Wrap(), torch.device("cpu"), torch.device("cpu"))
        rank, n = 4, basis.NUM_HORIZON_BASIS
        heads = {"video": (torch.randn(rank, 64), torch.randn(n * 96, rank)),
                 "audio": (torch.randn(rank, 64), torch.randn(n * 32, rank))}
        self.patcher.model_options.setdefault("transformer_options", {})["anyflow2_head"] = basis.BasisHead(heads, 1.0)
        self.sigmas = basis.anyflow2_sigmas(4, 12.0, 0.5)

    def final(self, patcher, per_token=False):
        rows = torch.randn(50, 64, generator=torch.Generator().manual_seed(1))
        t_emb = torch.randn(3, 32, generator=torch.Generator().manual_seed(2))
        video = (10, 50, torch.arange(40) % 3 if per_token else 1)
        head = patcher.model_options["transformer_options"]["anyflow2_head"]
        token = patch.ACTIVE_STATE.set((head, 12.0, 3.0))
        try:
            fwd = patcher.get_model_object(bridge.FINAL_LAYER_KEY)
            return fwd(rows, t_emb, video, (2, 10, 2), self.sigmas[1], self.sigmas, ([1.0, 0.0], [1.0, 0.0]))
        finally:
            patch.ACTIVE_STATE.reset(token)

    def bridged(self):
        return bridge.H3AnyFlowBridge().patch(self.patcher, 7)[0]

    def assert_same(self, a, b):
        for x, y in zip(a, b):
            self.assertEqual(x.shape, y.shape)
            self.assertTrue(torch.allclose(x, y, atol=1e-5), float((x - y).abs().max()))

    def test_chunks_do_not_change_the_result(self):
        for per_token in (False, True):
            self.assert_same(self.final(self.patcher, per_token), self.final(self.bridged(), per_token))

    def test_survives_h3_optimizations(self):
        path = ADDON_DIR / "H3-Optimizations"
        path = path if path.is_dir() else ADDON_DIR / "h3-optimizations"
        if not path.is_dir():
            self.skipTest("H3-Optimizations assente")
        load("h3opt", path)
        final_layer = importlib.import_module("h3opt.h3_optimizations.memory.final_layer")
        want = self.final(self.patcher)
        plain, safe = self.patcher.clone(), self.bridged()
        final_layer.install(plain, 7)
        final_layer.install(safe, 7)
        self.assertFalse(torch.allclose(self.final(plain)[0], want[0], atol=1e-3))  # il problema che il nodo risolve
        self.assert_same(want, self.final(safe))

    def test_needs_anyflow(self):
        self.patcher.model_options["transformer_options"].pop("anyflow2_head")
        with self.assertRaises(ValueError):
            self.bridged()


if __name__ == "__main__":
    unittest.main()
