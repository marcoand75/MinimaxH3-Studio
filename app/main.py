"""Entrypoint FastAPI: server, lifecycle, endpoint REST/WebSocket.

Implementa il contratto in docs/API.md. Il motore Mini-ComfyUI è gestito da
`supervisor.py` su loopback; la coda di esecuzione è FIFO single-GPU
(JOB_QUEUE + worker dedicato) con storico persistente su SQLite (job_queue.py).
"""

import asyncio
import base64
import json
import os
import re
import shutil
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

import io
import zipfile
from app import long_video as lv
from app.asset_manager import SLOT_TO_COMFY_SUBDIR, AssetLinker, validate_model_header
from app.comfy_client import ComfyAPIClient
from app.config import AIPromptsConfig, config_store
from app.error_i18n import MESSAGES, translate_detail
from app.gpu_backend import BACKEND_XPU, backend_of, is_xpu_fatal_error
from app.installer_manager import ResilientDownloader
from app.job_queue import JobStore
from app.optional_nodes import comfy_at_least, install_node, node_installed
from app.projects import ProjectStore
from app.resource_library import ResourceLibraryStore
from app.supervisor import ComfyEngineSupervisor
from app.telemetry import HardwareTelemetry
from app.updater import get_current_version
from app.workflow_builder import H3WorkflowBuilder, build_postprocess_graph, compute_h3_char_swap_frames
from app.workflow_nodes import label_for, stage_info

TEMPLATE_PATH = Path(__file__).parent / "templates" / "h3_ref2va_api.json"
UI_INDEX_PATH = Path(__file__).parent / "ui" / "index.html"
UI_STATIC_DIR = Path(__file__).parent / "ui" / "static"
SYNC_JOB_TIMEOUT_SEC = 30 * 60
SYNC_LONG_VIDEO_TIMEOUT_SEC = 24 * 3600


class ConnectionHub:
    """Hub WebSocket per telemetria, log motore, progresso job e download."""

    def __init__(self):
        self.clients: List[WebSocket] = []

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.clients.append(ws)

    def disconnect(self, ws: WebSocket):
        if ws in self.clients:
            self.clients.remove(ws)

    def broadcast_sync(self, payload: dict):
        for ws in list(self.clients):
            asyncio.create_task(self._safe_send(ws, payload))

    async def _safe_send(self, ws: WebSocket, payload: dict):
        try:
            await ws.send_json(payload)
        except Exception:
            self.disconnect(ws)


hub = ConnectionHub()
supervisor = ComfyEngineSupervisor(
    config_store.data,
    log_cb=lambda line: hub.broadcast_sync({"type": "engine_log", "line": line}),
)
comfy_client = ComfyAPIClient(
    config_store.data.network.comfy_internal_host,
    config_store.data.network.comfy_internal_port,
)
downloader = ResilientDownloader(
    Path(config_store.data.paths.temp_download_dir),
    broadcast_cb=hub.broadcast_sync,
)
job_store = JobStore(Path(config_store.data.paths.install_dir) / "data" / "state.db")
project_store = ProjectStore(Path(config_store.data.paths.install_dir) / "data" / "projects")
library_store = ResourceLibraryStore(Path(config_store.data.paths.install_dir) / "data" / "library")
telemetry = HardwareTelemetry(
    config_store.data.engine.cuda_device_id,
    xpu_stats_url=lambda: (
        f"{supervisor.base_url}/system_stats"
        if backend_of(config_store.data) == BACKEND_XPU and supervisor.status == "ready"
        else None
    ),
)

JOBS: Dict[str, dict] = {}
JOB_QUEUE: asyncio.Queue = asyncio.Queue()
CURRENT_EXEC_TASK: Optional[asyncio.Task] = None

TURBO_SKIPPED_NOTE = (
    "Turbo LoRA disattivata: il modello selezionato usa una build "
    "diversa (NF4/full) e le LoRA dist non sono compatibili."
)
TERMINAL_JOB_STATES = {"completed", "failed", "cancelled", "interrupted"}
_PROJECT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{4,64}$")


def _set_finished_at(job: dict) -> None:
    """Valorizza la data di fine solo se non è già presente."""
    if job.get("finished_at") is None:
        job["finished_at"] = time.time()


def verify_api_key(x_api_key: Optional[str] = Header(default=None)):
    expected = config_store.data.network.api_key
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="API Key non valida o mancante")


def get_hardware_telemetry() -> dict:
    return telemetry.snapshot()


# ------------------------------------------------------------------ worker

def _resolved_info(graph: Dict[str, Any], is_char_swap: bool, warnings: List[str]) -> Dict[str, Any]:
    """Parametri effettivi letti dal grafo costruito (mostrati nello storico)."""
    enh_applied = []
    for nid in sorted(
        (k for k in graph.keys() if k.isdigit() and int(k) >= 200),
        key=int,
    ):
        node = graph[nid]
        ctype = node.get("class_type")
        nin = node.get("inputs") or {}
        if ctype == "LoraLoaderModelOnly":
            enh_applied.append(
                {
                    "lora": nin["lora_name"],
                    "strength": nin.get("strength_model"),
                    "loader": ctype,
                }
            )
        elif ctype == "H3ModalityLoraLoader":
            try:
                stack = json.loads(nin.get("stack_data") or "[]")
            except Exception:
                stack = []
            vid = float(nin.get("video", 1.0))
            aud = float(nin.get("audio", 0.0))
            txt = float(nin.get("text", 0.0))
            for slot in stack:
                if isinstance(slot, dict) and slot.get("lora"):
                    enh_applied.append(
                        {
                            "lora": slot["lora"],
                            "strength": round(vid * float(slot.get("str", 1.0)), 4),
                            "loader": ctype,
                            "modality": {"video": vid, "audio": aud, "text": txt},
                        }
                    )
    turbo_on = bool(graph.get("146", {}).get("inputs", {}).get("value", False))
    if is_char_swap:
        return {
            "arch": "char_swap",
            "unet_name": graph.get("100", {}).get("inputs", {}).get("unet_name"),
            "unet_loader": graph.get("100", {}).get("class_type"),
            "clip_name": graph.get("101", {}).get("inputs", {}).get("clip_name"),
            "video_vae": graph.get("102", {}).get("inputs", {}).get("vae_name"),
            "turbo_active": False,
            "steps": 6,
            "sampler": "euler",
            "frames": graph.get("110", {}).get("inputs", {}).get("frames"),
            "short_edge": graph.get("110", {}).get("inputs", {}).get("short_edge"),
            "warnings": warnings,
            "final_prompt": graph.get("110", {}).get("inputs", {}).get("prompt"),
        }
    else:
        return {
            "arch": "fl2va" if graph.get("136", {}).get("class_type") == "MiniMaxH3ImageToVideo" else "ref2va",
            "unet_name": graph.get("127", {}).get("inputs", {}).get("unet_name"),
            "unet_loader": graph.get("127", {}).get("class_type"),
            "clip_name": graph.get("128", {}).get("inputs", {}).get("clip_name"),
            "video_vae": graph.get("119", {}).get("inputs", {}).get("vae_name"),
            "turbo_active": turbo_on,
            "turbo_lora": graph.get("145", {}).get("inputs", {}).get("lora_name") if turbo_on else None,
            "turbo_strength": (graph["145"]["inputs"].get("strength_model") or graph["145"]["inputs"].get("strength"))
            if turbo_on else None,
            "steps": graph.get("143", {}).get("inputs", {}).get("value"),
            "sampler": graph.get("123", {}).get("inputs", {}).get("sampler_name"),
            "scheduler": "AnyFlow 2.0" if graph.get("124", {}).get("class_type") == "AnyFlow2Sigmas"
            else graph.get("124", {}).get("inputs", {}).get("scheduler"),
            "aspect_ratio": graph.get("115", {}).get("inputs", {}).get("aspect_ratio"),
            "megapixels": graph.get("115", {}).get("inputs", {}).get("megapixels"),
            "frames": graph.get("136", {}).get("inputs", {}).get("length"),
            "vram_opt": graph.get("152", {}).get("class_type"),
            "residency": graph.get("153", {}).get("inputs", {}).get("residency") if "153" in graph else "none",
            "sparse_budget": graph.get("154", {}).get("inputs", {}).get("video_budget") if "154" in graph else None,
            "kitchen_mode": graph.get("152", {}).get("inputs", {}).get("kitchen_v_memory_mode"),
            "vae_tiled": graph.get("122", {}).get("class_type") == "VAEDecodeTiled",
            "kj_preview": "148" in graph,
            "preview_frames": graph.get("148", {}).get("inputs", {}).get("preview_frames") if "148" in graph else 0,
            "enhancer_loras": enh_applied,
            "warnings": warnings,
            "final_prompt": graph.get("138", {}).get("inputs", {}).get("value"),
        }


def _progress_callback(job_id: str, job: dict, arch: str):
    """Aggiorna il job (nodo, risorse, anteprima) e avvisa la UI a ogni evento del motore."""
    def on_progress(p: dict):
        job.update(p)
        if p.get("node"):
            lang = "en" if str((job.get("overrides") or {}).get("ui_lang") or "it").lower() == "en" else "it"
            info = label_for(str(p["node"]), lang, arch=arch)
            job["node"] = str(p["node"])
            job["node_label"] = info["label"]
            job["node_stage"] = info["stage"]
            job["node_stage_label"] = stage_info(info["stage"], lang)
            # Campionamento risorse del passaggio in esecuzione
            snap = telemetry.snapshot()
            gpu = snap.get("gpu") or {}
            sample = {
                "node": str(p["node"]),
                "label": info["label"],
                "stage": info["stage"],
                "vram_mb": gpu.get("vram_used_mb"),
                "ram_gb": snap.get("ram_used_gb"),
                "gpu_pct": gpu.get("gpu_util_pct"),
                "t": round(time.time() - job.get("started_at", time.time()), 1),
            }
            job.setdefault("samples", []).append(sample)
            if len(job["samples"]) > 240:
                job["samples"] = job["samples"][-240:]
            job["last_sample"] = sample
        hub.broadcast_sync({"type": "job_update", "job": job})
        if p.get("preview"):
            hub.broadcast_sync(
                {
                    "type": "preview",
                    "job_id": job_id,
                    "image": p["preview"],
                    "step": job.get("step", 0),
                    "total_steps": job.get("total_steps", 0),
                }
            )

    return on_progress


def _effective_vram_gb() -> float:
    """VRAM usata per scegliere i limiti di fascia (rilevata o forzata dall'utente)."""
    if config_store.data.vram_override_gb is not None:
        return config_store.data.vram_override_gb
    from app.hardware import detect_hardware_profile
    hw_now = detect_hardware_profile() or {}
    return hw_now.get("effective_vram_gb") or hw_now.get("vram_gb") or 8


def _add_source_frames(overrides: Dict[str, Any]) -> None:
    """Frame reali del sorgente Character Swap: servono al builder per la "durata originale"
    e per non chiedere a VHS/RemakeConditioning piu' frame di quelli esistenti."""
    if (
        overrides.get("arch_mode") != "char_swap"
        or not overrides.get("source_video")
        or overrides.get("video_frames_24fps")
    ):
        return
    try:
        src_p = Path(config_store.data.paths.input_staging_dir) / Path(str(overrides["source_video"])).name
        if src_p.is_file():
            src_f = int(_probe_video_stats(src_p).get("frames_at_24fps") or 0)
            if src_f > 0:
                overrides["video_frames_24fps"] = src_f
    except Exception:
        pass


def _saved_video(history: Dict[str, Any], node_id: str) -> Path:
    """File scritto da un nodo di salvataggio.

    Il core ComfyUI restituisce i video in 'images' (con animated=true) nelle versioni recenti,
    in 'videos'/'gifs' nelle precedenti.
    """
    outputs = history.get("outputs", {}).get(node_id, {})
    videos = outputs.get("videos") or outputs.get("gifs") or outputs.get("images") or []
    if not videos:
        raise RuntimeError(f"Nessun file video restituito dal nodo SaveVideo ({node_id})")
    first = videos[0]
    return Path(config_store.data.paths.output_dir) / (first.get("subfolder") or "") / first["filename"]


ADDON_NODE_CLASSES = {"AnyFlow2LoraLoader", "AnyFlow2Sigmas", "H3AnyFlowBridge"}


async def _require_addon_nodes(graph: Dict[str, Any]) -> None:
    """Errore chiaro se un componente facoltativo e' installato ma il motore non e' ancora stato riavviato."""
    used = {n.get("class_type") for n in graph.values() if isinstance(n, dict)} & ADDON_NODE_CLASSES
    if not used:
        return
    info = await comfy_client.get_object_info()
    missing = sorted(used - set(info))
    if missing:
        raise RuntimeError(
            "Componenti facoltativi non caricati dal motore (" + ", ".join(missing) + "): "
            "riavvia il motore dalle Impostazioni."
        )


async def _execute_graph(graph: Dict[str, Any], progress_cb) -> Dict[str, Any]:
    """Esegue un grafo tenendo il task annullabile da cancel_job."""
    global CURRENT_EXEC_TASK
    await _require_addon_nodes(graph)
    CURRENT_EXEC_TASK = asyncio.create_task(comfy_client.execute_prompt_and_wait(graph, progress_cb=progress_cb))
    try:
        return await CURRENT_EXEC_TASK
    finally:
        CURRENT_EXEC_TASK = None


# ------------------------------------------------------- video lunghi (catena)

def _chain_store(job_id: str) -> lv.ChainStore:
    try:
        return lv.ChainStore(Path(config_store.data.paths.output_dir), job_id)
    except lv.LongVideoError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


async def _chain_methods() -> List[str]:
    """Metodi di continuazione offerti dal motore; errore chiaro se mancano i nodi."""
    info = await comfy_client.get_object_info()
    missing = [n for n in lv.REQUIRED_NODES if n not in info]
    if missing:
        raise RuntimeError(
            "Nodi per i video lunghi non caricati dal motore (" + ", ".join(missing) + "): "
            "riavvia il motore dalle Impostazioni."
        )
    return list(info["H3ChainContinue"]["input"]["required"]["method"][0])


def _finish_chain_final(store: lv.ChainStore, job_id: str, out_dir: Path) -> None:
    """Mette da parte il video finale (e il Pass 2) della versione precedente prima di riscriverlo."""
    stamp = int(time.time())
    for name in (f"{job_id}_original.mp4", f"{job_id}_enhanced.mp4"):
        old = out_dir / name
        if old.is_file():
            dst = store.root / "old" / f"{old.stem[len(job_id) + 1:]}_{stamp}.mp4"
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.replace(old, dst)


def _check_chain_disk(plan: Dict[str, Any], overrides: Dict[str, Any]) -> None:
    cfg = config_store.data
    free = shutil.disk_usage(Path(cfg.paths.output_dir)).free
    need = lv.disk_needed_bytes(plan, float(overrides.get("megapixels") or cfg.defaults.megapixels or 0.4))
    if free < need + 1_000_000_000:
        raise lv.LongVideoError(
            f"Spazio insufficiente nella cartella output: servono circa {need / 1e9 + 1:.1f} GB, "
            f"liberi {free / 1e9:.1f} GB."
        )


