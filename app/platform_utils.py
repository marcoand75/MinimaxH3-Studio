"""Funzioni dipendenti dal sistema operativo (Windows / Linux).

Tutto il codice specifico di piattaforma passa da qui, così il resto
dell'applicazione resta identico. Su Windows (``os.name == "nt"``) ogni
funzione restituisce esattamente i valori usati prima del supporto Linux:
``runtime\\venv\\Scripts\\python.exe``, ``CREATE_NO_WINDOW``, ``os.startfile``.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Union

IS_WINDOWS = os.name == "nt"
IS_LINUX = sys.platform.startswith("linux")

PathLike = Union[str, Path]


def venv_dir(install_dir: PathLike) -> Path:
    """Cartella del venv isolato dell'applicazione (``runtime/venv``)."""
    return Path(install_dir) / "runtime" / "venv"


def venv_python(install_dir: PathLike, windowed: bool = False) -> Path:
    """Interprete Python del venv dell'applicazione.

    Windows: ``Scripts\\python.exe`` (``pythonw.exe`` se ``windowed``).
    Linux/macOS: ``bin/python`` (nessuna variante senza console).
    """
    base = venv_dir(install_dir)
    if IS_WINDOWS:
        return base / "Scripts" / ("pythonw.exe" if windowed else "python.exe")
    return base / "bin" / "python"


def start_script_name() -> str:
    """Script di avvio da suggerire all'utente nei messaggi."""
    return "start.bat" if IS_WINDOWS else "start.sh"


def _set_parent_death_signal() -> None:  # pragma: no cover - eseguita nel figlio
    """Linux: il figlio riceve SIGTERM se il processo padre termina (anche per crash).

    Equivale al Job Object KILL_ON_JOB_CLOSE usato su Windows: niente motore
    orfano che tiene occupata la VRAM o la porta.
    """
    try:
        import ctypes

        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        PR_SET_PDEATHSIG = 1
        libc.prctl(PR_SET_PDEATHSIG, signal.SIGTERM)
    except Exception:
        pass


def background_popen_kwargs() -> Dict[str, Any]:
    """Argomenti per ``subprocess.Popen`` di un processo figlio in background.

    Windows: nessuna finestra console (``CREATE_NO_WINDOW``); la chiusura
    dell'albero resta affidata al Job Object del chiamante.
    Linux: nuovo gruppo di processi (per chiudere anche i nipoti) e segnale
    al figlio quando il padre muore.
    """
    if IS_WINDOWS:
        return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    kwargs: Dict[str, Any] = {"start_new_session": True}
    if IS_LINUX:
        kwargs["preexec_fn"] = _set_parent_death_signal
    return kwargs


def terminate_process_tree(proc: subprocess.Popen, force: bool = False) -> None:
    """Termina il processo figlio; su Linux/macOS anche tutto il suo gruppo.

    Windows: ``terminate()``/``kill()`` come prima (il Job Object chiude i figli).
    """
    if proc is None or proc.poll() is not None:
        return
    if IS_WINDOWS:
        if force:
            proc.kill()
        else:
            proc.terminate()
        return
    sig = signal.SIGKILL if force else signal.SIGTERM
    try:
        os.killpg(os.getpgid(proc.pid), sig)
    except (ProcessLookupError, PermissionError, OSError):
        if force:
            proc.kill()
        else:
            proc.terminate()


def open_in_file_manager(target: PathLike) -> bool:
    """Apre una cartella o un file con l'applicazione predefinita del sistema."""
    path = str(target)
    try:
        if IS_WINDOWS:
            os.startfile(path)  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:
        return False


def default_browse_root() -> str:
    """Cartella iniziale del selettore file del backend."""
    return "C:\\" if IS_WINDOWS else str(Path.home())


def split_path_parts(value: str) -> list:
    """Divide un percorso accettando sia ``\\`` sia ``/`` come separatori.

    Serve per i percorsi salvati in config.json da un'installazione Windows
    e riletti su Linux (e viceversa).
    """
    return [p for p in value.replace("\\", "/").split("/") if p]


def native_path(*parts: PathLike) -> Path:
    """``Path`` che su Linux/macOS accetta anche percorsi scritti con ``\\``.

    Un config.json creato su Windows (es. ``D:\\te\\model.gguf``) letto su
    Linux: ``Path(...).name`` restituirebbe l'intera stringa. Su Windows è
    identico a ``Path(*parts)``.
    """
    if IS_WINDOWS:
        return Path(*parts)
    return Path(*[str(p).replace("\\", "/") if isinstance(p, str) and "\\" in p else p for p in parts])
