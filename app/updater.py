"""Gestione versioni, verifica aggiornamenti GitHub Releases e auto-aggiornamento."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import sys
import tarfile
import time
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx

logger = logging.getLogger("minimax.updater")

ROOT_DIR = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT_DIR / "VERSION"
DEFAULT_GITHUB_REPO = "marcoand75/MinimaxH3-Studio"

# Cartelle e file da preservare durante l'auto-aggiornamento
PRESERVE_DIRS = {
    "runtime",
    "data",
    "outputs",
    "projects",
    "models",
    "temp_downloads",
    "engine",
    ".git",
    "venv",
}
PRESERVE_FILES = {"config.json"}


def select_release_asset(assets: List[Dict[str, Any]], platform: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Sceglie il pacchetto della release adatto al sistema operativo.

    Windows: il primo ``.zip`` che non sia il wheelhouse né il pacchetto Linux
    (stesso criterio di prima, con l'esclusione di ``-linux``).
    Linux: il pacchetto ``*-linux.tar.gz``. Il formato tar.gz è voluto: le
    versioni Windows già installate cercano solo ``.zip`` e non possono quindi
    scaricare per errore il pacchetto Linux.
    """
    plat = platform or sys.platform
    for asset in assets or []:
        name = str(asset.get("name") or "").lower()
        if "wheels" in name:
            continue
        if plat.startswith("win"):
            if name.endswith(".zip") and "linux" not in name:
                return asset
        elif plat.startswith("linux"):
            if name.endswith("-linux.tar.gz"):
                return asset
    return None


def get_current_version() -> str:
    """Legge la versione corrente dal file VERSION."""
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0"


def parse_version(v: str) -> Tuple[int, ...]:
    """Converte una stringa semver (es. 'v1.2.3') in tupla di interi."""
    clean = v.strip().lstrip("vV").split("-")[0].split("+")[0]
    parts: List[int] = []
    for p in clean.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            parts.append(0)
    while len(parts) < 3:
        parts.append(0)
    return tuple(parts)


def is_newer_version(latest: str, current: str) -> bool:
    """Restituisce True se latest > current."""
    return parse_version(latest) > parse_version(current)


@dataclass
class UpdateProgress:
    """Stato corrente dell'operazione di auto-aggiornamento."""

    status: str = "idle"  # idle | downloading | extracting | applying | done | error
    progress: float = 0.0
    message: str = ""
    target_version: str = ""
    restart_required: bool = False
    error: Optional[str] = None
    updated_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "progress": round(self.progress, 1),
            "message": self.message,
            "target_version": self.target_version,
            "restart_required": self.restart_required,
            "error": self.error,
            "updated_at": self.updated_at,
        }


