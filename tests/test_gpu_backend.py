"""Test del backend GPU: NVIDIA invariato, Intel Arc solo su richiesta.

La prima metà fissa il comportamento NVIDIA/Windows della 1.4.0 (comandi di
installazione, argomenti del motore, grafo, profilo hardware): se uno di
questi test fallisce, il supporto Intel sta cambiando il percorso stabile.
Nessun test installa pacchetti, usa la rete o modifica config.json.

Uso:
    python tests/test_gpu_backend.py
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import app.bootstrap_engine as boot  # noqa: E402
import app.gpu_backend as gb  # noqa: E402
import app.hardware as hw  # noqa: E402
import app.portable_setup as psetup  # noqa: E402
from app.config import H3_OPTIMIZATIONS_REPO, AppConfig, ConfigStore  # noqa: E402
from app.platform_utils import venv_python  # noqa: E402
from app.supervisor import ComfyEngineSupervisor  # noqa: E402
from app.telemetry import HardwareTelemetry  # noqa: E402
from app.workflow_builder import H3WorkflowBuilder  # noqa: E402

B580 = {"name": "Intel(R) Arc(TM) B580 Graphics", "pci_id": r"PCI\VEN_8086&DEV_E20B", "vram_bytes": 12216 * 1024**2}
H3_NODES = {"H3MemoryOptimization", "H3AIMDOResidencyLimiter", "H3SparseAttention"}


def make_cfg(backend: str = "cuda") -> AppConfig:
    cfg = AppConfig()
    cfg.engine.gpu_backend = backend
    return cfg


def classes(graph: dict) -> set:
    return {n["class_type"] for n in graph.values() if isinstance(n, dict) and "class_type" in n}


def dangling(graph: dict) -> list:
    """Collegamenti verso nodi inesistenti."""
    return [
        (nid, key, val)
        for nid, node in graph.items() if isinstance(node, dict)
        for key, val in (node.get("inputs") or {}).items()
        if isinstance(val, list) and len(val) == 2 and isinstance(val[1], int) and str(val[0]) not in graph
    ]


class FakeInstall:
    """Installazione finta: registra i comandi e simula cloni e pip."""

    def __init__(self, root: Path, backend: str = "cuda", torch: str = "", comfy_head: str = "", fail_on: str = ""):
        self.root, self.fail_on = root, fail_on
        self.comfy = root / "engine" / "ComfyUI"
        self.nodes = self.comfy / "custom_nodes"
        self.site = root / "runtime" / "venv" / "Lib" / "site-packages"
        self.site.mkdir(parents=True)
        self.nodes.mkdir(parents=True)
        self.commands: list = []
        self.heads = {str(self.comfy): comfy_head}
        cfg = make_cfg(backend)
        cfg.paths.install_dir = str(root)
        self.store = ConfigStore(root / "config.json")
        self.store.save(cfg)
        # save/load riallinea i percorsi: serve la cartella finta
        self.store.data.paths.install_dir = str(root)
        if comfy_head:
            (self.comfy / ".git").mkdir()
            (self.comfy / "main.py").write_text("")
        if torch:
            self.set_torch(torch)

    def set_torch(self, build: str) -> None:
        for old in self.site.glob("torch-*.dist-info"):
            old.rmdir()
        if build:
            (self.site / f"torch-2.13.0+{build}.dist-info").mkdir()

    def run_cmd(self, cmd, cwd=None, log=None):
        cmd = [str(c) for c in cmd]
        self.commands.append(cmd)
        text = " ".join(cmd)
        if self.fail_on and self.fail_on in text:
            raise subprocess.CalledProcessError(1, cmd)
        if cmd[:2] == ["git", "clone"]:
            dst = Path(cmd[-1])
            dst.mkdir(parents=True, exist_ok=True)
            (dst / ".git").mkdir(exist_ok=True)
            (dst / "__init__.py").write_text("")
            self.heads[str(dst)] = gb.XPU_EXTENSION_COMMIT
            if dst == self.comfy:
                (dst / "main.py").write_text("")
                self.heads[str(dst)] = gb.XPU_COMFYUI_COMMIT if "--branch" in cmd else "main"
        elif "checkout" in cmd:
            self.heads[cmd[2]] = gb.XPU_COMFYUI_COMMIT if cmd[-1] == gb.XPU_COMFYUI_TAG else "main"
        elif "uninstall" in cmd:
            self.set_torch("")
        elif "--index-url" in cmd:
            self.set_torch(cmd[-1].rsplit("/", 1)[-1])
        elif "--force-reinstall" in cmd:
            for name in gb.XPU_PIP_NAMES:
                (self.site / f"{name.replace('-', '_')}-1.dist-info").mkdir(exist_ok=True)

    def install(self, **kwargs) -> None:
        with mock.patch.object(boot, "_store", lambda: self.store), \
                mock.patch.object(boot, "run_cmd", self.run_cmd), \
                mock.patch.object(boot, "_git_head", lambda p: self.heads.get(str(p), "?")), \
                mock.patch.object(boot, "check_xpu_requirements", lambda py: None), \
                mock.patch.object(boot, "verified_xpu_wheels", lambda d: [d / "wheels" / n for n in gb.XPU_WHEELS]), \
                mock.patch("urllib.request.urlretrieve", lambda url, dst: Path(dst).write_text("")):
            boot.install_mini_comfy_engine(**kwargs)

    @property
    def saved_backend(self) -> str:
        data = json.loads((self.root / "config.json").read_text(encoding="utf-8"))
        return data["engine"]["gpu_backend"]


class TempDirTest(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()


# ===================================================== NVIDIA: invariato

class NvidiaUnchangedTest(TempDirTest):
    def test_old_config_without_field_is_cuda(self) -> None:
        data = AppConfig().model_dump()
        del data["engine"]["gpu_backend"]
        self.assertEqual(gb.backend_of(AppConfig.model_validate(data)), "cuda")
        self.assertEqual(gb.backend_of(types.SimpleNamespace()), "cuda")

    def test_fresh_install_commands(self) -> None:
        fake = FakeInstall(self.root)
        fake.install()
        py, nodes = str(venv_python(self.root)), fake.nodes
        clone = ["git", "clone", "--depth", "1"]
        pip = [py, "-m", "pip", "install"]
        self.assertEqual(fake.commands, [
            [*clone, "https://github.com/Comfy-Org/ComfyUI.git", str(fake.comfy)],
            [*pip, "--upgrade", "pip"],
            [*pip, "torch", "torchvision", "torchaudio", "--index-url", "https://download.pytorch.org/whl/cu130"],
            [*pip, "-r", str(fake.comfy / "requirements.txt")],
            [*clone, "https://github.com/Zironic/H3-Optimizations.git", str(nodes / "h3-optimizations")],
            [*clone, "https://github.com/city96/ComfyUI-GGUF.git", str(nodes / "ComfyUI-GGUF")],
            [*clone, "https://github.com/Kosinkadink/ComfyUI-VideoHelperSuite.git",
             str(nodes / "ComfyUI-VideoHelperSuite")],
            [*clone, "https://github.com/Fannovel16/ComfyUI-Frame-Interpolation.git",
             str(nodes / "ComfyUI-Frame-Interpolation")],
            [*clone, "https://github.com/Dantemss/ComfyUI-H3-Modality-Lora-Loader.git",
             str(nodes / "ComfyUI-H3-Modality-Lora-Loader")],
        ])
        self.assertEqual(fake.saved_backend, "cuda")

    def test_existing_install_not_touched_by_git(self) -> None:
        fake = FakeInstall(self.root, torch="cu130", comfy_head="main")
        fake.install()
        self.assertFalse([c for c in fake.commands if "checkout" in c or "fetch" in c or "uninstall" in c])

    def test_check_engine_keys(self) -> None:
        fake = FakeInstall(self.root)
        with mock.patch.object(boot, "_store", lambda: fake.store):
            self.assertEqual(
                list(boot.check_engine()),
                ["comfy_core", "h3_optimizations", "comfyui_gguf", "extra_model_paths", "runtime_venv"],
            )

    def test_h3_optimizations_url(self) -> None:
        self.assertEqual(H3_OPTIMIZATIONS_REPO, "https://github.com/Zironic/H3-Optimizations.git")

    def test_engine_command(self) -> None:
        cfg = make_cfg()
        for available, extra in ((True, ["--use-sage-attention"]), (False, [])):
            sup = ComfyEngineSupervisor(cfg)
            with mock.patch.object(ComfyEngineSupervisor, "_module_available", return_value=available):
                cmd = sup._build_command(Path("py"), Path("main.py"))
            preview = ["--preview-method", "latent2rgb"] if cfg.preview.enabled else []
            self.assertEqual(cmd, [
                "py", "-s", "main.py", "--listen", "127.0.0.1", "--port", "8188",
                "--output-directory", cfg.paths.output_dir, "--input-directory", cfg.paths.input_staging_dir,
                "--cuda-device", "0", "--disable-auto-launch", "--disable-metadata",
                "--disable-comfy-compiler", "--disable-cuda-graphs", "--reserve-vram", "0.90", *extra, *preview,
            ])

    def test_nvidia_wins_over_arc(self) -> None:
        with mock.patch.object(hw, "_configured_backend", return_value="cuda"), \
                mock.patch.dict(sys.modules, {"torch": None}), \
                mock.patch.object(hw.subprocess, "check_output", return_value="NVIDIA GeForce RTX 4070, 12282\n"), \
                mock.patch.object(hw, "detect_intel_arc", side_effect=AssertionError("non va chiamata")):
            profile = hw.detect_hardware_profile()
        self.assertEqual((profile["gpu_name"], profile["vram_gb"]), ("NVIDIA GeForce RTX 4070", 11.99))
        self.assertTrue(profile["cuda_available"])
        self.assertEqual(profile["recommendation"]["tier"], "16gb")
        self.assertNotIn("effective_vram_gb", profile)
        self.assertNotIn("gpu_backend", profile)

    def test_graph_goes_straight_through(self) -> None:
        tpl = json.loads((BASE_DIR / "app/templates/h3_ref2va_api.json").read_text(encoding="utf-8"))
        builder = H3WorkflowBuilder(tpl, make_cfg())
        overrides = {"duration_sec": 5.0, "effective_vram_gb": 12, "seed": 7}
        graph = builder.build("x", ["a.png"], overrides)
        self.assertEqual(graph, builder._build_graph("x", ["a.png"], overrides))
        self.assertIn("H3MemoryOptimization", classes(graph))

    def test_telemetry_ignores_engine(self) -> None:
        tel = HardwareTelemetry(0, xpu_stats_url=lambda: None)
        before = tel.snapshot()["gpu"]
        asyncio.run(tel._refresh_xpu())
        self.assertEqual(tel.snapshot()["gpu"].get("available"), before.get("available"))
        self.assertIsNone(tel._xpu_gpu)


# ============================================================ Intel Arc

class ArcDetectionTest(unittest.TestCase):
    def test_supported_cards(self) -> None:
        for name in ("Intel(R) Arc(TM) B580 Graphics", "Intel(R) Arc(TM) B570 Graphics",
                     "Intel(R) Arc(TM) Pro B50 Graphics", "Intel(R) Arc(TM) Pro B70 Graphics"):
            self.assertTrue(gb.is_battlemage(name), name)
        self.assertTrue(gb.is_battlemage("", r"PCI\VEN_8086&DEV_E20B&SUBSYS_0"))

    def test_excluded_cards(self) -> None:
        for name in ("Intel(R) Arc(TM) A770 Graphics", "Intel(R) Arc(TM) 140V GPU", "Intel(R) Arc(TM) B390 GPU",
                     "Intel(R) UHD Graphics 770", "NVIDIA GeForce RTX 4070", ""):
            self.assertFalse(gb.is_battlemage(name, r"PCI\VEN_8086&DEV_56A0"), name)

    def test_b580_profile_uses_8gb_limits(self) -> None:
        igpu = {"name": "Intel(R) UHD Graphics 770", "pci_id": "", "vram_bytes": 0}
        for backend in ("cuda", "xpu"):
            with mock.patch.object(gb, "_read_windows_adapters", return_value=[igpu, B580]), \
                    mock.patch.object(hw, "_configured_backend", return_value=backend), \
                    mock.patch.dict(sys.modules, {"torch": None}), \
                    mock.patch.object(hw.subprocess, "check_output", side_effect=FileNotFoundError):
                profile = hw.detect_hardware_profile()
            self.assertEqual(profile["vram_gb"], 11.93)
            self.assertEqual(profile["effective_vram_gb"], 11.0)
            self.assertEqual(profile["recommendation"]["tier"], "8gb")
            self.assertFalse(profile["cuda_available"])

    def test_requirements_stop_before_changes(self) -> None:
        with mock.patch.object(gb, "IS_WINDOWS", False), self.assertRaises(gb.XpuRequirementError):
            gb.check_xpu_requirements("py")
        with mock.patch.object(gb, "IS_WINDOWS", True), \
                mock.patch.object(gb.subprocess, "check_output", return_value="3.12\n"), \
                self.assertRaisesRegex(gb.XpuRequirementError, "3.13"):
            gb.check_xpu_requirements("py")
        with mock.patch.object(gb, "IS_WINDOWS", True), \
                mock.patch.object(gb.subprocess, "check_output", return_value="3.13\n"):
            with mock.patch.object(gb, "_read_windows_adapters", return_value=[]), \
                    self.assertRaisesRegex(gb.XpuRequirementError, "serie B"):
                gb.check_xpu_requirements("py")
            with mock.patch.object(gb, "_read_windows_adapters", return_value=[B580]):
                gb.check_xpu_requirements("py")


class ArcInstallTest(TempDirTest):
    def test_fresh_install_is_pinned(self) -> None:
        fake = FakeInstall(self.root)
        fake.install(gpu="xpu")
        self.assertIn(gb.XPU_COMFYUI_TAG, fake.commands[0])
        torch_cmd = next(c for c in fake.commands if "--index-url" in c)
        self.assertEqual(torch_cmd[4:], [*gb.XPU_TORCH_PACKAGES, "--index-url", gb.XPU_TORCH_INDEX])
        self.assertIn("--force-reinstall", fake.commands[-1])  # provider per ultimi
        self.assertEqual(fake.saved_backend, "xpu")

    def test_convert_and_go_back(self) -> None:
        fake = FakeInstall(self.root, torch="cu130", comfy_head="main")
        fake.install(gpu="xpu")
        self.assertEqual(fake.heads[str(fake.comfy)], gb.XPU_COMFYUI_COMMIT)
        self.assertEqual(gb.installed_torch_build(self.root), "xpu")
        fake.commands.clear()
        fake.install(gpu="cuda")
        self.assertEqual(gb.installed_torch_build(self.root), "cu130")
        self.assertEqual(fake.heads[str(fake.comfy)], "main")
        self.assertFalse((fake.nodes / gb.XPU_EXTENSION_DIR).exists())
        self.assertEqual(fake.saved_backend, "cuda")

    def test_failure_keeps_cuda_and_is_recoverable(self) -> None:
        fake = FakeInstall(self.root, torch="cu130", comfy_head="main", fail_on=gb.XPU_EXTENSION_REPO)
        with self.assertRaises(subprocess.CalledProcessError):
            fake.install(gpu="xpu")
        self.assertEqual(fake.saved_backend, "cuda")
        fake.install()  # riesecuzione normale: ripristina NVIDIA
        self.assertEqual(gb.installed_torch_build(self.root), "cu130")
        self.assertEqual(fake.heads[str(fake.comfy)], "main")

    def test_tampered_wheel_is_rejected(self) -> None:
        (self.root / "wheels").mkdir()
        for name in gb.XPU_WHEELS:
            (self.root / "wheels" / name).write_bytes(b"x")
        with self.assertRaisesRegex(RuntimeError, "SHA-256"):
            gb.verified_xpu_wheels(self.root)

    def test_setup_accepts_gpu_option(self) -> None:
        with mock.patch.object(psetup, "run_setup", side_effect=lambda a: 0) as run:
            psetup.main(["--gpu", "xpu"])
            psetup.main([])
        self.assertEqual([c.args[0].gpu for c in run.call_args_list], ["xpu", None])


class ArcRuntimeTest(unittest.TestCase):
    def test_engine_command(self) -> None:
        cfg = make_cfg("xpu")
        cfg.engine.extra_cli_args += ["--lowvram", "--disable-dynamic-vram"]
        with mock.patch.object(ComfyEngineSupervisor, "_module_available", side_effect=AssertionError):
            cmd = ComfyEngineSupervisor(cfg)._build_command(Path("py"), Path("main.py"))
        for absent in ("--cuda-device", "--use-sage-attention", "--lowvram", "--disable-dynamic-vram"):
            self.assertNotIn(absent, cmd)
        self.assertIn("--enable-dynamic-vram", cmd)
        self.assertEqual(cmd[cmd.index("--reserve-vram") + 1], "2.00")
        cfg.engine.cuda_device_id = 1
        cmd = ComfyEngineSupervisor(cfg)._build_command(Path("py"), Path("main.py"))
        self.assertEqual(cmd[cmd.index("--oneapi-device-selector") + 1], "level_zero:1")

    def test_ref2va_graph_without_h3_nodes(self) -> None:
        tpl = json.loads((BASE_DIR / "app/templates/h3_ref2va_api.json").read_text(encoding="utf-8"))
        for overrides in ({}, {"use_turbo_lora": True, "quality_preset": "balanced"}):
            args = ("x", ["a.png"], {"duration_sec": 5.0, "effective_vram_gb": 11, "seed": 7, **overrides})
            intel = H3WorkflowBuilder(tpl, make_cfg("xpu")).build(*args)
            nvidia = H3WorkflowBuilder(tpl, make_cfg()).build(*args)
            self.assertFalse(classes(intel) & H3_NODES)
            self.assertEqual(dangling(intel), dangling(nvidia))
            self.assertEqual(intel["126"]["inputs"]["model"], nvidia["152"]["inputs"]["model"])
            self.assertTrue(any("Intel Arc" in w for w in intel["_warnings"]))

    def test_char_swap_uses_int8(self) -> None:
        overrides = {"arch_mode": "char_swap", "source_video": "v.mp4", "video_frames_24fps": 124}
        graph = H3WorkflowBuilder({}, make_cfg("xpu")).build("x", ["a.png"], overrides)
        self.assertEqual(graph["100"]["class_type"], "UNETLoader")
        self.assertFalse(classes(graph) & H3_NODES)
        self.assertEqual(graph["112"]["inputs"]["model"], ["100", 0])
        self.assertEqual(dangling(graph), [])
        self.assertNotIn("char_swap_use_int8", overrides)

    def test_telemetry_reads_engine(self) -> None:
        stats = {"devices": [{"name": "xpu:0 Intel Arc B580", "vram_total": 12 * 1024**3, "vram_free": 4 * 1024**3}]}
        client = mock.MagicMock()
        client.__aenter__ = mock.AsyncMock(return_value=client)
        client.__aexit__ = mock.AsyncMock(return_value=False)
        client.get = mock.AsyncMock(return_value=mock.Mock(json=lambda: stats))
        tel = HardwareTelemetry(0, xpu_stats_url=lambda: "http://engine/system_stats")
        with mock.patch("httpx.AsyncClient", return_value=client):
            asyncio.run(tel._refresh_xpu())
        gpu = tel.snapshot()["gpu"]
        self.assertEqual((gpu["vram_total_mb"], gpu["vram_used_mb"]), (12288, 8192))
        self.assertIsNone(gpu["gpu_util_pct"])

    def test_fatal_errors(self) -> None:
        self.assertTrue(gb.is_xpu_fatal_error("level_zero backend failed: UR_RESULT_ERROR_DEVICE_LOST"))
        self.assertFalse(gb.is_xpu_fatal_error("ValueError: prompt"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
