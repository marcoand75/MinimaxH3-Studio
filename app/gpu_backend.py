"""Backend GPU del motore: ``cuda`` (predefinito, NVIDIA) e ``xpu`` (Intel Arc).

Il supporto Intel Arc è **sperimentale e solo su richiesta esplicita**: finché
``engine.gpu_backend`` vale ``cuda`` (valore predefinito, anche per i
config.json precedenti che non hanno il campo) nessuna funzione di questo
modulo cambia l'installazione, gli argomenti del motore o il grafo.

Per Intel le versioni sono bloccate, perché i componenti di terze parti
(DynamicVRAM e kernel XPU) sono compilati per una combinazione precisa.
"""

from __future__ import annotations

import hashlib
import re
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.platform_utils import IS_WINDOWS, venv_dir

BACKEND_CUDA = "cuda"
BACKEND_XPU = "xpu"

# --- versioni bloccate per Intel Arc (aggiornarle sempre tutte insieme) ---
# comfy-kitchen 0.2.41 e comfy-aimdo 0.6.0 sono quelle richieste da questo
# ComfyUI e le uniche accettate dai provider XPU indicati sotto.
XPU_PYTHON = (3, 13)
XPU_COMFYUI_TAG = "v0.46.4"
XPU_COMFYUI_COMMIT = "4fcb66254e833ef1f22a81f8bcdd033b57579618"
XPU_TORCH_INDEX = "https://download.pytorch.org/whl/xpu"
XPU_TORCH_PACKAGES = ("torch==2.13.0+xpu", "torchvision==0.28.0+xpu", "torchaudio==2.11.0+xpu")
XPU_EXTENSION_REPO = "https://github.com/wildersa/ComfyUI-Intel-Arc-XPU.git"
XPU_EXTENSION_TAG = "v0.2.11"
XPU_EXTENSION_COMMIT = "a5c0ed376cc55d7b9a678b9224f526d54c359d0d"
XPU_EXTENSION_DIR = "ComfyUI-Intel-Arc-XPU"
XPU_WHEELS = {
    "omni_xpu_kernel-0.2.0b4+torch213.bmg-cp313-cp313-win_amd64.whl":
        "bb2c36574d9a807dcca4ecf24d270bc90546e0f510e91212c0ced99caf679f19",
    "comfy_kitchen_xpu_runtime-0.2.41-py3-none-any.whl":
        "311aa5d248c02cf1c6763e7eb867a09751c8966ee184553bbfc47a0a3b184a54",
    "comfy_aimdo_xpu_runtime-0.6.0-cp39-abi3-win_amd64.whl":
        "1a6b55ee314cf71e6fe2260471068d364ba6073cc369a5dc42b9cd606fbc7cc9",
}
XPU_PIP_NAMES = ("omni-xpu-kernel", "comfy-kitchen-xpu-runtime", "comfy-aimdo-xpu-runtime")

# VRAM minima (GB) riservata a Windows: su Arc lo sforamento non viene gestito
# dal driver come su NVIDIA (valore consigliato con monitor collegato).
XPU_MIN_RESERVE_VRAM = 2.0
# Sotto questa VRAM reale una Arc usa i limiti della fascia "8 GB".
XPU_FULL_TIER_MIN_VRAM = 20.0
XPU_CONSERVATIVE_VRAM = 11.0

# Argomenti che su Intel disattiverebbero la gestione della memoria necessaria.
_XPU_DROPPED_ARGS = {
    "--disable-dynamic-vram", "--disable-async-offload", "--disable-pinned-memory", "--lowvram",
}

# Nodi H3-Optimizations: kernel CUDA/ROCm, mai provati su Intel.
_H3_OPT_CLASSES = {"H3MemoryOptimization", "H3AIMDOResidencyLimiter", "H3SparseAttention"}

