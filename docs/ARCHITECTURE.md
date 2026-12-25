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

## Video lunghi (catena di clip)

`app/long_video.py` pianifica le clip, divide il prompt, prepara gli override di ogni clip e aggiunge al grafo normale due nodi: `180 H3ChainContinue` (coda della clip precedente) e `181 H3ChainSaveLatent`. Il builder dei grafi non cambia. Il worker esegue un `/prompt` per clip, poi un grafo a parte con `H3ChainAssemble`, che decodifica i latenti salvati una clip alla volta, taglia a metà della sovrapposizione, applica un unico guadagno audio e codifica una volta.

Griglia: 39 frame di sovrapposizione = 12 latenti video e 65 latenti audio esatti. Il taglio a metà sovrapposizione dà gli stessi fotogrammi di una decodifica continua, perché il VAE lavora a blocchi di 17 frame.

Su disco: `outputs/long_videos/<job_id>/{manifest.json, clips/, latents/, old/}`; il video finale è `outputs/<job_id>_original.mp4`. Il manifest è salvato dopo ogni clip ed è ciò che permette ripresa, rigenerazione e prolungamento (`ChainStore.extend` aggiunge clip in coda e rimette il lavoro in coda: vengono calcolate solo quelle nuove, poi si rifà l'unione). Con `extended.scenes` ogni scena viene pianificata a parte (`plan_scenes`) e i testi si dividono solo fra le clip della stessa scena.

## Flusso dell'assistente AI (AIMODE)

L'AI è un **componente client-side assistito dal backend**: l'UI decide *quando* e
*cosa* inviare, il backend proxy verso il provider OpenAI-compatible.

```
UI (index.html)
  │
  ├─ h3AiContext()  ──────────────► contesto strutturato della scena
  │                                  tier, uso scena, camera, luci, stile,
  │                                  musica, azione, dialogo, overlay, titoli,
  │                                  + reference[] con ruolo/nome/descrizione
  │
  ├─ POST /api/v1/ai/describe-image ──► app/ai_client.py: describe_image()
  │                                      → provider.vision_model
  │                                      ↳ descrizione SALVATA PER FOTO
  │                                        (resource_library: img.description)
  │                                        ↳ finisce in buildComposedPrompt()
  │                                          → subject_definitions → prompt
  │
  ├─ POST /api/v1/ai/enhance ─────────► app/ai_client.py: enhance_text()
  │                                      → provider.chat_model
  │                                      (contesto in blocchi separati)
  │
  ├─ POST /api/v1/ai/compose-prompt ───► app/ai_client.py: compose_prompt()
  │                                      → provider.chat_model
  │                                      (spec con chiavi top-level esplicite)
  │
  └─ POST /api/v1/ai/mermaid ─────────► provider.chat_model
```

### Invarianti

1. **Il contesto è obbligatorio.** Ogni chiamata generativa porta con sé il contesto
   della scena: senza, l'AI produce testo incoerente con i contenuti da generare.
   Le eccezioni sono le 4 endpoint generative, che rispondono `400` se
   `ai.aimode` è disattivato.
2. **La descrizione è per-foto, non per-item.** Un item con N foto ha N
   descrizioni: quando lo slot cambia foto, la descrizione cambia con essa.
3. **Il prompt composto non viene sovrascritto.** `state.promptEdited = true` dopo
   una modifica manuale o un enhance AI: `renderStepPanels()` smette di
   ricalcolare il prompt da template.
4. **I prompt di sistema sono persistiti.** Il config su disco conserva le
   istruzioni salvate; i default aggiornati non le sovrascrivono. Il pulsante
   «Ripristina default prompt» le riporta alle istruzioni correnti
   (`GET /api/v1/ai/default-prompts`).

### Componenti

- `app/ai_client.py` — client OpenAI-compatible: `chat_completion()`,
  `describe_image()`, `enhance_text()`, `compose_prompt()`, `list_models()`.
- `app/config.py` — `AIConfig` (provider, `aimode`) e `AIPromptsConfig` (istruzioni
  di sistema).
- `app/resource_library.py` — persiste `description` per immagine.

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