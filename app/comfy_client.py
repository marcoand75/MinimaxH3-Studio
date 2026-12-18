"""Client HTTP/WebSocket verso il motore ComfyUI interno (loopback 127.0.0.1:8188).
"""

import asyncio
import base64
import json
import uuid
from typing import Any, Callable, Dict, Optional

import httpx
import websockets

# Nodi minimi che il motore deve esporre per il workflow ref2va
REQUIRED_NODES = (
    "MiniMaxH3ReferenceToVideo",
    "MiniMaxH3ImageToVideo",
    "VAEDecodeTiled",
    "H3MemoryOptimization",
    "H3AIMDOResidencyLimiter",
    "H3SparseAttention",
)

# Eventi binari sul WS del motore (engine/ComfyUI/protocol.py BinaryEventTypes)
BINARY_PREVIEW_IMAGE = 1
BINARY_UNENCODED_PREVIEW_IMAGE = 2
BINARY_PREVIEW_IMAGE_WITH_METADATA = 4


def decode_preview_frame(raw: bytes) -> Optional[str]:
    """Decodifica un frame binario di anteprima dal WS del motore -> data URL.

    Formati (protocollo ComfyUI):
      PREVIEW_IMAGE_WITH_METADATA (4): [4B len metadata][metadata JSON][immagine]
      PREVIEW_IMAGE (1):               [4B tipo img 1=JPEG/2=PNG][immagine]
      UNENCODED_PREVIEW_IMAGE (2):     [immagine raw]
    Restituisce None se il messaggio non è un frame di preview noto.
    """
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 8:
        return None
    try:
        event_type = int.from_bytes(raw[:4], "big")
    except Exception:
        return None
    body = bytes(raw[4:])
    if event_type == BINARY_PREVIEW_IMAGE_WITH_METADATA:
        if len(body) < 4:
            return None
        meta_len = int.from_bytes(body[:4], "big")
        image_bytes = body[4 + meta_len:]
    elif event_type == BINARY_PREVIEW_IMAGE:
        image_bytes = body[4:]
    elif event_type == BINARY_UNENCODED_PREVIEW_IMAGE:
        image_bytes = body
    else:
        return None
    if not image_bytes:
        return None
    if image_bytes[:4] == b"\x89PNG":
        mime = "image/png"
    elif image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        mime = "image/webp"
    elif image_bytes[:4] == b"GIF8":
        mime = "image/gif"
    else:
        mime = "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(image_bytes).decode()


class ComfyAPIClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 8188):
        self.host = host
        self.port = port
        self.http_base = f"http://{host}:{port}"
        self.ws_base = f"ws://{host}:{port}/ws"

    # ------------------------------------------------------------- telemetry

    async def get_system_stats(self) -> dict:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{self.http_base}/system_stats")
            r.raise_for_status()
            return r.json()

    async def get_object_info(self) -> dict:
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.get(f"{self.http_base}/object_info")
            r.raise_for_status()
            return r.json()

    async def verify_required_nodes(self) -> Dict[str, bool]:
        """Smoke test: verifica che i nodi richiesti siano registrati nel motore."""
        object_info = await self.get_object_info()
        return {node: (node in object_info) for node in REQUIRED_NODES}

    # --------------------------------------------------------------- memoria

    async def unload_models_and_free_vram(self) -> dict:
        """Scarica tutti i modelli da VRAM/RAM senza terminare il motore."""
        async with httpx.AsyncClient(timeout=15.0) as client:
            r = await client.post(
                f"{self.http_base}/free",
                json={"unload_models": True, "free_memory": True},
            )
            r.raise_for_status()
            return {"status": "freed", "vram_unloaded": True}

    async def interrupt_current_execution(self) -> dict:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.post(f"{self.http_base}/interrupt")
            r.raise_for_status()
            return {"status": "interrupted"}

    async def preload_models(
        self, unet_name: str, clip_name: str, video_vae: str, audio_vae: str, te_device: str = "cpu"
    ) -> dict:
        """Esegue un micro-grafo con i soli loader per pre-caricare i pesi in memoria."""
        is_unet_gguf = unet_name.lower().endswith(".gguf")
        is_clip_gguf = clip_name.lower().endswith(".gguf")

        preload_prompt = {
            "1": {
                "class_type": "UnetLoaderGGUF" if is_unet_gguf else "UNETLoader",
                "inputs": {"unet_name": unet_name}
                if is_unet_gguf
                else {"unet_name": unet_name, "weight_dtype": "default"},
            },
            "2": {
                "class_type": "CLIPLoaderGGUF" if is_clip_gguf else "CLIPLoader",
                "inputs": {"clip_name": clip_name, "type": "minimax"}
                if is_clip_gguf
                else {"clip_name": clip_name, "type": "minimax", "device": te_device},
            },
            "3": {"class_type": "VAELoader", "inputs": {"vae_name": video_vae}},
            "4": {"class_type": "VAELoader", "inputs": {"vae_name": audio_vae}},
        }
        return await self.execute_prompt_and_wait(preload_prompt)

    # ------------------------------------------------------------- esecuzione

    async def execute_prompt_and_wait(
        self,
        prompt_graph: Dict[str, Any],
        progress_cb: Optional[Callable[[dict], None]] = None,
    ) -> dict:
        """Invia il grafo a /prompt e attende il completamento via WebSocket."""
        client_id = str(uuid.uuid4())
        ws_url = f"{self.ws_base}?clientId={client_id}"

        async with websockets.connect(
            ws_url,
            max_size=16 * 1024 * 1024,
            ping_interval=None,
            ping_timeout=None,
        ) as ws:
            async with httpx.AsyncClient(timeout=30.0) as client:
                res = await client.post(
                    f"{self.http_base}/prompt",
                    json={"prompt": prompt_graph, "client_id": client_id},
                )
                if res.status_code >= 400:
                    raise RuntimeError(f"ComfyUI /prompt HTTP {res.status_code}: {res.text[:1500]}")
                prompt_id = res.json()["prompt_id"]

            while True:
                raw_msg = await ws.recv()
                if isinstance(raw_msg, bytes):
                    data_url = decode_preview_frame(raw_msg)
                    if data_url and progress_cb:
                        progress_cb({"preview": data_url})
                    continue
                msg = json.loads(raw_msg)
                m_type = msg.get("type")
                data = msg.get("data", {})

                if m_type == "execution_interrupted":
                    if data.get("prompt_id") in (None, prompt_id):
                        raise RuntimeError("Esecuzione interrotta su ComfyUI (execution_interrupted)")
                    continue

                if data.get("prompt_id") != prompt_id:
                    continue

                if m_type == "executing" and data.get("node") and progress_cb:
                    # Nodo in esecuzione: la UI mostra lo schema parlante
                    progress_cb({"node": str(data.get("node"))})
                elif m_type == "progress" and progress_cb:
                    step = data.get("value", 0)
                    total = data.get("max", 1)
                    progress_cb(
                        {
                            "step": step,
                            "total_steps": total,
                            "progress_pct": round((step / max(total, 1)) * 100.0, 1),
                        }
                    )
                elif m_type == "executing" and data.get("node") is None:
                    break
                elif m_type == "execution_error":
                    raise RuntimeError(
                        f"Errore ComfyUI su nodo {data.get('node_id')}: "
                        f"{data.get('exception_message')}"
                    )

        async with httpx.AsyncClient(timeout=15.0) as client:
            hist_res = await client.get(f"{self.http_base}/history/{prompt_id}")
            hist_res.raise_for_status()
            return hist_res.json().get(prompt_id, {})