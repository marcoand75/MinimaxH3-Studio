"""Libreria risorse su filesystem (Avatar, Oggetti/Accessori, Scene).

Ogni risorsa è salvata in ``data/library/<category>/<item_id>/`` con:
- ``item.json``: metadati (nome obbligatorio, descrizione opzionale, immagine primaria, lista immagini, audio opzionale)
- ``assets/``: file immagini e audio locali.
"""

from __future__ import annotations

import base64
import json
import mimetypes
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional


_VALID_CATS = {"avatars", "props", "scenes"}
_CAT_ALIASES = {
    "avatar": "avatars",
    "avatars": "avatars",
    "prop": "props",
    "props": "props",
    "scene": "scenes",
    "scenes": "scenes",
}
_SAFE_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{3,64}$")


def _slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9_-]+", "-", (text or "").strip().lower()).strip("-")
    return s[:32] or "item"


def _decode_data_url(data_url: str) -> tuple[bytes, str]:
    if not data_url.startswith("data:") or ";base64," not in data_url:
        raise ValueError("Data URL non valida")
    header, b64 = data_url.split(";base64,", 1)
    mime = header[5:].split(";")[0].strip().lower()
    ext_map = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "audio/wav": ".wav",
        "audio/mpeg": ".mp3",
        "audio/mp4": ".m4a",
        "audio/ogg": ".ogg",
    }
    ext = ext_map.get(mime) or mimetypes.guess_extension(mime) or ".bin"
    return base64.b64decode(b64), ext