async def _run_extended_job(
    job_id: str, job: dict, builder: H3WorkflowBuilder, overrides: Dict[str, Any], plan: Optional[Dict[str, Any]]
) -> Optional[Path]:
    """Genera le clip mancanti, le conserva su disco e unisce i latenti. ``None`` se annullato."""
    cfg = config_store.data
    out_dir = Path(cfg.paths.output_dir)
    images = [str(x) for x in (job.get("staged_images") or []) if x]
    store = _chain_store(job_id)
    methods = await _chain_methods()

    manifest = store.load()
    if manifest is None:
        _check_chain_disk(plan, overrides)
        arch = lv.resolve_chain_arch(overrides, len(images), builder)
        manifest = store.create(
            plan,
            lv.prompts_for_job(job["prompt"], overrides, plan["clips"]),
            arch,
            lv.pick_method({**overrides, "arch_mode": arch}, methods),
            int(overrides.get("seed", -1) if overrides.get("seed") is not None else -1),
        )
    clips, arch = manifest["clips"], manifest["arch"]
    is_cs = arch == "char_swap"
    modifiers = overrides.get("modifiers") if isinstance(overrides.get("modifiers"), dict) else {}
    m1 = str(modifiers.get("m1") or "none")
    ref_frames = []
    for ref in ((modifiers.get("m3") or {}).get("video_refs") or [])[:3]:
        src = Path(cfg.paths.input_staging_dir) / Path(str((ref or {}).get("file") or "-")).name
        ref_frames.append(int(_probe_video_stats(src).get("frames_at_24fps") or 0) if src.is_file() else 0)

    sampled = sum(c["frames"] for c in clips)
    state = {"current": None, "started": 0.0, "node": "", "phase": "clips"}
    base_progress = _progress_callback(job_id, job, "char_swap" if is_cs else "ref2va")
    sampler_node = "117" if is_cs else "125"

    def refresh_chain() -> None:
        view = lv.summary(manifest, job_id, store)
        for c in view["clips"]:
            c.pop("prompt", None)
        cur = state["current"]
        view["current"] = cur
        view["phase"] = state["phase"]
        view["eta_sec"] = lv.eta_seconds(manifest, cur, time.time() - state["started"]) if state["phase"] == "clips" else None
        job["chain"] = view

    def on_progress(p: dict) -> None:
        p = dict(p)
        done = sum(c["frames"] for c in clips if c["status"] == "completed")
        if p.get("node"):
            state["node"] = str(p["node"])
        if state["phase"] == "assemble":
            p["progress_pct"] = round(95.0 + 0.05 * float(p.get("progress_pct") or 0.0), 1)
        else:
            frac = 0.02
            if state["node"] == sampler_node:
                frac = 0.05 + 0.85 * float(p.get("progress_pct") or 0.0) / 100.0
            elif state.get("sampled"):
                frac = 0.92
            if state["node"] == sampler_node:
                state["sampled"] = True
            current = clips[state["current"]]["frames"] if state["current"] is not None else 0
            pct = 95.0 * (done + frac * current) / sampled
            p["progress_pct"] = round(max(pct, float(state.get("pct") or 0.0)), 1)
            state["pct"] = p["progress_pct"]
        refresh_chain()
        base_progress(p)

    def announce() -> None:
        refresh_chain()
        hub.broadcast_sync({"type": "job_update", "job": job})

    warnings: List[str] = []
    for k, clip in enumerate(clips):
        if store.clip_ready(clip):
            continue
        if job["status"] == "cancelled":
            return None
        if clip["overlap"] and not store.clip_ready(clips[k - 1]):
            raise RuntimeError(f"Manca il latente della clip {k}: rigenerala prima di continuare")
        clip["status"] = "pending"
        clip_images, clip_ov = lv.clip_inputs(overrides, images, clips, k, arch, int(clip["seed"]))
        graph = builder.build(clip["prompt"], clip_images, clip_ov)
        notes = list(graph.pop("_warnings", []) or [])
        if graph.pop("_turbo_skipped", False) and not notes:
            notes.append(TURBO_SKIPPED_NOTE)
        for w in notes:
            if w not in warnings:
                warnings.append(w)
        lv.attach_chain(graph, arch, clips, k, job_id, manifest["method"], m1, ref_frames)
        got = int(graph["110" if is_cs else "136"]["inputs"]["frames" if is_cs else "length"])
        if got != clip["frames"]:
            raise RuntimeError(f"Clip {k + 1}: il grafo produce {got} frame invece di {clip['frames']}")

        info = _resolved_info(graph, is_cs, warnings)
        info.update({"clip_frames": clip["frames"], "frames": manifest["total_frames"], "clips": len(clips),
                     "chain_method": manifest["method"], "final_prompt": clips[0]["prompt"]})
        job["overrides"] = {**(job.get("overrides") or {}), "_resolved": info}
        await job_store.update_job(job_id, {"overrides": job["overrides"]})
        if warnings:
            job["note"] = " | ".join(warnings)

        (store.root / "clips").mkdir(parents=True, exist_ok=True)
        state.update(current=k, started=time.time(), node="", sampled=False)
        announce()
        history = await _execute_graph(graph, on_progress)
        if job["status"] == "cancelled":
            return None
        latent = store.path(clip["latent"])
        if not latent.is_file():
            raise RuntimeError(f"Clip {k + 1}: latente non salvato")
        os.replace(_saved_video(history, "121" if is_cs else "149"), store.path(clip["video"]))
        for left in (store.root / "clips").glob(f"tmp_{k + 1:03d}*"):
            left.unlink(missing_ok=True)      # miniatura PNG scritta da VideoHelperSuite
        clip["status"], clip["seconds"] = "completed", round(time.time() - state["started"], 1)
        store.save(manifest)
        state["current"] = None
        announce()

    if job["status"] == "cancelled":
        return None
    state.update(phase="assemble", current=None, node="")
    announce()
    try:
        # il decoder lavora meglio con la VRAM libera dal modello di generazione
        await comfy_client.unload_models_and_free_vram()
    except Exception:
        pass
    first = builder.build(clips[0]["prompt"], *lv.clip_inputs(overrides, images, clips, 0, arch, int(clips[0]["seed"])))
    vae_nodes = ("102", "103") if is_cs else ("119", "120")
    tmp_name = f"{lv.rel_dir(job_id)}/final_new.mp4"
    history = await _execute_graph(
        lv.build_assemble_graph(
            clips, job_id, first[vae_nodes[0]]["inputs"]["vae_name"], first[vae_nodes[1]]["inputs"]["vae_name"],
            tmp_name, not is_cs, cfg.long_video.crf, cfg.long_video.audio_crossfade_ms,
        ),
        on_progress,
    )
    if job["status"] == "cancelled":
        return None
    produced = _saved_video(history, lv.NODE_ASSEMBLE)
    _finish_chain_final(store, job_id, out_dir)
    final = out_dir / f"{job_id}_original.mp4"
    os.replace(produced, final)
    # i fotogrammi di anteprima estratti da una versione precedente non valgono piu'
    shutil.rmtree(_job_frames_dir(job_id), ignore_errors=True)
    manifest["final"] = {
        "file": final.name,
        "created_at": time.time(),
        "seams": history.get("outputs", {}).get(lv.NODE_ASSEMBLE, {}).get("h3_seams") or [],
    }
    store.save(manifest)
    state["phase"] = "done"
    refresh_chain()
    job["postprocessed_video_path"] = job["postprocessed_url"] = None
    await job_store.update_job(job_id, {"postprocessed_video_path": None})
    return final


async def _complete_job(job_id: str, job: dict, orig_path: Path, build_overrides: Dict[str, Any]) -> None:
    """Chiude il job con il video originale, poi esegue Pass 2 e webhook se richiesti."""
    upscale_mode = str(build_overrides.get("upscale_mode") or "none").strip().lower()
    rife_mode = str(build_overrides.get("rife_mode") or "none").strip().lower()
    wants_pp = upscale_mode != "none" or rife_mode != "none"

    job["status"] = "completed"
    job["progress_pct"] = 100.0
    job["output_filename"] = orig_path.name
    job["output_subfolder"] = ""
    job["output_url"] = f"/api/v1/outputs/{orig_path.name}"
    job["output_video_path"] = str(orig_path)
    job["postprocess_config"] = {"upscale_mode": upscale_mode, "rife_mode": rife_mode}
    job["postprocess_status"] = "pending" if wants_pp else "none"
    _set_finished_at(job)
    hub.broadcast_sync({"type": "job_update", "job": job})
    await job_store.update_job(
        job_id,
        {
            "status": "completed",
            "progress_pct": 100.0,
            "output_filename": orig_path.name,
            "output_url": job["output_url"],
            "output_video_path": str(orig_path),
            "postprocess_config": job["postprocess_config"],
            "postprocess_status": job["postprocess_status"],
        },
    )

    if lv.is_extended(job.get("overrides")) and not config_store.data.long_video.keep_parts:
        _chain_store(job_id).delete_parts()
        job.pop("chain", None)

    if wants_pp and orig_path.is_file():
        job["status"] = "upscaling"
        await job_store.update_job(job_id, {"status": "upscaling"})
        hub.broadcast_sync({"type": "job_update", "job": job})
        try:
            await _run_postprocess_pass(job_id, job, upscale_mode, rife_mode)
        finally:
            job["status"] = "completed"
            await job_store.update_job(job_id, {"status": "completed"})
            hub.broadcast_sync({"type": "job_update", "job": job})

    if job.get("webhook_url"):
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                await client.post(job["webhook_url"], json=job)
        except Exception as exc:
            print(f"[WARN] webhook fallito: {exc}")


async def queue_worker():
    """Worker FIFO single-GPU: un job (o Pass 2 upscaling) alla volta, con persistenza su SQLite."""
    while True:
        item = await JOB_QUEUE.get()
        if isinstance(item, dict) and item.get("type") == "postprocess":
            job_id = str(item["job_id"])
            job = JOBS.get(job_id) or await job_store.get_job(job_id)
            if not job or job.get("status") in {"cancelled", "completed"} and job.get("postprocess_status") in {"failed", "cancelled", "completed"}:
                JOB_QUEUE.task_done()
                continue
            JOBS[job_id] = job
            try:
                job["status"] = "upscaling"
                hub.broadcast_sync({"type": "job_update", "job": job})
                await job_store.update_job(job_id, {"status": "upscaling"})
                await _run_postprocess_pass(
                    job_id,
                    job,
                    str(item.get("upscale_mode") or "fast_2x"),
                    str(item.get("rife_mode") or "2x_48fps"),
                )
            finally:
                job["status"] = "completed"
                await job_store.update_job(job_id, {"status": "completed"})
                hub.broadcast_sync({"type": "job_update", "job": job})
                JOB_QUEUE.task_done()
            continue

        job_id = str(item)
        job = JOBS.get(job_id)
        if not job or job["status"] != "queued":
            # annullato, oppure doppione rimasto in coda dopo annulla + riprendi
            JOB_QUEUE.task_done()
            continue

        try:
            job["status"] = "running"
            job["started_at"] = time.time()
            hub.broadcast_sync({"type": "job_update", "job": job})
            await job_store.update_job(job_id, {"status": "running"})

            if supervisor.status != "ready":
                await supervisor.start()
            if job["status"] == "cancelled":
                _set_finished_at(job)
                await job_store.update_job(job_id, {"status": "cancelled"})
                continue

            AssetLinker(config_store.data).sync_all_assets()
            base_tpl = json.loads(TEMPLATE_PATH.read_text(encoding="utf-8"))
            builder = H3WorkflowBuilder(base_tpl, config_store.data)
            build_overrides = dict(job.get("overrides") or {})
            build_overrides["effective_vram_gb"] = _effective_vram_gb()
            _add_source_frames(build_overrides)
            prompt_text = job["prompt"]
            chain_plan = None
            if lv.is_extended(build_overrides):
                has_chain = _chain_store(job_id).load() is not None
                if not has_chain:
                    chain_plan = lv.plan_for_job(config_store.data, build_overrides["effective_vram_gb"], build_overrides)
                if has_chain or len(chain_plan["clips"]) > 1:
                    orig_path = await _run_extended_job(job_id, job, builder, build_overrides, chain_plan)
                    if orig_path is None:
                        _set_finished_at(job)
                        hub.broadcast_sync({"type": "job_update", "job": job})
                        continue
                    await _complete_job(job_id, job, orig_path, build_overrides)
                    continue
                # Basta una clip: si usa il percorso normale con la durata richiesta
                prompt_text = lv.prompts_for_job(prompt_text, build_overrides, chain_plan["clips"])[0]
                build_overrides["duration_mode"] = "custom"
                if build_overrides.get("arch_mode") == "char_swap":
                    build_overrides["frames"] = chain_plan["clips"][0]["frames"]
                else:
                    build_overrides["duration_sec"] = chain_plan["clips"][0]["frames"] / lv.FPS
            graph = builder.build(prompt_text, job["staged_images"], build_overrides)
            turbo_skipped = bool(graph.pop("_turbo_skipped", False))
            wf_warnings = list(graph.pop("_warnings", []) or [])
            job["overrides"] = dict(job.get("overrides") or {})
            is_char_swap = build_overrides.get("arch_mode") == "char_swap"
            job["overrides"]["_resolved"] = _resolved_info(graph, is_char_swap, wf_warnings)
            await job_store.update_job(job_id, {"overrides": job["overrides"]})
            if wf_warnings:
                job["note"] = " | ".join(wf_warnings)
            elif turbo_skipped:
                job["note"] = TURBO_SKIPPED_NOTE
            hub.broadcast_sync({"type": "job_update", "job": job})

            on_progress = _progress_callback(job_id, job, "char_swap" if is_char_swap else "ref2va")

            if job["status"] == "cancelled":
                _set_finished_at(job)
                await job_store.update_job(job_id, {"status": "cancelled"})
                continue
            history = await _execute_graph(graph, on_progress)
            # Se l'utente ha annullato durante l'esecuzione, non estrarre output
            if job["status"] == "cancelled":
                _set_finished_at(job)
                hub.broadcast_sync({"type": "job_update", "job": job})
                continue
            src_video_file = _saved_video(history, "121" if is_char_swap else "149")
            orig_path = Path(config_store.data.paths.output_dir) / f"{job_id}_original.mp4"
            if src_video_file.is_file() and src_video_file.resolve() != orig_path.resolve():
                shutil.copy2(src_video_file, orig_path)
            else:
                orig_path = src_video_file
            await _complete_job(job_id, job, orig_path, build_overrides)

        except asyncio.CancelledError:
            if job["status"] == "cancelled":
                job["error"] = None
                _set_finished_at(job)
                hub.broadcast_sync({"type": "job_update", "job": job})
                await job_store.update_job(job_id, {"status": "cancelled"})
            else:
                raise
        except Exception as exc:
            # Un annullamento esplicito non deve essere marcato come errore
            if job["status"] == "cancelled":
                job["error"] = None
                _set_finished_at(job)
                hub.broadcast_sync({"type": "job_update", "job": job})
                await job_store.update_job(job_id, {"status": "cancelled"})
            else:
                err_text = str(exc)
                low = err_text.lower()
                # Errori CUDA "sticky" o tensori non finiti/corrotti: il contesto
                # GPU va riavviato prima di processare i job successivi.
                cuda_sticky = (
                    "illegal memory access" in low
                    or "sticky error" in low
                    or "cuda_error_illegal_address" in low
                    or "h3 integrity guard" in low
                    or "avcodec_send_frame" in low
                    or (backend_of(config_store.data) == BACKEND_XPU and is_xpu_fatal_error(low))
                )
                if cuda_sticky:
                    err_text += (
                        "\n\n[H3 Studio] Errore CUDA o integrità tensori rilevato: il motore "
                        "viene riavviato automaticamente per ripristinare uno stato VRAM pulito."
                    )
                job["status"] = "failed"
                job["error"] = err_text
                _set_finished_at(job)
                hub.broadcast_sync({"type": "job_update", "job": job})
                await job_store.update_job(
                    job_id, {"status": "failed", "error": err_text}
                )
                if cuda_sticky:
                    try:
                        await supervisor.restart()
                    except Exception as restart_exc:
                        print(f"[WARN] riavvio motore dopo errore CUDA fallito: {restart_exc}")
        finally:
            JOB_QUEUE.task_done()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await job_store.initialize()
    stale = await job_store.mark_stale_running()
    if stale:
        print(f"[WARN] {stale} job rimasti in esecuzione al riavvio marcati 'interrupted'")
    worker_task = asyncio.create_task(queue_worker())
    telemetry_task = telemetry.start(hub.broadcast_sync)
    if os.environ.get("H3_SKIP_ENGINE_BOOT") != "1" and config_store.data.setup_completed and config_store.data.engine.auto_start_on_boot:
        # Il motore carica decine di GB di pesi: avviarlo in background,
        # altrimenti bloccherebbe il boot del server (health/UI non
        # risponderebbero per minuti — finestra nera).
        async def _boot_engine_bg():
            try:
                AssetLinker(config_store.data).sync_all_assets()
                await supervisor.start()
            except Exception as exc:
                print(f"[WARN] Auto-start motore fallito: {exc}")

        asyncio.create_task(_boot_engine_bg())
    yield
    worker_task.cancel()
    telemetry.stop()
    await supervisor.stop_async_safe()


