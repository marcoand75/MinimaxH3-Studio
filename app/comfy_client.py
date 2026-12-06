"""Client HTTP/WebSocket verso il motore ComfyUI interno (loopback 127.0.0.1:8188).
"""

import asyncio
import json
import uuid
from typing import Any, Callable, Dict, Optional

import httpx
import websockets

# Nodi minimi che il motore deve esporre per il workflow ref2va
REQUIRED_NODES = (
    "MiniMaxH3ReferenceToVideo",
    "H3MemoryOptimization",
    "H3AIMDOResidencyLimiter",
    "H3SparseAttention",
)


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
        self, unet_name: str, clip_name: str, video_vae: str, audio_vae: str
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
                else {"clip_name": clip_name, "type": "minimax", "device": "default"},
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

        async with websockets.connect(ws_url, max_size=16 * 1024 * 1024) as ws:
            async with httpx.AsyncClient(timeout=30.0) as client:
                res = await client.post(
                    f"{self.http_base}/prompt",
                    json={"prompt": prompt_graph, "client_id": client_id},
                )
                res.raise_for_status()
                prompt_id = res.json()["prompt_id"]

            while True:
                raw_msg = await ws.recv()
                if isinstance(raw_msg, bytes):
                    # Frame di anteprima VHS: [4B type=1][4B index][16B node_id][JPEG]
                    if len(raw_msg) > 24 and raw_msg[:4] == b"\x00\x00\x00\x01":
                        jpeg = raw_msg[24:]
                        if jpeg:
                            import base64 as _b64

                            data_url = "data:image/jpeg;base64," + _b64.b64encode(jpeg).decode()
                            if progress_cb:
                                progress_cb({"preview": data_url})
                    continue
                msg = json.loads(raw_msg)
                m_type = msg.get("type")
                data = msg.get("data", {})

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