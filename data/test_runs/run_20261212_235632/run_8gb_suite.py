"""Suite E2E Tier 8 GB VRAM (T01..T10) per MiniMax H3 Studio."""
import asyncio
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import numpy as np
import psutil
import websockets
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parents[3]
RUN_DIR = Path(__file__).resolve().parent
INPUTS_DIR = RUN_DIR / "inputs"
BASE_URL = "http://127.0.0.1:8000"
WS_URL = "ws://127.0.0.1:8000/ws/events"

PROMPT_6_SECTIONS = (
    "subject_definitions:\n"
    "* image_1: <Picture 1> Subject 1, primary character reference.\n\n"
    "summary: Cinematic continuous shot featuring <Picture 1> in a modern luxury suite.\n\n"
    "retention_analysis:\n"
    "* <Picture 1>: fully_preserved — Keep the face, hair, and clothing consistent with the reference.\n\n"
    "detailed_description:\n"
    "[Shot 1] Live-action, cinematic, medium shot frames <Picture 1> walking calmly across the room, "
    "natural lighting with soft atmospheric depth and smooth camera push-in.\n\n"
    "overall_soundscape: Soft natural room ambience and subtle footsteps.\n\n"
    "non_diegetic_music: N/A"
)

PROMPT_T2V = (
    "subject_definitions:\n"
    "* scene: Modern luxury penthouse overlooking a city skyline at dusk.\n\n"
    "summary: Cinematic continuous shot of a luxury penthouse interior at dusk.\n\n"
    "retention_analysis:\n"
    "* scene: reference — Maintain coherent architecture and warm evening lighting.\n\n"
    "detailed_description:\n"
    "[Shot 1] Live-action, cinematic wide shot slowly pans across a modern penthouse living room, "
    "warm ambient lamps reflecting on glass windows overlooking city lights.\n\n"
    "overall_soundscape: Soft evening wind and distant city ambience.\n\n"
    "non_diegetic_music: N/A"
)


def nvidia_query() -> Dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,driver_version,memory.total,memory.used,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "name": parts[0],
            "driver": parts[1],
            "vram_total_mb": float(parts[2]),
            "vram_used_mb": float(parts[3]),
            "gpu_util_pct": float(parts[4]),
            "gpu_temp_c": float(parts[5]),
        }
    except Exception as exc:
        return {"error": str(exc)}


def nvidia_compute_apps() -> str:
    try:
        return subprocess.check_output(
            [
                "nvidia-smi",
                "--query-compute-apps=pid,process_name,used_memory",
                "--format=csv,noheader",
            ],
            text=True,
            timeout=5,
        ).strip()
    except Exception as exc:
        return str(exc)


def prepare_inputs() -> None:
    INPUTS_DIR.mkdir(parents=True, exist_ok=True)
    src_candidates = [
        p
        for p in sorted((ROOT_DIR / "data" / "inputs").glob("*"))
        if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
    ]
    if not src_candidates:
        raise RuntimeError("Nessuna immagine reale trovata in data/inputs/")

    for idx in range(1, 5):
        dst = INPUTS_DIR / f"img{idx}.png"
        if not dst.exists():
            src = src_candidates[(idx - 1) % len(src_candidates)]
            with Image.open(src) as im:
                im.convert("RGB").resize((768, 1024), Image.Resampling.LANCZOS).save(dst)

    dst_16x9 = INPUTS_DIR / "img_16x9.png"
    if not dst_16x9.exists():
        with Image.open(src_candidates[0]) as im:
            im.convert("RGB").resize((1280, 720), Image.Resampling.LANCZOS).save(dst_16x9)


def img_b64(path: Path) -> Dict[str, str]:
    return {"data": base64.b64encode(path.read_bytes()).decode("ascii")}


def resolve_output_file(job: Dict[str, Any], output_dir: Path) -> Optional[Path]:
    fn = job.get("output_filename")
    if not fn:
        return None
    sub = job.get("output_subfolder") or ""
    cands = [
        output_dir / sub / fn if sub else output_dir / fn,
        output_dir / fn,
        output_dir / "minimax_h3" / fn,
    ]
    for c in cands:
        if c.is_file():
            return c
    return None


