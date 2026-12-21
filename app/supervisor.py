"""Supervisore del processo Mini-ComfyUI headless.

Il processo figlio è associato a un Windows Job Object con
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE: se l'orchestratore termina (anche per crash),
il kernel chiude l'intero albero dei processi e libera immediatamente la VRAM.
Su Linux lo stesso risultato si ottiene con un gruppo di processi dedicato e
PR_SET_PDEATHSIG (vedi app/platform_utils.py).
"""

import asyncio
import ctypes
from ctypes import wintypes
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, List, Optional

import httpx

from app.config import AppConfig
from app.gpu_backend import BACKEND_XPU, backend_of, installed_torch_build, xpu_engine_args
from app.platform_utils import (
    background_popen_kwargs,
    start_script_name,
    terminate_process_tree,
    venv_python,
)

# Costanti Win32 per Job Object (chiusura istantanea al termine del padre)
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JobObjectExtendedLimitInformation = 9


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
        ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.POINTER(wintypes.ULONG)),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class ComfyEngineSupervisor:
    """Avvia/ferma/riavvia il motore Mini-ComfyUI e ne monitora il ciclo di vita."""

    READINESS_TIMEOUT_SEC = 60.0

    def __init__(self, cfg: AppConfig, log_cb: Optional[Callable[[str], None]] = None):
        self.cfg = cfg
        self.log_cb = log_cb
        self.process: Optional[subprocess.Popen] = None
        self.status: str = "stopped"  # stopped | starting | ready | error
        self.started_at: Optional[float] = None
        self._job_handle = None
        self._log_task: Optional[asyncio.Task] = None
        self._lifecycle_lock = asyncio.Lock()
        if sys.platform == "win32":
            self._init_win32_job_object()

    def _init_win32_job_object(self):
        kernel32 = ctypes.windll.kernel32
        self._job_handle = kernel32.CreateJobObjectW(None, None)
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject(
            self._job_handle,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )

    def _log(self, message: str) -> None:
        if self.log_cb:
            self.log_cb(message)

    @staticmethod
    def _module_available(py_exe: Path, module: str) -> bool:
        """True se il modulo è importabile nel venv del motore."""
        try:
            r = subprocess.run(
                [str(py_exe), "-c", f"import {module}"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=30,
            )
            return r.returncode == 0
        except Exception:
            return False

    @property
    def base_url(self) -> str:
        return (
            f"http://{self.cfg.network.comfy_internal_host}"
            f":{self.cfg.network.comfy_internal_port}"
        )

    @property
    def uptime_sec(self) -> Optional[float]:
        return round(time.time() - self.started_at, 1) if self.started_at else None

    # ------------------------------------------------------------------ API

    def _build_command(self, py_exe: Path, main_py: Path) -> List[str]:
        """Riga di comando del motore (NVIDIA invariata; Intel in app/gpu_backend.py)."""
        cmd = [
            str(py_exe),
            "-s",
            str(main_py),
            "--listen",
            self.cfg.network.comfy_internal_host,
            "--port",
            str(self.cfg.network.comfy_internal_port),
            "--output-directory",
            self.cfg.paths.output_dir,
            "--input-directory",
            self.cfg.paths.input_staging_dir,
        ]
        if backend_of(self.cfg) == BACKEND_XPU:
            cmd += xpu_engine_args(self.cfg.engine, getattr(self.cfg, "rules", None))
            return self._with_preview(cmd)

        cmd += [
            "--cuda-device",
            str(self.cfg.engine.cuda_device_id),
            *self.cfg.engine.extra_cli_args,
        ]

        # Regole motore: reserve-vram e backend attention (docs/RULES.md)
        rules = getattr(self.cfg, "rules", None)
        if rules is not None:
            reserve = float(getattr(rules, "reserve_vram", 0.0) or 0.0)
            if reserve > 0:
                cmd += ["--reserve-vram", f"{reserve:.2f}"]
            backend = str(getattr(rules, "attention_backend", "default") or "default").lower()
            if backend == "sage":
                if self._module_available(py_exe, "sageattention"):
                    cmd += ["--use-sage-attention"]
                else:
                    self._log(
                        "[supervisor] SageAttention richiesto ma non installato: "
                        "il motore userà l'attention di default"
                    )
            elif backend == "comfykitchen":
                cmd += ["--use-ck-attention"]

        return self._with_preview(cmd)

    def _with_preview(self, cmd: List[str]) -> List[str]:
        preview = getattr(self.cfg, "preview", None)
        if preview is not None and getattr(preview, "enabled", False):
            cmd += ["--preview-method", "latent2rgb"]
        return cmd

    async def start(self) -> dict:
        from app.config import config_store

        async with self._lifecycle_lock:
            self.cfg = config_store.data
            if self.process and self.process.poll() is None and self.status == "ready":
                return {"status": "ready", "pid": self.process.pid}

            install_dir = Path(self.cfg.paths.install_dir)
            py_exe = venv_python(install_dir)
            main_py = install_dir / "engine" / "ComfyUI" / "main.py"

            if not py_exe.exists():
                self.status = "error"
                raise FileNotFoundError(
                    f"Runtime Python non trovato in {py_exe}. Eseguire {start_script_name()}."
                )
            if not main_py.exists():
                self.status = "error"
                raise FileNotFoundError(f"Motore Mini-ComfyUI non trovato in {main_py}")

            if backend_of(self.cfg) == BACKEND_XPU and installed_torch_build(install_dir) != "xpu":
                self.status = "error"
                raise RuntimeError(
                    "Backend Intel Arc selezionato ma componenti non installati: eseguire "
                    "'python -m app.bootstrap_engine --gpu xpu' con l'app chiusa."
                )

            cmd = self._build_command(py_exe, main_py)

            import os
            from app.bootstrap_engine import sync_bundled_custom_nodes

            sync_bundled_custom_nodes(main_py.parent, log=self._log)

            env = os.environ.copy()
            env.setdefault("TORCH_COMPILE_DISABLE", "1")
            env.setdefault("TORCHINDUCTOR_COMPILE_THREADS", "0")

            # Windows: CREATE_NO_WINDOW (+ Job Object sotto); Linux: gruppo di
            # processi dedicato e SIGTERM al motore se l'orchestratore muore.
            popen_kwargs = background_popen_kwargs()
            self.status = "starting"
            self.process = subprocess.Popen(
                cmd,
                cwd=str(main_py.parent),
                env=env,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                **popen_kwargs,
            )

            if sys.platform == "win32" and self._job_handle:
                ctypes.windll.kernel32.AssignProcessToJobObject(
                    self._job_handle, int(self.process._handle)
                )

            self.started_at = time.time()
            self._log_task = asyncio.create_task(self._stream_stdout())

            # Attesa readiness HTTP (fino a 60s)
            deadline = time.monotonic() + self.READINESS_TIMEOUT_SEC
            async with httpx.AsyncClient(timeout=2.0) as client:
                while time.monotonic() < deadline:
                    if self.process.poll() is not None:
                        self.status = "error"
                        raise RuntimeError(
                            f"Motore terminato prematuramente (exit={self.process.returncode})"
                        )
                    try:
                        r = await client.get(f"{self.base_url}/system_stats")
                        if r.status_code == 200:
                            self.status = "ready"
                            return {"status": "ready", "pid": self.process.pid}
                    except Exception:
                        await asyncio.sleep(0.5)

            self.status = "error"
            if self.process is not None:
                try:
                    terminate_process_tree(self.process)
                    await asyncio.to_thread(self.process.wait, 5)
                except Exception:
                    try:
                        terminate_process_tree(self.process, force=True)
                        await asyncio.to_thread(self.process.wait, 3)
                    except Exception:
                        pass
                self.process = None
                self.started_at = None
            raise TimeoutError("Timeout avvio motore Mini-ComfyUI")

    async def stop(self, force: bool = False) -> dict:
        async with self._lifecycle_lock:
            proc = self.process
            if not proc or proc.poll() is not None:
                self.status = "stopped"
                self.process = None
                self.started_at = None
                return {"status": "stopped"}

            self.status = "stopped"
            terminate_process_tree(proc)
            try:
                await asyncio.to_thread(proc.wait, 10)
            except subprocess.TimeoutExpired:
                terminate_process_tree(proc, force=True)
                await asyncio.to_thread(proc.wait, 5)

            self.process = None
            self.started_at = None
            return {"status": "stopped"}

    async def restart(self) -> dict:
        await self.stop()
        await asyncio.sleep(1.0)
        return await self.start()

    async def stop_async_safe(self) -> dict:
        """Stop idempotente, sicuro da chiamare nel lifespan shutdown."""
        try:
            return await self.stop()
        except Exception:
            self.status = "stopped"
            return {"status": "stopped"}

    # ------------------------------------------------------------- internals

    async def _stream_stdout(self):
        if not self.process or not self.process.stdout:
            return
        while True:
            try:
                line = await asyncio.to_thread(self.process.stdout.readline)
            except Exception:
                break
            if not line:
                break
            if self.log_cb:
                self.log_cb(line.rstrip())
                low = line.lower()
                if "already in use" in low or "10048" in low:
                    port = self.cfg.network.comfy_internal_port
                    self.log_cb(
                        f"[supervisor] porta {port} occupata: chiudere l'altra istanza "
                        "del motore prima di riavviare"
                    )
        if self.status in ("ready", "starting"):
            self.status = "error"
            rc = None
            try:
                rc = await asyncio.to_thread(self.process.wait, 10)
            except Exception:
                pass
            if self.log_cb:
                self.log_cb(
                    f"[supervisor] processo motore terminato inaspettatamente "
                    f"(exit={rc if rc is not None else 'n/a'})"
                )