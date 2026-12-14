import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import httpx
import psutil
import websockets

ROOT = Path(r"E:\PWA\MinimaxH3-Studio")
RUN_DIR = Path(__file__).resolve().parent
INPUTS_DIR = RUN_DIR / "inputs"
LOGS_DIR = RUN_DIR / "logs"
FRAMES_DIR = RUN_DIR / "frames"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
FRAMES_DIR.mkdir(parents=True, exist_ok=True)

BASE_URL = "http://127.0.0.1:8000"
WS_URL = "ws://127.0.0.1:8000/ws/events"
PYTHON_EXE = str(ROOT / "runtime" / "venv" / "Scripts" / "python.exe")
CONFIG_PATH = ROOT / "config.json"
BACKUP_PATH = RUN_DIR / "config.backup.json"


def nvidia_query():
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "name": parts[0],
            "driver": parts[1],
            "vram_total_mb": int(parts[2]),
            "vram_used_mb": int(parts[3]),
            "vram_free_mb": int(parts[4]),
            "gpu_util_pct": int(parts[5]),
            "temp_c": int(parts[6]),
        }
    except Exception as e:
        return {"error": str(e)}


def nvidia_compute_apps():
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-compute-apps=pid,process_name,used_memory",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        apps = []
        for line in out.splitlines():
            if line.strip():
                p = [x.strip() for x in line.split(",")]
                apps.append({"pid": p[0], "name": p[1], "used_mb": p[2]})
        return apps
    except Exception:
        return []


def img_b64(path: Path) -> str:
    return base64.b64encode(path.read_bytes()).decode("ascii")


def resolve_output_file(job: dict, output_dir: Path) -> Path | None:
    rel = job.get("output_path") or job.get("output_file") or ""
    if rel:
        p = Path(rel)
        if p.exists():
            return p
        p2 = ROOT / rel
        if p2.exists():
            return p2
        p3 = output_dir / p.name
        if p3.exists():
            return p3
    job_id = job.get("id", "")
    for sub in [output_dir, output_dir / "minimax_h3"]:
        if sub.exists():
            for f in sorted(sub.glob(f"*{job_id}*.mp4"), key=lambda x: x.stat().st_mtime, reverse=True):
                return f
    return None


def analyze_media(mp4_path: Path, frame_out: Path) -> dict:
    res = {"exists": mp4_path.exists(), "size_bytes": mp4_path.stat().st_size if mp4_path.exists() else 0}
    if not mp4_path.exists():
        return res
    try:
        probe = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "quiet",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(mp4_path),
            ],
            text=True,
            timeout=30,
        )
        pdata = json.loads(probe)
        streams = pdata.get("streams", [])
        v_streams = [s for s in streams if s.get("codec_type") == "video"]
        a_streams = [s for s in streams if s.get("codec_type") == "audio"]
        dur = float(pdata.get("format", {}).get("duration", 0) or 0)
        res["duration_sec"] = dur
        res["video_streams"] = len(v_streams)
        res["audio_streams"] = len(a_streams)
        if v_streams:
            res["width"] = v_streams[0].get("width")
            res["height"] = v_streams[0].get("height")
            res["codec_video"] = v_streams[0].get("codec_name")
        if a_streams:
            res["codec_audio"] = a_streams[0].get("codec_name")
        mid = max(0.1, dur / 2.0)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-ss",
                f"{mid:.2f}",
                "-i",
                str(mp4_path),
                "-frames:v",
                "1",
                str(frame_out),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=30,
            check=True,
        )
        if frame_out.exists():
            from PIL import Image
            import numpy as np

            arr = np.asarray(Image.open(frame_out).convert("L"), dtype=np.float32)
            res["mean_luma"] = round(float(arr.mean()), 2)
            res["std_luma"] = round(float(arr.std()), 2)
            res["frame_ok"] = bool(res["mean_luma"] > 5.0 and res["std_luma"] > 3.0)
        else:
            res["frame_ok"] = False
    except Exception as e:
        res["probe_error"] = str(e)
        res["frame_ok"] = False
    return res