def analyze_media(mp4_path: Path, frame_out: Path) -> Dict[str, Any]:
    probe_raw = subprocess.check_output(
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
        timeout=20,
    )
    probe = json.loads(probe_raw)
    streams = probe.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float((probe.get("format") or {}).get("duration") or 0.0)

    mid_t = max(0.1, dur / 2.0)
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-ss",
            f"{mid_t:.2f}",
            "-i",
            str(mp4_path),
            "-frames:v",
            "1",
            "-q:v",
            "2",
            str(frame_out),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=20,
    )
    with Image.open(frame_out) as im:
        arr = np.asarray(im.convert("L"), dtype=np.float32)
        mean_luma = float(arr.mean())
        std_luma = float(arr.std())

    return {
        "size_mb": round(mp4_path.stat().st_size / (1024 * 1024), 2),
        "duration_s": round(dur, 2),
        "video_codec": v_stream.get("codec_name") if v_stream else None,
        "width": v_stream.get("width") if v_stream else None,
        "height": v_stream.get("height") if v_stream else None,
        "nb_frames": int(v_stream.get("nb_frames") or 0) if v_stream else 0,
        "fps": v_stream.get("r_frame_rate") if v_stream else None,
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
        "sample_rate": int(a_stream.get("sample_rate") or 0) if a_stream else 0,
        "mean_luma": round(mean_luma, 2),
        "std_luma": round(std_luma, 2),
    }


