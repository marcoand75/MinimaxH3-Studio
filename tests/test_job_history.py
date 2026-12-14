"""Test automatici dello storico job durable.

I test usano ``unittest`` e SQLite temporanei, quindi non richiedono un server
ComfyUI reale.  Sono compatibili anche con pytest quando disponibile.
"""

import asyncio
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

from app.job_queue import JobStore  # noqa: E402
from app.main import cancel_job, rerun_job  # noqa: E402
from app.main import JOBS, JOB_QUEUE, job_store as default_job_store  # noqa: E402
from app.main import project_store as default_project_store  # noqa: E402
from app.main import _resolve_project_snapshot  # noqa: E402
from app.projects import ProjectStore  # noqa: E402


class JobHistoryTests(unittest.IsolatedAsyncioTestCase):
    """Verifica migrazione, metadati, transizioni e cancellazione."""

    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.store = JobStore(self.root / "state.db")
        self.original_store = default_job_store
        self.original_projects = default_project_store
        self.original_jobs = dict(JOBS)
        JOBS.clear()
        await self.store.initialize()

    async def asyncTearDown(self) -> None:
        JOBS.clear()
        JOBS.update(self.original_jobs)
        import app.main as main

        main.job_store = self.original_store
        main.project_store = self.original_projects
        self.temp_dir.cleanup()

    async def test_migration_additive_preserves_existing_rows(self) -> None:
        """Un DB legacy viene esteso senza perdere i job già persistiti."""
        legacy_path = self.root / "legacy.db"
        with closing(sqlite3.connect(legacy_path)) as db:
            db.execute(
                """CREATE TABLE jobs (
                    job_id TEXT PRIMARY KEY, status TEXT NOT NULL, prompt TEXT,
                    staged_images TEXT, overrides TEXT, webhook_url TEXT,
                    output_filename TEXT, output_url TEXT, error TEXT,
                    progress_pct REAL DEFAULT 0, step INTEGER DEFAULT 0,
                    total_steps INTEGER DEFAULT 0, created_at REAL, updated_at REAL
                )"""
            )
            db.execute(
                "INSERT INTO jobs (job_id, status, prompt) VALUES (?, ?, ?)",
                ("legacy-1", "queued", "prompt legacy"),
            )
            db.commit()

        migrated = JobStore(legacy_path)
        await migrated.initialize()
        with closing(sqlite3.connect(legacy_path)) as db:
            columns = {row[1] for row in db.execute("PRAGMA table_info(jobs)")}
            row = db.execute(
                "SELECT job_id, status, prompt FROM jobs WHERE job_id = ?",
                ("legacy-1",),
            ).fetchone()
        self.assertTrue({"project_id", "project_name", "finished_at"} <= columns)
        self.assertEqual(row, ("legacy-1", "queued", "prompt legacy"))

    async def test_create_list_get_preserve_project_and_finished_at(self) -> None:
        """I metadati del progetto e la prima data terminale sono persistenti."""
        await self.store.create_job(
            {
                "job_id": "job-1",
                "status": "queued",
                "prompt": "test",
                "project_id": "proj-1",
                "project_name": "Progetto originale",
            }
        )
        job = await self.store.get_job("job-1")
        self.assertIsNotNone(job)
        self.assertEqual(job["project_id"], "proj-1")
        self.assertEqual(job["project_name"], "Progetto originale")
        self.assertIsNone(job["finished_at"])
        self.assertIsNotNone(job["created_at"])

        # Una ricreazione del job non deve cambiare il timestamp di creazione.
        await self.store.create_job({"job_id": "job-1", "status": "queued"})
        recreated = await self.store.get_job("job-1")
        self.assertEqual(recreated["created_at"], job["created_at"])

        await self.store.update_job("job-1", {"status": "completed"})
        completed = await self.store.get_job("job-1")
        first_finished_at = completed["finished_at"]
        self.assertIsNotNone(first_finished_at)

        await self.store.update_job("job-1", {"status": "failed"})
        failed = await self.store.get_job("job-1")
        self.assertEqual(failed["finished_at"], first_finished_at)
        listed = await self.store.list_jobs()
        self.assertEqual(listed["jobs"][0]["project_name"], "Progetto originale")

    async def test_project_snapshot_and_fallback(self) -> None:
        """Il nome viene acquisito dal ProjectStore o dal fallback validato."""
        import app.main as main

        projects = ProjectStore(self.root / "projects")
        saved = projects.save_project({"name": "Progetto attivo"})
        with patch.object(main, "project_store", projects):
            project_id, project_name = _resolve_project_snapshot(saved["id"], None)
            self.assertEqual(project_id, saved["id"])
            self.assertEqual(project_name, "Progetto attivo")

            missing_id = "missing-project"
            fallback_id, fallback_name = _resolve_project_snapshot(
                missing_id, "Snapshot client"
            )
            self.assertEqual(fallback_id, missing_id)
            self.assertEqual(fallback_name, "Snapshot client")

    async def test_cancel_keeps_active_record_and_delete_removes_terminal(self) -> None:
        """DELETE annulla gli attivi e cancella fisicamente i terminali."""
        import app.main as main

        main.job_store = self.store
        await self.store.create_job({"job_id": "queued-1", "status": "queued"})
        JOBS["queued-1"] = {
            "job_id": "queued-1",
            "status": "queued",
            "finished_at": None,
        }
        cancelled = await cancel_job("queued-1")
        self.assertEqual(cancelled["status"], "cancelled")
        self.assertIsNotNone(cancelled["finished_at"])
        self.assertIsNotNone(await self.store.get_job("queued-1"))

        await self.store.create_job({"job_id": "done-1", "status": "completed"})
        JOBS["done-1"] = {"job_id": "done-1", "status": "completed"}
        deleted = await cancel_job("done-1")
        self.assertTrue(deleted["deleted"])
        self.assertIsNone(await self.store.get_job("done-1"))
        self.assertNotIn("done-1", JOBS)

    async def test_rerun_preserves_project_association(self) -> None:
        """Il rerun mantiene id e snapshot del progetto del task originale."""
        import app.main as main

        main.job_store = self.store
        await self.store.create_job(
            {
                "job_id": "source-1",
                "status": "completed",
                "prompt": "prompt",
                "project_id": "proj-1",
                "project_name": "Progetto originale",
            }
        )
        result = await rerun_job("source-1")
        new_job = await self.store.get_job(result["job_id"])
        self.assertEqual(new_job["project_id"], "proj-1")
        self.assertEqual(new_job["project_name"], "Progetto originale")
        self.assertEqual(new_job["status"], "queued")


if __name__ == "__main__":
    unittest.main()