def get_headers(api_key: str | None) -> dict:
    h = {}
    if api_key:
        h["X-API-Key"] = api_key
    return h


async def wait_engine_ready(client: httpx.AsyncClient, headers: dict, timeout_s: int = 180) -> dict:
    t0 = time.time()
    last = {}
    while time.time() - t0 < timeout_s:
        try:
            r = await client.get(f"{BASE_URL}/api/v1/engine/status", headers=headers, timeout=10)
            if r.status_code == 200:
                last = r.json()
                if last.get("status") == "ready":
                    return last
        except Exception:
            pass
        await asyncio.sleep(2)
    return last


async def switch_engine_config(
    client: httpx.AsyncClient,
    headers: dict,
    patch_payload: dict,
    boot_log_path: Path,
) -> dict:
    boot_lines = []
    stop_ws = asyncio.Event()

    async def ws_reader():
        try:
            async with websockets.connect(WS_URL, open_timeout=10) as ws:
                while not stop_ws.is_set():
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        data = json.loads(msg)
                        if data.get("type") == "engine_log":
                            line = data.get("line", "")
                            boot_lines.append(line)
                    except asyncio.TimeoutError:
                        continue
        except Exception:
            pass

    ws_task = asyncio.create_task(ws_reader())
    try:
        r = await client.patch(f"{BASE_URL}/api/v1/config", json=patch_payload, headers=headers, timeout=30)
        r.raise_for_status()
        r2 = await client.post(f"{BASE_URL}/api/v1/engine/restart", headers=headers, timeout=180)
        r2.raise_for_status()
        status = await wait_engine_ready(client, headers, timeout_s=180)
        await asyncio.sleep(2)
    finally:
        stop_ws.set()
        await asyncio.gather(ws_task, return_exceptions=True)

    boot_log_path.write_text("\n".join(boot_lines), encoding="utf-8", errors="replace")
    interesting = [
        ln
        for ln in boot_lines
        if any(
            k in ln
            for k in (
                "Set vram state to:",
                "DynamicVRAM",
                "async weight offloading",
                "pinned memory",
                "attention",
                "Using ",
                "sageattention",
            )
        )
    ]
    return {"engine_status": status.get("status"), "boot_highlights": interesting[-15:]}