app = FastAPI(title="MiniMax H3 Studio & API Server", version=get_current_version(), lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(HTTPException)
async def _localized_http_exception(request: Request, exc: HTTPException):
    """Messaggi in inglese se la UI è in inglese (header X-UI-Lang), altrimenti invariati."""
    if (request.headers.get("x-ui-lang") or "").lower() == "en":
        exc = HTTPException(status_code=exc.status_code, detail=translate_detail(exc.detail), headers=exc.headers)
    return await http_exception_handler(request, exc)


# ------------------------------------------------------------------ schemi

class RefImageInput(BaseModel):
    data: Optional[str] = None          # Base64 ("data:image/png;base64,..." o raw)
    url: Optional[str] = None           # URL HTTP/HTTPS raggiungibile dal server
    local_path: Optional[str] = None    # Percorso locale sul server


class GenerateRequest(BaseModel):
    prompt: str
    ref_images: List[RefImageInput] = Field(default_factory=list, max_length=9)
    overrides: Dict[str, Any] = Field(default_factory=dict)
    webhook_url: Optional[str] = None
    project_id: Optional[str] = None
    # Usato solo come fallback quando il progetto non è più su disco.
    project_name: Optional[str] = None


class AssetUpdateRequest(BaseModel):
    slot: str
    path: str


class DownloadAssetRequest(BaseModel):
    slot: str
    url: str
    target_path: str
    sha256: str = ""


# ------------------------------------------------------------------ helper

def _decode_ref_b64(raw: str, idx: int) -> bytes:
    """Decodifica base64 (anche da dataURL) con errore HTTP 400 pulito."""
    import binascii

    raw = (raw or "").strip()
    if raw.startswith("data:"):
        raw = raw.split(",", 1)[-1]
    raw += "=" * (-len(raw) % 4)
    try:
        return base64.b64decode(raw)
    except (binascii.Error, ValueError):
        raise HTTPException(
            status_code=400,
            detail=f"Reference #{idx + 1}: dati base64 non validi o immagine corrotta",
        )


def _ext_for(data: bytes) -> str:
    """Estensione reale dal magic number (LoadImage accetta png/jpg/webp)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return "png"


async def _stage_reference_images(refs: List[RefImageInput]) -> List[str]:
    """Porta ogni reference in data/inputs/ e ritorna i nomi file per il grafo."""
    staging_dir = Path(config_store.data.paths.input_staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    filenames = []

    for idx, ref in enumerate(refs):
        if ref.data:
            payload = _decode_ref_b64(ref.data, idx)
            ext = _ext_for(payload)
        elif ref.url:
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.get(ref.url)
                r.raise_for_status()
                payload = r.content
                ext = _ext_for(payload)
        elif ref.local_path:
            payload = None
            ext = Path(ref.local_path).suffix.lstrip(".") or "png"
        else:
            raise HTTPException(
                status_code=400, detail=f"Reference #{idx+1} priva di data, url o local_path"
            )
        fname = f"ref_{uuid.uuid4().hex}_{idx}.{ext}"
        dst = staging_dir / fname
        if payload is not None:
            dst.write_bytes(payload)
        else:
            shutil.copy2(ref.local_path, dst)
        filenames.append(fname)
    return filenames


def _resolve_project_snapshot(
    project_id: Optional[str], project_name: Optional[str]
) -> tuple[Optional[str], Optional[str]]:
    """Risolve il progetto attivo e ne conserva uno snapshot del nome.

    Il nome viene letto dal ``ProjectStore`` al momento del lancio.  Se il
    progetto è stato eliminato, un nome fornito dal client può essere usato
    come fallback solo dopo aver validato l'identificativo e il nome.
    """
    if not project_id:
        return None, None
    pid = str(project_id).strip()
    if not _PROJECT_ID_RE.fullmatch(pid):
        raise HTTPException(status_code=400, detail="ID progetto non valido")
    try:
        project = project_store.get_project(pid)
    except FileNotFoundError:
        snapshot = str(project_name or "").strip()
        if not snapshot:
            raise HTTPException(status_code=404, detail="Progetto non trovato")
        return pid, snapshot[:120]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    snapshot = str(project.get("name") or pid).strip()[:120]
    return pid, snapshot or pid


async def _create_job(
    prompt: str,
    staged: List[str],
    overrides: dict,
    webhook_url: Optional[str],
    project_id: Optional[str] = None,
    project_name: Optional[str] = None,
) -> dict:
    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id,
        "status": "queued",
        "progress_pct": 0.0,
        "step": 0,
        "total_steps": 0,
        "prompt": prompt,
        "staged_images": staged,
        "overrides": overrides,
        "webhook_url": webhook_url,
        "output_url": None,
        "output_filename": None,
        "error": None,
        "created_at": time.time(),
        "project_id": project_id,
        "project_name": project_name,
        "finished_at": None,
    }
    JOBS[job_id] = job
    await job_store.create_job(job)
    return job


def _check_extended_request(overrides: Dict[str, Any]) -> None:
    """Rifiuta subito (400) una durata estesa impossibile, invece di farla fallire in coda."""
    if not lv.is_extended(overrides):
        return
    probe = dict(overrides)
    _add_source_frames(probe)
    try:
        lv.plan_for_job(config_store.data, _effective_vram_gb(), probe)
    except (lv.LongVideoError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))


async def _await_job_terminal(job_id: str, timeout_sec: float) -> dict:
    """Attende lo stato terminale di un job (per /generate/sync)."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        job = JOBS.get(job_id)
        if job and job["status"] in TERMINAL_JOB_STATES:
            return job
        await asyncio.sleep(0.5)
    raise HTTPException(status_code=504, detail="Timeout attesa completamento job")


# ------------------------------------------------------- endpoint: engine

@app.get("/api/v1/engine/status", dependencies=[Depends(verify_api_key)])
async def engine_status():
    return {
        "engine_status": supervisor.status,
        "pid": supervisor.process.pid if supervisor.process else None,
        "uptime_sec": supervisor.uptime_sec,
        "setup_completed": config_store.data.setup_completed,
        "queue_size": JOB_QUEUE.qsize(),
        "telemetry": get_hardware_telemetry(),
    }


@app.post("/api/v1/engine/start", dependencies=[Depends(verify_api_key)])
async def engine_start():
    AssetLinker(config_store.data).sync_all_assets()
    result = await supervisor.start()
    # Smoke test: verifica che i nodi richiesti siano registrati nel motore
    try:
        nodes_ok = await comfy_client.verify_required_nodes()
        missing = [n for n, ok in nodes_ok.items() if not ok]
        result["required_nodes"] = nodes_ok
        if missing:
            hub.broadcast_sync({"type": "engine_log", "line": f"[WARN] nodi mancanti: {missing}"})
    except Exception as exc:
        result["required_nodes"] = {"error": str(exc)}
    return result


@app.post("/api/v1/engine/stop", dependencies=[Depends(verify_api_key)])
async def engine_stop():
    return await supervisor.stop()


@app.post("/api/v1/engine/restart", dependencies=[Depends(verify_api_key)])
async def engine_restart():
    AssetLinker(config_store.data).sync_all_assets()
    return await supervisor.restart()


@app.post("/api/v1/models/unload", dependencies=[Depends(verify_api_key)])
async def models_unload():
    return await comfy_client.unload_models_and_free_vram()


@app.post("/api/v1/models/preload", dependencies=[Depends(verify_api_key)])
async def models_preload():
    return {
        "status": "unsupported",
        "detail": "Preload disabilitato: ComfyUI /prompt richiede un nodo output valido.",
    }


# --------------------------------------------------- endpoint: asset modello

@app.get("/api/v1/models/assets", dependencies=[Depends(verify_api_key)])
async def list_model_assets():
    return AssetLinker(config_store.data).sync_all_assets()


VALID_ASSET_SLOTS = set(SLOT_TO_COMFY_SUBDIR.keys())


@app.put("/api/v1/models/assets", dependencies=[Depends(verify_api_key)])
async def update_single_model_asset(payload: Dict[str, Any]):
    if "slot" in payload and "path" in payload:
        updates = {str(payload["slot"]): str(payload["path"])}
    else:
        updates = {str(k): str(v) for k, v in payload.items() if v}
    if not updates:
        raise HTTPException(status_code=400, detail="Nessuno slot specificato")
    patch_assets: Dict[str, Dict[str, str]] = {}
    for slot, raw_path in updates.items():
        if slot not in VALID_ASSET_SLOTS:
            raise HTTPException(status_code=400, detail=f"Slot non valido: {slot}")
        p = Path(raw_path)
        valid, msg = validate_model_header(p)
        if not valid:
            raise HTTPException(status_code=400, detail=f"File non valido per '{slot}': {msg}")
        patch_assets[slot] = {"path": str(p)}
    config_store.patch({"model_assets": patch_assets})
    return AssetLinker(config_store.data).sync_all_assets()


@app.post("/api/v1/models/download", dependencies=[Depends(verify_api_key)])
async def trigger_model_download(req: DownloadAssetRequest):
    task_id = f"dl_{req.slot}_{uuid.uuid4().hex[:6]}"
    target = Path(req.target_path)
    downloader.temp_dir = Path(config_store.data.paths.temp_download_dir)

    async def _run():
        state = await downloader.download_file(
            task_id, req.slot, req.url, target, expected_sha256=req.sha256
        )
        # Persiste lo stato finale nello storico download (SQLite)
        await job_store.upsert_download(state.to_dict())

    asyncio.create_task(_run())
    return {"task_id": task_id, "status": "started", "target_path": str(target)}


@app.get("/api/v1/models/downloads", dependencies=[Depends(verify_api_key)])
async def list_model_downloads():
    """Elenco download attivi e recenti in memoria."""
    return {"downloads": downloader.list_tasks()}


# ------------------------------------------------------ endpoint: generazione

@app.post("/api/v1/generate", status_code=202, dependencies=[Depends(verify_api_key)])
async def generate_video_async(request: Request):
    """Accetta JSON o multipart/form-data (campo `payload` JSON + file ref_images)."""
    content_type = request.headers.get("content-type", "")

    if "multipart/form-data" in content_type:
        form = await request.form()
        payload = json.loads(form.get("payload", "{}"))
        req = GenerateRequest(**{k: v for k, v in payload.items() if k != "ref_images"})
        staged_extra: List[RefImageInput] = []
        staging_dir = Path(config_store.data.paths.input_staging_dir)
        staging_dir.mkdir(parents=True, exist_ok=True)
        for key in sorted(form.keys()):
            if key.startswith("ref_images"):
                upload = form[key]
                if isinstance(upload, UploadFile):
                    dst = staging_dir / f"ref_{uuid.uuid4().hex}_{len(staged_extra)}.png"
                    dst.write_bytes(await upload.read())
                    staged_extra.append(RefImageInput(local_path=str(dst)))
        if staged_extra:
            req = req.model_copy(update={"ref_images": staged_extra})
    else:
        body = await request.json()
        req = GenerateRequest(**body)

    _check_extended_request(req.overrides)
    project_id, project_name = _resolve_project_snapshot(req.project_id, req.project_name)
    staged = await _stage_reference_images(req.ref_images)
    job = await _create_job(
        req.prompt,
        staged,
        req.overrides,
        req.webhook_url,
        project_id=project_id,
        project_name=project_name,
    )
    await JOB_QUEUE.put(job["job_id"])
    hub.broadcast_sync({"type": "job_update", "job": job})
    return {
        "job_id": job["job_id"],
        "status": "queued",
        "queue_position": JOB_QUEUE.qsize(),
    }


@app.post("/api/v1/generate/sync", dependencies=[Depends(verify_api_key)])
async def generate_video_sync(
    request: Request, accept: Optional[str] = Header(default=None, alias="Accept")
):
    """Esegue un job attendendo il completamento (payload JSON o stream MP4)."""
    content_type = request.headers.get("content-type", "")
    if "multipart/form-data" in content_type:
        form = await request.form()
        payload = json.loads(form.get("payload", "{}"))
        req = GenerateRequest(**{k: v for k, v in payload.items() if k != "ref_images"})
        staged_extra = []
        for key, value in form.multi_items():
            if key.startswith("ref_images") and hasattr(value, "read"):
                raw = await value.read()
                staged_extra.append(
                    RefImageInput(data=base64.b64encode(raw).decode("ascii"))
                )
        if staged_extra:
            req = req.model_copy(update={"ref_images": staged_extra})
    else:
        body = await request.json()
        req = GenerateRequest(**body)

    _check_extended_request(req.overrides)
    project_id, project_name = _resolve_project_snapshot(req.project_id, req.project_name)
    staged = await _stage_reference_images(req.ref_images)
    job = await _create_job(
        req.prompt,
        staged,
        req.overrides,
        req.webhook_url,
        project_id=project_id,
        project_name=project_name,
    )
    await JOB_QUEUE.put(job["job_id"])

    default_timeout = SYNC_LONG_VIDEO_TIMEOUT_SEC if lv.is_extended(req.overrides) else SYNC_JOB_TIMEOUT_SEC
    timeout_sec = float(req.overrides.get("sync_timeout_sec", default_timeout))
    final_job = await _await_job_terminal(job["job_id"], timeout_sec)

    if final_job["status"] != "completed":
        raise HTTPException(
            status_code=502,
            detail={"job": final_job},
        )

    wants_video = accept and "video/mp4" in accept
    output_dir = Path(config_store.data.paths.output_dir)
    subfolder = final_job.get("output_subfolder") or ""
    video_path = (output_dir / subfolder / final_job["output_filename"]) if subfolder else (output_dir / final_job["output_filename"])
    if wants_video and video_path.exists():
        return FileResponse(video_path, media_type="video/mp4", filename=video_path.name)
    return final_job


@app.get("/api/v1/queue", dependencies=[Depends(verify_api_key)])
async def get_queue():
    """Coda attiva (queued + running + upscaling) in ordine di esecuzione."""
    active = [j for j in JOBS.values() if j["status"] in ("queued", "running", "upscaling")]
    active.sort(key=lambda j: j.get("created_at", 0))
    for pos, job in enumerate(active, start=1):
        job["queue_position"] = pos
    return {"count": len(active), "queue": active}


@app.get("/api/v1/jobs", dependencies=[Depends(verify_api_key)])
async def list_jobs(status: Optional[str] = None, limit: int = 50, offset: int = 0):
    """Storico persistente (SQLite) con overlay dei job live della sessione."""
    stored = await job_store.list_jobs(status=status, limit=limit, offset=offset)
    # Overlay: i job live della sessione corrente hanno precedenza sullo storico
    merged_jobs = []
    for job in stored["jobs"]:
        live = JOBS.get(job["job_id"])
        if live:
            merged_jobs.append({**job, **{k: v for k, v in live.items() if v is not None}})
        else:
            merged_jobs.append(job)
    stored["jobs"] = merged_jobs
    return stored


@app.get("/api/v1/jobs/{job_id}", dependencies=[Depends(verify_api_key)])
async def get_job(job_id: str):
    if job_id in JOBS:
        return JOBS[job_id]
    stored = await job_store.get_job(job_id)
    if not stored:
        raise HTTPException(status_code=404, detail="Job non trovato")
    return stored


def _job_frames_dir(job_id: str) -> Path:
    import re
    safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", job_id or "")
    if not safe_id:
        raise HTTPException(status_code=400, detail="ID job non valido")
    return Path(config_store.data.paths.install_dir) / "data" / "frames" / safe_id


def _list_job_frames(job_id: str) -> list[dict]:
    fdir = _job_frames_dir(job_id)
    out = []
    for key in ("first", "mid", "last"):
        if (fdir / f"{key}.png").is_file():
            out.append({"key": key, "url": f"/api/v1/jobs/{job_id}/frames/{key}.png"})
    return out


@app.get("/api/v1/jobs/{job_id}/frames", dependencies=[Depends(verify_api_key)])
async def get_job_frames(job_id: str):
    return {"frames": _list_job_frames(job_id)}


@app.post("/api/v1/jobs/{job_id}/extract-frames", dependencies=[Depends(verify_api_key)])
async def extract_job_frames(job_id: str):
    import subprocess
    job = await job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job non trovato")
    existing = _list_job_frames(job_id)
    if len(existing) == 3:
        return {"frames": existing}
    out_dir = Path(config_store.data.paths.output_dir)
    out_url = str(job.get("output_url") or "")
    out_name = str(job.get("output_filename") or "")
    candidates = []
    if out_url.startswith("/api/v1/outputs/"):
        rel = out_url[len("/api/v1/outputs/"):].lstrip("/")
        if rel and ".." not in rel.split("/"):
            candidates.append(out_dir / rel)
    if out_name:
        candidates.append(out_dir / out_name)
        candidates.append(out_dir / "minimax_h3" / out_name)
    video_path = next((p for p in candidates if p.is_file()), None)
    if not video_path:
        raise HTTPException(status_code=404, detail="File video non trovato su disco")

    fdir = _job_frames_dir(job_id)
    fdir.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin = shutil.which("ffmpeg")
    if not ffmpeg_bin:
        raise HTTPException(status_code=500, detail="ffmpeg non trovato nel sistema")

    dur = float((job.get("overrides") or {}).get("duration_sec") or 5.0)
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin:
        try:
            pr = subprocess.run(
                [ffprobe_bin, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(video_path)],
                capture_output=True, text=True, timeout=10
            )
            if pr.returncode == 0 and pr.stdout.strip():
                dur = float(pr.stdout.strip())
        except Exception:
            pass

    cmds = [
        [ffmpeg_bin, "-y", "-i", str(video_path), "-vframes", "1", str(fdir / "first.png")],
        [ffmpeg_bin, "-y", "-ss", f"{max(0.0, dur / 2.0):.3f}", "-i", str(video_path), "-vframes", "1", str(fdir / "mid.png")],
        [ffmpeg_bin, "-y", "-sseof", "-0.1", "-i", str(video_path), "-vframes", "1", "-update", "1", str(fdir / "last.png")],
    ]
    for cmd in cmds:
        subprocess.run(cmd, capture_output=True, timeout=30)

    frames = _list_job_frames(job_id)
    if not frames:
        raise HTTPException(status_code=500, detail="Estrazione frame fallita")
    return {"frames": frames}


@app.get("/api/v1/jobs/{job_id}/frames/{frame_name}")
async def serve_job_frame(job_id: str, frame_name: str):
    if frame_name not in {"first.png", "mid.png", "last.png"}:
        raise HTTPException(status_code=404, detail="Frame non valido")
    target = _job_frames_dir(job_id) / frame_name
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Frame non trovato")
    return FileResponse(target, media_type="image/png")


@app.delete("/api/v1/jobs/{job_id}", dependencies=[Depends(verify_api_key)])
async def cancel_job(job_id: str):
    """Annulla i job attivi oppure elimina definitivamente quelli terminali."""
    job = JOBS.get(job_id) or await job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job non trovato")
    if job["status"] in {"queued", "running", "upscaling"}:
        was_upscaling = job["status"] == "upscaling"
        was_running = job["status"] in {"running", "upscaling"}
        if was_upscaling:
            job["postprocess_status"] = "failed"
            job["status"] = "completed"
            await job_store.update_job(job_id, {"status": "completed", "postprocess_status": "failed"})
        else:
            job["status"] = "cancelled"
            _set_finished_at(job)
            await job_store.update_job(job_id, {"status": "cancelled"})
        hub.broadcast_sync({"type": "job_update", "job": job})
        if was_running:
            try:
                await comfy_client.interrupt_current_execution()
            except Exception:
                pass
            if CURRENT_EXEC_TASK is not None and not CURRENT_EXEC_TASK.done():
                CURRENT_EXEC_TASK.cancel()
        return job
    JOBS.pop(job_id, None)
    await job_store.delete_job(job_id)
    return {"job_id": job_id, "deleted": True}


def _serve_output(filename: str, subfolder: str = "") -> FileResponse:
    """FileResponse per un output, con supporto sottocartella (es. minimax_h3)."""
    base = Path(config_store.data.paths.output_dir).resolve()
    candidate = (base / subfolder / Path(filename).name) if subfolder else (base / Path(filename).name)
    candidate = candidate.resolve()
    if not str(candidate).startswith(str(base)) or not candidate.exists():
        raise HTTPException(status_code=404, detail="Video non trovato")
    return FileResponse(candidate, media_type="video/mp4", filename=candidate.name)


@app.get("/api/v1/inputs/{filename}")
async def serve_staged_input(filename: str):
    """Immagine di riferimento già caricata (per anteprima/ricarica job)."""
    base = Path(config_store.data.paths.input_staging_dir).resolve()
    candidate = (base / Path(filename).name).resolve()
    if not str(candidate).startswith(str(base)) or not candidate.exists():
        raise HTTPException(status_code=404, detail="Immagine non trovata")
    return FileResponse(candidate)


def _probe_video_stats(video_path: Path) -> Dict[str, Any]:
    """Legge fps, durata e numero frame del video sorgente (ffprobe o av)."""
    import subprocess
    fps = 24.0
    duration_sec = 0.0
    ffprobe_bin = shutil.which("ffprobe")
    if ffprobe_bin:
        try:
            pr = subprocess.run(
                [
                    ffprobe_bin, "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=r_frame_rate,duration:format=duration",
                    "-of", "json", str(video_path),
                ],
                capture_output=True, text=True, timeout=10,
            )
            if pr.returncode == 0 and pr.stdout.strip():
                info = json.loads(pr.stdout)
                streams = info.get("streams") or []
                fmt = info.get("format") or {}
                if streams:
                    rate = str(streams[0].get("r_frame_rate") or "24/1")
                    if "/" in rate:
                        a, b = rate.split("/", 1)
                        if float(b) > 0:
                            fps = float(a) / float(b)
                    else:
                        fps = float(rate)
                    duration_sec = float(streams[0].get("duration") or fmt.get("duration") or 0.0)
                elif fmt.get("duration"):
                    duration_sec = float(fmt["duration"])
        except Exception:
            pass
    if duration_sec <= 0.0:
        try:
            import av
            with av.open(str(video_path)) as container:
                vstream = container.streams.video[0]
                if vstream.average_rate:
                    fps = float(vstream.average_rate)
                if container.duration:
                    duration_sec = float(container.duration) / 1_000_000.0
        except Exception:
            pass
    # floor (non round): VHS_LoadVideo a 24 fps non restituisce mai piu' frame di quelli reali;
    # arrotondare per eccesso poteva chiedere 1 frame in piu' e far fallire RemakeConditioning.
    frames_24 = max(0, int(duration_sec * 24.0 + 1e-6))
    try:
        max_frames = compute_h3_char_swap_frames(frames_24, 345) if frames_24 >= 90 else 0
        valid_frames = compute_h3_char_swap_frames(frames_24, 124) if frames_24 >= 90 else 0
    except ValueError:
        max_frames = 0
        valid_frames = 0
    return {
        "fps": round(fps, 2),
        "duration_sec": round(duration_sec, 2),
        "frames_at_24fps": frames_24,
        "recommended_frames": valid_frames,
        "max_frames": max_frames,
    }


@app.post("/api/v1/staging/media", dependencies=[Depends(verify_api_key)])
async def upload_staging_media(kind: str = "video", file: UploadFile = File(...)):
    """Carica un video o un audio di riferimento (M3) nella cartella input del motore.

    Ref2VA accetta video di riferimento da 2 a 15 s a 24 fps; gli audio vengono passati
    come reference standalone (<Audio N>).
    """
    staging_dir = Path(config_store.data.paths.input_staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "").suffix.lower()
    video_ext = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
    audio_ext = {".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus"}
    if kind not in ("video", "audio"):
        raise HTTPException(status_code=400, detail="kind deve essere 'video' o 'audio'")
    allowed = video_ext if kind == "video" else audio_ext
    if ext not in allowed:
        raise HTTPException(status_code=400, detail=f"Formato {kind} non supportato: {ext or '?'}")
    fname = f"m3{kind[0]}_{uuid.uuid4().hex[:10]}{ext}"
    dst = staging_dir / fname
    dst.write_bytes(await file.read())
    info: Dict[str, Any] = {"filename": fname, "kind": kind}
    if kind == "video":
        stats = _probe_video_stats(dst)
        if 0 < stats["duration_sec"] < 2.0:
            dst.unlink(missing_ok=True)
            raise HTTPException(status_code=400, detail="Il video di riferimento deve durare almeno 2 secondi.")
        info.update(stats)
        if stats["duration_sec"] > 15.0:
            info["warning"] = "Video oltre 15 s: il motore usa solo i primi 15 s."
    return info


@app.post("/api/v1/staging/video", dependencies=[Depends(verify_api_key)])
async def upload_staging_video(file: UploadFile = File(...)):
    """Carica un video sorgente per Character Swap e ne calcola durata/frame validi 17n+5."""
    staging_dir = Path(config_store.data.paths.input_staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "source.mp4").suffix.lower() or ".mp4"
    if ext not in {".mp4", ".mov", ".webm", ".mkv", ".avi"}:
        raise HTTPException(status_code=400, detail=f"Formato video non supportato: {ext}")
    fname = f"srcvid_{uuid.uuid4().hex[:10]}{ext}"
    dst = staging_dir / fname
    dst.write_bytes(await file.read())
    stats = _probe_video_stats(dst)
    if stats["frames_at_24fps"] <= 0:
        dst.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail="Impossibile leggere la durata del video sorgente (file danneggiato o codec non supportato).",
        )
    if stats["frames_at_24fps"] < 90:
        dst.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail="Il video sorgente per Character Swap deve durare almeno 3.75 secondi (90 frame a 24 fps).",
        )
    return {
        "filename": fname,
        "url": f"/api/v1/inputs/{fname}",
        **stats,
    }


