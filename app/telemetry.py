"""Telemetria hardware: GPU/VRAM (pynvml) e RAM (psutil).

`HardwareTelemetry` espone uno snapshot sincrono e un campionatore asincrono
che trasmette lo snapshot ogni `interval` secondi via callback (WebSocket hub).
Degrada graceful senza GPU NVIDIA o senza pynvml installato.
"""

import asyncio
import time
from typing import Callable, Dict, Optional

try:
    import pynvml

    pynvml.nvmlInit()
    HAS_NVML = True
except Exception:
    pynvml = None  # type: ignore
    HAS_NVML = False

import psutil


class HardwareTelemetry:
    def __init__(self, cuda_device_id: int = 0):
        self.cuda_device_id = cuda_device_id
        self._task: Optional[asyncio.Task] = None

    # ------------------------------------------------------------------ API

    def snapshot(self) -> dict:
        """Snapshot immediato dello stato hardware."""
        vm = psutil.virtual_memory()
        gpu_info: Dict = {"available": False}
        if HAS_NVML:
            try:
                handle = pynvml.nvmlDeviceGetHandleByIndex(self.cuda_device_id)
                mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
                util = pynvml.nvmlDeviceGetUtilizationRates(handle)
                name = pynvml.nvmlDeviceGetName(handle)
                temp = None
                try:
                    temp = pynvml.nvmlDeviceGetTemperature(
                        handle, pynvml.NVML_TEMPERATURE_GPU
                    )
                except Exception:
                    pass
                gpu_info = {
                    "available": True,
                    "name": name.decode() if isinstance(name, bytes) else str(name),
                    "vram_total_mb": round(mem.total / (1024**2)),
                    "vram_used_mb": round(mem.used / (1024**2)),
                    "vram_free_mb": round(mem.free / (1024**2)),
                    "gpu_util_pct": util.gpu,
                    "gpu_temp_c": temp,
                }
            except Exception:
                pass
        cpu_pct = round(psutil.cpu_percent(interval=None), 1)
        disk_mbps = 0.0
        try:
            io = psutil.disk_io_counters()
            now = time.time()
            if io is not None:
                prev = getattr(self, "_prev_disk", None)
                cur_bytes = io.read_bytes + io.write_bytes
                if prev is not None and now > prev[0]:
                    disk_mbps = round(max(0.0, (cur_bytes - prev[1]) / (now - prev[0]) / (1024**2)), 1)
                self._prev_disk = (now, cur_bytes)
        except Exception:
            pass
        return {
            "cpu_pct": cpu_pct,
            "disk_mbps": disk_mbps,
            "ram_total_gb": round(vm.total / (1024**3), 1),
            "ram_used_gb": round(vm.used / (1024**3), 1),
            "ram_pct": vm.percent,
            "gpu": gpu_info,
        }

    async def sample_loop(self, broadcast_cb: Callable[[dict], None], interval: float = 1.0):
        """Loop di campionamento: emette `telemetry` ogni `interval` secondi."""
        while True:
            broadcast_cb({"type": "telemetry", "data": self.snapshot()})
            await asyncio.sleep(interval)

    def start(self, broadcast_cb: Callable[[dict], None], interval: float = 1.0):
        if self._task and not self._task.done():
            return self._task
        self._task = asyncio.create_task(self.sample_loop(broadcast_cb, interval))
        return self._task

    def stop(self):
        if self._task:
            self._task.cancel()
            self._task = None