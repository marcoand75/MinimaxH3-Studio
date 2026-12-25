"""Video lunghi (durata estesa): pianificazione, prompt, grafi e coda con un motore simulato.

Nessuna generazione reale: il finto motore scrive file vuoti al posto di clip, latenti e video finale.
"""

import asyncio
import copy
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("H3_SKIP_ENGINE_BOOT", "1")
if "MINIMAX_CONFIG" not in os.environ:
    os.environ["MINIMAX_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="h3_test_")) / "config.json")

import app.main as main  # noqa: E402
from app import long_video as lv  # noqa: E402
from app.config import AppConfig  # noqa: E402
from app.job_queue import JobStore  # noqa: E402
from app.workflow_builder import H3WorkflowBuilder, build_postprocess_graph  # noqa: E402
from app.workflow_nodes import label_for  # noqa: E402

TEMPLATE = json.loads((BASE_DIR / "app" / "templates" / "h3_ref2va_api.json").read_text(encoding="utf-8"))
PP_TEMPLATE = json.loads((BASE_DIR / "app" / "templates" / "h3_postprocess_api.json").read_text(encoding="utf-8"))

PROMPT = """subject_definitions: <Subject 1> is a woman in a red coat (appears in [Shot 1], [Shot 2], [Shot 3]).
summary: She crosses the city.
detailed_description:
[Shot 1] She walks along the river.
[Shot 2] At 00:12.000, She enters a cafe.
[Shot 3] At 00:26.000, She looks out of the window.
At 00:20.000, a waiter drops a glass.
Dialogue (<Subject 1>, calm): <d>First sentence here. Second sentence here! Third sentence here? Fourth sentence here.</d>
overall_soundscape: city noise
non_diegetic_music: none"""


def broken_links(graph):
    return [
        (nid, key, val) for nid, node in graph.items() if isinstance(node, dict)
        for key, val in (node.get("inputs") or {}).items()
        if isinstance(val, list) and len(val) == 2 and isinstance(val[0], str) and isinstance(val[1], int)
        and val[0] not in graph
    ]


def fake_models(cfg, root: Path):
    """Cartella modelli con i soli nomi FL2VA (file vuoti): il builder li cerca su disco."""
    (root / "diffusion_models").mkdir(parents=True, exist_ok=True)
    (root / "vae").mkdir(exist_ok=True)
    for name in ("minimax_h3_fl2va_pruned_int8_convrot.safetensors", "minimax_h3_fl2va_pruned_w6a8.safetensors"):
        (root / "diffusion_models" / name).write_bytes(b"x")
    cfg.paths.default_models_dir = str(root)
    cfg.model_assets.video_vae.path = str(root / "vae" / "minimax_h3_video_vae_int8_convrot.safetensors")


class PlannerTest(unittest.TestCase):
    def test_every_plan_is_valid(self):
        for limit in (124, 192, 345):
            for total in [x / 2 for x in range(8, 400, 3)] + [600, 3600]:
                for cuts in ([], [1], [1, 2, 5], list(range(1, 60))):
                    plan = lv.plan_clips(total, limit, cuts=cuts)
                    end = 0
                    for clip in plan["clips"]:
                        self.assertEqual((clip["frames"] - 5) % 17, 0)
                        self.assertLessEqual(clip["frames"], limit)
                        self.assertEqual(clip["start_frame"], end - clip["overlap"])
                        self.assertEqual(clip["overlap"], 39 if clip["transition"] == "continue" else 0)
                        end = clip["start_frame"] + clip["frames"]
                    self.assertEqual(end, plan["total_frames"])
                    # mai piu' corto del richiesto; con gli stacchi al massimo una manciata di fotogrammi in piu'
                    self.assertGreaterEqual(end, round(total * 24) - 0)
                    if not cuts:
                        self.assertLess(end - total * 24, 17)
                        sizes = [c["frames"] for c in plan["clips"]]
                        self.assertLessEqual(max(sizes) - min(sizes), 17)

    def test_single_clip_and_errors(self):
        self.assertEqual(len(lv.plan_clips(8, 192)["clips"]), 1)
        for bad in (0, -3, float("nan"), float("inf")):
            with self.assertRaises(lv.LongVideoError):
                lv.plan_clips(bad, 192)
        with self.assertRaises(lv.LongVideoError):
            lv.plan_clips(30, 192, context_frames=40)

    def test_source_is_never_exceeded(self):
        for source in range(90, 2000, 37):
            plan = lv.plan_clips(9999, 124, source_frames=source)
            self.assertLessEqual(plan["total_frames"], source)
            self.assertGreater(plan["total_frames"], source - 40)
            self.assertTrue(all(c["frames"] >= 56 for c in plan["clips"]))

    def test_tier_limits(self):
        cfg = AppConfig()
        self.assertEqual(lv.clip_frame_limit(cfg, 6, {}), 124)
        self.assertEqual(lv.clip_frame_limit(cfg, 8, {}), 192)
        self.assertEqual(lv.clip_frame_limit(cfg, 24, {}), 345)
        self.assertEqual(lv.clip_frame_limit(cfg, 8, {"extended": {"max_clip_frames": 130}}), 124)


class PromptTest(unittest.TestCase):
    def setUp(self):
        self.clips = lv.plan_clips(30, 192)["clips"]
        self.parts = lv.split_prompt(PROMPT, self.clips)

    def test_sections_and_dialogue_are_kept_once(self):
        self.assertEqual(len(self.parts), len(self.clips))
        joined = "\n".join(self.parts)
        for n in ("First", "Second", "Third", "Fourth"):
            self.assertEqual(joined.count(f"{n} sentence here"), 1, n)
        self.assertEqual(joined.count("a waiter drops a glass"), 1)
        for part in self.parts:
            for section in ("subject_definitions:", "summary:", "detailed_description:", "overall_soundscape:",
                            "non_diegetic_music:"):
                self.assertIn(section, part)
            self.assertIn("[Shot 1]", part)

    def test_times_are_local(self):
        for clip, part in zip(self.clips, self.parts):
            for m in lv.re.finditer(r"At (\d\d):(\d\d\.\d{3})", part):
                self.assertLess(int(m.group(1)) * 60 + float(m.group(2)), clip["frames"] / 24)
        self.assertEqual([lv.CONTINUE_NOTE in p for p in self.parts], [c["transition"] == "continue" for c in self.clips])

    def test_plain_prompt(self):
        parts = lv.split_prompt("A cat runs on the beach.", self.clips)
        self.assertTrue(all("A cat runs on the beach." in p for p in parts))

    def test_dollar_and_backslash_are_literal(self):
        parts = lv.split_prompt(PROMPT.replace("Second sentence", r"Costs \1 $5"), self.clips)
        self.assertIn(r"Costs \1 $5", "\n".join(parts))

    def test_segments_win(self):
        ov = {"extended": {"segments": [{"prompt": f"scene {i}"} for i in range(len(self.clips))]}}
        out = lv.prompts_for_job(PROMPT, ov, self.clips)
        self.assertTrue(all(o.startswith(f"scene {i}") for i, o in enumerate(out)))
        self.assertNotIn(lv.CONTINUE_NOTE, out[0])
        self.assertIn(lv.CONTINUE_NOTE, out[1])


class DirectionTest(unittest.TestCase):
    def test_action_and_speech_per_clip(self):
        clips = lv.plan_clips(30, 192)["clips"]
        segments = [{} for _ in clips]
        segments[1] = {"action": "she opens an umbrella", "speech": "It is raining."}
        out = lv.prompts_for_job(PROMPT, {"extended": {"segments": segments}}, clips)
        self.assertEqual(out[0], lv.split_prompt(PROMPT, clips)[0])
        self.assertIn("she opens an umbrella.", out[1])
        self.assertIn("Dialogue (<Subject 1>, calm): <d>It is raining.</d>", out[1])
        self.assertEqual(out[1].count("<d>"), 1)
        self.assertIn("overall_soundscape:", out[1])


class GraphTest(unittest.TestCase):
    """Ogni architettura: le clip differiscono solo dove devono, e nessun collegamento resta appeso."""

    def setUp(self):
        self.cfg = AppConfig()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fake_models(self.cfg, Path(tmp.name))
        self.builder = H3WorkflowBuilder(copy.deepcopy(TEMPLATE), self.cfg)

    def chain(self, images, overrides, total=30.0, vram=8):
        ov = {"duration_mode": "extended", "extended": {"total_sec": total}, "effective_vram_gb": vram, **overrides}
        clips = lv.plan_for_job(self.cfg, vram, ov)["clips"]
        for c in clips:
            c["latent"] = f"latents/clip_{c['index'] + 1:03d}.safetensors"
        arch = lv.resolve_chain_arch(ov, len(images), self.builder)
        m1 = ((ov.get("modifiers") or {}).get("m1")) or "none"
        method = lv.pick_method({**ov, "arch_mode": arch})
        graphs = []
        for k, clip in enumerate(clips):
            imgs, cov = lv.clip_inputs(ov, images, clips, k, arch, 100 + k)
            g = self.builder.build(f"prompt {k}", imgs, cov)
            g.pop("_warnings", None), g.pop("_turbo_skipped", None)
            lv.attach_chain(g, arch, clips, k, "job12345", method, m1, [2000])
            self.assertEqual(broken_links(g), [])
            graphs.append(g)
        return clips, arch, method, graphs

    def check_common(self, clips, graphs, cs=False):
        sampler, guider = ("117", "116") if cs else ("125", "126")
        size = None
        for k, (clip, g) in enumerate(zip(clips, graphs)):
            got = g["110"]["inputs"]["frames"] if cs else g["136"]["inputs"]["length"]
            self.assertEqual(got, clip["frames"])
            self.assertEqual("180" in g, k > 0)
            self.assertEqual(g["181"]["inputs"]["samples"], [sampler, 0])
            if k:
                self.assertEqual(g["180"]["inputs"]["previous"], f"long_videos/job12345/latents/clip_{k:03d}.safetensors")
                self.assertEqual(g[guider]["inputs"]["conditioning"], ["180", 0])
                self.assertEqual(g[sampler]["inputs"]["latent_image"], ["180", 1])
            dims = json.dumps([g.get("115"), g.get("110", {}).get("inputs", {}).get("short_edge") if cs else None])
            size = size or dims
            self.assertEqual(dims, size)
        loaders = [{n: v for n, v in g.items() if "oader" in v.get("class_type", "") and "Video" not in v["class_type"]} for g in graphs]
        self.assertTrue(all(x == loaders[0] for x in loaders), "stessi modelli in tutte le clip")

    def test_text_to_video(self):
        for vram in (6, 8, 24):
            clips, arch, method, graphs = self.chain([], {}, 40, vram)
            self.assertEqual((arch, method), ("fl2va", "mask"))
            self.check_common(clips, graphs)
            self.assertTrue(all("first_frame" not in g["136"]["inputs"] for g in graphs))

    def test_fl2va_frames_only_at_the_ends(self):
        clips, arch, _, graphs = self.chain(["a.png", "b.png"], {"arch_mode": "fl2va"})
        self.check_common(clips, graphs)
        self.assertGreater(len(clips), 2)
        files = [json.dumps([n["inputs"].get("image") for n in g.values() if n.get("class_type") == "LoadImage"]) for g in graphs]
        ends = [("first_frame" in g["136"]["inputs"], "last_frame" in g["136"]["inputs"]) for g in graphs]
        self.assertEqual(ends[0], (True, False))
        self.assertEqual(ends[-1], (False, True))
        self.assertTrue(all(e == (False, False) for e in ends[1:-1]))
        self.assertIn("a.png", files[0])
        self.assertIn("b.png", files[-1])

    def test_ref2va_keeps_references_everywhere(self):
        clips, arch, _, graphs = self.chain(["a.png", "b.png", "c.png"], {"arch_mode": "ref2va"})
        self.assertEqual(arch, "ref2va")
        self.check_common(clips, graphs)
        refs = [sorted(n["inputs"]["image"] for n in g.values() if n.get("class_type") == "LoadImage") for g in graphs]
        self.assertTrue(all(r == ["a.png", "b.png", "c.png"] for r in refs))

    def test_ref2va_first_and_last_anchor(self):
        clips, _, _, graphs = self.chain(["a.png", "b.png"], {"arch_mode": "ref2va", "modifiers": {"m1": "first_and_last"}})
        self.check_common(clips, graphs)
        guides = [[(n["inputs"]["frame_idx"], n["inputs"]["image"]) for n in g.values()
                   if n.get("class_type") == "MiniMaxH3AddGuide"] for g in graphs]
        self.assertEqual(guides[0], [(0, ["900", 0])])
        self.assertEqual(guides[-1], [(-1, ["901", 0])])
        self.assertTrue(all(not x for x in guides[1:-1]))

    def test_auto_method_with_reference_video(self):
        ov = {"arch_mode": "ref2va", "modifiers": {"m3": {"enabled": True, "video_refs": [{"file": "v.mp4"}]}}}
        self.assertEqual(lv.pick_method(ov), "guide")
        self.assertEqual(lv.pick_method({**ov, "extended": {"method": "mask"}}), "mask")
        self.assertEqual(lv.pick_method({}, ["guide"]), "guide")
        with self.assertRaises(lv.LongVideoError):
            lv.pick_method({"arch_mode": "char_swap"}, ["guide"])
        clips, _, _, graphs = self.chain(["a.png"], ov)
        self.check_common(clips, graphs)
        loads = [n["inputs"]["skip_first_frames"] for g in graphs for i, n in g.items() if i == "950"]
        self.assertEqual(loads, [c["start_frame"] for c in clips])

    def test_character_swap_follows_source(self):
        ov = {"arch_mode": "char_swap", "source_video": "s.mp4", "video_frames_24fps": 700}
        clips, _, method, graphs = self.chain(["a.png"], ov, 60)
        self.assertEqual(method, "mask")
        self.check_common(clips, graphs, cs=True)
        for c, g in zip(clips, graphs):
            self.assertEqual(g["104"]["inputs"]["skip_first_frames"], c["start_frame"])
            self.assertLessEqual(c["start_frame"] + c["frames"], 700)
            if "180" in g:
                self.assertFalse(g["180"]["inputs"]["carry_audio"])

    def test_option_off_graph_unchanged(self):
        """Senza durata estesa il builder non conosce i nodi nuovi."""
        for images, ov in (([], {}), (["a.png"], {"arch_mode": "ref2va"}), (["a.png"], {"arch_mode": "char_swap", "source_video": "s.mp4"})):
            g = self.builder.build("p", images, {**ov, "seed": 5})
            self.assertFalse(any(str(n.get("class_type", "")).startswith("H3Chain") for n in g.values() if isinstance(n, dict)))
        self.assertFalse(lv.is_extended({"duration_mode": "custom", "extended": {"total_sec": 60}}))

    def test_labels(self):
        self.assertIn("clip precedente", label_for("180")["label"])
        self.assertIn("clip precedente", label_for("180", arch="char_swap")["label"])
        self.assertEqual(label_for("950")["stage"], label_for("900")["stage"])
        self.assertNotIn("LoRA", label_for("970")["label"])
        self.assertIn("LoRA", label_for("200")["label"])

    def test_postprocess_chunks(self):
        for total in range(401, 3000, 13):
            parts = lv.postprocess_chunks(total)
            self.assertEqual(sum(p["frames"] for p in parts), total)
            self.assertTrue(all(p["skip"] == sum(q["frames"] for q in parts[:i]) for i, p in enumerate(parts)))
            self.assertTrue(all(p["frames"] % 2 == 0 and p["load"] == p["frames"] + 1 for p in parts[:-1]))
        for up in ("none", "fast_2x"):
            for rife, count in (("none", 240), ("2x_48fps", 480), ("60fps", 600)):
                g = build_postprocess_graph(PP_TEMPLATE, "x.mp4", up, rife)
                before = g["204"]["inputs"]["images"]
                lv.limit_postprocess_graph(g, lv.postprocess_chunks(900)[0], rife, "p")
                self.assertEqual(g["206"]["inputs"], {"images": before, "count": count})
                self.assertEqual(broken_links(g), [])


class AppendAndScenesTest(unittest.TestCase):
    def check_chain(self, clips, limit, ctx=39):
        end = 0
        for i, c in enumerate(clips):
            self.assertEqual((c["frames"] - 5) % 17, 0)
            self.assertLessEqual(c["frames"], limit)
            self.assertGreater(c["frames"], c["overlap"])
            self.assertEqual(c["index"], i)
            self.assertEqual(c["overlap"], 0 if c["transition"] in ("start", "cut") else ctx)
            self.assertEqual(c["start_frame"], end - c["overlap"])
            end = c["start_frame"] + c["frames"]
        return end

    def test_append_keeps_the_timeline(self):
        for limit in (124, 192, 345):
            for total in (20, 47.3):
                base = lv.plan_clips(total, limit)["clips"]
                for sec in (1, 8, 15, 60, 3600):
                    for transition in ("continue", "cut"):
                        with self.subTest(limit=limit, total=total, sec=sec, transition=transition):
                            new = lv.append_clips(base, sec, limit, transition=transition)
                            self.assertEqual(new[0]["transition"], transition)
                            self.assertTrue(all(c["transition"] == "continue" for c in new[1:]))
                            added = self.check_chain(base + new, limit) - self.check_chain(base, limit)
                            want = sec * 24 if sec >= 4 else 90
                            self.assertLessEqual(abs(added - want), 17 if sec >= 4 else 51)

    def test_append_never_exceeds_the_source(self):
        base = lv.plan_clips(10, 192, source_frames=500)["clips"]
        new = lv.append_clips(base, 60, 192, source_frames=500)
        self.assertLessEqual(new[-1]["start_frame"] + new[-1]["frames"], 500)
        with self.assertRaises(lv.LongVideoError):
            lv.append_clips(base + new, 5, 192, source_frames=500)

    def test_scenes_plan_and_prompts(self):
        ov = {"extended": {"scenes": [
            {"sec": 5, "action": "She opens a door."},
            {"sec": 20, "action": "She climbs the stairs. She looks back.", "speech": "Wait for me. I am coming.", "transition": "cut"},
            {"sec": 8, "action": "She sits down", "transition": "continue"}]}}
        plan = lv.plan_for_job(main.config_store.data, 8, ov)
        self.check_chain(plan["clips"], 192)
        self.assertAlmostEqual(plan["total_sec"], 33, delta=1.5)
        by_scene = [[c for c in plan["clips"] if c["scene"] == i] for i in range(3)]
        self.assertEqual([g[0]["transition"] for g in by_scene], ["start", "cut", "continue"])
        self.assertGreater(len(by_scene[1]), 1)
        prompts = lv.prompts_for_job(PROMPT, ov, plan["clips"])
        text = "\n".join(prompts)
        for said in ("She opens a door.", "She climbs the stairs.", "She looks back.", "Wait for me.", "I am coming.", "She sits down."):
            self.assertEqual(text.count(said), 1, said)
        self.assertNotIn("<d>", prompts[0])
        self.assertIn("Nobody speaks in this part.", prompts[0])
        for clip, prompt in zip(plan["clips"], prompts):
            self.assertEqual(lv.CONTINUE_NOTE in prompt, clip["transition"] == "continue")
            self.assertNotIn("[Shot 2]", prompt)

    def test_scene_errors(self):
        for sec in (0, -3, "x", float("nan")):
            with self.assertRaises(lv.LongVideoError):
                lv.plan_scenes([{"sec": 5}, {"sec": sec}], 192)

    def test_ending_frame_stays_where_it_was(self):
        ov = {"modifiers": {"m1": "first_and_last"}}
        clips = lv.plan_clips(20, 192)["clips"]
        last = len(clips) - 1
        for k, c in enumerate(clips):
            c["ending"] = lv.is_ending(clips, k)
        clips += [{**c, "ending": False} for c in lv.append_clips(clips, 10, 192)]
        images = [lv.clip_inputs(ov, ["a.png", "b.png"], clips, k, "fl2va", 1)[0] for k in range(len(clips))]
        self.assertEqual([k for k, i in enumerate(images) if i == ["b.png"]], [last])
        self.assertEqual(images[-1], [])

    def test_ai_scenes(self):
        from app.ai_client import parse_scenes
        out = parse_scenes('```json\n{"scenes":[{"sec":10,"action":" a  b ","transition":"continue"},'
                           '{"sec":"30","action":"c","speech":"ciao","transition":"continue"},{"sec":5}]}\n```', 20)
        self.assertEqual(out, [{"sec": 5.0, "transition": "cut", "action": "a b", "speech": ""},
                               {"sec": 15.0, "transition": "continue", "action": "c", "speech": "ciao"}])
        for bad in ("no", "{}", '{"scenes": []}', "[1]"):
            with self.assertRaises(ValueError):
                parse_scenes(bad)


class FakeEngine:
    """Sostituisce ComfyUI: registra i grafi e crea i file che i nodi scriverebbero."""

    def __init__(self, out: Path):
        self.out, self.graphs, self.fail_at, self.hook = out, [], None, None

    async def object_info(self):
        info = {n: {} for n in lv.REQUIRED_NODES}
        info["H3ChainContinue"] = {"input": {"required": {"method": [["mask", "guide"], {}]}}}
        return info

    def write(self, rel, text):
        p = self.out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        return {"filename": p.name, "subfolder": p.parent.relative_to(self.out).as_posix().replace(".", "")}

    async def execute(self, graph, progress_cb=None):
        self.graphs.append(graph)
        n = len(self.graphs)
        if self.hook:
            await self.hook(n)
        if self.fail_at == n:
            raise RuntimeError("errore simulato")
        if progress_cb:
            for node in ("125" if "125" in graph else "117", "149"):
                if node in graph:
                    progress_cb({"node": node})
                    progress_cb({"step": 1, "total_steps": 2, "progress_pct": 50.0})
        outputs = {}
        for nid, node in graph.items():
            ctype, ins = node["class_type"], node["inputs"]
            if ctype == "H3ChainContinue":
                assert (self.out / ins["previous"]).is_file(), "manca la clip precedente"
            elif ctype == "H3ChainSaveLatent":
                self.write(ins["path"], f"latent {n}")
            elif ctype == "H3ChainAssemble":
                for c in json.loads(ins["clips"]):
                    assert (self.out / c["path"]).is_file()
                outputs[nid] = {"images": [self.write(ins["path"], f"final {n}")], "h3_seams": [{"join_ratio": 1.0}]}
            elif ctype == "H3ChainConcat":
                for p in json.loads(ins["parts"]) + [ins["audio_from"]]:
                    assert (self.out / p).is_file(), p
                outputs[nid] = {"images": [self.write(ins["path"], "joined")]}
            elif nid in ("149", "121", "204") and "filename_prefix" in ins:
                outputs[nid] = {"images": [self.write(ins["filename_prefix"] + "_00001_.mp4", f"video {n}")]}
        return {"outputs": outputs}


class QueueTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cfg = main.config_store.data
        self.old_cfg = (self.cfg.paths.model_copy(), self.cfg.vram_override_gb, self.cfg.model_assets.model_copy(deep=True))
        fake_models(self.cfg, root / "models")
        for name in ("output_dir", "input_staging_dir", "install_dir"):
            (root / name).mkdir()
            setattr(self.cfg.paths, name, str(root / name))
        self.cfg.vram_override_gb = 8
        self.out = root / "output_dir"
        self.engine = FakeEngine(self.out)
        self.store = JobStore(root / "state.db")
        main.JOBS.clear()
        self.patches = [
            patch.object(main, "job_store", self.store),
            patch.object(main, "JOB_QUEUE", asyncio.Queue()),
            patch.object(main.supervisor, "status", "ready"),
            patch.object(main.AssetLinker, "sync_all_assets", lambda self: None),
            patch.object(main.comfy_client, "execute_prompt_and_wait", self.engine.execute),
            patch.object(main.comfy_client, "get_object_info", self.engine.object_info),
            patch.object(main.comfy_client, "unload_models_and_free_vram", AsyncMock()),
            patch.object(main.comfy_client, "interrupt_current_execution", AsyncMock()),
        ]
        for p in self.patches:
            p.start()
        self.worker = asyncio.create_task(main.queue_worker())

    async def asyncTearDown(self):
        self.assertFalse(self.worker.done(), "il worker della coda non deve mai fermarsi")
        self.worker.cancel()
        for p in self.patches:
            p.stop()
        self.cfg.paths, self.cfg.vram_override_gb, self.cfg.model_assets = self.old_cfg
        main.JOBS.clear()
        self.tmp.cleanup()

    async def submit(self, **ov):
        job = await main._create_job(
            PROMPT, [], {"duration_mode": "extended", "extended": {"total_sec": 20}, "seed": 7, "megapixels": 0.4, **ov}, None
        )
        await main.JOB_QUEUE.put(job["job_id"])
        return job

    async def drain(self):
        await asyncio.wait_for(main.JOB_QUEUE.join(), 20)

    async def test_full_chain(self):
        job = await self.submit()
        await self.drain()
        self.assertEqual(job["status"], "completed", job.get("error"))
        jid = job["job_id"]
        view = await main.get_job_chain(jid)
        self.assertEqual(view["done"], view["count"])
        self.assertEqual(len(self.engine.graphs), view["count"] + 1)
        self.assertTrue((self.out / f"{jid}_original.mp4").read_text().startswith("final"))
        root = self.out / "long_videos" / jid
        self.assertEqual(len(list((root / "clips").glob("*"))), view["count"])
        self.assertEqual(len(list((root / "latents").glob("*"))), view["count"])
        self.assertEqual([c["seed"] for c in view["clips"]], [7 + i for i in range(view["count"])])
        self.assertTrue(view["final"]["seams"])
        self.assertEqual(job["overrides"]["_resolved"]["frames"], view["total_frames"])
        resp = await main.serve_job_clip(jid, 1)
        self.assertTrue(Path(resp.path).is_file())
        with self.assertRaises(main.HTTPException) as ctx:
            await main.resume_job_chain(jid, None)
        self.assertEqual(ctx.exception.status_code, 409)

    async def test_extend_a_finished_video_twice(self):
        job = await self.submit()
        await self.drain()
        jid = job["job_id"]
        for k in (1, 2):
            before, graphs = await main.get_job_chain(jid), len(self.engine.graphs)
            req = main.ExtendRequest(add_sec=12, action="She enters a shop.", speech="Buongiorno.")
            reply = await main.extend_job_chain(jid, req)
            await self.drain()
            self.assertEqual(job["status"], "completed", job.get("error"))
            view = await main.get_job_chain(jid)
            self.assertEqual(reply["clips"], view["count"])
            self.assertGreaterEqual(view["total_sec"], before["total_sec"] + 11)
            new = view["count"] - before["count"]
            self.assertEqual(len(self.engine.graphs) - graphs, new + 1)       # clip nuove + unione, nessuna rifatta
            first = self.engine.graphs[graphs]["180"]["inputs"]
            self.assertTrue(first["previous"].endswith(f"clip_{before['count']:03d}.safetensors"))
            self.assertEqual([c["seed"] for c in view["clips"][:before["count"]]], [c["seed"] for c in before["clips"]])
            self.assertIn("She enters a shop.", view["clips"][before["count"]]["prompt"])
            self.assertEqual(len({c["seed"] for c in view["clips"]}), view["count"])
            stored = (await self.store.get_job(jid))["overrides"]
            self.assertEqual(stored["extended"]["total_sec"], view["total_sec"])
            self.assertEqual(len(stored["extended"]["segments"]), view["count"])
            self.assertEqual(stored["_resolved"]["frames"], view["total_frames"])
        self.assertTrue(list((self.out / "long_videos" / jid / "old").glob("original_*")))

    async def test_extend_needs_the_last_latent(self):
        job = await self.submit()
        with self.assertRaises(main.HTTPException) as ctx:
            await main.extend_job_chain(job["job_id"], main.ExtendRequest(add_sec=5))
        self.assertEqual(ctx.exception.status_code, 409)
        await self.drain()
        last = sorted((self.out / "long_videos" / job["job_id"] / "latents").glob("*"))[-1]
        last.unlink()
        with self.assertRaises(main.HTTPException) as ctx:
            await main.extend_job_chain(job["job_id"], main.ExtendRequest(add_sec=5))
        self.assertEqual(ctx.exception.status_code, 409)

    async def test_scenes_job(self):
        job = await self.submit(extended={"scenes": [{"sec": 5, "action": "a"}, {"sec": 12, "action": "b", "transition": "cut"}]})
        await self.drain()
        self.assertEqual(job["status"], "completed", job.get("error"))
        view = await main.get_job_chain(job["job_id"])
        await main.extend_job_chain(job["job_id"], main.ExtendRequest(add_sec=6, action="c", transition="cut"))
        await self.drain()
        self.assertEqual(job["status"], "completed", job.get("error"))
        scenes = job["overrides"]["extended"]["scenes"]
        self.assertEqual([s["action"] for s in scenes], ["a", "b", "c"])
        self.assertGreater((await main.get_job_chain(job["job_id"]))["count"], view["count"])

    async def test_short_request_uses_normal_path(self):
        job = await self.submit(extended={"total_sec": 6})
        await self.drain()
        self.assertEqual(job["status"], "completed", job.get("error"))
        self.assertEqual(len(self.engine.graphs), 1)
        self.assertFalse(any(k in self.engine.graphs[0] for k in ("180", "181")))
        self.assertEqual(self.engine.graphs[0]["136"]["inputs"]["length"], 158)

    async def test_failure_then_resume_keeps_done_clips(self):
        self.engine.fail_at = 2
        job = await self.submit()
        await self.drain()
        self.assertEqual(job["status"], "failed")
        self.assertIsNotNone(job["finished_at"])
        self.engine.fail_at = None
        main.JOBS.clear()                     # come dopo un riavvio dell'app
        await main.resume_job_chain(job["job_id"], None)
        await self.drain()
        stored = await self.store.get_job(job["job_id"])
        self.assertEqual(stored["status"], "completed", stored["error"])
        count = stored["overrides"]["_resolved"]["clips"]
        self.assertEqual(len(self.engine.graphs), count + 2)   # solo la clip fallita e' stata ripetuta
        first = self.out / "long_videos" / job["job_id"] / "clips" / "clip_001.mp4"
        self.assertEqual(first.read_text(), "video 1")

    async def test_cancel_then_resume_runs_once(self):
        gate = asyncio.Event()

        async def hook(n):
            if n == 2:
                gate.set()
                await asyncio.sleep(30)

        self.engine.hook = hook
        job = await self.submit()
        await asyncio.wait_for(gate.wait(), 10)
        await main.cancel_job(job["job_id"])
        await self.drain()
        self.assertEqual(job["status"], "cancelled")
        self.engine.hook = None
        await main.resume_job_chain(job["job_id"], None)
        await main.JOB_QUEUE.put(job["job_id"])        # doppione in coda
        await self.drain()
        self.assertEqual(job["status"], "completed", job.get("error"))
        self.assertEqual(len(self.engine.graphs), job["overrides"]["_resolved"]["clips"] + 2)

    async def test_regenerate_archives_and_stops_at_cut(self):
        segments = [{}, {}, {"transition": "cut"}, {}, {}]
        job = await self.submit(extended={"total_sec": 28, "segments": segments})
        await self.drain()
        jid = job["job_id"]
        before = len(self.engine.graphs)
        view = await main.get_job_chain(jid)
        self.assertEqual([c["transition"] for c in view["clips"]], ["start", "continue", "cut", "continue", "continue"])
        await main.resume_job_chain(jid, main.ResumeRequest(from_clip=2, prompt="new scene", seed=99))
        await self.drain()
        self.assertEqual(job["status"], "completed", job.get("error"))
        self.assertEqual(len(self.engine.graphs) - before, 2)      # clip 2 + unione: la 3 parte da uno stacco
        view = await main.get_job_chain(jid)
        self.assertEqual([c["revision"] for c in view["clips"]], [1, 2, 1, 1, 1])
        self.assertEqual((view["clips"][1]["prompt"], view["clips"][1]["seed"]), ("new scene", 99))
        old = sorted(p.name.split("_v")[0].rsplit("_1", 1)[0] for p in (self.out / "long_videos" / jid / "old").glob("*"))
        self.assertEqual(old, ["clip_002", "clip_002", "original"])

    async def test_pass2_in_parts(self):
        job = await self.submit(upscale_mode="fast_2x", rife_mode="60fps")
        await self.drain()
        self.assertEqual(job["postprocess_status"], "completed", job.get("postprocess_error"))
        total = job["overrides"]["_resolved"]["frames"]
        self.assertGreater(total, lv.PP_CHUNK_THRESHOLD)
        loads = [g["200"]["inputs"]["frame_load_cap"] for g in self.engine.graphs if "200" in g and "204" in g]
        self.assertEqual(len(loads), len(lv.postprocess_chunks(total)))
        self.assertEqual((self.out / f"{job['job_id']}_enhanced.mp4").read_text(), "joined")
        self.assertFalse((self.out / "long_videos" / job["job_id"] / "pass2").exists())

    async def test_cancel_pass2_keeps_queue_alive(self):
        gate = asyncio.Event()

        async def hook(n):
            if "204" in self.engine.graphs[-1]:
                gate.set()
                await asyncio.sleep(30)

        self.engine.hook = hook
        job = await self.submit(duration_mode="custom", duration_sec=5, upscale_mode="fast_2x")
        await asyncio.wait_for(gate.wait(), 10)
        await main.cancel_job(job["job_id"])
        await self.drain()
        self.assertEqual((job["status"], job["postprocess_status"]), ("completed", "failed"))
        self.engine.hook = None
        again = await self.submit(duration_mode="custom", duration_sec=5)
        await self.drain()
        self.assertEqual(again["status"], "completed", again.get("error"))

    async def test_missing_nodes_message(self):
        with patch.object(main.comfy_client, "get_object_info", AsyncMock(return_value={})):
            job = await self.submit()
            await self.drain()
        self.assertEqual(job["status"], "failed")
        self.assertIn("riavvia il motore", job["error"])

    async def test_delete_parts_keeps_final(self):
        job = await self.submit()
        await self.drain()
        res = await main.delete_job_clips(job["job_id"])
        self.assertGreater(res["freed_bytes"], 0)
        self.assertTrue((self.out / f"{job['job_id']}_original.mp4").is_file())
        with self.assertRaises(main.HTTPException) as ctx:
            await main.resume_job_chain(job["job_id"], None)
        self.assertEqual(ctx.exception.status_code, 409)

    async def test_plan_endpoint_and_validation(self):
        res = await main.plan_extended_video(main.ExtendedPlanRequest(prompt=PROMPT, overrides={"extended": {"total_sec": 60}}))
        self.assertTrue(all(c["prompt"] for c in res["clips"]))
        for bad in ({"total_sec": 0}, {"total_sec": "abc"}, {"total_sec": 30, "context_frames": 40}):
            with self.assertRaises(main.HTTPException) as ctx:
                main._check_extended_request({"duration_mode": "extended", "extended": bad})
            self.assertEqual(ctx.exception.status_code, 400)
        with self.assertRaises(main.HTTPException):
            main._chain_store("../../x")


if __name__ == "__main__":
    unittest.main()
