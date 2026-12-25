"""Test dei nodi app/custom_nodes/h3_long_video dentro un ComfyUI reale, su CPU e senza modelli.

Serve un ComfyUI con le sue dipendenze: ``H3_COMFY_DIR`` (oppure ``engine/ComfyUI``). Se manca, i test
sono saltati. I VAE usati qui hanno pesi casuali: si verifica la geometria delle giunzioni, non la qualita'.
Esecuzione: ``python tests/test_h3_long_video_nodes.py`` con il Python del motore.
"""

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMFY = Path(os.environ.get("H3_COMFY_DIR") or ROOT / "engine" / "ComfyUI")
READY = False
REASON = f"ComfyUI non trovato in {COMFY}"
_argv = sys.argv
if (COMFY / "comfy" / "ldm" / "minimax").is_dir():
    try:
        sys.path.insert(0, str(COMFY))
        sys.argv = [sys.argv[0], "--cpu"]
        import comfy.options
        comfy.options.enable_args_parsing()
        import av
        import numpy as np
        import torch
        import comfy.ldm.minimax.vae as h3_vae
        import comfy.nested_tensor
        import folder_paths
        spec = importlib.util.spec_from_file_location(
            "h3_long_video", ROOT / "app" / "custom_nodes" / "h3_long_video" / "__init__.py")
        node = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(node)
        READY = True
    except Exception as exc:  # dipendenze del motore assenti
        REASON = f"ComfyUI non importabile: {exc}"
    finally:
        sys.argv = _argv


def latent(frames, h=4, w=4, seed=0):
    g = torch.Generator().manual_seed(seed)
    v = torch.randn(1, 24, node.steps_of_frames(frames), h, w, generator=g)
    a = torch.randn(1, 32, 2, node.ticks_of_frames(frames), generator=g)
    return v, a


def nested(v, a):
    return {"samples": comfy.nested_tensor.NestedTensor((v, a))}


class FakeAudioVAE:
    """Decoder lineare: ogni latente diventa 800 campioni di valore noto, cosi' si legge il tempo."""

    audio_sample_rate = 32000

    def decode(self, z):
        ch = z[:, 0]  # [1, 2, T]
        return ch.repeat_interleave(800, dim=-1).movedim(1, -1)


class ColorVAE:
    """Un colore per fotogramma, preso dal primo canale del latente."""

    def decode(self, z):
        t = node.frames_of_steps(z.shape[2])
        vals = torch.cat([z[0, 0, k, 0, 0].repeat(node.FRAME_PER_TOKEN[k % 5]) for k in range(z.shape[2])])[:t]
        return vals.view(1, t, 1, 1, 1).expand(1, t, z.shape[3] * 16, z.shape[4] * 16, 3).clone()