async def run_generation_job(
    client: httpx.AsyncClient,
    headers: dict,
    test_id: str,
    payload: dict,
    timeout_s: int,
    output_dir: Path,
) -> dict:
    log_path = LOGS_DIR / f"{test_id}.log"
    frame_path = FRAMES_DIR / f"{test_id}.png"
    log_lines = []
    preview_count = 0
    ws_events = []
    stop_evt = asyncio.Event()
    vram_peaks = []
    ram_peaks = []

    async def ws_listener():
        nonlocal preview_count
        try:
            async with websockets.connect(WS_URL, open_timeout=10) as ws:
                while not stop_evt.is_set():
                    try:
                        msg = await asyncio.wait_for(ws.recv(), timeout=1.0)
                        data = json.loads(msg)
                        t = data.get("type")
                        if t == "engine_log":
                            log_lines.append(data.get("line", ""))
                        elif t == "preview":
                            preview_count += 1
                        elif t in ("job_started", "job_completed", "job_failed", "job_progress"):
                            ws_events.append(data)
                    except asyncio.TimeoutError:
                        continue
        except Exception:
            pass

    async def telemetry_sampler():
        while not stop_evt.is_set():
            nq = nvidia_query()
            if "vram_used_mb" in nq:
                vram_peaks.append(nq["vram_used_mb"])
            ram_peaks.append(round(psutil.virtual_memory().used / (1024**3), 2))
            await asyncio.sleep(2)

    ws_task = asyncio.create_task(ws_listener())
    tel_task = asyncio.create_task(telemetry_sampler())
    t0 = time.time()
    job_id = None
    job_data = {}
    error_msg = None

    try:
        r = await client.post(f"{BASE_URL}/api/v1/generate", json=payload, headers=headers, timeout=60)
        if r.status_code >= 400:
            error_msg = f"HTTP {r.status_code}: {r.text}"
        else:
            resp = r.json()
            job_id = resp.get("job_id") or resp.get("id")
            while time.time() - t0 < timeout_s:
                jr = await client.get(f"{BASE_URL}/api/v1/jobs/{job_id}", headers=headers, timeout=15)
                if jr.status_code == 200:
                    job_data = jr.json()
                    st = job_data.get("status")
                    if st in ("completed", "failed", "cancelled"):
                        break
                await asyncio.sleep(3)
            else:
                error_msg = f"Timeout after {timeout_s}s"
    except Exception as e:
        error_msg = str(e)
    finally:
        stop_evt.set()
        await asyncio.gather(ws_task, tel_task, return_exceptions=True)

    elapsed = round(time.time() - t0, 2)
    log_path.write_text("\n".join(log_lines), encoding="utf-8", errors="replace")

    status = job_data.get("status") or ("error" if error_msg else "unknown")
    if not error_msg and status == "failed":
        error_msg = job_data.get("error") or job_data.get("error_message") or "Job failed"

    media = {}
    passed = False
    if status == "completed":
        mp4 = resolve_output_file(job_data, output_dir)
        if mp4:
            media = analyze_media(mp4, frame_path)
            passed = bool(
                media.get("exists")
                and media.get("video_streams", 0) >= 1
                and media.get("audio_streams", 0) >= 1
                and (media.get("duration_sec") or 0) > 0
                and media.get("frame_ok")
            )
        else:
            error_msg = "Completed but MP4 not found on disk"

    # Check engine health & recover if needed
    try:
        eng = await client.get(f"{BASE_URL}/api/v1/engine/status", headers=headers, timeout=15)
        eng_status = eng.json().get("status") if eng.status_code == 200 else "unknown"
        if eng_status != "ready":
            await client.post(f"{BASE_URL}/api/v1/engine/restart", headers=headers, timeout=180)
            await wait_engine_ready(client, headers, timeout_s=180)
    except Exception:
        await wait_engine_ready(client, headers, timeout_s=180)

    resolved = (job_data.get("overrides") or {}).get("_resolved") or {}
    return {
        "test_id": test_id,
        "job_id": job_id,
        "status": status,
        "passed": passed,
        "elapsed_s": elapsed,
        "vram_peak_mb": max(vram_peaks) if vram_peaks else None,
        "ram_peak_gb": max(ram_peaks) if ram_peaks else None,
        "preview_frames_ws": preview_count,
        "error": error_msg,
        "media": media,
        "resolved": resolved,
        "log_file": str(log_path.relative_to(RUN_DIR)),
    }