class ResourceLibraryStore:
    """Archivio su disco per Avatar, Oggetti/Accessori e Scene."""

    def __init__(self, root_dir: Path) -> None:
        self.root_dir = Path(root_dir)
        for c in _VALID_CATS:
            (self.root_dir / c).mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _norm_cat(category: str) -> str:
        c = _CAT_ALIASES.get((category or "").strip().lower())
        if not c:
            raise ValueError("Categoria non valida (usa avatars, props o scenes)")
        return c

    def _item_dir(self, category: str, item_id: str) -> Path:
        c = self._norm_cat(category)
        if not _SAFE_ID_RE.match(item_id or ""):
            raise ValueError("ID risorsa non valido")
        p = (self.root_dir / c / item_id).resolve()
        if p.parent != (self.root_dir / c).resolve():
            raise ValueError("Percorso risorsa non consentito")
        return p

    def list_items(self, category: Optional[str] = None) -> List[Dict[str, Any]]:
        cats = [self._norm_cat(category)] if category else sorted(_VALID_CATS)
        out: List[Dict[str, Any]] = []
        for c in cats:
            cdir = self.root_dir / c
            if not cdir.is_dir():
                continue
            for d in cdir.iterdir():
                mf = d / "item.json"
                if not d.is_dir() or not mf.is_file():
                    continue
                try:
                    data = json.loads(mf.read_text(encoding="utf-8"))
                except Exception:
                    continue
                iid = data.get("id") or d.name
                imgs = data.get("images") or []
                prim = data.get("primary_image") or (imgs[0]["rel_path"] if imgs else None)
                out.append(
                    {
                        "id": iid,
                        "category": c,
                        "name": data.get("name") or iid,
                        "description": data.get("description") or "",
                        "primary_image": prim,
                        "thumbnail_url": f"/api/v1/library/{c}/{iid}/asset/{prim}" if prim else None,
                        "image_count": len(imgs),
                        "has_audio": bool(data.get("audio")),
                        "updated_at": data.get("updated_at") or 0,
                    }
                )
        out.sort(key=lambda x: float(x.get("updated_at") or 0), reverse=True)
        return out

    def get_item(self, category: str, item_id: str) -> Dict[str, Any]:
        c = self._norm_cat(category)
        idir = self._item_dir(c, item_id)
        mf = idir / "item.json"
        if not mf.is_file():
            raise FileNotFoundError("Risorsa non trovata")
        data = json.loads(mf.read_text(encoding="utf-8"))
        for img in data.get("images") or []:
            rel = img.get("rel_path")
            if rel:
                img["url"] = f"/api/v1/library/{c}/{item_id}/asset/{rel}"
        prim = data.get("primary_image")
        if prim:
            data["thumbnail_url"] = f"/api/v1/library/{c}/{item_id}/asset/{prim}"
        if data.get("audio") and data["audio"].get("rel_path"):
            data["audio"]["url"] = f"/api/v1/library/{c}/{item_id}/asset/{data['audio']['rel_path']}"
        return data

    def save_item(self, category: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        c = self._norm_cat(category)
        name = str(payload.get("name") or "").strip()[:120]
        if not name:
            raise ValueError("Il nome è obbligatorio")
        raw_id = payload.get("id")
        now = time.time()
        item_id = str(raw_id) if (raw_id and _SAFE_ID_RE.match(str(raw_id))) else f"{_slugify(name)}-{uuid.uuid4().hex[:8]}"
        idir = self._item_dir(c, item_id)
        adir = idir / "assets"
        adir.mkdir(parents=True, exist_ok=True)

        existing: Dict[str, Any] = {}
        mf = idir / "item.json"
        if mf.is_file():
            try:
                existing = json.loads(mf.read_text(encoding="utf-8"))
            except Exception:
                existing = {}

        saved_imgs: List[Dict[str, Any]] = []
        keep_files: set[str] = set()
        for idx, img in enumerate(payload.get("images") or []):
            if not img:
                continue
            fname = str(img.get("filename") or f"img_{idx}.png")
            data_url = img.get("data") or ""
            rel_path = img.get("rel_path") or ""
            if data_url.startswith("data:") and ";base64," in data_url:
                raw_bytes, ext = _decode_data_url(data_url)
                dest = f"img_{idx}_{uuid.uuid4().hex[:6]}{ext}"
                (adir / dest).write_bytes(raw_bytes)
                rel_path = f"assets/{dest}"
            elif rel_path and (idir / rel_path).is_file():
                pass
            else:
                continue
            keep_files.add(Path(rel_path).name)
            # Descrizione specifica della foto (generata dall'AI Vision): e' ciò
            # che finisce nel prompt per lo slot che usa questa immagine. La
            # description dell'item resta la descrizione complessiva.
            saved_imgs.append({
                "filename": fname,
                "rel_path": rel_path,
                "description": str(img.get("description") or "").strip(),
            })

        if not saved_imgs:
            raise ValueError("Carica almeno un'immagine")

        p_idx = int(payload.get("primary_index") or 0)
        if p_idx < 0 or p_idx >= len(saved_imgs):
            p_idx = 0
        primary_rel = saved_imgs[p_idx]["rel_path"]

        saved_audio: Optional[Dict[str, Any]] = None
        aud = payload.get("audio")
        if aud:
            afname = str(aud.get("filename") or "audio.wav")
            adata = aud.get("data") or ""
            arel = aud.get("rel_path") or ""
            if adata.startswith("data:") and ";base64," in adata:
                raw_bytes, ext = _decode_data_url(adata)
                dest = f"audio_{uuid.uuid4().hex[:6]}{ext}"
                (adir / dest).write_bytes(raw_bytes)
                arel = f"assets/{dest}"
            if arel and (idir / arel).is_file():
                keep_files.add(Path(arel).name)
                saved_audio = {"filename": afname, "rel_path": arel}

        for old in adir.iterdir():
            if old.is_file() and old.name not in keep_files:
                old.unlink(missing_ok=True)

        doc = {
            "id": item_id,
            "category": c,
            "name": name,
            "description": str(payload.get("description") or "").strip(),
            "primary_image": primary_rel,
            "images": saved_imgs,
            "audio": saved_audio,
            "created_at": existing.get("created_at") or now,
            "updated_at": now,
        }
        mf.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
        return self.get_item(c, item_id)

    def delete_item(self, category: str, item_id: str) -> bool:
        idir = self._item_dir(category, item_id)
        if not idir.exists():
            return False
        shutil.rmtree(idir, ignore_errors=False)
        return True

    def resolve_asset(self, category: str, item_id: str, rel_path: str) -> Path:
        idir = self._item_dir(category, item_id)
        clean = (rel_path or "").replace("\\", "/").lstrip("/")
        if not clean.startswith("assets/") or ".." in clean.split("/"):
            raise ValueError("Percorso asset non consentito")
        target = (idir / clean).resolve()
        if target.parent != (idir / "assets").resolve() or not target.is_file():
            raise FileNotFoundError("Asset non trovato")
        return target
