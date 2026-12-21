"""Test del supporto multipiattaforma (Windows / Linux).

Verificano che su Windows i valori restino quelli storici (Scripts\\python.exe,
CREATE_NO_WINDOW, C:\\) e che su Linux vengano usati gli equivalenti
(bin/python, gruppo di processi, home). Girano su entrambi i sistemi.

Uso:
    python tests/test_platform_utils.py
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

import app.platform_utils as pu  # noqa: E402
from app.updater import select_release_asset  # noqa: E402


class VenvPathTest(unittest.TestCase):
    def test_windows_paths_unchanged(self) -> None:
        with mock.patch.object(pu, "IS_WINDOWS", True):
            py = pu.venv_python("X")
            self.assertEqual(py.parts[-4:], ("runtime", "venv", "Scripts", "python.exe"))
            self.assertEqual(pu.venv_python("X", windowed=True).name, "pythonw.exe")
            self.assertEqual(pu.start_script_name(), "start.bat")
            self.assertEqual(pu.default_browse_root(), "C:\\")

    def test_linux_paths(self) -> None:
        with mock.patch.object(pu, "IS_WINDOWS", False):
            py = pu.venv_python("/opt/h3")
            self.assertEqual(py.parts[-4:], ("runtime", "venv", "bin", "python"))
            self.assertEqual(pu.venv_python("/opt/h3", windowed=True), py)
            self.assertEqual(pu.start_script_name(), "start.sh")
            self.assertEqual(pu.default_browse_root(), str(Path.home()))


class PopenKwargsTest(unittest.TestCase):
    def test_windows_no_window_flag(self) -> None:
        with mock.patch.object(pu, "IS_WINDOWS", True):
            kw = pu.background_popen_kwargs()
        self.assertEqual(list(kw), ["creationflags"])
        self.assertEqual(kw["creationflags"], getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def test_linux_new_session(self) -> None:
        with mock.patch.object(pu, "IS_WINDOWS", False), mock.patch.object(pu, "IS_LINUX", True):
            kw = pu.background_popen_kwargs()
        self.assertTrue(kw["start_new_session"])
        self.assertIn("preexec_fn", kw)
        self.assertNotIn("creationflags", kw)

    @unittest.skipIf(os.name == "nt", "gruppi di processi POSIX")
    def test_terminate_process_tree_kills_grandchildren(self) -> None:
        # Il figlio avvia un nipote: entrambi devono terminare.
        code = (
            "import subprocess, sys, time;"
            "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
            "print(p.pid, flush=True); time.sleep(60)"
        )
        proc = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True,
                                **pu.background_popen_kwargs())
        grandchild = int(proc.stdout.readline().strip())
        pu.terminate_process_tree(proc)
        proc.wait(timeout=10)
        deadline = time.monotonic() + 5
        alive = True
        while time.monotonic() < deadline:
            try:
                os.kill(grandchild, 0)
                # zombie: lo stato in /proc indica processo terminato
                stat = Path(f"/proc/{grandchild}/stat")
                if stat.exists() and stat.read_text().split()[2] == "Z":
                    alive = False
                    break
            except OSError:
                alive = False
                break
            time.sleep(0.1)
        self.assertFalse(alive, "il processo nipote è rimasto attivo")


class NativePathTest(unittest.TestCase):
    def test_windows_config_path_on_linux(self) -> None:
        with mock.patch.object(pu, "IS_WINDOWS", False):
            p = pu.native_path("D:\\te\\qwen3vl.gguf")
        self.assertEqual(p.name, "qwen3vl.gguf")
        self.assertEqual(p.suffix, ".gguf")

    def test_posix_path_untouched(self) -> None:
        with mock.patch.object(pu, "IS_WINDOWS", False):
            # as_posix(): su Windows ``Path`` resta WindowsPath e userebbe ``\\``.
            self.assertEqual(pu.native_path("/a/b/c.safetensors").as_posix(), "/a/b/c.safetensors")

    def test_split_path_parts(self) -> None:
        self.assertEqual(pu.split_path_parts("data\\inputs/x"), ["data", "inputs", "x"])


class ReleaseAssetTest(unittest.TestCase):
    ASSETS = [
        {"name": "MiniMaxH3-Studio-1.4.0-portable.zip"},
        {"name": "MiniMaxH3-Studio-1.4.0-wheels.zip"},
        {"name": "MiniMaxH3-Studio-1.4.0-linux.tar.gz"},
    ]

    def test_windows_picks_portable_zip(self) -> None:
        self.assertEqual(select_release_asset(self.ASSETS, "win32")["name"], "MiniMaxH3-Studio-1.4.0-portable.zip")

    def test_windows_never_picks_linux(self) -> None:
        only_linux = [{"name": "MiniMaxH3-Studio-1.4.0-linux.tar.gz"}, {"name": "x-linux.zip"}]
        self.assertIsNone(select_release_asset(only_linux, "win32"))

    def test_linux_picks_tarball(self) -> None:
        self.assertEqual(select_release_asset(self.ASSETS, "linux")["name"], "MiniMaxH3-Studio-1.4.0-linux.tar.gz")
        self.assertIsNone(select_release_asset(self.ASSETS[:2], "linux"))


class SelfHealTest(unittest.TestCase):
    def test_windows_config_relocated_on_this_system(self) -> None:
        """Un config.json scritto su Windows viene riallineato alla cartella corrente."""
        from app.config import BASE_DIR as CFG_BASE, ConfigStore

        tmp = Path(tempfile.mkdtemp(prefix="h3heal_"))
        cfg_path = tmp / "config.json"
        old = "E:\\PWA\\MinimaxH3-Studio"
        cfg_path.write_text(json.dumps({
            "paths": {
                "install_dir": old,
                "output_dir": old + "\\outputs",
                "input_staging_dir": old + "\\data\\inputs",
                "temp_download_dir": old + "\\temp_downloads",
                "default_models_dir": old + "\\models",
            }
        }), encoding="utf-8")
        store = ConfigStore(cfg_path)
        # Il riallineamento automatico avviene per il config.json accanto al
        # codice; qui lo si invoca direttamente sul file di prova.
        paths = store._self_heal(store.data).paths
        self.assertEqual(paths.install_dir, str(CFG_BASE))
        self.assertEqual(paths.input_staging_dir, str(CFG_BASE / "data" / "inputs"))
        self.assertEqual(paths.output_dir, str(CFG_BASE / "outputs"))
        if os.name != "nt":
            # Solo su Linux/macOS: su Windows il separatore nativo è proprio ``\\``.
            self.assertNotIn("\\", paths.input_staging_dir.replace(str(CFG_BASE), ""))


if __name__ == "__main__":
    unittest.main()