def _resolve_job_original_video(job: Dict[str, Any]) -> Optional[Path]:
    """Risolve il percorso su disco del video originale del Pass 1."""
    out_dir = Path(config_store.data.paths.output_dir)
    ovp = job.get("output_video_path")
    if ovp and Path(ovp).is_file():
        return Path(ovp)
    out_name = str(job.get("output_filename") or "")
    out_url = str(job.get("output_url") or "")
    candidates = []
    if out_url.startswith("/api/v1/outputs/"):
        rel = out_url[len("/api/v1/outputs/"):].lstrip("/")
        if rel and ".." not in rel.split("/"):
            candidates.append(out_dir / rel)
    if out_name:
        candidates.extend([out_dir / out_name, out_dir / "minimax_h3" / out_name])
    return next((p for p in candidates if p.is_file()), None)


async def _run_postprocess_pass(
    job_id: str,
    job: Dict[str, Any],
    upscale_mode: str,
    rife_mode: str,
) -> None:
    """Esegue il Pass 2 disaccoppiato (POST /free + Upscale/RIFE) preservando l'originale."""
    orig_path = _resolve_job_original_video(job)
    if not orig_path:
        raise FileNotFoundError("Video originale del Pass 1 non trovato su disco")

    job["postprocess_config"] = {"upscale_mode": upscale_mode, "rife_mode": rife_mode}
    job["postprocess_status"] = "running"
    job["postprocess_progress_pct"] = 2.0
    job["postprocess_stage_label"] = "Scaricamento VRAM e preparazione Pass 2..."
    job["node_label"] = "Fase 2/2: Scaricamento VRAM e avvio Post-Processing..."
    JOBS[job_id] = job
    hub.broadcast_sync({"type": "job_update", "job": job})
    await job_store.update_job(
        job_id,
        {
            "postprocess_config": job["postprocess_config"],
            "postprocess_status": "running",
        },
    )
    try:
        if supervisor.status != "ready":
            await supervisor.start()
        AssetLinker(config_store.data).sync_all_assets()
        try:
            await comfy_client.unload_models_and_free_vram()
        except Exception:
            pass

        staging_dir = Path(config_store.data.paths.input_staging_dir)
        staging_dir.mkdir(parents=True, exist_ok=True)
        pp_input_name = f"pp_{job_id}_{uuid.uuid4().hex[:6]}.mp4"
        shutil.copy2(orig_path, staging_dir / pp_input_name)

        pp_tpl_path = Path(__file__).parent / "templates" / "h3_postprocess_api.json"
        pp_tpl = json.loads(pp_tpl_path.read_text(encoding="utf-8"))
        # Un video lungo non sta tutto in RAM (il Pass 2 tiene i fotogrammi in memoria): si lavora a pezzi
        # e poi si accodano senza ricodifica. I video normali usano il grafo unico di sempre.
        total_frames = 0
        if lv.is_extended(job.get("overrides")):
            resolved = (job.get("overrides") or {}).get("_resolved") or {}
            total_frames = int(resolved.get("frames") or 0) if resolved.get("clips") else 0
        parts = lv.postprocess_chunks(total_frames) if total_frames > lv.PP_CHUNK_THRESHOLD else []

        def make_graph(prefix: str) -> Dict[str, Any]:
            return build_postprocess_graph(
                pp_tpl,
                input_video_filename=pp_input_name,
                upscale_mode=upscale_mode,
                rife_mode=rife_mode,
                filename_prefix=prefix,
            )

        has_up = upscale_mode != "none"
        has_rife = rife_mode != "none"
        if has_up and has_rife:
            ranges = {"200": (5.0, 12.0), "201": (12.0, 15.0), "202": (15.0, 55.0), "203": (55.0, 88.0), "205": (88.0, 90.0), "204": (90.0, 99.0)}
        elif has_up:
            ranges = {"200": (5.0, 12.0), "201": (12.0, 15.0), "202": (15.0, 90.0), "204": (90.0, 99.0)}
        else:
            ranges = {"200": (5.0, 12.0), "203": (12.0, 88.0), "205": (88.0, 90.0), "204": (90.0, 99.0)}
        labels = {
            "200": "Caricamento video sorgente",
            "201": "Caricamento modello Upscale",
            "202": "Upscale video 2x",
            "203": "Interpolazione framerate (RIFE)",
            "204": "Codifica e salvataggio MP4",
            "205": "Selezione frame 60 fps",
        }
        pp_state = {"node": "200", "part": 0}

        def overall(pct: float) -> float:
            """Percentuale del pezzo corrente riportata sull'intero video."""
            return round((pp_state["part"] * 100.0 + pct) / len(parts), 1) if parts else pct

        def on_pp_progress(p: dict):
            if p.get("node"):
                nid = str(p["node"])
                pp_state["node"] = nid
                start_pct = ranges.get(nid, (5.0, 95.0))[0]
                lbl = labels.get(nid, f"Post-Processing (nodo {nid})")
                if parts:
                    lbl += f" · parte {min(pp_state['part'] + 1, len(parts))}/{len(parts)}"
                job["postprocess_stage_label"] = lbl
                job["postprocess_progress_pct"] = max(float(job.get("postprocess_progress_pct") or 0.0), overall(start_pct))
                job["node_label"] = f"Pass 2 · {lbl}"
                job["progress_pct"] = job["postprocess_progress_pct"]
            elif "progress_pct" in p:
                nid = pp_state["node"]
                lo, hi = ranges.get(nid, (10.0, 95.0))
                local_pct = float(p.get("progress_pct") or 0.0)
                mapped = overall(round(lo + (hi - lo) * (local_pct / 100.0), 1))
                job["postprocess_progress_pct"] = mapped
                job["progress_pct"] = mapped
                job["step"] = int(p.get("step") or 0)
                job["total_steps"] = int(p.get("total_steps") or 0)
            hub.broadcast_sync({"type": "job_update", "job": job})

        out_dir = Path(config_store.data.paths.output_dir)
        if parts:
            pieces = []
            for i, part in enumerate(parts):
                pp_state["part"] = i
                piece_graph = lv.limit_postprocess_graph(
                    make_graph(""), part, rife_mode, f"{lv.rel_dir(job_id)}/pass2/part_{i + 1:03d}"
                )
                piece = _saved_video(await _execute_graph(piece_graph, on_pp_progress), "204")
                pieces.append(piece.resolve().relative_to(out_dir.resolve()).as_posix())
            history = await _execute_graph(
                lv.build_concat_graph(pieces, orig_path, out_dir, f"{lv.rel_dir(job_id)}/pass2/joined.mp4"), None
            )
            src_pp = _saved_video(history, lv.NODE_CONCAT)
        else:
            src_pp = _saved_video(await _execute_graph(make_graph(f"{job_id}_enhanced"), on_pp_progress), "204")
        enh_name = f"{job_id}_enhanced.mp4"
        enh_path = out_dir / enh_name
        if src_pp.is_file() and src_pp.resolve() != enh_path.resolve():
            shutil.copy2(src_pp, enh_path)
        else:
            enh_path = src_pp
            enh_name = src_pp.name
        if parts:
            shutil.rmtree(out_dir / lv.rel_dir(job_id) / "pass2", ignore_errors=True)

        job["postprocessed_video_path"] = str(enh_path)
        job["postprocessed_url"] = f"/api/v1/outputs/{enh_name}"
        job["postprocess_status"] = "completed"
        job["postprocess_progress_pct"] = 100.0
        job["postprocess_stage_label"] = "Post-Processing completato"
        job["progress_pct"] = 100.0
        job["node_label"] = "Post-Processing completato"
        hub.broadcast_sync({"type": "job_update", "job": job})
        await job_store.update_job(
            job_id,
            {
                "postprocessed_video_path": str(enh_path),
                "postprocess_status": "completed",
            },
        )
    except Exception as exc:
        job["postprocess_status"] = "failed"
        job["postprocess_error"] = str(exc)
        job["node_label"] = "Post-Processing fallito (originale salvo)"
        hub.broadcast_sync({"type": "job_update", "job": job})
        await job_store.update_job(job_id, {"postprocess_status": "failed"})
    except asyncio.CancelledError:
        # cancel_job ha gia' riportato il job a "completed"; senza questo ramo l'annullamento
        # usciva dal worker e la coda restava ferma fino al riavvio dell'app.
        if job.get("status") == "upscaling":
            raise
        job["postprocess_status"] = "failed"
        job["postprocess_error"] = "Post-Processing annullato"
        job["node_label"] = "Post-Processing annullato (originale salvo)"
        hub.broadcast_sync({"type": "job_update", "job": job})
        await job_store.update_job(job_id, {"postprocess_status": "failed"})


