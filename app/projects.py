"""Gestione progetti autoconsistenti per MiniMax H3 Studio.

Ogni progetto è salvato in ``data/projects/<project_id>/`` con:
- ``project.json``: metadati + stato completo dello Studio (tier, pb, genForm, modifiers, titleTracks)
- ``assets/``: copie locali delle immagini di riferimento e delle eventuali risorse M3 (video/audio)

Supporta anche export/import in archivio ``mmh3s-<progetto>.zip``.
"""

from __future__ import annotations

import base64
import io
import json
import mimetypes
import re
import shutil
import time
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional


_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{4,64}$")


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", (text or "").strip().lower()).strip("-")
    return s[:32] or "proj"


# File di sistema o nascosti che non fanno parte del progetto esportato.
_IGNORED_ARTIFACTS = {"thumbs.db", "desktop.ini", ".ds_store"}


def _is_ignored_artifact(rel_path: Path) -> bool:
    """True se il percorso relativo e' un file nascosto o di sistema."""
    if any(part.startswith(".") for part in rel_path.parts):
        return True
    return rel_path.name.lower() in _IGNORED_ARTIFACTS


def _legacy_refs_to_assets(refs: List[Dict[str, Any]], assets_dir: Path) -> List[Dict[str, Any]]:
    """Converte le ``ref_images`` di un archivio legacy nel formato ``assets``.

    Le immagini inline (data URL) diventano file in ``assets/``; quelle gia'
    presenti come ``rel_path`` vengono solo referenziate.
    """
    assets: List[Dict[str, Any]] = []
    for idx, ref in enumerate(refs or []):
        if not isinstance(ref, dict):
            continue
        data_url = str(ref.get("data") or "")
        rel_path = str(ref.get("rel_path") or "")
        if data_url.startswith("data:") and ";base64," in data_url:
            try:
                raw_bytes, ext = _decode_data_url(data_url)
            except ValueError:
                continue
            dest_name = f"ref_{idx}_{uuid.uuid4().hex[:6]}{ext}"
            (assets_dir / dest_name).write_bytes(raw_bytes)
            rel_path = f"assets/{dest_name}"
        elif not rel_path:
            continue
        try:
            slot = int(ref.get("slot"))
        except (TypeError, ValueError):
            slot = idx
        assets.append(
            {
                "slot": slot,
                "role": str(ref.get("role") or "character"),
                "filename": str(ref.get("name") or f"ref_{idx}.png"),
                "rel_path": rel_path,
            }
        )
    return assets


def _decode_data_url(data_url: str) -> tuple[bytes, str]:
    """Decodifica una data URL base64 restituendo (bytes, estensione)."""
    if not data_url.startswith("data:") or ";base64," not in data_url:
        raise ValueError("Data URL non valida")
    header, b64 = data_url.split(";base64,", 1)
    mime = header[5:].split(";")[0].strip().lower()
    ext_map = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "video/mp4": ".mp4",
        "video/webm": ".webm",
        "audio/wav": ".wav",
        "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a",
        "audio/ogg": ".ogg",
    }
    ext = ext_map.get(mime) or mimetypes.guess_extension(mime) or ".bin"
    return base64.b64decode(b64), ext


