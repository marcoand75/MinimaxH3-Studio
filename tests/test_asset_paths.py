"""Test di extra_model_paths.yaml: i modelli gia' collegati restano visibili al motore."""

import sys
import tempfile
import unittest
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.asset_manager import AssetLinker
from app.config import AppConfig


class ExtraModelPathsTest(unittest.TestCase):
    def test_linked_file_survives_missing_config_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = AppConfig()
            cfg.paths.install_dir = tmp
            cfg.model_assets.video_vae.path = str(Path(tmp) / "assente" / "vae" / "m.safetensors")
            linker = AssetLinker(cfg)
            registry = linker.registry_dir / "upscale_models"
            registry.mkdir(parents=True)
            (linker.registry_dir / "vae").mkdir()
            (registry / "RealESRGAN_x2plus.pth").write_bytes(b"PK")
            linker._write_extra_model_paths_yaml([], {})
            data = yaml.safe_load(linker.extra_model_paths_path().read_text(encoding="utf-8"))
            self.assertEqual(data["minimax_h3_registry"], {
                "base_path": str(linker.registry_dir), "upscale_models": "upscale_models/"})


if __name__ == "__main__":
    unittest.main()