# Arc serie B desktop/workstation (Battlemage): PCI 8086:E2xx. Le GPU integrate
# "Arc B3xx" non sono Battlemage e restano escluse.
_BMG_PCI_RE = re.compile(r"ven_8086&dev_e2[0-9a-f]{2}", re.IGNORECASE)
_BMG_NAME_RE = re.compile(r"\bArc\b.*\bB(?:570|580|50|60|65|70)\b", re.IGNORECASE)

_XPU_ERROR_MARKERS = ("ur_result_error_device_lost", "ur_result_error_out_of_resources", "device_lost")


class XpuRequirementError(RuntimeError):
    """Il PC non soddisfa i requisiti del supporto Intel Arc."""


def backend_of(cfg: Any) -> str:
    """Backend configurato; ``cuda`` se il campo manca."""
    value = getattr(getattr(cfg, "engine", None), "gpu_backend", BACKEND_CUDA)
    return BACKEND_XPU if value == BACKEND_XPU else BACKEND_CUDA


def is_battlemage(name: str, pci_id: str = "") -> bool:
    """True per le schede Arc serie B supportate."""
    clean = re.sub(r"\((?:R|TM)\)", " ", name or "", flags=re.IGNORECASE)
    return bool(_BMG_PCI_RE.search(pci_id or "") or _BMG_NAME_RE.search(clean))


def _read_windows_adapters() -> List[Dict[str, Any]]:
    """Schede video dal registro di Windows (nome, id PCI, VRAM in byte)."""
    if not IS_WINDOWS:
        return []
    import winreg

    base = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    adapters: List[Dict[str, Any]] = []
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
        for idx in range(winreg.QueryInfoKey(root)[0]):
            sub = winreg.EnumKey(root, idx)
            if not sub.isdigit():
                continue

            def value(key: Any, name: str) -> Any:
                try:
                    return winreg.QueryValueEx(key, name)[0]
                except OSError:
                    return None

            try:
                with winreg.OpenKey(root, sub) as key:
                    mem = value(key, "HardwareInformation.qwMemorySize")
                    if isinstance(mem, bytes):
                        mem = int.from_bytes(mem, "little")
                    adapters.append({
                        "name": str(value(key, "DriverDesc") or ""),
                        "pci_id": str(value(key, "MatchingDeviceId") or ""),
                        "vram_bytes": int(mem or 0),
                    })
            except OSError:
                continue
    return adapters


def detect_intel_arc() -> Optional[Dict[str, Any]]:
    """Prima Arc serie B del PC (quella con più VRAM), oppure None."""
    try:
        cards = [a for a in _read_windows_adapters() if is_battlemage(a["name"], a["pci_id"])]
    except Exception:
        return None
    if not cards:
        return None
    best = max(cards, key=lambda a: a["vram_bytes"])
    return {
        "gpu_name": best["name"] or "Intel Arc",
        "vram_gb": round(best["vram_bytes"] / (1024**3), 2),
        "cuda_available": False,
        "gpu_backend": BACKEND_XPU,
    }


def conservative_vram_gb(vram_gb: float) -> float:
    """VRAM usata per scegliere la fascia su Arc (prudente sotto i 20 GB)."""
    if vram_gb <= 0:
        return 8.0
    return vram_gb if vram_gb >= XPU_FULL_TIER_MIN_VRAM else min(vram_gb, XPU_CONSERVATIVE_VRAM)


# ------------------------------------------------------------ avvio motore

def xpu_engine_args(engine_cfg: Any, rules: Any = None) -> List[str]:
    """Argomenti ComfyUI per Intel, al posto di ``--cuda-device`` e delle regole CUDA."""
    args: List[str] = []
    # Con un solo dispositivo PyTorch sceglie da sé la scheda dedicata; il
    # selettore serve solo per indicarne un'altra (l'indice 0 di Level Zero
    # potrebbe essere la GPU integrata).
    if int(engine_cfg.cuda_device_id) > 0:
        args += ["--oneapi-device-selector", f"level_zero:{int(engine_cfg.cuda_device_id)}"]
    args += [a for a in engine_cfg.extra_cli_args if a not in _XPU_DROPPED_ARGS]
    if "--enable-dynamic-vram" not in args:
        args.append("--enable-dynamic-vram")
    if "--reserve-vram" not in args:
        reserve = max(float(getattr(rules, "reserve_vram", 0.0) or 0.0), XPU_MIN_RESERVE_VRAM)
        args += ["--reserve-vram", f"{reserve:.2f}"]
    return args