async def main():
    if not BACKUP_PATH.exists():
        shutil.copy2(CONFIG_PATH, BACKUP_PATH)
    orig_cfg = json.loads(BACKUP_PATH.read_text(encoding="utf-8"))
    api_key = (orig_cfg.get("network") or {}).get("api_key") or None
    headers = get_headers(api_key)
    output_dir = Path((orig_cfg.get("paths") or {}).get("output_dir") or (ROOT / "outputs"))

    # Start uvicorn if not running
    server_proc = None
    already_up = False
    try:
        r = httpx.get(f"{BASE_URL}/health", timeout=3)
        if r.status_code == 200:
            already_up = True
    except Exception:
        pass

    if not already_up:
        server_proc = subprocess.Popen(
            [PYTHON_EXE, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--log-level", "warning"],
            cwd=str(ROOT),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    results_phase1 = []
    results_phase2 = []
    preflight = {}

    try:
        async with httpx.AsyncClient() as client:
            # Wait for /health
            for _ in range(45):
                try:
                    hr = await client.get(f"{BASE_URL}/health", timeout=3)
                    if hr.status_code == 200:
                        break
                except Exception:
                    pass
                await asyncio.sleep(2)

            eng_ready = await wait_engine_ready(client, headers, timeout_s=180)
            hw = (await client.get(f"{BASE_URL}/api/v1/system/hardware", headers=headers, timeout=15)).json()
            cat = (await client.get(f"{BASE_URL}/api/v1/catalog", headers=headers, timeout=15)).json()

            # Check sageattention in venv
            sage_check = subprocess.run(
                [PYTHON_EXE, "-c", "import sageattention; print(getattr(sageattention, '__version__', 'installed'))"],
                capture_output=True,
                text=True,
            )
            preflight = {
                "timestamp": datetime.now().isoformat(),
                "nvidia_smi": nvidia_query(),
                "compute_apps": nvidia_compute_apps(),
                "engine_status": eng_ready,
                "hardware": hw,
                "sageattention": sage_check.stdout.strip() if sage_check.returncode == 0 else "NOT_INSTALLED",
                "taeh3_exists": (Path(r"M:\ComfyUI_windows_portable\ComfyUI\models\vae_approx\taeh3.safetensors")).exists(),
                "w6a8_exists": (Path(r"M:\ComfyUI_windows_portable\ComfyUI\models\diffusion_models\MINIMAX-H3\minimax_h3_ref2va_pruned_w6a8.safetensors")).exists(),
            }
            (RUN_DIR / "preflight.json").write_text(json.dumps(preflight, indent=2), encoding="utf-8")

            # Set vram_override_gb = 8
            await client.patch(f"{BASE_URL}/api/v1/config", json={"vram_override_gb": 8}, headers=headers, timeout=15)

            img1 = img_b64(INPUTS_DIR / "img1.png")
            img2 = img_b64(INPUTS_DIR / "img2.png")
            img3 = img_b64(INPUTS_DIR / "img3.png")
            img4 = img_b64(INPUTS_DIR / "img4.png")
            img16 = img_b64(INPUTS_DIR / "img_16x9.png")

            # PHASE 1: S0..S7
            phase1_matrix = [
                ("S0", {"lowvram_mode": False, "disable_dynamic_vram": True, "async_offload": False, "disable_pinned_memory": True, "attention_backend": "auto", "reserve_vram_gb": 1.0}),
                ("S1", {"lowvram_mode": False, "disable_dynamic_vram": False, "async_offload": False, "disable_pinned_memory": True, "attention_backend": "auto", "reserve_vram_gb": 1.0}),
                ("S2", {"lowvram_mode": False, "disable_dynamic_vram": False, "async_offload": True, "disable_pinned_memory": False, "attention_backend": "auto", "reserve_vram_gb": 1.0}),
                ("S3", {"lowvram_mode": True, "disable_dynamic_vram": False, "async_offload": True, "disable_pinned_memory": False, "attention_backend": "auto", "reserve_vram_gb": 1.0}),
                ("S4", {"lowvram_mode": False, "disable_dynamic_vram": False, "async_offload": True, "disable_pinned_memory": False, "attention_backend": "auto", "reserve_vram_gb": 0.6}),
                ("S5", {"lowvram_mode": False, "disable_dynamic_vram": False, "async_offload": True, "disable_pinned_memory": False, "attention_backend": "auto", "reserve_vram_gb": 1.5}),
                ("S6", {"lowvram_mode": False, "disable_dynamic_vram": False, "async_offload": True, "disable_pinned_memory": False, "attention_backend": "pytorch_sdpa", "reserve_vram_gb": 1.0}),
            ]
            if preflight["sageattention"] != "NOT_INSTALLED":
                phase1_matrix.append(("S7", {"lowvram_mode": False, "disable_dynamic_vram": False, "async_offload": True, "disable_pinned_memory": False, "attention_backend": "sage", "reserve_vram_gb": 1.0}))

            for sid, eng_cfg in phase1_matrix:
                boot_info = await switch_engine_config(client, headers, {"engine": eng_cfg}, LOGS_DIR / f"{sid}_boot.log")
                payload = {
                    "prompt": "A woman walking in a sunlit Dubai suite, natural motion, cinematic lighting",
                    "images": [{"data": img1}],
                    "overrides": {
                        "quality_preset": "balanced",
                        "duration_sec": 3.0,
                        "aspect_ratio": "9:16 (Portrait Widescreen)",
                        "seed": 42,
                        "enabled_enhancers": [],
                    },
                }
                res = await run_generation_job(client, headers, sid, payload, timeout_s=1800, output_dir=output_dir)
                res["engine_cfg"] = eng_cfg
                res["boot_info"] = boot_info
                results_phase1.append(res)

            # Pick BEST_ENGINE_CONFIG: fastest passing S0..S7
            passing_p1 = [r for r in results_phase1 if r["passed"]]
            best_p1 = min(passing_p1, key=lambda x: x["elapsed_s"]) if passing_p1 else results_phase1[0]
            best_cfg = best_p1["engine_cfg"]
            await switch_engine_config(client, headers, {"engine": best_cfg}, LOGS_DIR / "best_boot.log")

            # PHASE 2: T01..T14
            t_specs = [
                ("T01", {"prompt": "Portrait video of a woman smiling in a modern lounge, smooth camera", "images": [{"data": img1}], "overrides": {"quality_preset": "draft", "duration_sec": 5.0, "aspect_ratio": "9:16 (Portrait Widescreen)", "enabled_enhancers": []}}, 900),
                ("T02", {"prompt": "Woman walking through a luxury hotel lobby, natural movement", "images": [{"data": img1}], "overrides": {"quality_preset": "balanced", "duration_sec": 5.0, "aspect_ratio": "9:16 (Portrait Widescreen)", "enabled_enhancers": []}}, 900),
                ("T03", {"prompt": "Woman turning toward the window in warm golden hour light", "images": [{"data": img1}], "overrides": {"quality_preset": "hq", "duration_sec": 5.0, "aspect_ratio": "9:16 (Portrait Widescreen)", "enabled_enhancers": []}}, 1800),
                ("T04", {"prompt": "Two friends talking at a cafe table, natural expressions", "images": [{"data": img1}, {"data": img2}, {"data": img3}, {"data": img4}], "overrides": {"quality_preset": "balanced", "duration_sec": 5.0, "aspect_ratio": "9:16 (Portrait Widescreen)", "enabled_enhancers": []}}, 900),
                ("T05", {"prompt": "Wide landscape shot of a yacht sailing at sunset", "images": [{"data": img16}], "overrides": {"quality_preset": "balanced", "duration_sec": 5.0, "aspect_ratio": "16:9 (Widescreen)", "enabled_enhancers": []}}, 900),
                ("T06", {"prompt": "Ocean waves crashing against dramatic coastal cliffs at sunset, cinematic", "images": [], "overrides": {"quality_preset": "draft", "duration_sec": 5.0, "aspect_ratio": "16:9 (Widescreen)", "enabled_enhancers": []}}, 900),
                ("T07", {"prompt": "Slow pan across a futuristic neon city street in rain", "images": [], "overrides": {"quality_preset": "balanced", "duration_sec": 5.0, "aspect_ratio": "16:9 (Widescreen)", "enabled_enhancers": []}}, 900),
                ("T08", {"prompt": "Close up of coffee pouring into a glass cup, slow motion", "images": [], "overrides": {"quality_preset": "hq", "duration_sec": 5.0, "aspect_ratio": "16:9 (Widescreen)", "enabled_enhancers": []}}, 1800),
                ("T09", {"prompt": "Woman smiling in a sunlit room, natural motion", "images": [{"data": img1}], "overrides": {"quality_preset": "", "steps": 8, "duration_sec": 3.0, "aspect_ratio": "9:16 (Portrait Widescreen)", "text_encoder_mode": "int4_convrot", "enabled_enhancers": []}}, 900),
                ("T10", {"prompt": "Woman smiling in a sunlit room, natural motion", "images": [{"data": img1}], "overrides": {"quality_preset": "", "steps": 8, "duration_sec": 3.0, "aspect_ratio": "9:16 (Portrait Widescreen)", "model_profile": "compact_w6a8", "enabled_enhancers": []}}, 900),
                ("T11", {"prompt": "Woman walking in a sunlit Dubai suite, natural motion", "images": [{"data": img1}], "overrides": {"quality_preset": "draft", "duration_sec": 3.0, "aspect_ratio": "9:16 (Portrait Widescreen)", "enable_kj_preview": True, "enabled_enhancers": []}}, 900),
                ("T12", {"prompt": "Woman smiling in a sunlit room, natural motion", "images": [{"data": img1}], "overrides": {"quality_preset": "draft", "duration_sec": 10.0, "aspect_ratio": "9:16 (Portrait Widescreen)", "enabled_enhancers": []}}, 900),
            ]

            for tid, payload, tmo in t_specs:
                res = await run_generation_job(client, headers, tid, payload, timeout_s=tmo, output_dir=output_dir)
                results_phase2.append(res)
                # Safe fallback for hq failures
                if tid in ("T03", "T08") and not res["passed"]:
                    safe_payload = json.loads(json.dumps(payload))
                    safe_payload["overrides"]["quality_preset"] = ""
                    safe_payload["overrides"]["steps"] = 20
                    safe_payload["overrides"]["target_megapixels"] = 0.4
                    safe_payload["overrides"]["video_vae_mode"] = "int8"
                    safe_res = await run_generation_job(client, headers, f"{tid}_safe", safe_payload, timeout_s=1800, output_dir=output_dir)
                    results_phase2.append(safe_res)

            # T13: 5 refs validation
            r13 = await client.post(
                f"{BASE_URL}/api/v1/generate",
                json={"prompt": "test 5 refs", "images": [{"data": img1}] * 5, "overrides": {"quality_preset": "draft", "duration_sec": 3.0, "enabled_enhancers": []}},
                headers=headers,
                timeout=30,
            )
            results_phase2.append({
                "test_id": "T13",
                "status": "validation_rejected" if r13.status_code >= 400 else "unexpected_accept",
                "passed": r13.status_code >= 400,
                "http_status": r13.status_code,
                "error": r13.text[:300],
            })

            # T14: sync + extract-frames + cancel + FIFO check
            t14_sync = await client.post(
                f"{BASE_URL}/api/v1/generate/sync",
                json={"prompt": "sync test", "images": [{"data": img1}], "overrides": {"quality_preset": "draft", "duration_sec": 3.0, "enabled_enhancers": []}},
                headers={**headers, "Accept": "video/mp4"},
                timeout=900,
            )
            t01_job_id = next((x["job_id"] for x in results_phase2 if x["test_id"] == "T01" and x.get("job_id")), None)
            ext_ok = False
            if t01_job_id:
                er = await client.post(f"{BASE_URL}/api/v1/jobs/{t01_job_id}/extract-frames", json={"count": 3}, headers=headers, timeout=30)
                ext_ok = er.status_code == 200

            # Cancel + FIFO check
            jr_c = await client.post(
                f"{BASE_URL}/api/v1/generate",
                json={"prompt": "cancel test", "images": [{"data": img1}], "overrides": {"quality_preset": "draft", "duration_sec": 3.0, "enabled_enhancers": []}},
                headers=headers,
                timeout=30,
            )
            cancel_ok = False
            if jr_c.status_code == 200:
                cid = jr_c.json().get("job_id") or jr_c.json().get("id")
                await asyncio.sleep(2)
                dr = await client.delete(f"{BASE_URL}/api/v1/jobs/{cid}", headers=headers, timeout=15)
                cancel_ok = dr.status_code in (200, 204)

            fifo_res = await run_generation_job(
                client,
                headers,
                "T14_fifo",
                {"prompt": "fifo alive check", "images": [{"data": img1}], "overrides": {"quality_preset": "draft", "duration_sec": 3.0, "enabled_enhancers": []}},
                timeout_s=900,
                output_dir=output_dir,
            )
            results_phase2.append({
                "test_id": "T14",
                "passed": bool(t14_sync.status_code == 200 and ext_ok and cancel_ok and fifo_res["passed"]),
                "sync_status": t14_sync.status_code,
                "extract_frames_ok": ext_ok,
                "cancel_ok": cancel_ok,
                "fifo_passed": fifo_res["passed"],
            })

            # Restore config.json
            shutil.copy2(BACKUP_PATH, CONFIG_PATH)
            await client.patch(f"{BASE_URL}/api/v1/config", json=orig_cfg, headers=headers, timeout=15)
            await client.post(f"{BASE_URL}/api/v1/engine/restart", headers=headers, timeout=30)
            final_eng = await wait_engine_ready(client, headers, timeout_s=180)
            final_smi = nvidia_query()

    finally:
        if BACKUP_PATH.exists():
            shutil.copy2(BACKUP_PATH, CONFIG_PATH)
        if server_proc is not None:
            server_proc.terminate()
            try:
                server_proc.wait(timeout=10)
            except Exception:
                server_proc.kill()

    report_data = {
        "preflight": preflight,
        "phase1": results_phase1,
        "phase2": results_phase2,
        "final_engine": final_eng if "final_eng" in locals() else {},
        "final_nvidia_smi": final_smi if "final_smi" in locals() else nvidia_query(),
    }
    (RUN_DIR / "report.json").write_text(json.dumps(report_data, indent=2), encoding="utf-8")

    # Build REPORT.md
    lines = [
        "# Report Validazione End-to-End Tier 8 GB VRAM — MiniMax H3 Studio",
        "",
        "## 1. Preflight Ambiente",
        f"- **GPU**: {preflight.get('nvidia_smi', {}).get('name')} ({preflight.get('nvidia_smi', {}).get('vram_total_mb')} MiB)",
        f"- **Driver**: {preflight.get('nvidia_smi', {}).get('driver')}",
        f"- **SageAttention**: {preflight.get('sageattention')}",
        f"- **TAEH3**: {preflight.get('taeh3_exists')}",
        f"- **W6A8**: {preflight.get('w6a8_exists')}",
        "",
        "## 2. Fase 1 — Matrice Setting Motore (S0..S7)",
        "| ID | Config | Stato | Pass | Tempo (s) | VRAM Picco (MiB) | RAM Picco (GB) |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results_phase1:
        lines.append(f"| {r['test_id']} | `{json.dumps(r['engine_cfg'])}` | {r['status']} | {r['passed']} | {r['elapsed_s']} | {r['vram_peak_mb']} | {r['ram_peak_gb']} |")

    lines += [
        "",
        "## 3. Fase 2 — Matrice Completa Studio (T01..T14)",
        "| ID | Stato | Pass | Tempo (s) | VRAM Picco (MiB) | Note / Errore |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in results_phase2:
        lines.append(f"| {r['test_id']} | {r.get('status', '')} | {r['passed']} | {r.get('elapsed_s', '-')} | {r.get('vram_peak_mb', '-')} | {str(r.get('error') or '')[:80]} |")

    lines += [
        "",
        "## 4. Verifica Integrità Media",
        "Controlli `ffprobe` (video+audio) e luma frame centrale (`mean_luma > 5`, `std_luma > 3`) registrati in `report.json`.",
        "",
        "## 5. Stato Finale & Ripristino",
        "- `config.json` ripristinato da `config.backup.json`.",
        f"- Stato finale `nvidia-smi`: `{json.dumps(report_data['final_nvidia_smi'])}`",
        "",
        "## 6. Raccomandazioni",
        "- Vedere `report.json` e i log in `logs/` per i dettagli completi di ogni step.",
    ]
    (RUN_DIR / "REPORT.md").write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(main())
