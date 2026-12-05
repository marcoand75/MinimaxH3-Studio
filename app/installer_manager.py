"""Download manager resiliente: HTTP Range resume, retry con backoff, verifica integrità.

Ogni download scrive in ``<temp_dir>/<filename>.part`` e riprende dal byte esatto
dell'interruzione (header ``Range``). A completamento: verifica header del file
(+ SHA256 se configurato) e move atomico nella destinazione finale.
"""

import asyncio
import hashlib
import shutil
import time
from pathlib import Path
from typing import Callable, Dict, Optional

import httpx

from app.asset_manager import validate_model_header


class DownloadTaskState:
    """Stato osservabile di un singolo download (propagato via WebSocket)."""

    def __init__(self, task_id: str, label: str, url: str, target_path: str):
        self.task_id = task_id
        self.label = label
        self.url = url
        self.target_path = target_path
        self.status: str = "pending"  # pending | downloading | verifying | completed | failed
        self.downloaded_bytes: int = 0
        self.total_bytes: int = 0
        self.progress_pct: float = 0.0
        self.speed_mbps: float = 0.0
        self.eta_sec: Optional[int] = None
        self.attempt: int = 0
        self.max_retries: int = 5
        self.error: Optional[str] = None

    def to_dict(self) -> dict:
        return dict(self.__dict__)


class ResilientDownloader:
    """Code di download con resume/retry; un task per file modello."""

    def __init__(self, temp_dir: Path, broadcast_cb: Optional[Callable[[dict], None]] = None):
        self.temp_dir = Path(temp_dir)
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.broadcast_cb = broadcast_cb
        self.tasks: Dict[str, DownloadTaskState] = {}

    # ------------------------------------------------------------------ API

    def get_task(self, task_id: str) -> Optional[DownloadTaskState]:
        return self.tasks.get(task_id)

    def list_tasks(self) -> Dict[str, dict]:
        return {tid: t.to_dict() for tid, t in self.tasks.items()}

    # ------------------------------------------------------------- internals

    def _emit(self, task: DownloadTaskState):
        if self.broadcast_cb:
            self.broadcast_cb({"type": "download_progress", "data": task.to_dict()})

    async def download_file(
        self,
        task_id: str,
        label: str,
        url: str,
        target_path: Path,
        expected_sha256: str = "",
        max_retries: int = 5,
    ) -> DownloadTaskState:
        target_path = Path(target_path)
        state = DownloadTaskState(task_id, label, url, str(target_path))
        state.max_retries = max_retries
        self.tasks[task_id] = state

        # Se il file esiste già ed è integro, salta il download
        if target_path.exists():
            ok, _ = validate_model_header(target_path)
            if ok:
                state.status = "completed"
                state.progress_pct = 100.0
                state.total_bytes = target_path.stat().st_size
                state.downloaded_bytes = state.total_bytes
                self._emit(state)
                return state

        part_file = self.temp_dir / f"{target_path.name}.part"
        target_path.parent.mkdir(parents=True, exist_ok=True)

        for attempt in range(1, max_retries + 1):
            state.attempt = attempt
            state.status = "downloading"
            state.error = None
            existing_size = part_file.stat().st_size if part_file.exists() else 0
            headers = {"User-Agent": "MiniMaxH3-Studio/1.0"}
            if existing_size > 0:
                headers["Range"] = f"bytes={existing_size}-"

            try:
                timeout = httpx.Timeout(connect=20.0, read=60.0, write=30.0, pool=10.0)
                async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
                    async with client.stream("GET", url, headers=headers) as resp:
                        if resp.status_code == 416:
                            # Range già completo: riparte da zero
                            existing_size = 0
                            part_file.unlink(missing_ok=True)
                            raise RuntimeError("HTTP 416 Range Not Satisfiable, restart download")
                        resp.raise_for_status()

                        is_resume = resp.status_code == 206
                        if not is_resume and existing_size > 0:
                            existing_size = 0

                        content_len = int(resp.headers.get("Content-Length", 0))
                        state.total_bytes = existing_size + content_len if content_len else 0
                        state.downloaded_bytes = existing_size

                        mode = "ab" if is_resume else "wb"
                        last_emit = time.monotonic()
                        bytes_since_emit = 0

                        with open(part_file, mode) as f:
                            async for chunk in resp.aiter_bytes(chunk_size=1024 * 1024):
                                f.write(chunk)
                                chunk_len = len(chunk)
                                state.downloaded_bytes += chunk_len
                                bytes_since_emit += chunk_len

                                now = time.monotonic()
                                dt = now - last_emit
                                if dt >= 0.5:
                                    state.speed_mbps = round((bytes_since_emit / (1024 * 1024)) / dt, 2)
                                    if state.total_bytes > 0:
                                        state.progress_pct = round(
                                            (state.downloaded_bytes / state.total_bytes) * 100.0, 2
                                        )
                                        rem = state.total_bytes - state.downloaded_bytes
                                        bps = bytes_since_emit / dt
                                        state.eta_sec = int(rem / bps) if bps > 0 else None
                                    self._emit(state)
                                    last_emit = now
                                    bytes_since_emit = 0

                # Verifica integrità header + SHA256 opzionale
                state.status = "verifying"
                state.progress_pct = 99.5
                self._emit(state)

                valid, msg = await asyncio.to_thread(validate_model_header, part_file)
                if not valid:
                    raise ValueError(f"File scaricato non valido: {msg}")

                if expected_sha256:
                    digest = await asyncio.to_thread(self._compute_sha256, part_file)
                    if digest.lower() != expected_sha256.lower():
                        part_file.unlink(missing_ok=True)
                        raise ValueError(
                            f"Checksum SHA256 errato: atteso {expected_sha256}, ottenuto {digest}"
                        )

                # Spostamento atomico nella destinazione finale
                shutil.move(str(part_file), str(target_path))
                state.status = "completed"
                state.progress_pct = 100.0
                state.speed_mbps = 0.0
                state.eta_sec = 0
                self._emit(state)
                return state

            except Exception as exc:
                state.error = f"Tentativo {attempt}/{max_retries} fallito: {exc}"
                self._emit(state)
                if attempt < max_retries:
                    await asyncio.sleep(min(2 ** attempt, 30))

        state.status = "failed"
        self._emit(state)
        return state

    @staticmethod
    def _compute_sha256(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while block := f.read(4 * 1024 * 1024):
                h.update(block)
        return h.hexdigest()