def is_xpu_fatal_error(message: str) -> bool:
    """Errori dopo i quali il contesto Intel va ricreato riavviando il motore."""
    low = message.lower()
    return any(marker in low for marker in _XPU_ERROR_MARKERS)


# ------------------------------------------------------------------- grafo

def strip_h3_optimizations(graph: Dict[str, Any]) -> bool:
    """Toglie i nodi H3-Optimizations ricollegando il modello a monte."""
    removed = False
    for node_id in [k for k, n in graph.items() if isinstance(n, dict) and n.get("class_type") in _H3_OPT_CLASSES]:
        upstream = graph[node_id]["inputs"]["model"]
        del graph[node_id]
        for node in graph.values():
            if not isinstance(node, dict):
                continue
            for key, link in (node.get("inputs") or {}).items():
                if isinstance(link, list) and len(link) == 2 and str(link[0]) == node_id:
                    node["inputs"][key] = list(upstream)
        removed = True
    return removed


# ----------------------------------------------------------- installazione

def installed_torch_build(install_dir: Any) -> str:
    """Variante di PyTorch nel venv (``xpu``, ``cu130``, ...), vuota se assente."""
    base = venv_dir(install_dir)
    for site in [base / "Lib" / "site-packages", *base.glob("lib/python*/site-packages")]:
        for info in site.glob("torch-*.dist-info"):
            return info.name[: -len(".dist-info")].partition("+")[2]
    return ""


def xpu_runtime_ready(install_dir: Any, comfy_dir: Path) -> bool:
    """PyTorch XPU, provider ed estensione presenti."""
    site = venv_dir(install_dir) / "Lib" / "site-packages"
    return (
        installed_torch_build(install_dir) == BACKEND_XPU
        and all(any(site.glob(f"{n.replace('-', '_')}-*.dist-info")) for n in XPU_PIP_NAMES)
        and (comfy_dir / "custom_nodes" / XPU_EXTENSION_DIR / "__init__.py").exists()
    )


def check_xpu_requirements(py_exe: Any) -> None:
    """Verifica sistema, Python e scheda PRIMA di toccare l'installazione."""
    if not IS_WINDOWS:
        raise XpuRequirementError("Il supporto Intel Arc sperimentale è disponibile solo su Windows 11 x64.")
    try:
        out = subprocess.check_output(
            [str(py_exe), "-c", "import sys; print('%d.%d' % sys.version_info[:2])"], text=True, timeout=30
        ).strip()
    except Exception as exc:
        raise XpuRequirementError(f"Interprete del venv non utilizzabile ({py_exe}): {exc}") from exc
    wanted = "%d.%d" % XPU_PYTHON
    if out != wanted:
        raise XpuRequirementError(
            f"Intel Arc richiede Python {wanted}, ma l'ambiente dell'app usa Python {out}. "
            f"Installare Python {wanted} e rifare il setup in una cartella nuova con -Gpu intel."
        )
    if detect_intel_arc() is None:
        raise XpuRequirementError(
            "Nessuna Intel Arc serie B (B570, B580, Pro B50/B60/B70) rilevata: installazione non modificata."
        )


def verified_xpu_wheels(extension_dir: Path) -> List[Path]:
    """Wheel dell'estensione, solo se l'impronta SHA-256 è quella attesa."""
    wheels: List[Path] = []
    for name, expected in XPU_WHEELS.items():
        path = extension_dir / "wheels" / name
        if not path.is_file():
            raise RuntimeError(f"Componente Intel mancante: {path}")
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise RuntimeError(f"Impronta SHA-256 non valida per {name}: installazione interrotta.")
        wheels.append(path)
    return wheels
