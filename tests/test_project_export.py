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

    def test_asset_description_is_persisted(self) -> None:
        """La descrizione AI della reference sopravvive al salvataggio.

        La descrizione entra nel prompt composto: perderla al reload cambierebbe
        il prompt finale senza che l'utente abbia toccato nulla.
        """
        payload = json.loads(json.dumps(self.payload))
        payload["ref_images"][0]["description"] = "uomo con occhiali neri e polo scura"
        project = self.store.save_project(payload)
        got = self.store.get_project(project["id"])
        descriptions = {a["filename"]: a.get("description", "") for a in got["assets"]}
        self.assertEqual(
            descriptions.get("soggetto.png"), "uomo con occhiali neri e polo scura"
        )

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

    def test_assets_keep_their_original_slot(self) -> None:
        """Gli asset ricordano lo slot di origine nella griglia, non quello compatto.

        Gli slot vuoti non vengono salvati: senza ``slot`` l'indice compatto
        riposizionerebbe i ruoli sugli slot sbagliati al reload del progetto
        (per esempio lo slot ``scene`` riceverebbe il ruolo ``prop``).
        """
        payload = {
            "name": "Slot",
            "tier": "T1_subject_environment",
            "studio": {"pb": {"roles": {}}, "genForm": {}, "modifiers": {}},
            "ref_images": [
                {"slot": 2, "name": "oggetto.png", "role": "prop", "data": PNG_1PX, "rel_path": ""},
                {"slot": 0, "name": "soggetto.png", "role": "character", "data": PNG_1PX, "rel_path": ""},
                {"slot": 1, "name": "scena.png", "role": "scene", "data": PNG_1PX, "rel_path": ""},
            ],
            "m3_assets": [],
        }
        project = self.store.save_project(payload)
        saved = self.store.get_project(project["id"])
        by_slot = {a["slot"]: a["role"] for a in saved["assets"]}
        self.assertEqual(by_slot, {0: "character", 1: "scene", 2: "prop"})

    def test_assets_without_slot_fall_back_to_compacted_index(self) -> None:
        """I progetti vecchi (senza ``slot``) mantengono l'indice compatto."""
        payload = {
            "name": "Legacy",
            "tier": "T1_subject_environment",
            "studio": {"pb": {"roles": {}}, "genForm": {}, "modifiers": {}},
            "ref_images": [
                {"name": "soggetto.png", "role": "character", "data": PNG_1PX, "rel_path": ""},
                {"name": "scena.png", "role": "scene", "data": PNG_1PX, "rel_path": ""},
            ],
            "m3_assets": [],
        }
        project = self.store.save_project(payload)
        saved = self.store.get_project(project["id"])
        self.assertEqual([a["slot"] for a in saved["assets"]], [0, 1])
        self.assertEqual([a["role"] for a in saved["assets"]], ["character", "scene"])

    def test_export_skips_hidden_and_system_files(self) -> None:
        """I file nascosti o di sistema non fanno parte dell'archivio."""
        project = self.store.save_project(self.payload)
        pdir = self.store._proj_dir(project["id"])
        (pdir / ".gitignore").write_text("ignorato\n", encoding="utf-8")
        (pdir / "Thumbs.db").write_bytes(b"binario")
        _, data = self.store.export_zip(project["id"])
        with zipfile.ZipFile(io.BytesIO(data), "r") as zf:
            names = zf.namelist()
        self.assertIn("project.json", names)
        self.assertNotIn(".gitignore", names)
        self.assertNotIn("Thumbs.db", names)

    def test_import_legacy_archive_restores_slot(self) -> None:
        """Un archivio legacy senza ``slot`` viene riparato in import.

        Senza questo, le reference tornerebbero sugli slot sbagliati al reload
        del progetto importato e il selettore della libreria mostrerebbe la
        categoria sbagliata (scene al posto di props).
        """
        legacy = {
            "name": "Progetto Legacy",
            "tier": "T1_subject_environment",
            "studio": {"pb": {"roles": {}}, "genForm": {}, "modifiers": {}},
            "ref_images": [
                {"name": "soggetto.png", "role": "character", "data": PNG_1PX, "rel_path": ""},
                {"name": "scena.png", "role": "scene", "data": PNG_1PX, "rel_path": ""},
            ],
            "m3_assets": [],
        }
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("project.json", json.dumps(legacy))
        imported = self.store.import_zip(buf.getvalue())
        self.assertEqual([a["slot"] for a in imported["assets"]], [0, 1])
        self.assertEqual([a["role"] for a in imported["assets"]], ["character", "scene"])


if __name__ == "__main__":
    unittest.main()
