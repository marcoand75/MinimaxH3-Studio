"""Test del nodo app/custom_nodes/h3_swap_memory con il ComfyUI reale, su CPU e senza modelli.

Esecuzione: ``python tests/test_h3_swap_memory.py`` con il Python del motore.
"""

import importlib.util
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMFY = Path(os.environ.get("H3_COMFY_DIR") or ROOT / "engine" / "ComfyUI")
READY = False
REASON = f"ComfyUI non trovato in {COMFY}"
GB = 1024 ** 3
_argv = sys.argv
if (COMFY / "comfy").is_dir():
    try:
        sys.path.insert(0, str(COMFY))
        sys.argv = [sys.argv[0], "--cpu"]
        import comfy.options
        comfy.options.enable_args_parsing()
        import torch
        import comfy.model_patcher
        import comfy.sampler_helpers
        import comfy.ldm.minimax.model as h3
        import comfy.ops
        spec = importlib.util.spec_from_file_location(
            "h3_swap_memory", ROOT / "app" / "custom_nodes" / "h3_swap_memory" / "__init__.py")
        node = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(node)
        READY = True
    except Exception as exc:  # dipendenze del motore assenti
        REASON = f"ComfyUI non importabile: {exc}"
    finally:
        sys.argv = _argv


@unittest.skipUnless(READY, REASON)
class SwapMemoryTest(unittest.TestCase):
    def test_tokens_include_source_and_photos(self):
        video = 24 * 37 * 80 * 46
        refs = [{"latent": torch.empty(1, 24, 37, 80, 46, device="meta")},
                {"latent": torch.empty(1, 24, 1, 80, 46, device="meta")}]
        self.assertEqual(node.count_tokens((1, 1, video), {"positive": [{"minimax_refs": refs}]}), 920 * (37 + 37 + 1))
        self.assertEqual(node.count_tokens((1, 1, video), {"positive": [{}]}), 920 * 37)

    def test_offload_only_when_needed(self):
        self.assertTrue(node.must_offload(70000, 13.3 * GB, 8 * GB))
        self.assertTrue(node.must_offload(20000, 13.3 * GB, 8 * GB))
        self.assertFalse(node.must_offload(70000, 13.3 * GB, 24 * GB))

    def run_prepare(self, total):
        """Passa dal vero prepare_sampling di ComfyUI; restituisce force_offload ricevuto dal motore."""
        class Tiny(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.diffusion_model = torch.nn.Module()
                self.diffusion_model.blocks = torch.nn.ModuleList([torch.nn.Module()])
                self.diffusion_model.blocks[0].mlp = torch.nn.Linear(4, 4)

        cpu = torch.device("cpu")
        patcher = node.H3SwapMemory().patch(comfy.model_patcher.ModelPatcher(Tiny(), cpu, cpu))[0]
        seen = {}
        original, memory = comfy.sampler_helpers._prepare_sampling, node.mm.get_total_memory
        comfy.sampler_helpers._prepare_sampling = lambda *a, **k: seen.update(k)
        node.mm.get_total_memory = lambda *a, **k: total
        try:
            options = comfy.model_patcher.create_model_options_clone(patcher.model_options)
            options.setdefault("transformer_options", {})
            comfy.sampler_helpers.prepare_model_patcher(patcher, {"positive": [{}]}, options)  # come CFGGuider.sample
            comfy.sampler_helpers.prepare_sampling(patcher, (1, 1, 96 * 70000), {"positive": [{}]}, options)
        finally:
            comfy.sampler_helpers._prepare_sampling, node.mm.get_total_memory = original, memory
        return seen["force_offload"]

    def test_chunked_mlp_gives_the_same_result(self):
        mlp = h3.MLP(16, 32, dtype=torch.float32, device="cpu", operations=comfy.ops.disable_weight_init)
        for p in mlp.parameters():
            torch.nn.init.normal_(p, std=0.1)
        x = torch.randn(103, 16)
        whole = mlp(x)
        calls, run = [], mlp.forward
        mlp.forward = lambda part: calls.append(part.shape[0]) or run(part)
        torch.testing.assert_close(node.chunked_mlp(mlp, 25)(x), whole)
        self.assertEqual(calls, [25, 25, 25, 25, 3])

    def test_engine_receives_the_choice(self):
        self.assertTrue(self.run_prepare(4 * GB))
        self.assertFalse(self.run_prepare(24 * GB))


if __name__ == "__main__":
    unittest.main()