@unittest.skipUnless(READY, REASON)
class ChainNodesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        folder_paths.set_output_directory(self.tmp.name)

    def save(self, name, v, a):
        node.H3ChainSaveLatent().run(nested(v, a), name)

    def test_grid(self):
        for f in (5, 39, 90, 124, 192, 345, 362):
            self.assertEqual(node.frames_of_steps(node.steps_of_frames(f)), f)
        self.assertEqual(node.ticks_of_frames(39), 65)
        self.assertEqual(node.steps_of_frames(39), 12)
        with self.assertRaises(ValueError):
            node.steps_of_frames(120)

    def test_grid_matches_comfy(self):
        import comfy_extras.nodes_minimax_h3 as core
        for f in range(5, 380, 17):
            lat, n = core._empty_av_latent(64, 64, f)
            v, a = lat["samples"].unbind()
            self.assertEqual((v.shape[2], a.shape[-1]), (node.steps_of_frames(f), node.ticks_of_frames(f)))

    def test_save_load_and_path_guard(self):
        v, a = latent(124)
        self.save("long/x/latents/clip_001.safetensors", v, a)
        rv, ra = node._load_clip("long/x/latents/clip_001.safetensors")
        self.assertTrue(torch.equal(rv, v) and torch.equal(ra, a))
        for bad in ("../x.safetensors", "/etc/passwd", "."):
            with self.assertRaises(ValueError):
                node._output_path(bad)
        v[0, 0, 0, 0, 0] = float("nan")
        with self.assertRaisesRegex(ValueError, "Integrity Guard"):
            self.save("long/x/latents/bad.safetensors", v, a)
        self.assertFalse((Path(self.tmp.name) / "long/x/latents/bad.safetensors").exists())

    def test_prefix_copies_tail_and_masks_it(self):
        pv, pa = latent(192, seed=1)
        nv, na = latent(124, seed=2)
        self.save("p.safetensors", pv, pa)
        cond = [[torch.zeros(1, 1, 1), {}]]
        pos, out = node.H3ChainContinue().run(cond, nested(nv, na), "p.safetensors", 39, "mask", True)
        v, a = out["samples"].unbind()
        vm, am = out["noise_mask"].unbind()
        self.assertTrue(torch.equal(v[:, :, :12], pv[:, :, -12:]))
        self.assertTrue(torch.equal(v[:, :, 12:], nv[:, :, 12:]))
        self.assertTrue(torch.equal(a[..., :65], pa[..., -65:]))
        self.assertEqual(float(vm[:, :, :12].max()), 0.0)
        self.assertEqual(float(vm[:, :, 12:].min()), 1.0)
        self.assertEqual((float(am[..., :65].max()), float(am[..., 65:].min())), (0.0, 1.0))
        self.assertIs(pos, cond)

    def test_prefix_keeps_locked_soundtrack(self):
        """Character Swap: l'audio sorgente e' gia' bloccato e non va sostituito."""
        pv, pa = latent(124, seed=1)
        nv, na = latent(124, seed=2)
        lat = nested(nv, na)
        lat["noise_mask"] = comfy.nested_tensor.NestedTensor((torch.ones_like(nv), torch.zeros_like(na)))
        out = node.apply_latent_prefix(lat, pv, pa, 39, carry_audio=False)
        v, a = out["samples"].unbind()
        vm, am = out["noise_mask"].unbind()
        self.assertTrue(torch.equal(a, na))
        self.assertEqual(float(am.max()), 0.0)
        self.assertEqual(float(vm[:, :, :12].max()), 0.0)

    def test_guide_method(self):
        pv, pa = latent(124, seed=1)
        self.save("p.safetensors", pv, pa)
        lat = nested(*latent(124, seed=2))
        last = {"resolved_frame_index": 123, "latent": torch.zeros(1, 24, 1, 4, 4)}
        cond = [[torch.zeros(1, 1, 1), {"minimax_keyframes": [last]}]]
        pos, out = node.H3ChainContinue().run(cond, lat, "p.safetensors", 39, "guide", True)
        kf = pos[0][1]["minimax_keyframes"]
        self.assertEqual([k["resolved_frame_index"] for k in kf], [0, 123])
        self.assertTrue(torch.equal(kf[0]["latent"], pv[:, :, -12:]))
        self.assertTrue(torch.equal(kf[0]["audio_latent"], pa[..., -65:]))
        self.assertIs(out, lat)
        self.assertEqual(len(cond[0][1]["minimax_keyframes"]), 1)

    def test_resolution_mismatch(self):
        pv, pa = latent(124, h=4)
        with self.assertRaisesRegex(ValueError, "Risoluzione"):
            node.apply_latent_prefix(nested(*latent(124, h=6)), pv, pa, 39)

    def _vae(self):
        torch.manual_seed(0)
        m = h3_vae.MiniMaxH3VideoVAE(num_layers=1, encoder=False).eval()
        for p in m.parameters():
            torch.nn.init.normal_(p, std=0.05)
        return m

    def test_cut_equals_continuous_decode(self):
        """Il taglio a meta' sovrapposizione e' identico alla decodifica di un unico latente."""
        vae = self._vae()
        pv, _ = latent(90, seed=1)
        nv, _ = latent(90, seed=2)
        nv[:, :, :12] = pv[:, :, -12:]
        whole = torch.cat([pv, nv[:, :, 12:]], dim=2)
        with torch.no_grad():
            a, b, c = vae.decode(pv), vae.decode(nv), vae.decode(whole)
        start = 90 - 39
        self.assertEqual(c.shape[2], 90 + 51)
        cut = start + 19
        joined = torch.cat([a[:, :, :cut], b[:, :, cut - start:]], dim=2)
        self.assertLess(float((joined - c).abs().max()), 1e-5)
        self.assertLess(float((a[:, :, start + 5:85] - b[:, :, 5:34]).abs().max()), 1e-5)
        # e la giunzione ingenua (fine clip + inizio clip senza prefisso) non lo e'
        naive = torch.cat([a, b[:, :, 39:]], dim=2)
        self.assertGreater(float((naive - c).abs().max()), 1e-4)

    def test_sampling_leaves_prefix_untouched(self):
        """Il vero codice di campionamento H3 (modello minuscolo, pesi casuali) restituisce il prefisso intatto."""
        import comfy.ldm.minimax.model as h3_model
        import comfy.ops
        import comfy.sample
        import comfy.samplers
        import comfy.sd

        torch.manual_seed(0)
        tiny = h3_model.MiniMaxH3Model(
            hidden_size=96, num_layers=1, token_refiner_num_layers=1, num_attention_heads=1, attention_head_dim=96,
            ffn_hidden_size=64, text_dim=32, timestep_input_dim=32, time_embed_hidden_size=32, time_embed_dim=32,
            dtype=torch.float32, operations=comfy.ops.disable_weight_init)
        sd = {k: torch.randn(v.shape) * 0.05 for k, v in tiny.state_dict().items()}
        model = comfy.sd.load_diffusion_model_state_dict(sd)
        self.assertEqual(type(model.model).__name__, "MiniMaxH3")

        pv, pa = latent(90, seed=1)
        self.save("p.safetensors", pv, pa)
        for method in ("mask", "guide"):
            nv, na = latent(90, seed=2)
            cond = [[torch.randn(1, 6, 32), {"minimax_token_tags": torch.zeros(1, 6, dtype=torch.long)}]]
            pos, lat = node.H3ChainContinue().run(cond, nested(nv * 0, na * 0), "p.safetensors", 39, method, True)
            guider = comfy.samplers.CFGGuider(model)
            guider.inner_set_conds({"positive": pos})
            guider.set_cfg(1.0)
            noise = comfy.sample.prepare_noise(lat["samples"], 3)
            out = guider.sample(noise, lat["samples"], comfy.samplers.sampler_object("euler"),
                                torch.tensor([1.0, 0.9, 0.6, 0.0]), denoise_mask=lat.get("noise_mask"), disable_pbar=True, seed=3)
            v, a = out.unbind()
            self.assertEqual(tuple(v.shape), tuple(nv.shape))
            self.assertTrue(bool(torch.isfinite(v).all() and torch.isfinite(a).all()))
            same = float((v[:, :, :12] - pv[:, :, -12:]).abs().max()), float((a[..., :65] - pa[..., -65:]).abs().max())
            if method == "mask":
                self.assertLess(max(same), 1e-4)
                self.assertGreater(float(v[:, :, 12:].abs().max()), 1e-3)
            else:
                self.assertGreater(same[0], 1e-3)

    def test_cut_points(self):
        clips = [{"start_frame": 0, "frames": 124}, {"start_frame": 85, "frames": 124, "overlap": 39},
                 {"start_frame": 209, "frames": 90, "overlap": 0}]
        self.assertEqual(node.cut_points(clips), [0, 104, 209, 299])

    def test_assemble_order_length_and_sync(self):
        # tempo assoluto codificato nei latenti: video = rampa per latente, audio = rampa per tick
        clips, start = [], 0
        for i, frames in enumerate((124, 124, 107)):
            if i:
                start += clips[-1]["frames"] - 39
            v, a = latent(frames)
            edges = [node.frames_of_steps(k) for k in range(v.shape[2])]
            v[0, 0] = torch.tensor([(start + e) / 400 for e in edges]).view(-1, 1, 1)
            a[0, 0] = torch.tensor([(start / 24 + k / 40) / 20 for k in range(a.shape[-1])])
            if i:
                pv, pa = node._load_clip(clips[-1]["path"])
                self.assertTrue(torch.allclose(v[:, 0, :12], pv[:, 0, -12:]))
                a[..., :65] = pa[..., -65:]
            name = f"l/clip_{i}.safetensors"
            self.save(name, v, a)
            clips.append({"path": name, "start_frame": start, "frames": frames, "overlap": 39 if i else 0,
                          "carry_audio": True})
        total = start + 107
        out = node.H3ChainAssemble().run(ColorVAE(), FakeAudioVAE(), json.dumps(clips), "l/final.mp4", 1, 20.0)
        self.assertEqual(out["ui"]["images"][0], {"filename": "final.mp4", "subfolder": "l", "type": "output"})
        self.assertEqual(len(out["ui"]["h3_seams"]), 2)
        with av.open(str(Path(self.tmp.name) / "l/final.mp4")) as c:
            levels = [f.to_ndarray(format="gray").mean() for f in c.decode(video=0)]
        self.assertEqual(len(levels), total)
        self.assertGreater(min(np.diff(np.array(levels)[4::17])), 0)  # sempre in avanti: niente ripetizioni
        with av.open(str(Path(self.tmp.name) / "l/final.mp4")) as c:
            pcm = np.concatenate([f.to_ndarray() for f in c.decode(audio=0)], axis=1)[0]
        self.assertAlmostEqual(pcm.shape[0] / 32000, total / 24, delta=0.07)

    def test_audio_join_has_no_skip(self):
        """Con 124 frame la coda audio e' sfasata di 8,3 ms: la giunzione deve restare continua."""
        rate = 32000
        clips = [{"start_frame": 0, "frames": 124, "overlap": 0},
                 {"start_frame": 85, "frames": 124, "overlap": 39, "carry_audio": True}]
        shift = node.audio_shift_sec(124, 39)
        self.assertAlmostEqual(shift, 1 / 120, places=6)
        n = 207 * 800
        t = np.arange(n) / rate
        tone = lambda x: 0.3 * np.sin(2 * np.pi * 220 * x)
        w0 = np.stack([tone(t)] * 2).astype(np.float32)
        # la clip 2 ripete il suono della clip 1 a partire dal tick copiato
        w1 = np.stack([tone(t + 85 / 24 + shift)] * 2).astype(np.float32)
        master = np.zeros((2, round(209 / 24 * rate)), dtype=np.float32)
        node.place_audio(master, [w0, w1], clips, node.cut_points(clips), rate)
        at = round(104 / 24 * rate)
        near, ref = master[0, at - 320:at + 320], w0[0, at - 320:at + 320]
        self.assertLess(np.abs(near - ref).max(), 0.03)
        # lo scarto si recupera senza strappi e a fine sovrapposizione si e' di nuovo a tempo
        zone = master[0, at - 3200:round(124 / 24 * rate) + 3200]
        self.assertLess(np.abs(np.diff(zone)).max(), 1.03 * np.abs(np.diff(w0[0])).max())
        end = round(130 / 24 * rate)
        self.assertAlmostEqual(float(master[0, end]), float(w1[0, end - round(85 / 24 * rate)]), places=4)

    def test_hard_cut(self):
        clips = [{"start_frame": 0, "frames": 90, "overlap": 0}, {"start_frame": 90, "frames": 90, "overlap": 0}]
        master = np.zeros((2, round(180 / 24 * 32000)), dtype=np.float32)
        w = [np.full((2, 120000), 0.5, dtype=np.float32), np.full((2, 120000), -0.5, dtype=np.float32)]
        node.place_audio(master, w, clips, node.cut_points(clips), 32000)
        self.assertAlmostEqual(float(master[0, 60000]), 0.5, places=5)
        self.assertAlmostEqual(float(master[0, 180000]), -0.5, places=5)
        self.assertLess(abs(float(master[0, 119999])), 0.01)

    def test_concat_parts(self):
        total, chunk = 100, 40
        base = Path(self.tmp.name)

        def write(path, ids, audio=False):
            with av.open(str(path), "w") as c:
                s = c.add_stream("libx264", rate=48)
                s.width = s.height = 64
                s.pix_fmt = "yuv420p"
                s.options = {"crf": "10"}
                a = c.add_stream("aac", rate=32000, layout="stereo") if audio else None
                for i in ids:
                    c.mux(s.encode(av.VideoFrame.from_ndarray(np.full((64, 64, 3), 20 + 2 * i, np.uint8), format="rgb24")))
                c.mux(s.encode(None))
                if a:
                    for k in range(0, int(len(ids) / 48 * 32000), 1024):
                        af = av.AudioFrame.from_ndarray(np.zeros((2, 1024), np.float32), format="fltp", layout="stereo")
                        af.sample_rate, af.pts = 32000, k
                        c.mux(a.encode(af))
                    c.mux(a.encode(None))

        write(base / "orig.mp4", range(total), audio=True)
        parts = []
        for k in range(0, total, chunk):
            write(base / f"p{k}.mp4", range(k, min(k + chunk, total)))
            parts.append(f"p{k}.mp4")
        node.H3ChainConcat().run(json.dumps(parts), "orig.mp4", "joined.mp4")
        with av.open(str(base / "joined.mp4")) as c:
            fr = list(c.decode(video=0))
            pts = [float(f.pts * f.time_base) for f in fr]
            lum = [f.to_ndarray(format="rgb24").mean() for f in fr]
            self.assertEqual(len(c.streams.audio), 1)
        self.assertEqual(len(fr), total)
        self.assertTrue(np.allclose(np.diff(pts), 1 / 48, atol=1e-4))
        self.assertTrue(np.allclose(lum, [20 + 2 * i for i in range(total)], atol=3))


if __name__ == "__main__":
    unittest.main(verbosity=2)