class UpdateManager:
    """Gestore centrale per verifica release su GitHub e auto-aggiornamento."""

    def __init__(self, repo: str = DEFAULT_GITHUB_REPO) -> None:
        self.repo = repo
        self.progress = UpdateProgress()
        self._lock = asyncio.Lock()
        self._task: Optional[asyncio.Task] = None

    async def check_for_updates(self, timeout: float = 10.0) -> Dict[str, Any]:
        """Interroga GitHub Releases API per verificare l'ultima release disponibile."""
        current = get_current_version()
        url = f"https://api.github.com/repos/{self.repo}/releases/latest"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"MiniMaxH3-Studio/{current}",
        }
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=True) as client:
                resp = await client.get(url, headers=headers)
                if resp.status_code == 404:
                    return {
                        "ok": True,
                        "current_version": current,
                        "latest_version": current,
                        "update_available": False,
                        "message": "Nessuna release pubblicata su GitHub.",
                        "repo": self.repo,
                    }
                resp.raise_for_status()
                data = resp.json()
        except Exception as exc:
            logger.warning("Verifica aggiornamenti fallita: %s", exc)
            return {
                "ok": False,
                "current_version": current,
                "latest_version": current,
                "update_available": False,
                "error": f"Impossibile contattare GitHub: {exc}",
                "repo": self.repo,
            }

        tag = str(data.get("tag_name") or "").strip()
        latest = tag.lstrip("vV") or current
        update_avail = is_newer_version(latest, current)

        # Cerca l'asset zip principale (escludendo -wheels.zip)
        asset_url: Optional[str] = None
        asset_name: Optional[str] = None
        asset_size: int = 0
        picked = select_release_asset(data.get("assets") or [])
        if picked:
            asset_url = picked.get("browser_download_url")
            asset_name = str(picked.get("name") or "")
            asset_size = int(picked.get("size") or 0)

        # Fallback: zipball_url del sorgente se non ci sono asset binari
        if not asset_url and data.get("zipball_url"):
            asset_url = data["zipball_url"]
            asset_name = f"MiniMaxH3-Studio-{latest}-source.zip"

        return {
            "ok": True,
            "repo": self.repo,
            "current_version": current,
            "latest_version": latest,
            "update_available": update_avail,
            "release_name": data.get("name") or tag,
            "release_notes": data.get("body") or "",
            "published_at": data.get("published_at") or "",
            "html_url": data.get("html_url") or f"https://github.com/{self.repo}/releases",
            "asset_url": asset_url,
            "asset_name": asset_name,
            "asset_size": asset_size,
        }

    async def start_update(self, asset_url: Optional[str] = None, target_version: str = "") -> Dict[str, Any]:
        """Avvia il download e l'applicazione dell'aggiornamento in background."""
        from urllib.parse import urlparse

        async with self._lock:
            if self._task and not self._task.done():
                return {"started": False, "message": "Aggiornamento già in corso", "state": self.progress.to_dict()}

            if not asset_url:
                info = await self.check_for_updates()
                if not info.get("ok"):
                    return {"started": False, "message": info.get("error", "Errore verifica update")}
                if not info.get("update_available"):
                    return {"started": False, "message": "L'applicazione è già aggiornata."}
                asset_url = info.get("asset_url")
                target_version = info.get("latest_version", "")

            if not asset_url:
                return {"started": False, "message": "Nessun pacchetto scaricabile trovato nella release."}

            parsed = urlparse(asset_url)
            repo_lc = self.repo.lower()
            path_lc = (parsed.path or "").lower()
            host_lc = (parsed.hostname or "").lower()
            valid_url = parsed.scheme == "https" and (
                (host_lc in {"github.com", "codeload.github.com"} and path_lc.startswith(f"/{repo_lc}/"))
                or (host_lc == "api.github.com" and path_lc.startswith(f"/repos/{repo_lc}/"))
                or host_lc == "objects.githubusercontent.com"
            )
            if not valid_url:
                return {
                    "started": False,
                    "message": f"URL aggiornamento non consentito (ammesso solo il repository ufficiale {self.repo}).",
                }

            self.progress = UpdateProgress(
                status="downloading",
                progress=0.0,
                message="Avvio download aggiornamento...",
                target_version=target_version,
            )
            self._task = asyncio.create_task(self._run_update(asset_url, target_version))
            return {"started": True, "state": self.progress.to_dict()}

    async def _run_update(self, asset_url: str, target_version: str) -> None:
        temp_dir = ROOT_DIR / "temp_downloads" / f"update_{int(time.time())}"
        zip_path = temp_dir / "release.zip"
        extract_dir = temp_dir / "extracted"
        try:
            temp_dir.mkdir(parents=True, exist_ok=True)
            headers = {"User-Agent": f"MiniMaxH3-Studio/{get_current_version()}"}
            async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
                async with client.stream("GET", asset_url, headers=headers) as resp:
                    resp.raise_for_status()
                    total = int(resp.headers.get("content-length") or 0)
                    downloaded = 0
                    with open(zip_path, "wb") as f:
                        async for chunk in resp.aiter_bytes(chunk_size=1024 * 64):
                            f.write(chunk)
                            downloaded += len(chunk)
                            if total > 0:
                                self.progress.progress = min(60.0, (downloaded / total) * 60.0)
                                self.progress.message = f"Download in corso ({downloaded // (1024*1024)} MB)..."
                            self.progress.updated_at = time.time()

            self.progress.status = "extracting"
            self.progress.progress = 65.0
            self.progress.message = "Estrazione pacchetto..."
            self.progress.updated_at = time.time()

            await asyncio.to_thread(self._extract_and_apply, zip_path, extract_dir, target_version)

            self.progress.status = "done"
            self.progress.progress = 100.0
            self.progress.restart_required = True
            self.progress.message = (
                f"Aggiornamento alla versione {target_version or get_current_version()} completato. "
                "Riavvia l'applicazione per applicare le modifiche."
            )
            self.progress.updated_at = time.time()
        except Exception as exc:
            logger.exception("Errore durante l'auto-aggiornamento")
            self.progress.status = "error"
            self.progress.error = str(exc)
            self.progress.message = f"Aggiornamento fallito: {exc}"
            self.progress.updated_at = time.time()
        finally:
            try:
                if temp_dir.exists():
                    shutil.rmtree(temp_dir, ignore_errors=True)
            except Exception:
                pass

    def _extract_and_apply(self, zip_path: Path, extract_dir: Path, target_version: str) -> None:
        base_extract = extract_dir.resolve()
        with open(zip_path, "rb") as fh:
            magic = fh.read(2)
        if magic == b"\x1f\x8b":
            # Pacchetto Linux (tar.gz): conserva i permessi di esecuzione degli script.
            with tarfile.open(zip_path, "r:gz") as tf:
                for member in tf.getmembers():
                    target = (base_extract / member.name).resolve()
                    if not target.is_relative_to(base_extract) or member.issym() or member.islnk():
                        raise ValueError(f"Archivio TAR non sicuro: {member.name}")
                try:
                    tf.extractall(base_extract, filter="data")
                except TypeError:  # Python senza filtri di estrazione
                    tf.extractall(base_extract)
        else:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for member in zf.infolist():
                    target = (base_extract / member.filename).resolve()
                    if not target.is_relative_to(base_extract):
                        raise ValueError(f"Archivio ZIP non sicuro: {member.filename}")
                zf.extractall(base_extract)

        # Se lo zip contiene una singola cartella radice (es. zipball GitHub o portable), entra in essa
        entries = list(extract_dir.iterdir())
        source_root = entries[0] if len(entries) == 1 and entries[0].is_dir() else extract_dir

        self.progress.status = "applying"
        self.progress.progress = 80.0
        self.progress.message = "Backup configurazione e aggiornamento file..."
        self.progress.updated_at = time.time()

        # Backup config.json
        cfg_path = ROOT_DIR / "config.json"
        if cfg_path.exists():
            backup_dir = ROOT_DIR / "data" / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cfg_path, backup_dir / f"config_{get_current_version()}_{int(time.time())}.json")

        # Copia file aggiornati preservando dati utente e runtime
        for item in source_root.iterdir():
            if item.name in PRESERVE_DIRS or item.name in PRESERVE_FILES:
                continue
            dest = ROOT_DIR / item.name
            if item.is_dir():
                shutil.copytree(item, dest, dirs_exist_ok=True)
            else:
                shutil.copy2(item, dest)

        if os.name != "nt":
            # Lo zip del sorgente (fallback) non conserva i permessi: gli script
            # di avvio Linux tornano eseguibili.
            for script in (ROOT_DIR / "start.sh", ROOT_DIR / "setup" / "setup.sh"):
                if script.exists():
                    script.chmod(script.stat().st_mode | 0o111)

        if target_version:
            VERSION_FILE.write_text(target_version.strip(), encoding="utf-8")


update_manager = UpdateManager()