class PostprocessRequest(BaseModel):
    upscale_mode: str = "fast_2x"
    rife_mode: str = "2x_48fps"


@app.post("/api/v1/jobs/{job_id}/postprocess", status_code=202, dependencies=[Depends(verify_api_key)])
async def trigger_job_postprocess(job_id: str, req: PostprocessRequest):
    """Accoda il Pass 2 (Upscale + RIFE) nella coda GPU unica su un job dello Storico."""
    job = JOBS.get(job_id) or await job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job non trovato")
    if job.get("status") == "upscaling" or job.get("postprocess_status") in {"running", "pending"}:
        raise HTTPException(status_code=409, detail="Post-Processing già accodato o in corso per questo job")
    if req.upscale_mode == "none" and req.rife_mode == "none":
        raise HTTPException(status_code=400, detail="Seleziona almeno un filtro (Upscale o RIFE)")
    if not _resolve_job_original_video(job):
        raise HTTPException(status_code=404, detail="Video originale non trovato su disco")
    job["status"] = "upscaling"
    job["postprocess_config"] = {"upscale_mode": req.upscale_mode, "rife_mode": req.rife_mode}
    job["postprocess_status"] = "pending"
    job["postprocess_progress_pct"] = 0.0
    job["postprocess_stage_label"] = "In attesa nella coda GPU..."
    JOBS[job_id] = job
    await job_store.update_job(
        job_id,
        {"status": "upscaling", "postprocess_config": job["postprocess_config"], "postprocess_status": "pending"},
    )
    hub.broadcast_sync({"type": "job_update", "job": job})
    await JOB_QUEUE.put(
        {
            "type": "postprocess",
            "job_id": job_id,
            "upscale_mode": req.upscale_mode,
            "rife_mode": req.rife_mode,
        }
    )
    return {"job_id": job_id, "status": "upscaling", "postprocess_status": "pending", "queue_position": JOB_QUEUE.qsize()}


@app.delete("/api/v1/jobs/{job_id}/postprocess", dependencies=[Depends(verify_api_key)])
async def delete_job_postprocess(job_id: str):
    """Elimina solo il video post-processato (Pass 2), preservando l'originale per rigenerarlo."""
    job = JOBS.get(job_id) or await job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job non trovato")
    if job.get("status") == "upscaling" or job.get("postprocess_status") in {"running", "pending"}:
        raise HTTPException(status_code=409, detail="Post-Processing in corso: annullalo prima di eliminarlo")

    out_dir = Path(config_store.data.paths.output_dir).resolve()
    pp_path_raw = job.get("postprocessed_video_path")
    if pp_path_raw:
        cand = Path(pp_path_raw).resolve()
        if str(cand).startswith(str(out_dir)) and cand.is_file():
            cand.unlink(missing_ok=True)
    # Rimuovi anche eventuale default {job_id}_enhanced.mp4 nella cartella output
    def_enh = (out_dir / f"{job_id}_enhanced.mp4").resolve()
    if str(def_enh).startswith(str(out_dir)) and def_enh.is_file():
        def_enh.unlink(missing_ok=True)

    job["postprocessed_video_path"] = None
    job["postprocessed_url"] = None
    job["postprocess_status"] = "none"
    job["postprocess_config"] = {}
    job["postprocess_progress_pct"] = 0.0
    job["postprocess_stage_label"] = ""
    if job_id in JOBS:
        JOBS[job_id] = job
    await job_store.update_job(
        job_id,
        {
            "postprocessed_video_path": None,
            "postprocess_status": "none",
            "postprocess_config": {},
        },
    )
    hub.broadcast_sync({"type": "job_update", "job": job})
    return {"job_id": job_id, "deleted_postprocess": True}


