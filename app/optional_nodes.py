"""Componenti facoltativi: custom node scaricati solo su richiesta, a un commit fisso.

Le voci stanno in ``optional_addons`` di ``models_catalog.json``. Il nodo arriva da GitHub come archivio del commit
indicato (niente git) e viene spostato in ``custom_nodes`` solo quando e' completo.
"""

from __future__ import annotations

import io
import re
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Optional, Tuple

_MARKER = ".studio_commit"


def comfy_version(comfy_dir: Path) -> Optional[Tuple[int, ...]]:
    """Versione del ComfyUI installato, ``None`` se non leggibile."""
    try:
        text = (Path(comfy_dir) / "comfyui_version.py").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"__version__\s*=\s*[\"'](\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(x) for x in m.groups()) if m else None


def comfy_at_least(comfy_dir: Path, minimum: str) -> bool:
    """Vero anche se la versione non e' leggibile: in quel caso decide il motore."""
    have = comfy_version(comfy_dir)
    return have is None or not minimum or have >= tuple(int(x) for x in minimum.split("."))


def node_installed(custom_nodes: Path, node: Dict[str, Any]) -> bool:
    return (Path(custom_nodes) / node["dir"] / "__init__.py").is_file()


def install_node(custom_nodes: Path, node: Dict[str, Any]) -> bool:
    """Installa il nodo se manca. ``True`` se e' stato aggiunto ora (serve riavviare il motore)."""
    if node_installed(custom_nodes, node):
        return False
    url = f"https://codeload.github.com/{node['repo']}/zip/{node['commit']}"
    with urllib.request.urlopen(url, timeout=60) as resp:
        data = resp.read()
    custom_nodes = Path(custom_nodes)
    custom_nodes.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".addon_", dir=custom_nodes) as tmp:
        staged = Path(tmp) / "node"
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            for info in zf.infolist():
                parts = PurePosixPath(info.filename.replace("\\", "/")).parts[1:]  # via la cartella repo-commit/
                if info.is_dir() or not parts:
                    continue
                if ".." in parts or any(":" in p for p in parts):
                    raise ValueError(f"Percorso non valido nell'archivio: {info.filename}")
                dst = staged.joinpath(*parts)
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(zf.read(info))
        if not (staged / "__init__.py").is_file():
            raise ValueError(f"Archivio di {node['repo']} senza __init__.py")
        (staged / _MARKER).write_text(node["commit"] + "\n", encoding="utf-8")
        dst = custom_nodes / node["dir"]
        if dst.exists():  # cartella incompleta di un tentativo precedente
            shutil.rmtree(dst)
        shutil.move(str(staged), str(dst))
    return True
