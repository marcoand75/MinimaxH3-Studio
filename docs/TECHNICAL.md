# Panoramica tecnica

Struttura del progetto, asset modello, endpoint e dettagli dei flussi. Per una presentazione delle
funzionalità vedi il [README](../README.md); versione inglese in [TECHNICAL.en.md](TECHNICAL.en.md).

MiniMax H3 Studio è un server applicativo stand-alone (FastAPI) che incapsula un motore **Mini-ComfyUI
headless** dedicato a **MiniMax H3 Reference-to-Video (`ref2va`)** con audio stereo nativo.

- **Web UI** su `http://127.0.0.1:8000`
- **REST API** documentata su `/docs` (FastAPI/OpenAPI)
- **WebSocket** eventi real-time su `/ws/events`

## Struttura

```text
├── start.bat                 # entry-point Windows
├── start.sh                  # entry-point Linux (vedi docs/LINUX.md)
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
| `char_swap_unet` | `models\diffusion_models\viggle_remake_swap-Q4_K_M.gguf` (14.3 GB, consigliato 8 GB) | `UnetLoaderGGUF` (100) |
| `char_swap_unet_int8` | `models\diffusion_models\viggle_remake_swap_pruned_int8_convrot.safetensors` (opzionale ≥16 GB) | `UNETLoader` (100) |
| `upscale_fast_2x` | `models\upscale_models\RealESRGAN_x2plus.pth` (64 MB) | `UpscaleModelLoader` (201) |

Ogni slot è modificabile a caldo da UI/API (`PUT /api/v1/models/assets`). I file `.gguf` commutano
automaticamente i loader su `UnetLoaderGGUF`/`CLIPLoaderGGUF`. Dettagli e varianti disponibili in
[`MODELS.md`](MODELS.md).

## Endpoint principali

| Metodo | Endpoint | Descrizione |
| --- | --- | --- |
| `GET` | `/api/v1/engine/status` | stato motore + telemetria GPU/VRAM/RAM |
| `POST` | `/api/v1/engine/start` \| `stop` \| `restart` | ciclo di vita motore |
| `POST` | `/api/v1/models/unload` | `POST /free` su ComfyUI (scarica pesi, mantiene server) |
| `POST` | `/api/v1/models/preload` | pre-carica UNet/CLIP/VAE in VRAM |
| `GET`/`PUT` | `/api/v1/models/assets` | lettura/aggiornamento percorsi singoli file |
| `POST` | `/api/v1/generate` | job asincrono (202) — `ref2va`, `fl2va` o `char_swap` |
| `POST` | `/api/v1/generate/sync` | job sincrono (ritorna payload o stream MP4) |
| `POST` | `/api/v1/staging/video` | upload video sorgente (`char_swap`) + calcolo frame $17n+5$ |
| `GET` | `/api/v1/jobs` / `/api/v1/jobs/{id}` | coda e stato job (`queued`, `running`, `upscaling`, `completed`) |
| `POST` | `/api/v1/jobs/{id}/postprocess` | accoda Pass 2 (Upscale + RIFE) su un job dello Storico |
| `DELETE` | `/api/v1/jobs/{id}/postprocess` | elimina solo il video enhanced preservando l'originale |
| `GET` | `/api/v1/jobs/{id}/export` | ZIP Dual-Output (`_original.mp4` + `_enhanced.mp4` + `manifest.json`) |
| `DELETE` | `/api/v1/jobs/{id}` | rimuove da coda o interrompe esecuzione |
| `GET` | `/api/v1/outputs/{filename}` | download/stream MP4 |
| `GET`/`PATCH` | `/api/v1/config` | configurazione completa / patch parziale |
| `GET` | `/api/v1/fs/browse` | esplorazione directory per il file-picker |
| `WS` | `/ws/events` | telemetria 2s, log motore, progresso job/download |

Contratto completo: [`API.md`](API.md).

## Character Swap (Viggle Remake GGUF) & Post-Processing Globale

- **Character Swap (`T11_character_swap`):** sostituisce la persona in un video sorgente preservando movimenti, inquadratura, ambiente e traccia audio originale tramite `viggle_remake_swap-Q4_K_M.gguf` (14.3 GB, ottimizzato 8 GB VRAM) e `ComfyUI-Viggle-Remake` (`RemakeConditioning`, `RemakeKeyframeUntil`, `RemakeNoise`).
  - **Step 2:** carica il **Video Sorgente (`<Video 1>`)** (minimo 90 frame / 3.75 s a 24 fps, multipli $17n+5$) + `ref_1` Persona da sostituire (obbligatoria) + eventuali `ref_2` Accessori/Outfit e `ref_3` Ambiente. Il video allegato viene salvato automaticamente dentro i progetti (`data/projects/<id>/assets/`).
  - **Step 4–5:** `ManualSigmas` ufficiali Viggle Remake (`1.0, 0.990476, 0.965243, 0.923077, 0.8, 0.631579, 0.0`), supporto `pins` (`""` o `"0"`), campo opzionale *Persona da sostituire* e prompt a 6 sezioni specifico per `[video editing + character replacement]` (anche via **Componi con AI**).
- **Post-Processing Globale (Pass 2 Disaccoppiato · Dual-Output):** comune a tutti i flussi (`Ref2VA`, `FL2VA`, `Character Swap`) e rieseguibile on-demand dallo Storico.
  - Al termine del Pass 1 salva sempre il video originale (`_original.mp4`), invia `POST /free` a ComfyUI per liberare tutta la VRAM, quindi esegue **Upscale 2x (`RealESRGAN_x2plus.pth`)** e/o **Interpolazione RIFE (`rife49.pth`, 48/60 fps)** salvando `_enhanced.mp4` affiancato.
  - **Coda GPU unica & Storico affiancato:** durante il Pass 2 il job resta in stato `upscaling` (con barra percentuale live e tasto `Annulla`) serializzato nella coda FIFO single-GPU; al termine mostra i due player affiancati (**Originale** vs **Post-Processato**), con eliminazione con conferma del solo video enhanced ed export ZIP Dual-Output.
- **Avvio senza finestra DOS:** `start.bat` chiude subito la console dopo il lancio di `pythonw -m app.desktop` (e conferma alla chiusura del programma); in alternativa usa [`MiniMaxH3Studio.vbs`](../MiniMaxH3Studio.vbs) per avvio diretto senza finestra DOS.

## Nota prompt

Il nodo nativo presenta automaticamente le reference come `<Picture i>: ` in ordine; i tag
`<Image N>` usati nei prompt restano convenzione testuale dell'utente (vedi [`MODELS.md`](MODELS.md)).