@app.get("/api/v1/jobs/{job_id}/export", dependencies=[Depends(verify_api_key)])
async def export_job_zip(job_id: str):
    """Esporta lo ZIP del job includendo Originale, Post-Processato (se presente) e manifest.json."""
    job = JOBS.get(job_id) or await job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job non trovato")
    orig_path = _resolve_job_original_video(job)
    pp_path = Path(job["postprocessed_video_path"]) if job.get("postprocessed_video_path") else None

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        if orig_path and orig_path.is_file():
            zf.write(orig_path, arcname=f"{job_id}_original.mp4")
        if pp_path and pp_path.is_file():
            zf.write(pp_path, arcname=f"{job_id}_enhanced.mp4")
        if lv.is_extended(job.get("overrides")):
            store = _chain_store(job_id)
            for clip in sorted((store.root / "clips").glob("clip_*.mp4")):
                zf.write(clip, arcname=f"clips/{clip.name}", compress_type=zipfile.ZIP_STORED)
            if store.manifest_path.is_file():
                zf.write(store.manifest_path, arcname="long_video.json")
        manifest = {
            "job_id": job_id,
            "prompt": job.get("prompt", ""),
            "overrides": job.get("overrides", {}),
            "postprocess_config": job.get("postprocess_config", {}),
            "postprocess_status": job.get("postprocess_status", "none"),
            "files": {
                "original": f"{job_id}_original.mp4" if orig_path and orig_path.is_file() else None,
                "enhanced": f"{job_id}_enhanced.mp4" if pp_path and pp_path.is_file() else None,
            },
        }
        zf.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False))
    buf.seek(0)
    return Response(
        content=buf.read(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="mmh3s-{job_id}.zip"'},
    )


@app.post("/api/v1/jobs/{job_id}/rerun", status_code=202, dependencies=[Depends(verify_api_key)])
async def rerun_job(job_id: str):
    """Riesegue un job esistente (storico) creandone uno nuovo."""
    job = JOBS.get(job_id) or await job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job non trovato")
    staged = list(job.get("staged_images") or [])
    missing = [f for f in staged if not (Path(config_store.data.paths.input_staging_dir) / f).exists()]
    if missing:
        raise HTTPException(
            status_code=410,
            detail={"message": "Immagini di riferimento non più disponibili", "missing": missing},
        )
    clean_overrides = {k: v for k, v in (job.get("overrides") or {}).items() if k != "_resolved"}
    new_job = await _create_job(
        job.get("prompt", ""),
        staged,
        clean_overrides,
        job.get("webhook_url"),
        project_id=job.get("project_id"),
        project_name=job.get("project_name"),
    )
    await JOB_QUEUE.put(new_job["job_id"])
    hub.broadcast_sync({"type": "job_update", "job": new_job})
    return {"job_id": new_job["job_id"], "status": "queued", "source_job_id": job_id}


# ------------------------------------------------- endpoint: video lunghi

class ExtendedPlanRequest(BaseModel):
    prompt: str = ""
    overrides: Dict[str, Any] = Field(default_factory=dict)


class ResumeRequest(BaseModel):
    from_clip: Optional[int] = Field(default=None, ge=1)   # numero della clip da rigenerare (da 1)
    prompt: Optional[str] = None                           # nuovo prompt di quella clip
    seed: Optional[int] = None


@app.post("/api/v1/extended/plan", dependencies=[Depends(verify_api_key)])
async def plan_extended_video(req: ExtendedPlanRequest):
    """Anteprima della divisione in clip (durate, sovrapposizioni, prompt) senza generare nulla."""
    overrides = {**req.overrides, "duration_mode": "extended"}
    _add_source_frames(overrides)
    vram = _effective_vram_gb()
    try:
        plan = lv.plan_for_job(config_store.data, vram, overrides)
        prompts = lv.prompts_for_job(req.prompt, overrides, plan["clips"]) if req.prompt else []
    except (lv.LongVideoError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    for clip, prompt in zip(plan["clips"], prompts):
        clip["prompt"] = prompt
    megapixels = float(overrides.get("megapixels") or config_store.data.defaults.megapixels or 0.4)
    out_dir = Path(config_store.data.paths.output_dir)
    return {
        **plan,
        "effective_vram_gb": vram,
        "warn_after_sec": config_store.data.long_video.warn_after_sec,
        "disk_needed_bytes": lv.disk_needed_bytes(plan, megapixels),
        "disk_free_bytes": shutil.disk_usage(out_dir).free if out_dir.is_dir() else None,
    }


def _load_chain(job_id: str) -> Tuple[lv.ChainStore, Dict[str, Any]]:
    store = _chain_store(job_id)
    manifest = store.load()
    if manifest is None:
        raise HTTPException(status_code=404, detail="Nessuna clip salvata per questo job")
    return store, manifest


@app.get("/api/v1/jobs/{job_id}/extended", dependencies=[Depends(verify_api_key)])
async def get_job_chain(job_id: str):
    """Clip di un video lungo: stato, tempi, prompt e link ai file parziali."""
    store, manifest = _load_chain(job_id)
    return lv.summary(manifest, job_id, store)


@app.get("/api/v1/jobs/{job_id}/clips/{number}")
async def serve_job_clip(job_id: str, number: int):
    store, manifest = _load_chain(job_id)
    if not 1 <= number <= len(manifest["clips"]):
        raise HTTPException(status_code=404, detail="Clip non trovata")
    target = store.path(manifest["clips"][number - 1]["video"])
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Clip non trovata")
    return FileResponse(target, media_type="video/mp4", filename=f"{job_id}_{target.name}")


async def _restartable_chain_job(job_id: str) -> dict:
    """Job con durata estesa fermo e con i suoi file di riferimento ancora presenti."""
    job = JOBS.get(job_id) or await job_store.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job non trovato")
    if not lv.is_extended(job.get("overrides")):
        raise HTTPException(status_code=400, detail="Solo i video con durata estesa si possono riprendere")
    if job.get("status") not in TERMINAL_JOB_STATES or job.get("postprocess_status") in {"running", "pending"}:
        raise HTTPException(status_code=409, detail="Job ancora in coda o in corso")
    overrides = job.get("overrides") or {}
    files = list(job.get("staged_images") or [])
    if overrides.get("source_video"):
        files.append(Path(str(overrides["source_video"])).name)
    missing = [f for f in files if not (Path(config_store.data.paths.input_staging_dir) / f).exists()]
    if missing:
        raise HTTPException(
            status_code=410, detail={"message": "File di riferimento non più disponibili", "missing": missing}
        )
    return job


async def _requeue_chain_job(job: dict, **changes: Any) -> dict:
    job_id = job["job_id"]
    job.update(status="queued", error=None, finished_at=None, progress_pct=0.0, step=0, total_steps=0, **changes)
    JOBS[job_id] = job
    await job_store.update_job(
        job_id, {"status": "queued", "error": None, "finished_at": None, "progress_pct": 0.0, **changes}
    )
    await JOB_QUEUE.put(job_id)
    hub.broadcast_sync({"type": "job_update", "job": job})
    return {"job_id": job_id, "status": "queued", "queue_position": JOB_QUEUE.qsize()}


@app.post("/api/v1/jobs/{job_id}/resume", status_code=202, dependencies=[Depends(verify_api_key)])
async def resume_job_chain(job_id: str, req: Optional[ResumeRequest] = None):
    """Riprende un video lungo interrotto, o rigenera dalla clip indicata riusando quelle precedenti."""
    req = req or ResumeRequest()
    job = await _restartable_chain_job(job_id)
    store = _chain_store(job_id)
    manifest = store.load()
    if req.from_clip is not None:
        if manifest is None:
            raise HTTPException(status_code=404, detail="Nessuna clip salvata per questo job")
        if req.from_clip > len(manifest["clips"]):
            raise HTTPException(status_code=400, detail="Clip inesistente")
        store.invalidate_from(manifest, req.from_clip - 1, (req.prompt or "").strip() or None, req.seed)
    elif manifest is not None and manifest.get("final"):
        raise HTTPException(status_code=409, detail="Video già completo: indica from_clip per rigenerare")
    elif manifest is None and job.get("status") == "completed":
        raise HTTPException(status_code=409, detail="Le clip di questo video non sono più su disco: usa Riesegui")
    return await _requeue_chain_job(job)


class ExtendRequest(BaseModel):
    add_sec: float = Field(gt=0)                           # secondi da aggiungere in coda
    action: str = ""                                       # cosa succede nel nuovo tratto
    speech: str = ""                                       # battute del nuovo tratto
    transition: Literal["continue", "cut"] = "continue"


@app.post("/api/v1/jobs/{job_id}/extended/extend", status_code=202, dependencies=[Depends(verify_api_key)])
async def extend_job_chain(job_id: str, req: ExtendRequest):
    """Prolunga un video lungo dal latente della sua ultima clip. Si può ripetere quante volte si vuole."""
    job = await _restartable_chain_job(job_id)
    store, manifest = _load_chain(job_id)
    clips = manifest["clips"]
    if clips[-1]["status"] == "completed" and not store.clip_ready(clips[-1]):
        raise HTTPException(status_code=409, detail="Il latente dell'ultima clip non è più su disco: rigenerala prima di prolungare")
    overrides = {**(job.get("overrides") or {}), "arch_mode": manifest["arch"]}
    _add_source_frames(overrides)
    is_cs = manifest["arch"] == "char_swap"
    transition = "continue" if is_cs else req.transition
    action, speech = " ".join(req.action.split()), " ".join(req.speech.split())
    try:
        new = lv.append_clips(
            clips, req.add_sec, lv.clip_frame_limit(config_store.data, _effective_vram_gb(), overrides),
            manifest["context_frames"], transition,
            int(overrides.get("video_frames_24fps") or 0) if is_cs else None,
        )
        # anche il finale va riscritto per intero accanto a quello vecchio
        _check_chain_disk({"sampled_frames": sum(c["frames"] for c in clips + new)}, overrides)
    except lv.LongVideoError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    talks = "<d>" in job["prompt"] or any("<d>" in str(c.get("prompt") or "") for c in clips)
    prompts = [job["prompt"]] * len(new) if is_cs else lv.prompts_for_scene(job["prompt"], new, action, speech, silent=talks)

    # La richiesta salvata descrive il video intero, così Riesegui e Ripristina restano coerenti.
    ext = dict((job.get("overrides") or {}).get("extended") or {})
    added = {"transition": transition, "action": action, "speech": speech}
    if ext.get("scenes"):
        ext["scenes"] = [*ext["scenes"], {**added, "sec": round(sum(c["new_frames"] for c in new) / lv.FPS, 3)}]
    elif not is_cs and (ext.get("segments") or action or speech or transition == "cut"):
        old = list(ext.get("segments") or [])[:len(clips)]
        old += [{"transition": c["transition"]} for c in clips[len(old):]]
        parts = zip(new, lv.split_sentences(action, [c["new_frames"] for c in new]),
                    lv.split_sentences(speech, [c["new_frames"] for c in new]))
        ext["segments"] = old + [{"transition": c["transition"], "action": a, "speech": s} for c, a, s in parts]
    store.extend(manifest, new, prompts)
    ext["total_sec"] = manifest["total_sec"]
    saved = {**(job.get("overrides") or {}), "extended": ext, "duration_sec": manifest["total_sec"]}
    return {**await _requeue_chain_job(job, overrides=saved), "clips": len(clips), "total_sec": manifest["total_sec"]}


@app.delete("/api/v1/jobs/{job_id}/extended", dependencies=[Depends(verify_api_key)])
async def delete_job_clips(job_id: str):
    """Elimina clip parziali e latenti per liberare spazio. Il video finale resta."""
    job = JOBS.get(job_id) or await job_store.get_job(job_id)
    if job and job.get("status") not in TERMINAL_JOB_STATES:
        raise HTTPException(status_code=409, detail="Job in coda o in corso")
    store, _ = _load_chain(job_id)
    freed = store.delete_parts()
    if job_id in JOBS:
        JOBS[job_id].pop("chain", None)
    return {"job_id": job_id, "freed_bytes": freed}


@app.get("/api/v1/outputs/{filename}")
async def serve_output_video(filename: str):
    return _serve_output(filename, "")


@app.get("/api/v1/outputs/{subfolder}/{filename}")
async def serve_output_video_in_subfolder(subfolder: str, filename: str):
    return _serve_output(filename, subfolder)


# ------------------------------------------------- endpoint: configurazione

@app.get("/api/v1/config", dependencies=[Depends(verify_api_key)])
async def get_config():
    data = config_store.data.model_dump()
    data["app_version"] = get_current_version()
    return data


@app.patch("/api/v1/config", dependencies=[Depends(verify_api_key)])
async def patch_config(updates: Dict[str, Any]):
    updated = config_store.patch(updates)
    if "model_assets" in updates or "linking" in updates:
        AssetLinker(updated).sync_all_assets()
    return updated.model_dump()


@app.get("/api/v1/prompt-library", dependencies=[Depends(verify_api_key)])
async def get_prompt_library():
    """Libreria parametrica di testi/prompt (modificabile senza toccare il codice)."""
    from app.prompt_library import get_library

    return get_library()


@app.get("/api/v1/fs/browse", dependencies=[Depends(verify_api_key)])
async def browse_filesystem(path: str = "", ext: str = ".safetensors,.gguf"):
    from app.platform_utils import default_browse_root

    # Default: C:\\ su Windows (come prima), cartella home su Linux.
    target = Path(path or default_browse_root())
    if not target.exists():
        raise HTTPException(status_code=404, detail="Percorso non esistente")
    if not target.is_dir():
        raise HTTPException(status_code=400, detail="Il percorso non è una directory")
    allowed_exts = {e.strip().lower() for e in ext.split(",") if e.strip()}
    entries = []
    for item in sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower())):
        if item.is_dir():
            entries.append({"name": item.name, "path": str(item), "is_dir": True})
        elif not allowed_exts or item.suffix.lower() in allowed_exts:
            entries.append(
                {
                    "name": item.name,
                    "path": str(item),
                    "is_dir": False,
                    "size_gb": round(item.stat().st_size / (1024**3), 2),
                }
            )
    return {"current_path": str(target), "parent": str(target.parent), "entries": entries}


# --------------------------------------------------------- sistema & UI/WS

from fastapi.staticfiles import StaticFiles

UI_STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=UI_STATIC_DIR), name="static")


_ALLOWED_DOC_FILES = {
    "README.md",
    "README.en.md",
    "CHANGELOG.md",
    "docs/USER_GUIDE.md",
    "docs/RULES.md",
    "docs/PROMPT_LIBRARY.md",
    "docs/API.md",
    "docs/MODELS.md",
    "docs/FAQ.md",
    "docs/LINUX.md",
    "docs/ARCHITECTURE.md",
}


@app.get("/api/v1/docs/{doc_name:path}")
async def get_doc_markdown(doc_name: str):
    clean = doc_name.replace("\\", "/").lstrip("/")
    if clean not in _ALLOWED_DOC_FILES:
        raise HTTPException(status_code=404, detail="Documento non disponibile")
    target = (Path(__file__).resolve().parent.parent / clean).resolve()
    if not target.is_file():
        raise HTTPException(status_code=404, detail="File non trovato")
    content = target.read_text(encoding="utf-8", errors="replace")
    return {"file": clean, "content": content}


@app.get("/api/v1/projects")
async def list_projects(_: None = Depends(verify_api_key)):
    return {"projects": project_store.list_projects()}


@app.post("/api/v1/projects/open-folder")
async def open_projects_folder(_: None = Depends(verify_api_key)):
    target = project_store.root_dir.resolve()
    target.mkdir(parents=True, exist_ok=True)
    from app.platform_utils import open_in_file_manager

    # Windows: os.startfile (Esplora file); Linux: xdg-open.
    if not open_in_file_manager(target):
        raise HTTPException(status_code=500, detail=f"Impossibile aprire la cartella: {target}")
    return {"path": str(target)}


@app.post("/api/v1/projects")
async def save_project(payload: Dict[str, Any], _: None = Depends(verify_api_key)):
    try:
        sv = payload.get("source_video")
        if isinstance(sv, dict) and sv.get("filename") and not sv.get("rel_path"):
            staging_dir = Path(config_store.data.paths.input_staging_dir).resolve()
            cand = (staging_dir / Path(str(sv["filename"])).name).resolve()
            if str(cand).startswith(str(staging_dir)) and cand.is_file():
                sv["staged_path"] = str(cand)
        saved = project_store.save_project(payload)
        return {"project": saved}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/v1/projects/import")
async def import_project(file: UploadFile = File(...), _: None = Depends(verify_api_key)):
    raw = await file.read()
    try:
        imported = project_store.import_zip(raw)
        return {"project": imported}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/v1/projects/{project_id}")
async def get_project(project_id: str, _: None = Depends(verify_api_key)):
    try:
        proj = project_store.get_project(project_id)
        sv = proj.get("source_video")
        if isinstance(sv, dict) and sv.get("rel_path") and sv.get("filename"):
            staging_dir = Path(config_store.data.paths.input_staging_dir)
            staging_dir.mkdir(parents=True, exist_ok=True)
            dst = staging_dir / Path(str(sv["filename"])).name
            if not dst.is_file():
                try:
                    src = project_store.resolve_asset(project_id, sv["rel_path"])
                    shutil.copy2(src, dst)
                except Exception:
                    pass
        return {"project": proj}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Progetto non trovato")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/v1/projects/{project_id}")