async def run_single_test(
    client: httpx.AsyncClient,
    spec: Dict[str, Any],
    output_dir: Path,
) -> Dict[str, Any]:
    tid = spec["id"]
    log_path = RUN_DIR / f"{tid}.log"
    timeout_sec = 1500 if spec["quality_preset"] == "hq" else 900
    log_lines: List[str] = []

    gpu0 = nvidia_query()
    vram_before = gpu0.get("vram_used_mb")
    vram_peak = vram_before or 0.0
    gpu_util_max = 0.0
    gpu_temp_max = gpu0.get("gpu_temp_c") or 0.0
    ram_peak_gb = round(psutil.virtual_memory().used / (1024**3), 2)

    t_submit = time.perf_counter()
    t_running = None
    t_zero_pct = None
    t_hundred_pct = None
    done_event = asyncio.Event()
    job_id_holder: Dict[str, Optional[str]] = {"id": None}

    async def ws_listener():
        nonlocal t_running, t_zero_pct, t_hundred_pct
        try:
            async with websockets.connect(WS_URL, max_size=8 * 1024 * 1024) as ws:
                while not done_event.is_set():
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    msg = json.loads(raw)
                    mtype = msg.get("type")
                    now = time.perf_counter()
                    if mtype == "engine_log":
                        line = msg.get("line", "")
                        log_lines.append(f"[COMFY] {line}")
                        if t_zero_pct is None and re.search(r"\b0%\|", line):
                            t_zero_pct = now
                        if t_hundred_pct is None and re.search(r"\b100%\|", line):
                            t_hundred_pct = now
                    elif mtype == "job_update":
                        j = msg.get("job") or {}
                        if job_id_holder["id"] and j.get("job_id") == job_id_holder["id"]:
                            st = j.get("status")
                            log_lines.append(
                                f"[JOB] status={st} step={j.get('step')}/{j.get('total_steps')} pct={j.get('progress_pct')}"
                            )
                            if st == "running" and t_running is None:
                                t_running = now
                            if st in ("completed", "failed", "cancelled"):
                                done_event.set()
        except Exception as exc:
            log_lines.append(f"[WS-ERR] {exc}")

    ws_task = asyncio.create_task(ws_listener())
    await asyncio.sleep(0.5)

    payload = {
        "prompt": spec["prompt"],
        "ref_images": spec["ref_images"],
        "overrides": spec["overrides"],
    }

    http_status = None
    timed_out = False
    try:
        r = await client.post("/api/v1/generate", json=payload, timeout=30.0)
        http_status = r.status_code
        if r.status_code >= 400:
            done_event.set()
            ws_task.cancel()
            log_path.write_text("\n".join(log_lines), encoding="utf-8")
            return {
                "id": tid,
                "esito": "FAIL",
                "http_status": http_status,
                "error": r.text,
                "overrides_sent": spec["overrides"],
            }
        job_id = r.json()["job_id"]
        job_id_holder["id"] = job_id

        while not done_event.is_set():
            await asyncio.sleep(2.0)
            g = nvidia_query()
            if "vram_used_mb" in g:
                vram_peak = max(vram_peak, g["vram_used_mb"])
                gpu_util_max = max(gpu_util_max, g["gpu_util_pct"])
                gpu_temp_max = max(gpu_temp_max, g["gpu_temp_c"])
            ram_peak_gb = max(ram_peak_gb, round(psutil.virtual_memory().used / (1024**3), 2))
            if time.perf_counter() - t_submit > timeout_sec:
                timed_out = True
                await client.delete(f"/api/v1/jobs/{job_id}")
                done_event.set()
                break
            # fallback poll in case WS missed terminal state
            jr = await client.get(f"/api/v1/jobs/{job_id}")
            if jr.status_code == 200 and jr.json().get("status") in ("completed", "failed", "cancelled"):
                done_event.set()
                break
    finally:
        done_event.set()
        try:
            await asyncio.wait_for(ws_task, timeout=3.0)
        except Exception:
            ws_task.cancel()

    wall_sec = round(time.perf_counter() - t_submit, 1)
    log_path.write_text("\n".join(log_lines), encoding="utf-8")

    jr = await client.get(f"/api/v1/jobs/{job_id_holder['id']}")
    job = jr.json() if jr.status_code == 200 else {}
    gpu_after = nvidia_query()

    prep_sec = round((t_zero_pct - (t_running or t_submit)), 1) if t_zero_pct else None
    sample_sec = round((t_hundred_pct - t_zero_pct), 1) if (t_zero_pct and t_hundred_pct) else None
    resolved = (job.get("overrides") or {}).get("_resolved") or {}
    steps = resolved.get("steps") or spec["overrides"].get("steps") or 1
    sec_per_it = round(sample_sec / steps, 2) if sample_sec else None

    media_info = None
    esito = "TIMEOUT" if timed_out else ("PASS" if job.get("status") == "completed" else "FAIL")
    if esito == "PASS":
        mp4 = resolve_output_file(job, output_dir)
        if not mp4:
            esito = "FAIL"
            job["error"] = (job.get("error") or "") + " | File MP4 non trovato su disco"
        else:
            try:
                media_info = analyze_media(mp4, RUN_DIR / f"{tid}_mid.png")
                if (
                    not media_info["video_codec"]
                    or not media_info["audio_codec"]
                    or media_info["duration_s"] <= 0
                    or media_info["mean_luma"] <= 5
                    or media_info["std_luma"] <= 3
                ):
                    esito = "FAIL"
                    job["error"] = f"Media check fallito: {media_info}"
            except Exception as exc:
                esito = "FAIL"
                job["error"] = f"ffprobe/ffmpeg fallito: {exc}"

    # Cleanup & recovery
    try:
        await client.post("/api/v1/models/unload", timeout=15.0)
    except Exception:
        pass
    await asyncio.sleep(3.0)
    st_res = (await client.get("/api/v1/engine/status")).json()
    recovery = None
    if st_res.get("engine_status") != "ready":
        rr = await client.post("/api/v1/engine/restart", timeout=120.0)
        recovery = rr.json() if rr.status_code == 200 else rr.text

    h3_plan = next((l for l in log_lines if "[H3 Optimizations] final plan:" in l), None)
    return {
        "id": tid,
        "esito": esito,
        "http_status": http_status,
        "job_status": job.get("status"),
        "error": job.get("error"),
        "note": job.get("note"),
        "output_filename": job.get("output_filename"),
        "output_url": job.get("output_url"),
        "overrides_sent": spec["overrides"],
        "resolved": resolved,
        "media": media_info,
        "h3_plan": h3_plan,
        "metrics": {
            "wall_sec": wall_sec,
            "prep_encode_sec": prep_sec,
            "sampling_sec": sample_sec,
            "sec_per_it": sec_per_it,
            "vram_before_mb": vram_before,
            "vram_peak_mb": vram_peak,
            "vram_after_mb": gpu_after.get("vram_used_mb"),
            "gpu_util_max_pct": gpu_util_max,
            "gpu_temp_max_c": gpu_temp_max,
            "ram_peak_gb": ram_peak_gb,
        },
        "recovery": recovery,
        "log_tail": log_lines[-80:] if esito != "PASS" else [],
    }


