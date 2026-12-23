"""Registro job persistente su SQLite in modalità WAL.

La coda di esecuzione resta FIFO single-GPU in `main.py` (asyncio.Queue);
questo modulo è lo **storico durevole** (ADR-005): ogni transizione di stato
viene persistita, così `GET /api/v1/jobs` è paginabile e lo storico sopravvive
al riavvio del server.
"""

import json
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

import aiosqlite

_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    prompt TEXT,
    staged_images TEXT,
    overrides TEXT,
    webhook_url TEXT,
    output_filename TEXT,
    output_url TEXT,
    error TEXT,
    progress_pct REAL DEFAULT 0,
    step INTEGER DEFAULT 0,
    total_steps INTEGER DEFAULT 0,
    created_at REAL,
    updated_at REAL,
    project_id TEXT,
    project_name TEXT,
    finished_at REAL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status ON jobs(status);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);

CREATE TABLE IF NOT EXISTS download_tasks (
    task_id TEXT PRIMARY KEY,
    slot TEXT,
    url TEXT,
    target_path TEXT,
    status TEXT,
    progress_pct REAL DEFAULT 0,
    downloaded_bytes INTEGER DEFAULT 0,
    total_bytes INTEGER DEFAULT 0,
    error TEXT,
    updated_at REAL
);
"""


class JobStore:
    """Accesso async a data/state.db (SQLite WAL)."""

    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialized = False

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[aiosqlite.Connection]:
        async with aiosqlite.connect(self.db_path, timeout=15.0) as db:
            await db.execute("PRAGMA busy_timeout=5000")
            yield db

    async def initialize(self):
        if self._initialized:
            return
        async with self._connect() as db:
            await db.executescript(_SCHEMA)
            # I database creati prima delle colonne di progetto devono essere
            # migrati senza ricreare la tabella (e quindi senza perdere dati).
            async with db.execute("PRAGMA table_info(jobs)") as cur:
                columns = {row[1] for row in await cur.fetchall()}
            for column, sql_type in (
                ("project_id", "TEXT"),
                ("project_name", "TEXT"),
                ("finished_at", "REAL"),
                ("output_video_path", "TEXT"),
                ("postprocessed_video_path", "TEXT"),
                ("postprocess_config", "TEXT"),
                ("postprocess_status", "TEXT DEFAULT 'none'"),
            ):
                if column not in columns:
                    await db.execute(
                        f"ALTER TABLE jobs ADD COLUMN {column} {sql_type}"
                    )
            await db.commit()
            await db.execute("PRAGMA journal_mode=WAL")
        self._initialized = True

    # ------------------------------------------------------------------ jobs

    async def create_job(self, job: Dict[str, Any]) -> None:
        await self.initialize()
        now = time.time()
        status = str(job.get("status", "queued"))
        async with self._connect() as db:
            # Se il job esiste già, conserva i metadati non forniti dalla
            # chiamante: la creazione non deve azzerare il progetto o la data
            # di fine già associati.
            async with db.execute(
                "SELECT project_id, project_name, finished_at, created_at FROM jobs WHERE job_id = ?",
                (job["job_id"],),
            ) as cur:
                existing = await cur.fetchone()
            project_id = job.get("project_id")
            project_name = job.get("project_name")
            finished_at = job.get("finished_at")
            created_at = now
            if existing:
                project_id = project_id if project_id is not None else existing[0]
                project_name = project_name if project_name is not None else existing[1]
                finished_at = finished_at if finished_at is not None else existing[2]
                # La ricreazione/aggiornamento di un job esistente non deve
                # alterare la data di creazione originale.
                if existing[3] is not None:
                    created_at = float(existing[3])
            if status in {"completed", "failed", "cancelled", "interrupted"} and finished_at is None:
                finished_at = now
            await db.execute(
                """INSERT OR REPLACE INTO jobs
                   (job_id, status, prompt, staged_images, overrides, webhook_url,
                    output_filename, output_url, error, progress_pct, step,
                    total_steps, created_at, updated_at, project_id, project_name,
                    finished_at, output_video_path, postprocessed_video_path,
                    postprocess_config, postprocess_status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    job["job_id"],
                    status,
                    job.get("prompt", ""),
                    json.dumps(job.get("staged_images", [])),
                    json.dumps(job.get("overrides", {})),
                    job.get("webhook_url"),
                    job.get("output_filename"),
                    job.get("output_url"),
                    job.get("error"),
                    float(job.get("progress_pct", 0.0)),
                    int(job.get("step", 0)),
                    int(job.get("total_steps", 0)),
                    created_at,
                    now,
                    project_id,
                    project_name,
                    finished_at,
                    job.get("output_video_path"),
                    job.get("postprocessed_video_path"),
                    json.dumps(job.get("postprocess_config") or {}),
                    job.get("postprocess_status") or "none",
                ),
            )
            await db.commit()

    async def update_job(self, job_id: str, updates: Dict[str, Any]) -> None:
        await self.initialize()
        fields: List[str] = []
        values: List[Any] = []
        status = updates.get("status")
        if status is not None:
            fields.append("status = ?")
            values.append(status)
            if status in {"completed", "failed", "cancelled", "interrupted"}:
                # La prima transizione terminale fissa la data di fine; le
                # transizioni successive non devono sovrascriverla.
                fields.append("finished_at = CASE WHEN finished_at IS NULL THEN ? ELSE finished_at END")
                values.append(time.time())
        for key, col in (
            ("output_filename", "output_filename"),
            ("output_url", "output_url"),
            ("output_video_path", "output_video_path"),
            ("postprocessed_video_path", "postprocessed_video_path"),
            ("postprocess_status", "postprocess_status"),
            ("error", "error"),
            ("progress_pct", "progress_pct"),
            ("step", "step"),
            ("total_steps", "total_steps"),
            ("project_id", "project_id"),
            ("project_name", "project_name"),
            # azzerata alla ripresa di un video lungo: la prossima fine e' quella vera
            *((("finished_at", "finished_at"),) if status not in {"completed", "failed", "cancelled", "interrupted"} else ()),
        ):
            if key in updates:
                fields.append(f"{col} = ?")
                values.append(updates[key])
        if "postprocess_config" in updates:
            fields.append("postprocess_config = ?")
            values.append(json.dumps(updates["postprocess_config"] or {}))
        if "staged_images" in updates:
            fields.append("staged_images = ?")
            values.append(json.dumps(updates["staged_images"]))
        if "overrides" in updates:
            fields.append("overrides = ?")
            values.append(json.dumps(updates["overrides"]))
        if not fields:
            return
        fields.append("updated_at = ?")
        values.append(time.time())
        values.append(job_id)
        async with self._connect() as db:
            await db.execute(
                f"UPDATE jobs SET {', '.join(fields)} WHERE job_id = ?", values
            )
            await db.commit()

    async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        await self.initialize()
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)) as cur:
                row = await cur.fetchone()
                return self._row_to_job(row) if row else None

    async def list_jobs(
        self, status: Optional[str] = None, limit: int = 50, offset: int = 0
    ) -> Dict[str, Any]:
        await self.initialize()
        where = "WHERE status = ?" if status else ""
        params: List[Any] = [status] if status else []
        async with self._connect() as db:
            db.row_factory = aiosqlite.Row
            async with db.execute(
                f"SELECT COUNT(*) AS n FROM jobs {where}", params
            ) as cur:
                total = (await cur.fetchone())["n"]
            async with db.execute(
                f"SELECT * FROM jobs {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                params + [limit, offset],
            ) as cur:
                rows = await cur.fetchall()
        return {
            "total": total,
            "limit": limit,
            "offset": offset,
            "jobs": [self._row_to_job(r) for r in rows],
        }

    async def delete_job(self, job_id: str) -> bool:
        await self.initialize()
        async with self._connect() as db:
            cur = await db.execute("DELETE FROM jobs WHERE job_id = ?", (job_id,))
            await db.commit()
            return cur.rowcount > 0

    async def mark_stale_running(self) -> int:
        """Segna come 'interrupted' i job rimasti queued/running dopo un riavvio (o 'completed' se in upscaling con originale salvo)."""
        await self.initialize()
        now = time.time()
        async with self._connect() as db:
            await db.execute(
                "UPDATE jobs SET status = 'completed', postprocess_status = 'failed', updated_at = ? "
                "WHERE status = 'upscaling'",
                (now,),
            )
            cur = await db.execute(
                "UPDATE jobs SET status = 'interrupted', "
                "finished_at = CASE WHEN finished_at IS NULL THEN ? ELSE finished_at END, "
                "updated_at = ? WHERE status IN ('queued', 'running')",
                (now, now),
            )
            await db.commit()
            return cur.rowcount

    # ------------------------------------------------------------- download

    async def upsert_download(self, task: Dict[str, Any]) -> None:
        await self.initialize()
        async with self._connect() as db:
            await db.execute(
                """INSERT OR REPLACE INTO download_tasks
                   (task_id, slot, url, target_path, status, progress_pct,
                    downloaded_bytes, total_bytes, error, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    task.get("task_id"),
                    task.get("label") or task.get("slot"),
                    task.get("url"),
                    task.get("target_path"),
                    task.get("status"),
                    float(task.get("progress_pct", 0.0)),
                    int(task.get("downloaded_bytes", 0)),
                    int(task.get("total_bytes", 0)),
                    task.get("error"),
                    time.time(),
                ),
            )
            await db.commit()

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _row_to_job(row) -> Dict[str, Any]:
        data = dict(row)
        data["staged_images"] = json.loads(data.get("staged_images") or "[]")
        data["overrides"] = json.loads(data.get("overrides") or "{}")
        data["postprocess_config"] = json.loads(data.get("postprocess_config") or "{}")
        if data.get("postprocessed_video_path"):
            data["postprocessed_url"] = f"/api/v1/outputs/{Path(data['postprocessed_video_path']).name}"
        return data