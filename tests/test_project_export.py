"""Test dell'export/import dei progetti in archivio ZIP.

Verifica che l'export produca ``mmh3s-<progetto>.zip`` (nome richiesto dall'utente)
e che l'archivio risultante sia reimportabile senza perdere gli asset.
"""

import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from app.projects import ProjectStore


PNG_1PX = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="


class ProjectExportTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ProjectStore(Path(self._tmp.name))
        self.payload = {
            "name": "Campagna Estate 2026",
            "tier": "T1_subject_environment",
            "studio": {
                "tier": "T1_subject_environment",
                "pb": {"roles": {"0": "character", "1": "scene"}},
                "genForm": {"steps": 20},
                "modifiers": {"m1": "none"},
            },
            "ref_images": [
                {"name": "soggetto.png", "role": "character", "data": PNG_1PX, "rel_path": ""},
                {"name": "scena.png", "role": "scene", "data": PNG_1PX, "rel_path": ""},
            ],
            "m3_assets": [],
        }

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_export_uses_mmh3s_project_name(self) -> None:
        """Il file esportato si chiama mmh3s-<slug-progetto>.zip."""
        project = self.store.save_project(self.payload)
        filename, data = self.store.export_zip(project["id"])
        self.assertEqual(filename, "mmh3s-campagna-estate-2026.zip")
        self.assertTrue(filename.endswith(".zip"))
        self.assertTrue(filename.startswith("mmh3s-"))

    def test_export_archive_contains_manifest_and_assets(self) -> None:
        """L'archivio contiene project.json e gli asset delle immagini."""
        project = self.store.save_project(self.payload)
        _, data = self.store.export_zip(project["id"])
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            names = zf.namelist()
            self.assertIn("project.json", names)
            self.assertTrue(any(n.startswith("assets/") for n in names))
            manifest = json.loads(zf.read("project.json").decode("utf-8"))
        self.assertEqual(manifest["name"], "Campagna Estate 2026")
        roles = [a.get("role") for a in manifest["assets"]]
        self.assertEqual(roles, ["character", "scene"])

    def test_export_import_roundtrip(self) -> None:
        """L'archivio esportato e reimportabile e conserva ruoli e asset."""
        project = self.store.save_project(self.payload)
        _, data = self.store.export_zip(project["id"])
        imported = self.store.import_zip(data)
        self.assertNotEqual(imported["id"], project["id"])
        self.assertEqual(imported["name"], "Campagna Estate 2026")
        self.assertEqual(len(imported["assets"]), 2)
        self.assertEqual([a.get("role") for a in imported["assets"]], ["character", "scene"])

    def test_export_missing_project_raises(self) -> None:
        """Un progetto inesistente solleva FileNotFoundError."""
        with self.assertRaises(FileNotFoundError):
            self.store.export_zip("proj-non-esistente-1234")


if __name__ == "__main__":
    unittest.main()
