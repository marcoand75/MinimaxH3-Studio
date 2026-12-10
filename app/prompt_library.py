"""Libreria parametrica dei prompt MiniMax H3 (Ref2VA).

Carica e valida `app/data/prompt_library.json`: testi, sezioni, ruoli, camere,
illuminazioni, musiche, template e preset. Modificando il JSON si personalizza
la UI e la composizione dei prompt senza toccare il codice.

Uso:
    from app.prompt_library import prompt_library
    lib = prompt_library()
    lib.templates  -> lista template
"""

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

LIBRARY_PATH = Path(__file__).parent / "data" / "prompt_library.json"

REQUIRED_SECTIONS = [
    "subject_definitions",
    "summary",
    "retention_analysis",
    "detailed_description",
    "overall_soundscape",
    "non_diegetic_music",
]

# Placeholder risolvibili da buildComposedPrompt(): i ruoli sono risolti
# dinamicamente (role_to_pictures), questi quattro hanno default fissi.
KNOWN_PLACEHOLDERS = {
    "character", "character2", "scene", "outfit", "prop",
    "style", "shot", "movement", "action",
}

_cache: Optional[Dict[str, Any]] = None
_cache_mtime: Optional[int] = None


class PromptLibraryError(RuntimeError):
    pass


def _validate(data: Dict[str, Any]) -> None:
    """Controlli strutturali minimi: sezioni, ruoli, template, preset."""
    if not isinstance(data, dict):
        raise PromptLibraryError("la libreria deve essere un oggetto JSON")
    sections = {s.get("id") for s in data.get("sections", [])}
    missing = [s for s in REQUIRED_SECTIONS if s not in sections]
    if missing:
        raise PromptLibraryError(f"sezioni mancanti: {missing}")
    for key in ("roles", "cameras", "lightings", "musics", "templates", "presets"):
        if not data.get(key):
            raise PromptLibraryError(f"sezione '{key}' assente o vuota")
    for tpl in data["templates"]:
        for field in ("id", "name", "desc", "roles", "summary", "retention", "shots"):
            if field not in tpl:
                raise PromptLibraryError(f"template {tpl.get('id')} privo di '{field}'")
        for role in tpl["roles"]:
            if role not in data["roles"]:
                raise PromptLibraryError(f"template {tpl['id']} usa ruolo sconosciuto '{role}'")
        for field in ("summary", "retention", "shots"):
            for key in re.findall(r"\{(\w+)\}", tpl.get(field) or ""):
                if key not in KNOWN_PLACEHOLDERS:
                    raise PromptLibraryError(
                        f"template {tpl['id']}: placeholder sconosciuto '{{{key}}}' in '{field}'"
                    )


def load_library(path: Path = LIBRARY_PATH, force: bool = False) -> Dict[str, Any]:
    """Carica (con cache mtime) e valida la libreria."""
    global _cache, _cache_mtime
    if not path.exists():
        raise PromptLibraryError(f"libreria non trovata: {path}")
    mtime = path.stat().st_mtime_ns
    if _cache is not None and not force and _cache_mtime == mtime:
        return _cache
    data = json.loads(path.read_text(encoding="utf-8"))
    _validate(data)
    _cache = data
    _cache_mtime = mtime
    return data


def get_library() -> Dict[str, Any]:
    return load_library()


def list_templates() -> List[Dict[str, Any]]:
    return get_library()["templates"]


def list_presets() -> List[Dict[str, Any]]:
    return get_library()["presets"]


def options(kind: str) -> Dict[str, Any]:
    """Opzioni per 'cameras' | 'lightings' | 'musics' | 'roles'."""
    lib = get_library()
    if kind not in ("cameras", "lightings", "musics", "roles"):
        raise PromptLibraryError(f"categoria non valida: {kind}")
    return lib[kind]


def check() -> Dict[str, Any]:
    """Verifica sintetica per CLI/tests."""
    lib = load_library(force=True)
    return {
        "version": lib.get("version"),
        "sections": [s["id"] for s in lib["sections"]],
        "roles": list(lib["roles"]),
        "templates": [t["id"] for t in lib["templates"]],
        "presets": len(lib["presets"]),
        "cameras": list(lib["cameras"]),
        "lightings": list(lib["lightings"]),
        "musics": list(lib["musics"]),
    }


if __name__ == "__main__":
    print(json.dumps(check(), indent=2, ensure_ascii=False))