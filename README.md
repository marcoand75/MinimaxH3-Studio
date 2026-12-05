# MiniMax H3 Studio & API Server

Server applicativo stand-alone (Windows 10/11 x64) che incapsula un motore **Mini-ComfyUI headless**
dedicato al workflow **MiniMax H3 Reference-to-Video (`ref2va`)** con generazione audio stereo nativa,
ed espone REST API + WebSocket per controllo remoto, coda job, telemetria e lifecycle dei modelli.

- **Web UI** (Setup Wizard + Dashboard + Studio) servita su `http://127.0.0.1:8000`
- **REST API** documentata su `/docs` (FastAPI/OpenAPI)
- **WebSocket** eventi real-time su `/ws/events`

## Avvio rapido

```bat
start.bat
```

Lo script verifica/crea il runtime Python isolato (`runtime\venv`), installa le dipendenze
dell'orchestratore e avvia il server. Al primo avvio si apre automaticamente il **Setup Wizard**:
i 5 file modello sono già preconfigurati con puntamento diretto alla libreria esistente
`M:\ComfyUI_windows_portable\ComfyUI\models` (nessuna copia, nessuno spostamento).

## Struttura

```text
├── start.bat                 # entry-point Windows
├── config.json               # configurazione persistente (percorsi, asset singoli, rete)
├── AGENTS.md                 # regole operative per agenti/sviluppatori
├── docs/                     # ARCHITECTURE, API, MODELS, DEPLOYMENT, DECISIONS
├── app/
│   ├── main.py               # server FastAPI, lifecycle, middleware auth
│   ├── config.py             # modelli Pydantic v2 & persistenza atomica config.json
│   ├── asset_manager.py       # risoluzione percorsi singoli file, link NTFS, hash check
│   ├── installer_manager.py  # setup guidato, download chunked con resume/retry
│   ├── supervisor.py          # gestione processo ComfyUI + Windows Job Object
│   ├── comfy_client.py        # client HTTP/WS interno + load/unload VRAM
│   ├── workflow_builder.py    # mutatore grafo API JSON (Safetensors/GGUF + 1..9 Ref)
│   ├── job_queue.py           # coda FIFO SQLite WAL + store job persistente
│   ├── telemetry.py           # monitoraggio GPU/VRAM/RAM via pynvml/psutil
│   ├── bootstrap_engine.py    # provisioning Mini-ComfyUI + custom nodes
│   ├── templates/h3_ref2va_api.json   # grafo base derivato dal workflow utente
│   └── ui/index.html          # Web UI completa (Setup Wizard + Admin + Studio)
├── data/inputs/              # staging upload immagini di riferimento
├── engine/ComfyUI/           # core ComfyUI minimale + models_registry + custom_nodes
├── outputs/                  # video MP4 generati
└── temp_downloads/           # download parziali (.part) con resume
```

`runtime/`, `engine/ComfyUI/` (contenuto installato) e `outputs/` non sono versionati: sono
rigenerati dal bootstrap o dal primo run.

## Asset modello (puntamento diretto, zero duplicazione)

| Slot | File preconfigurato (in `config.json`) | Nodo target |
| --- | --- | --- |
| `unet_model` | `M:\...\models\diffusion_models\MINIMAX-H3\minimax_h3_ref2va_pruned_int8_convrot.safetensors` | `UNETLoader` (127) |
| `text_encoder` | `M:\...\models\text_encoders\qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | `CLIPLoader` (128) |
| `video_vae` | `M:\...\models\vae\minimax_h3_video_vae_fp16.safetensors` | `VAELoader` (119) |
| `audio_vae` | `M:\...\models\vae\minimax_h3_audio_vae_fp32.safetensors` | `VAELoader` (120) |
| `turbo_lora` | `M:\...\models\loras\minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors` | `LoraLoaderModelOnly` (145) |

Ogni slot è modificabile a caldo da UI/API (`PUT /api/v1/models/assets`). I file `.gguf` commutano
automaticamente i loader su `UnetLoaderGGUF`/`CLIPLoaderGGUF`. Dettagli e varianti disponibili in
`docs/MODELS.md`.

## Endpoint principali

| Metodo | Endpoint | Descrizione |
| --- | --- | --- |
| `GET` | `/api/v1/engine/status` | stato motore + telemetria GPU/VRAM/RAM |
| `POST` | `/api/v1/engine/start` \| `stop` \| `restart` | ciclo di vita motore |
| `POST` | `/api/v1/models/unload` | `POST /free` su ComfyUI (scarica pesi, mantiene server) |
| `POST` | `/api/v1/models/preload` | pre-carica UNet/CLIP/VAE in VRAM |
| `GET`/`PUT` | `/api/v1/models/assets` | lettura/aggiornamento percorsi singoli file |
| `POST` | `/api/v1/generate` | job asincrono (202) — 1..9 immagini di riferimento |
| `POST` | `/api/v1/generate/sync` | job sincrono (ritorna payload o stream MP4) |
| `GET` | `/api/v1/jobs` / `/api/v1/jobs/{id}` | coda e stato job |
| `DELETE` | `/api/v1/jobs/{id}` | rimuove da coda o interrompe esecuzione |
| `GET` | `/api/v1/outputs/{filename}` | download/stream MP4 |
| `GET`/`PATCH` | `/api/v1/config` | configurazione completa / patch parziale |
| `GET` | `/api/v1/fs/browse` | esplorazione directory per il file-picker |
| `WS` | `/ws/events` | telemetria 2s, log motore, progresso job/download |

Contratto completo: `docs/API.md`.

## Documentazione

- `docs/ARCHITECTURE.md` — componenti, flusso dati, porte, lifecycle
- `docs/API.md` — contratto REST/WebSocket completo
- `docs/MODELS.md` — inventario verificato dei modelli su `M:` e convenzioni
- `docs/DEPLOYMENT.md` — installazione, prerequisiti, bootstrap motore, smoke test
- `docs/DECISIONS.md` — decisioni architetturali (ADR) e scostamenti motivati dal piano

## Nota prompt

Il nodo nativo presenta automaticamente le reference come `<Picture i>: ` in ordine; i tag
`<Image N>` usati nei prompt restano convenzione testuale dell'utente (vedi `docs/MODELS.md`).