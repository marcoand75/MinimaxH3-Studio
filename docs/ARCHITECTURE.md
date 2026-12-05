# Architettura

## Componenti

```text
+-----------------------------------------------------------------------------+
|  CLIENT RETE (n8n, Script, App)              WEB UI ADMIN & STUDIO (:8000)  |
+--------------------------------------+--------------------------------------+
                                        | HTTP REST / WebSocket (JSON/Binary)
                                        v
+-----------------------------------------------------------------------------+
|  ORCHESTRATORE FASTAPI (Python 3.12/3.13)                                   |
|  +-- Config & Asset Registry (config.json + validazione Pydantic v2)        |
|  +-- Asset Linker (Hardlink/Symlink | extra_model_paths.yaml diretto)       |
|  +-- Chunked Download Manager (HTTP Range Resume, SHA256, Retry, Temp Dir)  |
|  +-- Windows Process Supervisor (Job Object KILL_ON_JOB_CLOSE + Watchdog)   |
|  +-- VRAM & Model Lifecycle Controller (/free, Preload, Hard Restart)       |
|  +-- Single-GPU FIFO Job Queue (asyncio.Queue + SQLite WAL storico)         |
|  +-- Dynamic Graph Mutator (parametri, 1..9 Ref Images, LoRA, GGUF switch)  |
+--------------------------------------+--------------------------------------+
                                        | Internal Loopback (127.0.0.1:8188)
                                        v
+-----------------------------------------------------------------------------+
|  MINI-COMFYUI ENGINE (Headless, zero UI, zero ComfyUI-Manager)              |
|  +-- Core ComfyUI (nodo nativo MiniMaxH3ReferenceToVideo)                    |
|  +-- Custom Node: H3-Optimizations (MemoryOpt, AIMDOResidency, SparseAttn) |
|  +-- Custom Node: ComfyUI-GGUF (pesi .gguf per UNet/CLIP)                    |
+-----------------------------------------------------------------------------+
```

## Flusso di una generazione

1. Il client chiama `POST /api/v1/generate` (JSON con `ref_images`: base64/URL/path locale, o
   `multipart/form-data`).
2. `main.py` staginga le reference in `data/inputs/` (`_stage_reference_images`), crea il job
   (persistito in SQLite via `JobStore`) e lo accoda in `JOB_QUEUE` (risposta `202`).
3. Il worker FIFO (`queue_worker`) ensemble:
   - avvia il motore se necessario (`supervisor.start()`);
   - risincronizza gli asset (`AssetLinker.sync_all_assets()`);
   - costruisce il grafo (`H3WorkflowBuilder.build`, da `app/templates/h3_ref2va_api.json`);
   - esegue su ComfyUI via `comfy_client.execute_prompt_and_wait` (WebSocket per il progresso);
   - raccoglie l'output dal nodo `149` (`SaveVideo`) e aggiorna job/storico;
   - chiama l'eventuale webhook.
4. Telemetria GPU/VRAM/RAM (`telemetry.py`, campione ogni 2s), log motore e progresso job/download
   sono trasmessi su `/ws/events`.

## Lifecycle del motore

- `start`: verifica `engine/ComfyUI/main.py`, lancia il processo con
  `--listen 127.0.0.1 --port 8188 --output-directory <output_dir> --input-directory <staging>
   --cuda-device <id>` + `extra_cli_args` (`--disable-auto-launch`, `--disable-metadata`),
  attende readiness su `/system_stats` (fino a 60s), lega il processo al Job Object.
- `stop`: `terminate()` → attesa 10s → `kill()`; il Job Object garantisce la chiusura dell'intero
  albero dei processi e il rilascio della VRAM anche in caso di crash dell'orchestratore.
- `restart`: stop + risync symlink/extra_model_paths + start.

## Porte e rete

| Interfaccia | Default | Note |
| --- | --- | --- |
| API/UI orchestratore | `0.0.0.0:8000` | `network.host/port`; API Key opzionale (`network.api_key`) |
| Motore ComfyUI | `127.0.0.1:8188` | solo loopback, mai esposto in LAN |

## Persistenza

| Risorsa | Percorso | Formato |
| --- | --- | --- |
| Configurazione | `config.json` | scrittura atomica (`.tmp` + `os.fsync` + `os.replace`) |
| Storico job/download | `data/state.db` | SQLite WAL |
| Staging reference | `data/inputs/` | file immagine |
| Output video | `outputs/` (configurabile) | MP4 (SaveVideo 149) |
| Download parziali | `temp_downloads/` (configurabile) | `*.part` con resume HTTP Range |