async def main() -> int:
    prepare_inputs()
    cfg_path = ROOT_DIR / "config.json"
    backup_path = RUN_DIR / "config.backup.json"
    cfg_raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    api_key = (cfg_raw.get("network") or {}).get("api_key") or ""
    headers = {"X-API-Key": api_key} if api_key else {}

    # Avvia server uvicorn isolato su porta 8000
    py_exe = ROOT_DIR / "runtime" / "venv" / "Scripts" / "python.exe"
    srv_proc = subprocess.Popen(
        [str(py_exe), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000", "--log-level", "warning"],
        cwd=str(ROOT_DIR),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    results: List[Dict[str, Any]] = []
    preflight: Dict[str, Any] = {}
    try:
        async with httpx.AsyncClient(base_url=BASE_URL, headers=headers, timeout=30.0) as client:
            for _ in range(45):
                try:
                    hr = await client.get("/health")
                    if hr.status_code == 200:
                        break
                except Exception:
                    pass
                await asyncio.sleep(1.0)
            else:
                raise RuntimeError("Server non avviato entro 45s")

            # Attendi engine ready
            for _ in range(90):
                st = (await client.get("/api/v1/engine/status")).json()
                if st.get("engine_status") == "ready":
                    break
                await asyncio.sleep(1.0)

            await client.patch("/api/v1/config", json={"vram_override_gb": 8})
            hw = (await client.get("/api/v1/system/hardware")).json()
            eng = (await client.get("/api/v1/engine/status")).json()
            cat = (await client.get("/api/v1/catalog")).json()
            preflight = {
                "gpu_init": nvidia_query(),
                "hardware": hw,
                "engine_status": eng,
                "catalog_8gb": (cat.get("tiers") or {}).get("8gb"),
                "shared_vae": cat.get("shared_vae"),
                "turbo_loras": cat.get("turbo_loras"),
                "extra_cli_args": cfg_raw.get("engine", {}).get("extra_cli_args"),
                "rules": cfg_raw.get("rules"),
            }
            (RUN_DIR / "preflight.json").write_text(json.dumps(preflight, indent=2), encoding="utf-8")

            img1 = img_b64(INPUTS_DIR / "img1.png")
            img2 = img_b64(INPUTS_DIR / "img2.png")
            img3 = img_b64(INPUTS_DIR / "img3.png")
            img4 = img_b64(INPUTS_DIR / "img4.png")
            img16 = img_b64(INPUTS_DIR / "img_16x9.png")

            base_ov = {"seed": 42, "enabled_enhancers": [], "enable_kj_preview": False}
            tests = [
                {"id": "T01", "quality_preset": "draft", "prompt": PROMPT_6_SECTIONS, "ref_images": [img1], "overrides": {**base_ov, "arch_mode": "ref2va", "quality_preset": "draft", "model_profile": "standard", "text_encoder_mode": "nvfp4", "duration_sec": 5.0, "aspect_ratio": "9:16 (Portrait Widescreen)"}},
                {"id": "T02", "quality_preset": "balanced", "prompt": PROMPT_6_SECTIONS, "ref_images": [img1], "overrides": {**base_ov, "arch_mode": "ref2va", "quality_preset": "balanced", "model_profile": "standard", "text_encoder_mode": "nvfp4", "duration_sec": 5.0, "aspect_ratio": "9:16 (Portrait Widescreen)"}},
                {"id": "T03", "quality_preset": "balanced", "prompt": PROMPT_6_SECTIONS, "ref_images": [img1, img2, img3, img4], "overrides": {**base_ov, "arch_mode": "ref2va", "quality_preset": "balanced", "model_profile": "standard", "text_encoder_mode": "nvfp4", "duration_sec": 8.0, "aspect_ratio": "9:16 (Portrait Widescreen)"}},
                {"id": "T04", "quality_preset": "hq", "prompt": PROMPT_6_SECTIONS, "ref_images": [img1], "overrides": {**base_ov, "arch_mode": "ref2va", "quality_preset": "hq", "model_profile": "standard", "text_encoder_mode": "nvfp4", "duration_sec": 5.0, "aspect_ratio": "9:16 (Portrait Widescreen)"}},
                {"id": "T05", "quality_preset": "hq", "prompt": PROMPT_6_SECTIONS, "ref_images": [img1, img2], "overrides": {**base_ov, "arch_mode": "ref2va", "quality_preset": "hq", "model_profile": "standard", "text_encoder_mode": "nvfp4", "duration_sec": 8.0, "aspect_ratio": "9:16 (Portrait Widescreen)"}},
                {"id": "T06", "quality_preset": "draft", "prompt": PROMPT_6_SECTIONS, "ref_images": [img16], "overrides": {**base_ov, "arch_mode": "fl2va", "quality_preset": "draft", "model_profile": "standard", "text_encoder_mode": "nvfp4", "duration_sec": 3.0, "aspect_ratio": "9:16 (Portrait Widescreen)"}},
                {"id": "T07", "quality_preset": "balanced", "prompt": PROMPT_6_SECTIONS, "ref_images": [img1, img2], "overrides": {**base_ov, "arch_mode": "fl2va", "quality_preset": "balanced", "model_profile": "standard", "text_encoder_mode": "nvfp4", "duration_sec": 5.0, "aspect_ratio": "9:16 (Portrait Widescreen)"}},
                {"id": "T08", "quality_preset": "hq", "prompt": PROMPT_T2V, "ref_images": [], "overrides": {**base_ov, "arch_mode": "fl2va", "quality_preset": "hq", "model_profile": "standard", "text_encoder_mode": "nvfp4", "duration_sec": 5.0, "aspect_ratio": "16:9 (Widescreen)"}},
                {"id": "T09", "quality_preset": "draft", "prompt": PROMPT_6_SECTIONS, "ref_images": [img1], "overrides": {**base_ov, "arch_mode": "ref2va", "quality_preset": "draft", "model_profile": "standard", "text_encoder_mode": "int4_convrot", "duration_sec": 3.0, "aspect_ratio": "1:1 (Square)"}},
                {"id": "T10", "quality_preset": "balanced", "prompt": PROMPT_6_SECTIONS, "ref_images": [img1], "overrides": {**base_ov, "arch_mode": "ref2va", "quality_preset": "balanced", "model_profile": "compact_w6a8", "text_encoder_mode": "nvfp4", "duration_sec": 3.0, "aspect_ratio": "9:16 (Portrait Widescreen)"}},
            ]

            output_dir = Path(cfg_raw.get("paths", {}).get("output_dir") or (ROOT_DIR / "outputs"))
            for sp in tests:
                print(f"[SUITE] Running {sp['id']}...", flush=True)
                res = await run_single_test(client, sp, output_dir)
                results.append(res)
                print(f"[SUITE] {sp['id']} -> {res['esito']} ({res['metrics']['wall_sec']}s)", flush=True)
    finally:
        shutil.copy2(backup_path, cfg_path)
        srv_proc.terminate()
        try:
            srv_proc.wait(timeout=10)
        except Exception:
            srv_proc.kill()

    report_data = {
        "preflight": preflight,
        "results": results,
        "final_compute_apps": nvidia_compute_apps(),
    }
    (RUN_DIR / "report.json").write_text(json.dumps(report_data, indent=2), encoding="utf-8")
    print("[SUITE] DONE", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
