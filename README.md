# MiniMax H3 Studio & API Server

[![CI](https://github.com/marcoand75/MiniMaxH3-Studio/actions/workflows/ci.yml/badge.svg)](https://github.com/marcoand75/MiniMaxH3-Studio/actions/workflows/ci.yml)
[![Docs](https://github.com/marcoand75/MiniMaxH3-Studio/actions/workflows/pages.yml/badge.svg)](https://github.com/marcoand75/MiniMaxH3-Studio/actions/workflows/pages.yml)
[![Release](https://img.shields.io/github/v/release/marcoand75/MiniMaxH3-Studio?label=release)](https://github.com/marcoand75/MiniMaxH3-Studio/releases/latest)
[![License](https://img.shields.io/badge/License-MIT-blue.svg)](https://github.com/marcoand75/MinimaxH3-Studio/blob/main/LICENSE)
[![Python](https://img.shields.io/badge/Python-3.12%2F3.13-3776AB)](https://python.org)
[![Windows](https://img.shields.io/badge/Windows-10%2F11-0078D6)](https://microsoft.com/windows)
[![Linux](https://img.shields.io/badge/Linux-x86__64%20%2B%20NVIDIA-FCC624)](docs/LINUX.md)

Server applicativo stand-alone (Windows 10/11 x64 e Linux x86_64 con GPU NVIDIA) che incapsula un motore **Mini-ComfyUI headless**
dedicato al workflow **MiniMax H3 Reference-to-Video (`ref2va`)** con generazione audio stereo nativa,
ed espone REST API + WebSocket per controllo remoto, coda job, telemetria e lifecycle dei modelli.

- **Web UI** (Setup Wizard + Dashboard + Studio) servita su `http://127.0.0.1:8000`
- **REST API** documentata su `/docs` (FastAPI/OpenAPI)
- **WebSocket** eventi real-time su `/ws/events`
- **App portatile**: setup con scelta della destinazione, ambiente indipendente (venv isolato,
  installazione offline dal wheelhouse) e **aggiornamento incrementale** che preserva
  configurazioni e dati utente — [`docs/INSTALLER.md`](docs/INSTALLER.md)

> **Novità 1.4.0 — supporto Linux (sperimentale):** disponibile il pacchetto `*-linux.tar.gz` per
> Linux x86_64 + GPU NVIDIA. **È ancora da testare e verificare su hardware reale**: Windows resta
> la piattaforma principale e non cambia. Dalla 1.3.2 anche durata libera, reference video/audio e
> keyframe realmente usati dal modello, Prompt Director AI più preciso e correzioni su durata UI,
> RIFE 60 fps e Character Swap — vedi [`CHANGELOG.md`](CHANGELOG.md).

> **English version:** [`README.en.md`](README.en.md) · **Sito ufficiale:** https://marcoand75.github.io/MinimaxH3-Studio/

## Anteprima interfaccia

| Reference & Ruoli (Step 2) | Stile & Prompt AI (Step 5) |
| :---: | :---: |
| ![Studio Step 2](web/assets/img/04-studio-step2-immagini-caricate.webp) | ![Studio Step 5](web/assets/img/07-studio-step5-stile.webp) |

| Review & Generazione (Step 6) | Storico & Export |
| :---: | :---: |
| ![Studio Step 6](web/assets/img/08-studio-step6-review.webp) | ![Storico](web/assets/img/11-storico.webp) |

## Installazione (pacchetto portable o installer)

```powershell
# Pacchetto zip: estrai e lancia il setup (scegli destinazione, modelli, cartelle)
Expand-Archive .\MiniMaxH3-Studio-1.0.0-portable.zip -DestinationPath C:\MiniMaxH3-Studio
powershell -ExecutionPolicy Bypass -File C:\MiniMaxH3-Studio\setup\Setup.ps1

# Oppure dal codice sorgente (questa cartella)
setup\Setup.ps1
```

Il setup rileva la libreria modelli esistente (`M:\ComfyUI_windows_portable\ComfyUI\models`),
precompila i 5 slot, crea il venv isolato, installa le dipendenze (anche offline dal
wheelhouse `wheels/`) e provisiona il motore. Su un'installazione esistente esegue
l'**aggiornamento incrementale**: solo i file realmente cambiati, con backup di `config.json`.

**Linux (sperimentale, da testare e verificare):** `./setup/setup.sh` e poi `./start.sh` — requisiti,
opzioni e differenze in [`docs/LINUX.md`](docs/LINUX.md). Segnala eventuali problemi su GitHub.

## Avvio rapido (dopo il setup)

```bat
start.bat
```

Al primo avvio si apre il browser su `http://127.0.0.1:8000`: se i 5 file modello sono
stati rilevati si apre direttamente la Dashboard, altrimenti il **Setup Wizard**.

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
`docs/MODELS.md`.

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

Contratto completo: `docs/API.md`.

## Documentazione

| Documento | Contenuto |
| --- | --- |
| [`docs/INSTALLER.md`](docs/INSTALLER.md) | pacchetto portable, installer, aggiornamento incrementale, percorsi |
| [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) | guida utente completa (IT) |
| [`docs/guide/index.md`](docs/guide/index.md) | guida per vista con screenshot: Studio, Progetti, Libreria, Storico, Configurazione, assistente AI |
| [`docs/PROMPT_LIBRARY.md`](docs/PROMPT_LIBRARY.md) | libreria parametrica di testi e prompt |
| [`docs/RULES.md`](docs/RULES.md) | regole di generazione H3 (Ref2VA, CPU text encoder, SageAttention, resize ref, fasce VRAM) |
| [`docs/FAQ.md`](docs/FAQ.md) | domande frequenti |
| [`docs/API.md`](docs/API.md) | contratto REST/WebSocket completo |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | componenti, flusso dati, porte, lifecycle |
| [`docs/MODELS.md`](docs/MODELS.md) | inventario verificato dei modelli su `M:` e convenzioni |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | prerequisiti, bootstrap motore, smoke test, troubleshooting |
| [`docs/BUILD.md`](docs/BUILD.md) | build locale: wheelhouse, portable zip, installer |
| [`docs/RELEASE.md`](docs/RELEASE.md) | processo di rilascio e versioning |
| [`docs/DECISIONS.md`](docs/DECISIONS.md) | decisioni architetturali (ADR) e scostamenti motivati dal piano |
| [`THIRD-PARTY-NOTICES.txt`](THIRD-PARTY-NOTICES.txt) | attribuzioni e licenze verificate delle terze parti |
| [`CONTRIBUTING.md`](CONTRIBUTING.md), [`SECURITY.md`](SECURITY.md), [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) | governo del progetto |

## Character Swap (Viggle Remake GGUF) & Post-Processing Globale

- **Character Swap (`T11_character_swap`):** sostituisce la persona in un video sorgente preservando movimenti, inquadratura, ambiente e traccia audio originale tramite `viggle_remake_swap-Q4_K_M.gguf` (14.3 GB, ottimizzato 8 GB VRAM) e `ComfyUI-Viggle-Remake` (`RemakeConditioning`, `RemakeKeyframeUntil`, `RemakeNoise`).
  - **Step 2:** carica il **Video Sorgente (`<Video 1>`)** (minimo 90 frame / 3.75 s a 24 fps, multipli $17n+5$) + `ref_1` Persona da sostituire (obbligatoria) + eventuali `ref_2` Accessori/Outfit e `ref_3` Ambiente. Il video allegato viene salvato automaticamente dentro i progetti (`data/projects/<id>/assets/`).
  - **Step 4–5:** `ManualSigmas` ufficiali Viggle Remake (`1.0, 0.990476, 0.965243, 0.923077, 0.8, 0.631579, 0.0`), supporto `pins` (`""` o `"0"`), campo opzionale *Persona da sostituire* e prompt a 6 sezioni specifico per `[video editing + character replacement]` (anche via **Componi con AI**).
- **Post-Processing Globale (Pass 2 Disaccoppiato · Dual-Output):** comune a tutti i flussi (`Ref2VA`, `FL2VA`, `Character Swap`) e rieseguibile on-demand dallo Storico.
  - Al termine del Pass 1 salva sempre il video originale (`_original.mp4`), invia `POST /free` a ComfyUI per liberare tutta la VRAM, quindi esegue **Upscale 2x (`RealESRGAN_x2plus.pth`)** e/o **Interpolazione RIFE (`rife49.pth`, 48/60 fps)** salvando `_enhanced.mp4` affiancato.
  - **Coda GPU unica & Storico affiancato:** durante il Pass 2 il job resta in stato `upscaling` (con barra percentuale live e tasto `Annulla`) serializzato nella coda FIFO single-GPU; al termine mostra i due player affiancati (**Originale** vs **Post-Processato**), con eliminazione con conferma del solo video enhanced ed export ZIP Dual-Output.
- **Avvio senza finestra DOS:** `start.bat` chiude subito la console dopo il lancio di `pythonw -m app.desktop` (e conferma alla chiusura del programma); in alternativa usa [`MiniMaxH3Studio.vbs`](MiniMaxH3Studio.vbs) per avvio diretto senza finestra DOS.

## Nota prompt

Il nodo nativo presenta automaticamente le reference come `<Picture i>: ` in ordine; i tag
`<Image N>` usati nei prompt restano convenzione testuale dell'utente (vedi `docs/MODELS.md`).


## Licenza

Distribuito sotto licenza **MIT** — vedi [`LICENSE`](LICENSE).  
Per le licenze dei componenti e modelli di terze parti, vedi [`THIRD-PARTY-NOTICES.txt`](THIRD-PARTY-NOTICES.txt).