async def delete_project(project_id: str, _: None = Depends(verify_api_key)):
    try:
        ok = project_store.delete_project(project_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not ok:
        raise HTTPException(status_code=404, detail="Progetto non trovato")
    return {"deleted": project_id}


@app.get("/api/v1/projects/{project_id}/asset/{rel_path:path}")
async def get_project_asset(project_id: str, rel_path: str):
    try:
        target = project_store.resolve_asset(project_id, rel_path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Asset non trovato")
    return FileResponse(target)


@app.get("/api/v1/projects/{project_id}/export")
async def export_project(project_id: str, _: None = Depends(verify_api_key)):
    try:
        filename, data = project_store.export_zip(project_id)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Progetto non trovato")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _get_ai_provider(provider_id: Optional[str] = None) -> dict:
    ai_cfg = getattr(config_store.data, "ai", None)
    if not ai_cfg:
        raise HTTPException(status_code=400, detail="Configurazione AI non presente")
    pid = provider_id or ai_cfg.active_provider_id
    for p in ai_cfg.providers or []:
        if p.id == pid:
            return p.model_dump()
    if ai_cfg.providers:
        return ai_cfg.providers[0].model_dump()
    raise HTTPException(status_code=400, detail="Nessun provider AI configurato")


# I prompt di sistema di default servono a ripristinare le istruzioni correnti:
# il config salvato su disco conserva i prompt vecchi, quindi i default aggiornati
# non si applicherebbero da soli a un utente gia' configurato.
@app.get("/api/v1/ai/default-prompts", dependencies=[Depends(verify_api_key)])
async def ai_default_prompts():
    from app.config import AIPromptsConfig

    return {"prompts": AIPromptsConfig().model_dump()}


# Diagnostica del provider: non richiede AIMODE attivo perche' serve proprio a
# configurarlo (il pulsante "Testa connessione" resta visibile anche a modo
# disattivato). Le endpoint che generano contenuto hanno invece la guardia.
@app.post("/api/v1/ai/test", dependencies=[Depends(verify_api_key)])
async def ai_test_provider(payload: Dict[str, Any]):
    from app.ai_client import list_models
    base_url = payload.get("base_url") or _get_ai_provider(payload.get("provider_id")).get("base_url", "")
    api_key = payload.get("api_key") if "api_key" in payload else _get_ai_provider(payload.get("provider_id")).get("api_key", "")
    try:
        models = await list_models(base_url, api_key)
        return {"ok": True, "models": models}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Connessione LLM fallita: {e}")


@app.post("/api/v1/ai/describe-image", dependencies=[Depends(verify_api_key)])
async def ai_describe_image(payload: Dict[str, Any]):
    from app.ai_client import describe_image
    ai_cfg = config_store.data.ai
    if not ai_cfg.aimode:
        raise HTTPException(status_code=400, detail="AIMODE non attivo nelle impostazioni")
    prov = _get_ai_provider(payload.get("provider_id"))
    img = payload.get("image") or ""
    if not img:
        raise HTTPException(status_code=400, detail="Immagine mancante")
    sys_p = payload.get("system_prompt") or ai_cfg.prompts.vision_describe
    try:
        desc = await describe_image(prov, img, str(payload.get("role") or "subject"), sys_p)
        return {"description": desc}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Errore AI Vision: {e}")


@app.post("/api/v1/ai/enhance", dependencies=[Depends(verify_api_key)])
async def ai_enhance_text(payload: Dict[str, Any]):
    from app.ai_client import enhance_text
    ai_cfg = config_store.data.ai
    if not ai_cfg.aimode:
        raise HTTPException(status_code=400, detail="AIMODE non attivo nelle impostazioni")
    prov = _get_ai_provider(payload.get("provider_id"))
    text = str(payload.get("text") or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Testo vuoto")
    sys_p = payload.get("system_prompt") or ai_cfg.prompts.enhance_text
    try:
        out = await enhance_text(prov, text, str(payload.get("kind") or "action"), sys_p, str(payload.get("context") or ""))
        return {"text": out}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Errore AI Enhance: {e}")


@app.post("/api/v1/ai/compose-prompt", dependencies=[Depends(verify_api_key)])
async def ai_compose_prompt(payload: Dict[str, Any]):
    from app.ai_client import compose_prompt_ai
    ai_cfg = config_store.data.ai
    if not ai_cfg.aimode:
        raise HTTPException(status_code=400, detail="AIMODE non attivo nelle impostazioni")
    prov = _get_ai_provider(payload.get("provider_id"))
    spec = payload.get("spec") or {}
    # Il prompt Character Swap e' configurabile come quello Ref2VA; se il
    # config salvato non lo contiene si usa il default corrente.
    default_compose = (
        (ai_cfg.prompts.compose_char_swap or AIPromptsConfig().compose_char_swap)
        if spec.get("arch_mode") == "char_swap"
        else ai_cfg.prompts.compose_ref2va
    )
    sys_p = payload.get("system_prompt") or default_compose
    try:
        prompt = await compose_prompt_ai(prov, spec, sys_p)
        return {"prompt": prompt}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Errore AI Compose: {e}")


class SplitScenesRequest(BaseModel):
    story: str
    total_sec: float = Field(default=30.0, gt=0)
    context: str = ""
    provider_id: Optional[str] = None


@app.post("/api/v1/ai/split-scenes", dependencies=[Depends(verify_api_key)])
async def ai_split_scenes(req: SplitScenesRequest):
    """Divide un racconto in scene (durata, azione, battuta, passaggio) per il template a scene."""
    from app.ai_client import split_scenes
    if not config_store.data.ai.aimode:
        raise HTTPException(status_code=400, detail="AIMODE non attivo nelle impostazioni")
    if not req.story.strip():
        raise HTTPException(status_code=400, detail="Testo vuoto")
    prov = _get_ai_provider(req.provider_id)
    try:
        return {"scenes": await split_scenes(prov, req.story.strip(), req.total_sec, req.context)}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Errore AI Scene: {e}")


@app.get("/api/v1/i18n/messages", dependencies=[Depends(verify_api_key)])
async def localized_messages():
    """Traduzioni inglesi dei messaggi del backend, per errori e avvisi salvati nei job."""
    return MESSAGES


@app.post("/api/v1/ai/mermaid", dependencies=[Depends(verify_api_key)])
async def ai_generate_mermaid(payload: Dict[str, Any]):
    from app.ai_client import generate_mermaid
    ai_cfg = config_store.data.ai
    if not ai_cfg.aimode:
        raise HTTPException(status_code=400, detail="AIMODE non attivo nelle impostazioni")
    prov = _get_ai_provider(payload.get("provider_id"))
    sys_p = payload.get("system_prompt") or ai_cfg.prompts.mermaid_flow
    try:
        code = await generate_mermaid(prov, payload.get("spec") or {}, sys_p)
        return {"mermaid": code}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Errore AI Mermaid: {e}")


@app.get("/api/v1/system/version", dependencies=[Depends(verify_api_key)])
async def system_version():
    from app.updater import ROOT_DIR, DEFAULT_GITHUB_REPO, get_current_version

    return {
        "version": get_current_version(),
        "root_dir": str(ROOT_DIR),
        "repo": DEFAULT_GITHUB_REPO,
    }


@app.get("/api/v1/system/updates", dependencies=[Depends(verify_api_key)])
async def system_check_updates():
    from app.updater import update_manager

    return await update_manager.check_for_updates()


@app.post("/api/v1/system/updates/apply", dependencies=[Depends(verify_api_key)])
async def system_apply_update(payload: Optional[Dict[str, Any]] = None):
    from app.updater import update_manager

    body = payload or {}
    return await update_manager.start_update(
        asset_url=body.get("asset_url"),
        target_version=str(body.get("target_version") or ""),
    )


@app.get("/api/v1/system/updates/status", dependencies=[Depends(verify_api_key)])
async def system_update_status():
    from app.updater import update_manager

    return update_manager.progress.to_dict()


@app.get("/api/v1/system/hardware", dependencies=[Depends(verify_api_key)])
async def system_hardware():
    from app.hardware import detect_hardware_profile

    return detect_hardware_profile()


def _resolve_models_root(cfg) -> Path:
    """Restituisce la cartella modelli attiva (es. M:\\ComfyUI_windows_portable\\ComfyUI\\models)."""
    try:
        cand = Path(cfg.model_assets.video_vae.path).parent.parent
        if cand.is_dir():
            return cand
    except Exception:
        pass
    return Path(cfg.paths.default_models_dir)


def _find_catalog_file(models_root: Path, subdirs: List[str], spec: Dict[str, Any]) -> Dict[str, Any]:
    """Cerca il file primario o eventuali varianti locali (alt_filenames) senza duplicare file."""
    names = []
    if spec.get("filename"):
        names.append(spec["filename"])
    if spec.get("download_filename") and spec["download_filename"] not in names:
        names.append(spec["download_filename"])
    for alt in spec.get("alt_filenames") or []:
        if alt not in names:
            names.append(alt)

    for sd in subdirs:
        base = models_root / sd
        if not base.exists():
            continue
        for name in names:
            direct = base / name
            if direct.is_file():
                return {"installed": True, "resolved_filename": name, "rel_path": name}
            for p in base.rglob(name):
                if p.is_file():
                    return {
                        "installed": True,
                        "resolved_filename": name,
                        "rel_path": p.relative_to(base).as_posix(),
                    }
    return {"installed": False, "resolved_filename": None, "rel_path": None}


CATALOG_DOWNLOADS: Dict[str, Dict[str, Any]] = {}


def _scan_partial_downloads(cfg) -> List[Dict[str, Any]]:
    """Cerca file parziali (.incomplete, .part, .tmp) in models_root e temp_download_dir."""
    models_root = _resolve_models_root(cfg)
    temp_dir = Path(cfg.paths.temp_download_dir)
    roots: List[Tuple[str, Path]] = [("models", models_root)]
    if temp_dir.resolve() != models_root.resolve():
        roots.append(("temp", temp_dir))

    now = time.time()
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for kind, base in roots:
        if not base.exists():
            continue
        for ext in ("*.incomplete", "*.part", "*.tmp"):
            for p in base.rglob(ext):
                if not p.is_file():
                    continue
                rpath = str(p.resolve())
                if rpath in seen:
                    continue
                seen.add(rpath)
                try:
                    st = p.stat()
                    age_sec = round(max(0.0, now - st.st_mtime), 1)
                    rel = p.relative_to(base).as_posix()
                    out.append({
                        "scope": kind,
                        "path": str(p),
                        "rel_path": rel,
                        "filename": p.name,
                        "size_bytes": st.st_size,
                        "size_mb": round(st.st_size / (1024 * 1024), 2),
                        "mtime": st.st_mtime,
                        "age_sec": age_sec,
                        "active": age_sec < 30.0,
                    })
                except OSError:
                    continue
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


def _verify_models_integrity(cfg) -> Dict[str, Any]:
    """Verifica header e completezza payload di tutti i modelli H3 e slot configurati."""
    models_root = _resolve_models_root(cfg)
    cat_path = Path(__file__).resolve().parent / "models_catalog.json"
    cat = json.loads(cat_path.read_text(encoding="utf-8"))

    targets: List[Tuple[str, str, Path]] = []
    # 1. Slot configurati in config.json
    for slot in (
        "unet_model",
        "unet_model_fast",
        "text_encoder",
        "text_encoder_int4",
        "video_vae",
        "audio_vae",
        "turbo_lora",
    ):
        spec = getattr(cfg.model_assets, slot, None)
        if spec and spec.path:
            targets.append(("slot", slot, Path(spec.path)))

    # 2. Tutti i file del catalogo effettivamente presenti su disco
    def _collect(subdirs: List[str], label: str, spec: Dict[str, Any]):
        names = [spec.get("filename"), spec.get("download_filename")] + list(spec.get("alt_filenames") or [])
        for sd in subdirs:
            base = models_root / sd
            if not base.is_dir():
                continue
            for nm in names:
                if not nm:
                    continue
                for p in base.rglob(nm):
                    if p.is_file() and ".cache" not in p.parts:
                        targets.append((sd, label, p))

    for tk, td in (cat.get("tiers") or {}).items():
        for arch, m in (td.get("models") or {}).items():
            _collect(["diffusion_models", "unet"], f"{tk}/{arch}", m)
        for te in (td.get("text_encoders") or []):
            _collect(["text_encoders", "clip"], f"{tk}/te", te)
    for vk, vae in (cat.get("shared_vae") or {}).items():
        _collect(["vae"], f"vae/{vk}", vae)
    for k, tl in (cat.get("turbo_loras") or {}).items():
        _collect(["loras"], f"turbo/{k}", tl)
    for e in (cat.get("enhancer_loras") or []):
        _collect(["loras"], f"enhancer/{e['id']}", e)
    for a in (cat.get("optional_addons") or []):
        for f in a["files"]:
            _collect([f["category"]], f"addon/{a['id']}", f)

    taeh3_user = models_root / "vae_approx" / "taeh3.safetensors"
    taeh3_reg = Path(cfg.paths.install_dir) / "engine" / "ComfyUI" / "models_registry" / "vae_approx" / "taeh3.safetensors"
    for tp in (taeh3_user, taeh3_reg):
        if tp.is_file():
            targets.append(("vae_approx", "preview_taeh3", tp))

    checked: Dict[str, Dict[str, Any]] = {}
    for category, label, path in targets:
        try:
            key = str(path.resolve())
        except OSError:
            key = str(path)
        if key in checked:
            continue
        exists = path.is_file()
        valid, msg = validate_model_header(path) if exists else (False, "File non presente su disco")
        try:
            size_gb = round(path.stat().st_size / (1024**3), 2) if exists else None
        except OSError:
            size_gb = None
        checked[key] = {
            "category": category,
            "label": label,
            "filename": path.name,
            "path": str(path),
            "exists": exists,
            "valid": valid,
            "message": msg,
            "size_gb": size_gb,
        }

    results = list(checked.values())
    # Mostra eventuali file corrotti per primi, poi validi, infine slot configurati mancanti
    results.sort(key=lambda r: (0 if (r["exists"] and not r["valid"]) else (1 if r["valid"] else 2), r["filename"].lower()))
    partials = _scan_partial_downloads(cfg)
    corrupted = [r for r in results if r["exists"] and not r["valid"]]
    valid_list = [r for r in results if r["valid"]]
    return {
        "total": len(results),
        "valid_count": len(valid_list),
        "corrupted_count": len(corrupted),
        "partial_count": len(partials),
        "checked_at": time.time(),
        "files": results,
        "partial_files": partials,
    }


@app.get("/api/v1/system/tasks", dependencies=[Depends(verify_api_key)])
async def system_background_tasks():
    """Aggrega download catalogo, download slot, file parziali su disco e coda generazione."""
    cfg = config_store.data
    cat_list = list(CATALOG_DOWNLOADS.values())
    cat_list.sort(key=lambda x: x.get("started_at") or 0, reverse=True)
    slot_raw = downloader.list_tasks()
    slot_list = list(slot_raw.values()) if isinstance(slot_raw, dict) else list(slot_raw or [])
    partials = _scan_partial_downloads(cfg)
    active_jobs = [
        {
            "job_id": j["job_id"],
            "status": j.get("status"),
            "step": j.get("step", 0),
            "total_steps": j.get("total_steps", 0),
            "progress": round(float(j.get("progress_pct") or 0.0) / 100.0, 4),
            "node_stage": j.get("node_stage"),
            "model_profile": (j.get("overrides") or {}).get("model_profile"),
            "created_at": j.get("created_at"),
        }
        for j in JOBS.values()
        if j.get("status") in ("queued", "running")
    ]
    active_jobs.sort(key=lambda j: j.get("created_at") or 0)

    active_dl = sum(1 for d in cat_list if d.get("status") in ("queued", "downloading"))
    active_slot = sum(1 for d in slot_list if d.get("status") in ("queued", "downloading"))
    active_partials = sum(1 for p in partials if p.get("active"))
    return {
        "catalog_downloads": cat_list,
        "slot_downloads": slot_list,
        "partial_files": partials,
        "engine_jobs": active_jobs,
        "active_count": active_dl + active_slot + active_partials + len(active_jobs),
        "partial_count": len(partials),
    }


@app.delete("/api/v1/system/tasks/partial", dependencies=[Depends(verify_api_key)])
async def delete_partial_download(path: str):
    """Elimina un file parziale interrotto (.incomplete/.part/.tmp) dentro le cartelle modelli o temp."""
    cfg = config_store.data
    target = Path(path)
    if target.suffix.lower() not in {".incomplete", ".part", ".tmp"}:
        raise HTTPException(status_code=400, detail="Consentita solo la rimozione di file .incomplete, .part o .tmp")
    allowed_roots = [
        _resolve_models_root(cfg).resolve(),
        Path(cfg.paths.temp_download_dir).resolve(),
    ]
    try:
        resolved = target.resolve()
    except OSError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not any(resolved.is_relative_to(r) for r in allowed_roots):
        raise HTTPException(status_code=403, detail="Percorso fuori dalle cartelle modelli o download")
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="File parziale non trovato")
    resolved.unlink()
    return {"deleted": str(resolved)}


@app.post("/api/v1/models/verify", dependencies=[Depends(verify_api_key)])
async def verify_models_endpoint():
    """Controlla integrità header e payload completo dei modelli su disco."""
    return await asyncio.to_thread(_verify_models_integrity, config_store.data)


@app.get("/api/system/hardware", dependencies=[Depends(verify_api_key)])
async def system_hardware_alias():
    from app.hardware import detect_hardware_profile

    info = detect_hardware_profile()
    return {
        "detected_vram_gb": info.get("vram_gb") or info.get("detected_vram_gb") or 8,
        "detected_ram_gb": info.get("ram_gb") or info.get("detected_ram_gb") or 32,
        "gpu_name": info.get("gpu_name") or "GPU",
        "disk_free_gb": info.get("disk_free_gb") or 0,
    }


@app.get("/api/v1/catalog", dependencies=[Depends(verify_api_key)])
async def get_models_catalog():
    from app.hardware import detect_hardware_profile

    cfg = config_store.data
    cat_path = Path(__file__).resolve().parent / "models_catalog.json"
    data = json.loads(cat_path.read_text(encoding="utf-8"))
    models_root = _resolve_models_root(cfg)
    custom_nodes_dir = Path(cfg.paths.install_dir) / "engine" / "ComfyUI" / "custom_nodes"

    hw = detect_hardware_profile()
    det_vram = hw.get("vram_gb") or 8
    det_ram = hw.get("ram_gb") or 32
    eff_vram = cfg.vram_override_gb if cfg.vram_override_gb is not None else (hw.get("effective_vram_gb") or det_vram)
    eff_ram = cfg.ram_override_gb if cfg.ram_override_gb is not None else det_ram
    active_tier = "6gb" if eff_vram <= 6.5 else ("8gb" if eff_vram <= 11.5 else "16gb")

    for tier_id, tier in data.get("tiers", {}).items():
        all_req_ok = True
        for arch, spec in tier.get("models", {}).items():
            found = _find_catalog_file(models_root, ["diffusion_models", "unet"], spec)
            spec.update(found)
            if not found["installed"]:
                all_req_ok = False
        te_ok = False
        for te in tier.get("text_encoders", []):
            found = _find_catalog_file(models_root, ["text_encoders", "clip"], te)
            te.update(found)
            if found["installed"]:
                te_ok = True
        tier["ready"] = all_req_ok and te_ok

    for k, vae in data.get("shared_vae", {}).items():
        vae.update(_find_catalog_file(models_root, ["vae"], vae))

    for t in data.get("turbo_loras", {}).values():
        t.update(_find_catalog_file(models_root, ["loras"], t))

    for a in data.get("optional_addons", []):
        for f in a["files"]:
            f.update(_find_catalog_file(models_root, [f["category"]], f))
        a["node_installed"] = node_installed(custom_nodes_dir, a["node"])
        a["comfyui_ok"] = comfy_at_least(custom_nodes_dir.parent, a.get("min_comfyui") or "")
        a["backend_ok"] = backend_of(cfg) != BACKEND_XPU
        a["installed"] = a["node_installed"] and all(f["installed"] for f in a["files"])

    enhancers = []
    for e in data.get("enhancer_loras", []):
        if e.get("nsfw") and not cfg.enable_nsfw:
            continue
        item = dict(e)
        item.update(_find_catalog_file(models_root, ["loras"], e))
        req_node = e.get("requires_node")
        item["node_installed"] = (custom_nodes_dir / req_node).exists() if req_node else True
        mod_node = e.get("modality_node")
        if mod_node:
            item["modality_node_installed"] = (custom_nodes_dir / mod_node).exists()
        enhancers.append(item)

    data["enhancer_loras"] = enhancers
    data["enable_nsfw"] = bool(cfg.enable_nsfw)
    data["vram_override_gb"] = cfg.vram_override_gb
    data["ram_override_gb"] = cfg.ram_override_gb
    data["effective_vram_gb"] = eff_vram
    data["effective_ram_gb"] = eff_ram
    data["active_tier"] = active_tier
    data["models_root"] = str(models_root)
    data["hardware"] = {
        "detected_vram_gb": det_vram,
        "detected_ram_gb": det_ram,
        "gpu_name": hw.get("gpu_name") or "GPU",
        "disk_free_gb": hw.get("disk_free_gb") or 0,
    }
    data["active_downloads"] = CATALOG_DOWNLOADS
    return data


@app.post("/api/v1/catalog/download", dependencies=[Depends(verify_api_key)])
async def catalog_download(payload: Dict[str, Any], background_tasks: BackgroundTasks):
    """Accoda il download atomico di un bundle tier (inclusi VAE/TE/Turbo mancanti) o di una LoRA."""
    cfg = config_store.data
    cat_path = Path(__file__).resolve().parent / "models_catalog.json"
    data = json.loads(cat_path.read_text(encoding="utf-8"))
    models_root = _resolve_models_root(cfg)

    items: List[Dict[str, str]] = []
    tier_id = payload.get("tier")
    enhancer_id = payload.get("enhancer_id")

    def _enqueue(repo: str, dl_file: str, subfolder: str, dest_dir: Path, sha256: str = ""):
        if not repo or not dl_file:
            return
        key = dl_file
        if CATALOG_DOWNLOADS.get(key, {}).get("status") == "downloading":
            return
        items.append({
            "key": key,
            "repo": repo,
            "filename": dl_file,
            "subfolder": subfolder,
            "dest_dir": str(dest_dir),
            "sha256": str(sha256 or "").strip().lower(),
        })

    if tier_id and tier_id in data.get("tiers", {}):
        tier = data["tiers"][tier_id]
        for arch, spec in tier.get("models", {}).items():
            if not _find_catalog_file(models_root, ["diffusion_models", "unet"], spec)["installed"]:
                _enqueue(spec.get("repo", ""), spec.get("download_filename") or spec["filename"], spec.get("subfolder", ""), models_root / "diffusion_models")
        tes = tier.get("text_encoders", [])
        if tes and not any(_find_catalog_file(models_root, ["text_encoders", "clip"], te)["installed"] for te in tes):
            te = tes[0]
            _enqueue(te.get("repo", ""), te.get("download_filename") or te["filename"], te.get("subfolder", ""), models_root / "text_encoders")
        for vk in ("video_int8", "video", "audio"):
            vae = (data.get("shared_vae") or {}).get(vk)
            if vae and not _find_catalog_file(models_root, ["vae"], vae)["installed"]:
                _enqueue(vae.get("repo", ""), vae["filename"], vae.get("subfolder", ""), models_root / "vae")
        for tk, t in data.get("turbo_loras", {}).items():
            if t.get("steps") in (4, 8) and not _find_catalog_file(models_root, ["loras"], t)["installed"]:
                _enqueue(t.get("repo", ""), t["filename"], t.get("subfolder", ""), models_root / "loras")

    if enhancer_id:
        for e in data.get("enhancer_loras", []):
            if e["id"] == enhancer_id:
                if e.get("enabled", True) is False:
                    raise HTTPException(
                        status_code=400,
                        detail=f"LoRA '{enhancer_id}' disabilitata ({e.get('requires_pipeline', 'non supportata')})",
                    )
                if e.get("nsfw") and not cfg.enable_nsfw:
                    raise HTTPException(status_code=403, detail="NSFW disabilitato nelle impostazioni")
                if not _find_catalog_file(models_root, ["loras"], e)["installed"]:
                    local_subdir = str(e.get("local_subdir") or "").strip().strip("/\\")
                    lora_dest = (models_root / "loras" / local_subdir) if local_subdir else (models_root / "loras")
                    _enqueue(
                        e.get("repo", ""),
                        e.get("download_filename") or e["filename"],
                        e.get("subfolder", ""),
                        lora_dest,
                        e.get("sha256", ""),
                    )

    node_added = False
    addon_id = payload.get("addon")
    if addon_id:
        addon = next((a for a in data.get("optional_addons", []) if a["id"] == addon_id), None)
        if not addon:
            raise HTTPException(status_code=404, detail="Componente facoltativo non trovato")
        if backend_of(cfg) == BACKEND_XPU:
            raise HTTPException(status_code=400, detail="Componente non disponibile su Intel Arc")
        custom_nodes_dir = Path(cfg.paths.install_dir) / "engine" / "ComfyUI" / "custom_nodes"
        if not (custom_nodes_dir.parent / "main.py").is_file():
            raise HTTPException(status_code=409, detail="Installa prima il motore")
        minimum = addon.get("min_comfyui") or ""
        if not comfy_at_least(custom_nodes_dir.parent, minimum):
            raise HTTPException(status_code=409, detail=f"Aggiorna il motore: serve ComfyUI {minimum} o successivo")
        try:
            node_added = await asyncio.to_thread(install_node, custom_nodes_dir, addon["node"])
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"Installazione del nodo non riuscita: {exc}")
        for f in addon["files"]:
            if not _find_catalog_file(models_root, [f["category"]], f)["installed"]:
                _enqueue(f["repo"], f["filename"], f.get("subfolder", ""), models_root / f["category"])

    def _run_downloads(dl_items: List[Dict[str, str]]):
        from huggingface_hub import hf_hub_download

        for it in dl_items:
            key = it["key"]
            started = time.time()
            CATALOG_DOWNLOADS[key] = {
                "status": "downloading",
                "filename": key,
                "repo": it["repo"],
                "dest_dir": it["dest_dir"],
                "started_at": started,
                "finished_at": None,
                "error": None,
            }
            try:
                dest = Path(it["dest_dir"])
                dest.mkdir(parents=True, exist_ok=True)
                hf_name = f"{it['subfolder']}/{it['filename']}" if it["subfolder"] else it["filename"]
                downloaded_path = Path(hf_hub_download(repo_id=it["repo"], filename=hf_name, local_dir=str(dest)))
                valid, vmsg = validate_model_header(downloaded_path)
                if not valid:
                    raise ValueError(f"Verifica file post-download fallita: {vmsg}")
                expected_sha = str(it.get("sha256") or "").strip().lower()
                if expected_sha:
                    import hashlib

                    h = hashlib.sha256()
                    with open(downloaded_path, "rb") as hf:
                        for chunk in iter(lambda: hf.read(1024 * 1024), b""):
                            h.update(chunk)
                    actual_sha = h.hexdigest().lower()
                    if actual_sha != expected_sha:
                        raise ValueError(f"SHA-256 non valido: {actual_sha} != {expected_sha}")
                    vmsg = f"{vmsg} · SHA-256 OK"
                CATALOG_DOWNLOADS[key] = {
                    "status": "completed",
                    "filename": key,
                    "repo": it["repo"],
                    "dest_dir": it["dest_dir"],
                    "started_at": started,
                    "finished_at": time.time(),
                    "detail": vmsg,
                    "error": None,
                }
            except Exception as exc:
                CATALOG_DOWNLOADS[key] = {
                    "status": "error",
                    "filename": key,
                    "repo": it["repo"],
                    "dest_dir": it["dest_dir"],
                    "started_at": started,
                    "finished_at": time.time(),
                    "error": str(exc),
                }
        try:
            AssetLinker(config_store.data).sync_all_assets()
        except Exception:
            pass
        try:
            if supervisor.status == "ready":
                import urllib.request

                urllib.request.urlopen(f"{supervisor.base_url}/object_info/LoraLoaderModelOnly", timeout=5).read()
        except Exception:
            pass

    if items:
        now_q = time.time()
        for it in items:
            CATALOG_DOWNLOADS[it["key"]] = {
                "status": "queued",
                "filename": it["key"],
                "repo": it["repo"],
                "dest_dir": it["dest_dir"],
                "started_at": now_q,
                "finished_at": None,
                "error": None,
            }
        background_tasks.add_task(_run_downloads, items)
    out: Dict[str, Any] = {"queued": len(items), "files": [i["filename"] for i in items]}
    if addon_id:
        out["restart_required"] = node_added
    return out


@app.post("/api/v1/models/scan-folder", dependencies=[Depends(verify_api_key)])
async def models_scan_folder(payload: Dict[str, Any]):
    from app.hardware import scan_models_folder

    folder = str(payload.get("folder") or "").strip()
    if not folder:
        raise HTTPException(status_code=400, detail="Specificare il percorso della cartella da scansionare")
    try:
        return scan_models_folder(folder)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# --- menu desktop nativo (app/desktop.py: splash + scelta Inizia/Configura) ---
# Lo splash viene servito via HTTP (non con NavigateToString): l'origine about:blank
# non puo' leggere il localStorage del tema e della lingua salvati dall'app.
@app.get("/splash", response_class=HTMLResponse)
async def ui_splash():
    from app.desktop import SPLASH_HTML

    return HTMLResponse(SPLASH_HTML)


@app.get("/menu", response_class=HTMLResponse)
async def ui_menu():
    from app.desktop import MENU_HTML

    return HTMLResponse(MENU_HTML)


@app.get("/menu/start")
async def ui_menu_start():
    return RedirectResponse("/?mode=start")


@app.get("/api/v1/library")
async def list_library_items(category: Optional[str] = None, _: None = Depends(verify_api_key)):
    try:
        return {"items": library_store.list_items(category)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/v1/library/{category}/{item_id}")
async def get_library_item(category: str, item_id: str, _: None = Depends(verify_api_key)):
    try:
        return {"item": library_store.get_item(category, item_id)}
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Risorsa non trovata")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/v1/library/{category}")
async def save_library_item(category: str, payload: Dict[str, Any], _: None = Depends(verify_api_key)):
    try:
        return {"item": library_store.save_item(category, payload)}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.delete("/api/v1/library/{category}/{item_id}")
async def delete_library_item(category: str, item_id: str, _: None = Depends(verify_api_key)):
    try:
        ok = library_store.delete_item(category, item_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not ok:
        raise HTTPException(status_code=404, detail="Risorsa non trovata")
    return {"deleted": item_id}


@app.get("/api/v1/library/{category}/{item_id}/asset/{rel_path:path}")
async def get_library_asset(category: str, item_id: str, rel_path: str):
    try:
        target = library_store.resolve_asset(category, item_id, rel_path)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Asset non trovato")
    return FileResponse(target)


@app.get("/menu/manage")
async def ui_menu_manage():
    return RedirectResponse("/?mode=manage")


@app.get("/menu/library")
async def ui_menu_library():
    return RedirectResponse("/?mode=library")


@app.get("/health")
async def health():
    return {"status": "ok", "engine": supervisor.status}


@app.websocket("/ws/events")
async def websocket_events(ws: WebSocket):
    await hub.connect(ws)
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        hub.disconnect(ws)


@app.get("/", response_class=HTMLResponse)
async def serve_ui():
    if UI_INDEX_PATH.exists():
        return HTMLResponse(
            UI_INDEX_PATH.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store"},
        )
    return "<h1>MiniMax H3 Server Online - UI non trovata in app/ui/index.html</h1>"