class ProjectStore:
    """Archivio su disco dei progetti completi in ``data/projects``."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _proj_dir(self, project_id: str) -> Path:
        if not _SAFE_ID_RE.match(project_id or ""):
            raise ValueError("ID progetto non valido")
        p = (self.root_dir / project_id).resolve()
        if p.parent != self.root_dir.resolve():
            raise ValueError("Percorso progetto non consentito")
        return p

    def list_projects(self) -> List[Dict[str, Any]]:
        """Elenca tutti i progetti salvati ordinati per aggiornamento decrescente."""
        items: List[Dict[str, Any]] = []
        for d in self.root_dir.iterdir():
            if not d.is_dir():
                continue
            meta_file = d / "project.json"
            if not meta_file.is_file():
                continue
            try:
                data = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                continue
            pid = data.get("id") or d.name
            assets = data.get("assets") or []
            thumb = assets[0].get("rel_path") if assets else None
            studio = data.get("studio") or {}
            pb = studio.get("pb") or {}
            items.append(
                {
                    "id": pid,
                    "name": data.get("name") or pid,
                    "tier": data.get("tier") or studio.get("tier") or "",
                    "created_at": data.get("created_at") or 0,
                    "updated_at": data.get("updated_at") or 0,
                    "ref_count": len(assets),
                    "title_count": len(pb.get("titleTracks") or []),
                    "thumbnail_url": (
                        f"/api/v1/projects/{pid}/asset/{thumb}" if thumb else None
                    ),
                }
            )
        items.sort(key=lambda x: float(x.get("updated_at") or 0), reverse=True)
        return items

    def get_project(self, project_id: str) -> Dict[str, Any]:
        """Carica il manifest completo di un progetto con gli URL dei suoi asset."""
        pdir = self._proj_dir(project_id)
        meta_file = pdir / "project.json"
        if not meta_file.is_file():
            raise FileNotFoundError("Progetto non trovato")
        data = json.loads(meta_file.read_text(encoding="utf-8"))
        for a in data.get("assets") or []:
            rel = a.get("rel_path")
            if rel:
                a["url"] = f"/api/v1/projects/{project_id}/asset/{rel}"
        for m in data.get("m3_assets") or []:
            rel = m.get("rel_path")
            if rel:
                m["url"] = f"/api/v1/projects/{project_id}/asset/{rel}"
        sv = data.get("source_video")
        if isinstance(sv, dict) and sv.get("rel_path"):
            sv["url"] = f"/api/v1/projects/{project_id}/asset/{sv['rel_path']}"
        return data

    def save_project(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Salva o aggiorna un progetto e tutte le sue risorse su disco."""
        name = str(payload.get("name") or "Progetto senza nome").strip()[:120]
        raw_id = payload.get("id")
        now = time.time()
        if raw_id and _SAFE_ID_RE.match(str(raw_id)):
            project_id = str(raw_id)
        else:
            project_id = f"{_slugify(name)}-{uuid.uuid4().hex[:8]}"

        pdir = self._proj_dir(project_id)
        assets_dir = pdir / "assets"
        assets_dir.mkdir(parents=True, exist_ok=True)

        existing_meta: Dict[str, Any] = {}
        meta_file = pdir / "project.json"
        if meta_file.is_file():
            try:
                existing_meta = json.loads(meta_file.read_text(encoding="utf-8"))
            except Exception:
                existing_meta = {}

        # Salviamo le immagini di riferimento in assets/ mantenendo eventuali file già presenti
        saved_assets: List[Dict[str, Any]] = []
        keep_files: set[str] = set()
        for idx, ref in enumerate(payload.get("ref_images") or []):
            if not ref:
                continue
            fname = str(ref.get("name") or f"ref_{idx}.png")
            role = str(ref.get("role") or "character")
            data_url = ref.get("data") or ""
            rel_path = ref.get("rel_path") or ""
            if data_url.startswith("data:") and ";base64," in data_url:
                raw_bytes, ext = _decode_data_url(data_url)
                dest_name = f"ref_{idx}_{uuid.uuid4().hex[:6]}{ext}"
                (assets_dir / dest_name).write_bytes(raw_bytes)
                rel_path = f"assets/{dest_name}"
            elif rel_path and (pdir / rel_path).is_file():
                pass
            else:
                continue
            keep_files.add(Path(rel_path).name)
            # slot: indice dello slot nella griglia della UI. Gli slot vuoti non
            # vengono salvati, quindi usare l'indice compatto riposizionerebbe
            # i ruoli sugli slot sbagliati al reload del progetto.
            try:
                slot_idx = int(ref.get("slot"))
            except (TypeError, ValueError):
                slot_idx = len(saved_assets)
            saved_assets.append(
                {
                    "slot": slot_idx,
                    "role": role,
                    "filename": fname,
                    "rel_path": rel_path,
                    # Descrizione AI della reference: entra nel prompt composto,
                    # quindi deve sopravvivere alla chiusura del progetto.
                    "description": str(ref.get("description") or "").strip(),
                }
            )

        # Salviamo eventuali risorse M3 (video_refs / audio_refs)
        saved_m3: List[Dict[str, Any]] = []
        for idx, mref in enumerate(payload.get("m3_assets") or []):
            if not mref:
                continue
            kind = "video" if mref.get("kind") == "video" else "audio"
            fname = str(mref.get("name") or f"m3_{kind}_{idx}.bin")
            retention = str(mref.get("retention") or "reference")
            data_url = mref.get("data") or ""
            rel_path = mref.get("rel_path") or ""
            if data_url.startswith("data:") and ";base64," in data_url:
                raw_bytes, ext = _decode_data_url(data_url)
                dest_name = f"m3_{kind}_{idx}_{uuid.uuid4().hex[:6]}{ext}"
                (assets_dir / dest_name).write_bytes(raw_bytes)
                rel_path = f"assets/{dest_name}"
            elif rel_path and (pdir / rel_path).is_file():
                pass
            else:
                rel_path = ""
            if rel_path:
                keep_files.add(Path(rel_path).name)
            saved_m3.append(
                {
                    "kind": kind,
                    "index": idx,
                    "filename": fname,
                    "retention": retention,
                    "rel_path": rel_path,
                }
            )

        # Salviamo eventuale video sorgente (Character Swap) dentro assets/
        saved_source_video: Optional[Dict[str, Any]] = None
        sv = payload.get("source_video")
        if isinstance(sv, dict) and (sv.get("filename") or sv.get("rel_path")):
            rel_sv = str(sv.get("rel_path") or "")
            staged_sv = sv.get("staged_path")
            if staged_sv and Path(staged_sv).is_file():
                src_f = Path(staged_sv)
                ext = src_f.suffix.lower() or ".mp4"
                dest_name = f"srcvid_{uuid.uuid4().hex[:8]}{ext}"
                shutil.copy2(src_f, assets_dir / dest_name)
                rel_sv = f"assets/{dest_name}"
            elif rel_sv and (pdir / rel_sv).is_file():
                pass
            else:
                rel_sv = ""
            if rel_sv:
                keep_files.add(Path(rel_sv).name)
                saved_source_video = {
                    "filename": str(sv.get("filename") or Path(rel_sv).name),
                    "rel_path": rel_sv,
                    "fps": sv.get("fps"),
                    "duration_sec": sv.get("duration_sec"),
                    "frames_at_24fps": sv.get("frames_at_24fps"),
                    "recommended_frames": sv.get("recommended_frames"),
                }

        # Pulizia vecchi asset orfani non più referenziati nel progetto
        for old_file in assets_dir.iterdir():
            if old_file.is_file() and old_file.name not in keep_files:
                old_file.unlink(missing_ok=True)

        studio = payload.get("studio") or {}
        doc = {
            "version": 1,
            "id": project_id,
            "name": name,
            "tier": studio.get("tier") or payload.get("tier") or "",
            "created_at": existing_meta.get("created_at") or now,
            "updated_at": now,
            "studio": studio,
            "assets": saved_assets,
            "m3_assets": saved_m3,
            "source_video": saved_source_video,
        }
        meta_file.write_text(
            json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return self.get_project(project_id)

    def delete_project(self, project_id: str) -> bool:
        """Elimina un progetto e tutte le sue risorse su disco."""
        pdir = self._proj_dir(project_id)
        if not pdir.exists():
            return False
        shutil.rmtree(pdir, ignore_errors=False)
        return True

    def resolve_asset(self, project_id: str, rel_path: str) -> Path:
        """Risolve in sicurezza un file asset interno al progetto."""
        pdir = self._proj_dir(project_id)
        clean = (rel_path or "").replace("\\", "/").lstrip("/")
        if not clean.startswith("assets/") or ".." in clean.split("/"):
            raise ValueError("Percorso asset non consentito")
        target = (pdir / clean).resolve()
        if target.parent != (pdir / "assets").resolve() or not target.is_file():
            raise FileNotFoundError("Asset non trovato")
        return target

    def export_zip(self, project_id: str) -> tuple[str, bytes]:
        """Esporta il progetto completo (manifest + assets/) come ``mmh3s-<progetto>.zip``."""
        pdir = self._proj_dir(project_id)
        if not (pdir / "project.json").is_file():
            raise FileNotFoundError("Progetto non trovato")
        data = json.loads((pdir / "project.json").read_text(encoding="utf-8"))
        slug = _slugify(data.get("name") or project_id)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for item in pdir.rglob("*"):
                if item.is_file() and not _is_ignored_artifact(item.relative_to(pdir)):
                    zf.write(item, item.relative_to(pdir).as_posix())
        return f"mmh3s-{slug}.zip", buf.getvalue()

    def import_zip(self, raw_bytes: bytes) -> Dict[str, Any]:
        """Importa un archivio ``mmh3s-<progetto>.zip`` assegnando un nuovo ID univoco."""
        buf = io.BytesIO(raw_bytes)
        with zipfile.ZipFile(buf, "r") as zf:
            names = zf.namelist()
            if "project.json" not in names:
                raise ValueError("Archivio progetto non valido: project.json mancante")
            meta = json.loads(zf.read("project.json").decode("utf-8"))
            name = str(meta.get("name") or "Progetto importato").strip()[:120]
            new_id = f"{_slugify(name)}-{uuid.uuid4().hex[:8]}"
            pdir = self._proj_dir(new_id)
            assets_dir = pdir / "assets"
            assets_dir.mkdir(parents=True, exist_ok=True)
            for member in names:
                if member == "project.json" or not member.startswith("assets/"):
                    continue
                if ".." in member.split("/") or member.endswith("/"):
                    continue
                dest = (pdir / member).resolve()
                if dest.parent == assets_dir.resolve():
                    dest.write_bytes(zf.read(member))
            now = time.time()
            meta["id"] = new_id
            meta["created_at"] = now
            meta["updated_at"] = now
            # Gli archivi legacy usano "ref_images" (immagini inline) e non hanno
            # il campo "slot". Senza la normalizzazione le reference tornerebbero
            # sugli slot sbagliati al reload (ruoli e categoria della libreria
            # disallineati) e le immagini inline non sarebbero raggiungibili.
            legacy_refs = meta.pop("ref_images", None)
            if legacy_refs and not meta.get("assets"):
                meta["assets"] = _legacy_refs_to_assets(legacy_refs, assets_dir)
            # Gli asset senza "slot" (indice compatto) vengono riparati: e' l'unica
            # posizione affidabile in quel formato.
            for idx, asset in enumerate(meta.get("assets") or []):
                if not isinstance(asset, dict):
                    continue
                try:
                    int(asset.get("slot"))
                except (TypeError, ValueError):
                    asset["slot"] = idx
            (pdir / "project.json").write_text(
                json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return self.get_project(new_id)
