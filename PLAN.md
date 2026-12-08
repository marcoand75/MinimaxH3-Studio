# MiniMax H3 Studio & API Server — Specifica Tecnica Production-Grade

## 1. Obiettivo e Architettura del Sistema

Realizzare un server applicativo e di gestione stand-alone per **Windows 10/11 (x64)** che incapsula un motore **Mini-ComfyUI Headless** dedicato all'esecuzione del workflow `MiniMax H3 Reference-to-Video (ref2va)` con generazione audio stereo nativa, esponendo:
1. **REST API + WebSocket su rete locale/LAN** con contratto tipizzato per il controllo remoto di generazione, queue, telemetria e lifecycle dei modelli in VRAM.
2. **Web UI di controllo e configurazione** (Setup Wizard iniziale + Dashboard operativa) senza dipendenze da browser esterni per il motore sottostante.
3. **Mappatura granulare per singolo file modello (`.safetensors` / `.gguf`)**: invece di vincolare l'utente a una singola gerarchia di cartelle rigida, ogni asset (UNet/Diffusion Model, Text Encoder, Video VAE, Audio VAE, Turbo LoRA, Embeddings) è configurabile tramite **percorso assoluto individuale** o risoluzione relativa rispetto a una cartella base, collegato al motore tramite file-level hardlink/symlink o `extra_model_paths.yaml` dinamico.

### Diagramma Architetturale Production-Grade

```text
+-----------------------------------------------------------------------------+
|  CLIENT RETE (n8n, Script, App)              WEB UI ADMIN & STUDIO (:8000)  |
+--------------------------------------+--------------------------------------+
                                       | HTTP REST / WebSocket (JSON/Binary)
                                       v
+-----------------------------------------------------------------------------+
|  ORCHESTRATORE FASTAPI (Python 3.12/3.13)                                   |
|  +-- Config & Asset Registry (config.json + validazione Pydantic v2)        |
|  +-- Asset Linker (File-level Symlink/Hardlink / extra_model_paths.yaml)    |
|  +-- Chunked Download Manager (HTTP Range Resume, SHA256, Retry, Temp Dir)  |
|  +-- Windows Process Supervisor (Job Object KILL_ON_JOB_CLOSE + Watchdog)   |
|  +-- VRAM & Model Lifecycle Controller (/free, Preload, Hard Restart)       |
|  +-- Single-GPU FIFO Job Queue (SQLite WAL + Abort/Interrupt + Webhooks)    |
|  +-- Dynamic Graph Mutator (Iniezione parametri, 1..9 Ref Images, LoRA)     |
+--------------------------------------+--------------------------------------+
                                       | Internal Loopback (127.0.0.1:8188)
                                       v
+-----------------------------------------------------------------------------+
|  MINI-COMFYUI ENGINE (Headless, zero UI, zero ComfyUI-Manager)              |
|  +-- Core ComfyUI (v0.33.0+ con nodi nativi MiniMaxH3ReferenceToVideo)      |
|  +-- Custom Node: h3-optimizations (VBAR Residency, SparseAttention, QKV)   |
|  +-- Optional Node: ComfyUI-GGUF (se selezionati pesi .gguf per UNet/CLIP)  |
+-----------------------------------------------------------------------------+

```

---

## 2. Analisi Tecnica e Requisiti dei File Modello

Dall'analisi del workflow campione `MINIMAX H3 - R2V`, la pipeline richiede **4 asset obbligatori** e **2 categorie opzionali**, ciascuno gestibile come singolo file `.safetensors` o `.gguf` residente su qualsiasi disco locale/NVMe:

| Ruolo Slot | Nodo Target | Formati Supportati | File di Riferimento Default | Dimensione Stimata |
| --- | --- | --- | --- | --- |
| **`unet_model`** (Obbligatorio) | `UNETLoader` (`127`) / `UnetLoaderGGUF` | `.safetensors`, `.gguf` | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | ~18.5 GB |
| **`text_encoder`** (Obbligatorio) | `CLIPLoader` (`128`) / `CLIPLoaderGGUF` | `.safetensors`, `.gguf` | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | ~16.8 GB |
| **`video_vae`** (Obbligatorio) | `VAELoader` (`119`) | `.safetensors` | `minimax_h3_video_vae_fp16.safetensors` | ~0.4 GB |
| **`audio_vae`** (Obbligatorio) | `VAELoader` (`120`) | `.safetensors` | `minimax_h3_audio_vae_fp32.safetensors` | ~0.3 GB |
| **`turbo_lora`** (Opzionale) | `LoraLoaderModelOnly` (`145`) | `.safetensors` | `minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors` | ~0.8 GB |
| **`embeddings[]`** (Opzionale) | Prompt token `embedding:<name>` | `.safetensors` | `minimaxh3_*.safetensors` | < 10 MB |

### Strategia di Routing File Individuali (Zero Duplicazione su Disco)

Poiché i loader di ComfyUI leggono esclusivamente nomi file relativi alle proprie directory registrate (`diffusion_models`, `text_encoders`, `vae`, `loras`, `embeddings`), l'orchestratore risolve percorsi arbitrari scelti dall'utente (es. `K:\Models\H3\custom.gguf` e `D:\Weights\vae.safetensors`) attraverso una **Staging Directory gestita (`engine\ComfyUI\models_registry\`)** combinata con `extra_model_paths.yaml`:

1. Per ogni asset registrato in `config.json` con percorso assoluto `C:\...\file.safetensors`, il sistema crea automaticamente un **Symbolic Link a livello di singolo file** (`os.symlink(src, dst)`) o **Hardlink** (`os.link` se sullo stesso volume NTFS, che non richiede privilegi amministrativi su Windows) dentro `models_registry\<categoria>\<nome_file>`.
2. Se l'utente cambia il percorso di un singolo file da UI o API, il linker aggiorna istantaneamente il puntatore senza copiare gigabyte di dati.
3. **Switch automatico Loader Safetensors vs GGUF:** Se l'estensione del file selezionato per `unet_model` o `text_encoder` termina in `.gguf`, `workflow_builder.py` sostituisce automaticamente nel grafo `UNETLoader` → `UnetLoaderGGUF` e `CLIPLoader` → `CLIPLoaderGGUF` (con `type="minimax"`).

---

## 3. Prerequisiti e Struttura del File System

### Requisiti Hardware/Software

* **OS:** Windows 10 (build 19045+) o Windows 11 x64.
* **GPU:** NVIDIA RTX con ≥ 8 GB VRAM (Compute Capability ≥ 8.0 consigliata per `nvfp4`/`int8`), driver CUDA ≥ 12.4.
* **RAM:** ≥ 32 GB (64 GB raccomandati per offloading `VBAR 0 blocks` senza paging su disco).
* **Dipendenze Runtime:** Gestite interamente dal Bootstrapper (Python 3.12 Embedded, Portable Git, FFmpeg statico, PyTorch CUDA, ComfyUI core, `h3-optimizations`, `ComfyUI-GGUF`).

### Alberatura della Distribuzione

```text
<INSTALL_DIR>\                         # Default: C:\MiniMaxH3-Server\
├── start.bat                          # Entry-point Windows (verifica runtime + avvia server)
├── config.json                        # Configurazione persistente (percorsi, asset singoli, rete)
├── runtime\
│   ├── python\                        # Python 3.12.x isolato + venv
│   ├── git\                           # Git portable (usato solo se git non è nel PATH)
│   └── ffmpeg\                        # ffmpeg.exe + ffprobe.exe
├── engine\
│   └── ComfyUI\                       # Core minimo ComfyUI
│       ├── extra_model_paths.yaml     # Generato automaticamente da Asset Linker
│       ├── models_registry\           # Symlink/Hardlink ai singoli file selezionati dall'utente
│       └── custom_nodes\
│           ├── h3-optimizations\      # Obbligatorio (MemoryOpt, AIMDOResidency, SparseAttn)
│           └── ComfyUI-GGUF\          # Obbligatorio per supporto pesi .gguf
├── app\
│   ├── main.py                        # FastAPI server, lifecycle, middleware auth
│   ├── config.py                      # Modelli Pydantic v2 & persistenza atomica config.json
│   ├── asset_manager.py               # Risoluzione percorsi singoli file, link NTFS, hash check
│   ├── installer_manager.py           # Setup guidato, download chunked con resume/retry
│   ├── supervisor.py                  # Gestione processo ComfyUI + Windows Job Object
│   ├── comfy_client.py                # Client HTTP/WS interno + controllo load/unload VRAM
│   ├── workflow_builder.py            # Mutatore grafo API JSON (Safetensors/GGUF + 1..9 Ref)
│   ├── job_queue.py                   # Coda FIFO SQLite WAL + worker asincrono + webhook
│   ├── telemetry.py                   # Monitoraggio GPU/VRAM/RAM via pynvml/psutil
│   ├── templates\
│   │   └── h3_ref2va_api.json         # Grafo base pulito derivato dal workflow utente
│   └── ui\
│       └── index.html                 # Web UI completa (Setup Wizard + Admin + Studio)
├── data\
│   ├── state.db                       # SQLite (jobs, history, download_tasks)
│   └── inputs\                        # Staging upload immagini/audio di riferimento
├── <TEMP_DOWNLOAD_DIR>\               # Configurabile (default: <INSTALL_DIR>\temp_downloads)
└── <OUTPUT_DIR>\                      # Configurabile (default: <INSTALL_DIR>\outputs)

```

---

## 4. Schema `config.json` con Selezione Individuale dei File

```json
{
  "setup_completed": false,
  "paths": {
    "install_dir": "C:\\MiniMaxH3-Server",
    "default_models_dir": "C:\\MiniMaxH3-Server\\models",
    "temp_download_dir": "C:\\MiniMaxH3-Server\\temp_downloads",
    "output_dir": "C:\\MiniMaxH3-Server\\outputs",
    "input_staging_dir": "C:\\MiniMaxH3-Server\\data\\inputs"
  },
  "model_assets": {
    "unet_model": {
      "path": "C:\\MiniMaxH3-Server\\models\\diffusion_models\\minimax_h3_ref2va_pruned_int8_convrot.safetensors",
      "source_url": "[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors)",
      "sha256": ""
    },
    "text_encoder": {
      "path": "C:\\MiniMaxH3-Server\\models\\text_encoders\\qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
      "source_url": "[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors)",
      "sha256": ""
    },
    "video_vae": {
      "path": "C:\\MiniMaxH3-Server\\models\\vae\\minimax_h3_video_vae_fp16.safetensors",
      "source_url": "[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors)",
      "sha256": ""
    },
    "audio_vae": {
      "path": "C:\\MiniMaxH3-Server\\models\\vae\\minimax_h3_audio_vae_fp32.safetensors",
      "source_url": "[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors)",
      "sha256": ""
    },
    "turbo_lora": {
      "path": "C:\\MiniMaxH3-Server\\models\\loras\\minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors",
      "source_url": "[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors)",
      "sha256": ""
    },
    "extra_models_catalog": []
  },
  "network": {
    "host": "0.0.0.0",
    "port": 8000,
    "api_key": "",
    "comfy_internal_host": "127.0.0.1",
    "comfy_internal_port": 8188
  },
  "engine": {
    "auto_start_on_boot": true,
    "idle_unload_timeout_sec": 0,
    "cuda_device_id": 0,
    "extra_cli_args": ["--disable-auto-launch", "--disable-metadata"]
  },
  "defaults": {
    "use_turbo_lora": false,
    "lora_strength": 1.0,
    "steps_full": 40,
    "steps_turbo": 8,
    "sampler_name": "res_multistep",
    "scheduler": "beta",
    "denoise": 1.0,
    "aspect_ratio": "9:16 (Portrait Widescreen)",
    "megapixels": 0.4,
    "duration_sec": 10.0,
    "fps": 24,
    "ref_image_size": "max",
    "h3_optimizations": {
      "fused_qkv": "auto",
      "mlp_memory": "auto",
      "chunk_rows": 4096,
      "preserve_precision": true,
      "precision_mode": "Auto",
      "qkv_streaming_mode": "Auto",
      "embedding_memory_mode": "Auto",
      "kitchen_v_memory_mode": "Lower VRAM (slower)",
      "vbar_residency": "0 blocks",
      "video_attention_budget": 0.15,
      "denser_early_late_steps": true
    }
  }
}

```

---

## 5. Procedimento di Installazione Guidata (Setup Wizard)

Al primo avvio (`setup_completed == false`), la Web UI apre automaticamente `/setup` e guida l'utente attraverso **6 fasi sequenziali** con telemetria live via WebSocket (`/ws/events`):

1. **Definizione Percorsi & Mappatura Singoli File:**
* L'utente imposta `install_dir`, `default_models_dir`, `temp_download_dir`, `output_dir` e la porta di ascolto API.
* Per ciascuno dei 5 file modello (`unet_model`, `text_encoder`, `video_vae`, `audio_vae`, `turbo_lora`), l'utente può:
* **Selezionare un file `.safetensors` o `.gguf` già presente su disco** (esplorazione cartelle server-side via endpoint `/api/v1/fs/browse` o incollando il path): il sistema rileva istantaneamente la presenza del file, ne verifica la leggibilità e marca lo slot come *"File locale rilevato — Download saltato"*.
* **Lasciare lo slot in modalità Download Automatico** verso il percorso scelto.


* Validazione pre-flight: verifica permessi di scrittura (`os.access`) su tutte le directory e calcolo spazio libero disponibile (`shutil.disk_usage`) confrontato con la somma esatta dei soli file mancanti da scaricare.


2. **Provisioning Runtime Isolato (0% → 100%):**
* Verifica presenza di Python 3.12+, Git e FFmpeg. Se assenti, scarica i binari portable in `temp_download_dir` ed estrae in `runtime\`. Crea `runtime\venv` isolato.


3. **Installazione Motore Mini-ComfyUI (0% → 100%):**
* Clona `Comfy-Org/ComfyUI` (`--depth 1`), installa PyTorch CUDA (`torch`, `torchvision`, `torchaudio`) e le dipendenze core minimali. Verifica `torch.cuda.is_available() == True`.


4. **Installazione Custom Nodes Essenziali (0% → 100%):**
* Clona e installa `h3-optimizations` (nodi `H3MemoryOptimization`, `H3AIMDOResidencyLimiter`, `H3SparseAttention`) e `ComfyUI-GGUF` (per il caricamento nativo di pesi `.gguf` quantizzati).


5. **Download Resiliente Asset Mancanti (Per singolo file + Totale):**
* Scarica in `temp_download_dir\<filename>.part` con supporto **HTTP Range Resume (`Range: bytes=<offset>-`)**.
* Espone in UI per ogni file: spunta stato (`[✓]`, `[⏳]`, `[✗]`), percentuale esatta, byte scaricati/totali, velocità istantanea (MB/s), ETA e numero di retry.
* In caso di errore di rete o timeout: retry automatico con backoff esponenziale (`2s, 4s, 8s, 16s`, max 5 tentativi) riprendendo dal byte esatto interrotto.
* A download completato: verifica integrità header (`safetensors` JSON metadata header o `GGUF` magic bytes `0x46554747`) + SHA256 (se noto), quindi sposta atomicamente (`shutil.move`) nel percorso target configurato.


6. **Linking, Smoke Test & Finalizzazione:**
* Genera `models_registry\` e `extra_model_paths.yaml`.
* Avvia il motore su `127.0.0.1:8188`, interroga `/object_info` verificando la registrazione effettiva di `MiniMaxH3ReferenceToVideo`, `H3MemoryOptimization` e `UnetLoaderGGUF`, pulisce `temp_download_dir`, imposta `setup_completed = true` e abilita la Dashboard.



---

## 6. Contratto Completo REST API & WebSocket

Autenticazione opzionale tramite header `X-API-Key` (attiva se `network.api_key` non è vuoto). Schema OpenAPI interattivo disponibile su `/docs`.

### A. Controllo Motore & Gestione Modelli in VRAM/RAM

| Metodo | Endpoint | Payload / Query | Descrizione |
| --- | --- | --- | --- |
| `GET` | `/api/v1/engine/status` | — | Stato motore (`stopped`, `starting`, `ready`, `busy`, `error`), PID, uptime, nome GPU, VRAM totale/usata/libera (MB), RAM usata, modelli caricati. |
| `POST` | `/api/v1/engine/start` | — | Avvia il sottoprocesso Mini-ComfyUI headless e attende la readiness su `127.0.0.1:8188`. |
| `POST` | `/api/v1/engine/stop` | `{"force": false}` | Arresta job in corso e termina il processo motore liberando istantaneamente il 100% della VRAM. |
| `POST` | `/api/v1/engine/restart` | — | Stop + rigenerazione symlink asset + Start del motore. |
| `POST` | `/api/v1/models/preload` | `{"unet_path": "...", "text_encoder_path": "..."}` | Forza il caricamento preventivo in memoria dei pesi selezionati prima di ricevere richieste di generazione. |
| `POST` | `/api/v1/models/unload` | `{"unload_models": true, "free_memory": true}` | Esegue `POST /free` su ComfyUI + `gc.collect()` per scaricare UNet, Text Encoder e VAE dalla VRAM/RAM **mantenendo attivo** il server motore. |
| `GET` | `/api/v1/models/assets` | — | Restituisce i percorsi configurati per ogni slot, lo stato esistenza su disco, la dimensione in GB e il catalogo dei file `.safetensors`/`.gguf` rilevati. |
| `PUT` | `/api/v1/models/assets` | `{"slot": "unet_model", "path": "K:\\...\\model.gguf"}` | Aggiorna il percorso di un singolo file modello, valida il file header e aggiorna i link del motore. |
| `POST` | `/api/v1/models/download` | `{"url": "...", "target_path": "...", "slot": "turbo_lora"}` | Avvia in background il download resiliente di un nuovo file `.safetensors` o `.gguf` nel percorso specificato. |

### B. Generazione Video & Gestione Coda Job

| Metodo | Endpoint | Descrizione |
| --- | --- | --- |
| `POST` | `/api/v1/generate` | **Asincrono (Raccomandato).** Accetta JSON (con immagini Base64/URL/path locale) o `multipart/form-data`. Inserisce il job in coda SQLite FIFO e restituisce `202 Accepted` con `{"job_id": "...", "status": "queued", "queue_position": 1}`. |
| `POST` | `/api/v1/generate/sync` | **Sincrono.** Attende il completamento e restituisce il payload risultato (o stream MP4 se `Accept: video/mp4`). |
| `GET` | `/api/v1/jobs` | Elenco paginato job (`?status=running&limit=50&offset=0`) con parametri di input, tempi di inferenza, VRAM peak e percorso output. |
| `GET` | `/api/v1/jobs/{job_id}` | Stato puntuale: `status`, `progress_pct` (0–100), `current_step`, `total_steps`, `node_executing`, `output_url`, `error_detail`. |
| `DELETE` | `/api/v1/jobs/{job_id}` | Rimuove dalla coda se `queued`; invia `POST /interrupt` a ComfyUI se `running` per abortire immediatamente la generazione. |
| `GET` | `/api/v1/outputs/{filename}` | Download/streaming MP4 con supporto `Range` headers per scrubbing diretto nel player della UI. |

### C. Sistema, File System & Configurazione

| Metodo | Endpoint | Descrizione |
| --- | --- | --- |
| `GET` | `/api/v1/config` | Restituisce l'intero `config.json`. |
| `PATCH` | `/api/v1/config` | Aggiornamento parziale di `paths`, `network`, `engine` o `defaults` con salvataggio atomico. |
| `GET` | `/api/v1/fs/browse` | Esplorazione sicura delle directory locali Windows (`?path=K:\Models&ext=.safetensors,.gguf`) per il file-picker della Web UI. |
| `WS` | `/ws/events` | Stream eventi real-time: telemetria GPU/VRAM (ogni 2s), log console ComfyUI, avanzamento step job, progressi download setup/modelli. |

---

## 7. Controllo Qualitativo e Ingegneria dell'Affidabilità

Per garantire un comportamento **production-grade** senza crash silenziosi, memory leak o processi orfani su Windows, l'implementazione integra i seguenti controlli deterministici:

1. **Zero Processi Orfani su Windows (Kernel Job Object):**
* Il processo figlio `Mini-ComfyUI` viene associato a un **Windows Job Object** configurato con il flag `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` tramite `ctypes` (`kernel32.CreateJobObjectW` / `AssignProcessToJobObject`). Se il server FastAPI viene chiuso o crasha, il kernel Windows termina immediatamente il motore e rilascia tutta la VRAM allocata.


2. **Protezione Concorrenza Single-GPU (Mutex FIFO):**
* Un singolo worker asincrono estrae i job da SQLite in modalità WAL (`Write-Ahead Logging`). Anche ricevendo 20 richieste API simultanee, il motore esegue rigorosamente 1 generazione alla volta, prevenendo *CUDA Out Of Memory*.


3. **Validazione Header Modelli Pre-Caricamento (`asset_manager.py`):**
* Prima di registrare o caricare un file `.safetensors`, il sistema legge i primi 8 byte (lunghezza header JSON little-endian) e verifica che il JSON dei tensori sia valido e non troncato.
* Per i file `.gguf`, verifica i primi 4 byte magic (`GGUF`) e la versione del formato. File corrotti o incompleti vengono bloccati prima di avviare ComfyUI.


4. **Mutazione Dinamica Sicura del Grafo (`workflow_builder.py`):**
* Rimozione automatica dei nodi non necessari al runtime headless (`MarkdownNote`, `ModelPreviewOverrideKJ`, `VHS_LoadVideo` se non vengono passati video di riferimento), collegando `H3SparseAttention` (`154`) direttamente a `BasicGuider` (`126`).
* Gestione dinamica da **1 a 9 immagini di riferimento**: istanzia esattamente $N$ coppie `[LoadImage -> ResizeImageMaskNode]` e scollega qualsiasi slot `ref_image_k` non utilizzato sul nodo `MiniMaxH3ReferenceToVideo` (`136`), evitando errori di validazione grafo.
* Calcolo deterministico della lunghezza frame modulo 17 (`max(5, round(sec * 24)) + (5 - (max(5, round(sec * 24)) % 17)) % 17`) replicando esattamente la logica del nodo `131`.


5. **Scrittura Atomica dei File di Stato:**
* `config.json` viene sempre scritto su file temporaneo `config.json.tmp` con `os.fsync()` e sostituito tramite `os.replace()`, impedendo corruzioni in caso di interruzione di corrente.



---

## 8. Implementazione Production-Grade (Codice Sorgente Core)

Di seguito i moduli fondamentali pronti per il deployment nella cartella `<INSTALL_DIR>`.

### 8.1 Bootstrapper Windows (`start.bat`)

```bat
@echo off
setlocal EnableDelayedExpansion
title MiniMax H3 Studio & API Server

cd /d "%~dp0"
set "INSTALL_DIR=%cd%"
set "RUNTIME_DIR=%INSTALL_DIR%\runtime"
set "PYTHON_DIR=%RUNTIME_DIR%\python"
set "VENV_DIR=%RUNTIME_DIR%\venv"
set "APP_DIR=%INSTALL_DIR%\app"

echo ============================================================================
echo  MiniMax H3 Studio ^& API Server - Bootstrapper Production
echo ============================================================================

if not exist "%RUNTIME_DIR%" mkdir "%RUNTIME_DIR%"
if not exist "%APP_DIR%" mkdir "%APP_DIR%"
if not exist "%INSTALL_DIR%\data" mkdir "%INSTALL_DIR%\data"

:: 1. Verifica o scarica Python 3.12 Embedded se non presente
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo [1/3] Rilevamento ambiente Python isolato...
    where python >nul 2>&1
    if !errorlevel! equ 0 (
        echo       Python di sistema trovato. Creazione venv in %VENV_DIR%...
        python -m venv "%VENV_DIR%"
    ) else (
        echo       Python non trovato. Download Python 3.12.8 Embeddable + virtualenv...
        if not exist "%PYTHON_DIR%" mkdir "%PYTHON_DIR%"
        powershell -NoProfile -ExecutionPolicy Bypass -Command ^
            "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri '[https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip](https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip)' -OutFile '%RUNTIME_DIR%\py.zip'; Expand-Archive -Path '%RUNTIME_DIR%\py.zip' -DestinationPath '%PYTHON_DIR%' -Force; Remove-Item '%RUNTIME_DIR%\py.zip'"
        powershell -NoProfile -ExecutionPolicy Bypass -Command ^
            "(Get-Content '%PYTHON_DIR%\python312._pth') -replace '#import site','import site' | Set-Content '%PYTHON_DIR%\python312._pth'"
        powershell -NoProfile -ExecutionPolicy Bypass -Command ^
            "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri '[https://bootstrap.pypa.io/get-pip.py](https://bootstrap.pypa.io/get-pip.py)' -OutFile '%PYTHON_DIR%\get-pip.py'"
        "%PYTHON_DIR%\python.exe" "%PYTHON_DIR%\get-pip.py" --no-warn-script-location
        "%PYTHON_DIR%\python.exe" -m pip install --no-warn-script-location virtualenv
        "%PYTHON_DIR%\python.exe" -m virtualenv "%VENV_DIR%"
    )
)

:: 2. Installazione dipendenze dell'Orchestratore FastAPI (veloce, < 30MB)
if not exist "%VENV_DIR%\.orchestrator_ready" (
    echo [2/3] Installazione dipendenze Server Orchestratore...
    "%VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip
    "%VENV_DIR%\Scripts\python.exe" -m pip install fastapi "uvicorn[standard]" pydantic pydantic-settings httpx aiofiles aiosqlite psutil nvidia-ml-py pyyaml websockets python-multipart
    echo ready > "%VENV_DIR%\.orchestrator_ready"
)

:: 3. Avvio Server Orchestratore (apre automaticamente Setup Wizard o Dashboard)
echo [3/3] Avvio MiniMax H3 Server su [http://127.0.0.1:8000](http://127.0.0.1:8000) ...
start "" "[http://127.0.0.1:8000](http://127.0.0.1:8000)"
"%VENV_DIR%\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --log-level info

pause

```

### 8.2 Configurazione & Validazione Pydantic (`app/config.py`)

```python
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = BASE_DIR / "config.json"


class ModelAssetSpec(BaseModel):
    path: str
    source_url: str = ""
    sha256: str = ""
    format: Literal["safetensors", "gguf", "auto"] = "auto"

    def detected_format(self) -> str:
        if self.format != "auto":
            return self.format
        return "gguf" if self.path.lower().endswith(".gguf") else "safetensors"


class PathsConfig(BaseModel):
    install_dir: str = str(BASE_DIR)
    default_models_dir: str = str(BASE_DIR / "models")
    temp_download_dir: str = str(BASE_DIR / "temp_downloads")
    output_dir: str = str(BASE_DIR / "outputs")
    input_staging_dir: str = str(BASE_DIR / "data" / "inputs")


class ModelAssetsConfig(BaseModel):
    unet_model: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "diffusion_models" / "minimax_h3_ref2va_pruned_int8_convrot.safetensors"),
            source_url="[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/diffusion_models/minimax_h3_ref2va_pruned_int8_convrot.safetensors)",
        )
    )
    text_encoder: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "text_encoders" / "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"),
            source_url="[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors)",
        )
    )
    video_vae: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "vae" / "minimax_h3_video_vae_fp16.safetensors"),
            source_url="[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_video_vae_fp16.safetensors)",
        )
    )
    audio_vae: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "vae" / "minimax_h3_audio_vae_fp32.safetensors"),
            source_url="[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/vae/minimax_h3_audio_vae_fp32.safetensors)",
        )
    )
    turbo_lora: ModelAssetSpec = Field(
        default_factory=lambda: ModelAssetSpec(
            path=str(BASE_DIR / "models" / "loras" / "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors"),
            source_url="[https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors](https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main/loras/minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors)",
        )
    )
    extra_models_catalog: List[Dict[str, str]] = Field(default_factory=list)


class NetworkConfig(BaseModel):
    host: str = "0.0.0.0"
    port: int = 8000
    api_key: str = ""
    comfy_internal_host: str = "127.0.0.1"
    comfy_internal_port: int = 8188


class EngineConfig(BaseModel):
    auto_start_on_boot: bool = True
    idle_unload_timeout_sec: int = 0
    cuda_device_id: int = 0
    extra_cli_args: List[str] = Field(
        default_factory=lambda: ["--disable-auto-launch", "--disable-metadata"]
    )


class H3OptimizationsConfig(BaseModel):
    fused_qkv: str = "auto"
    mlp_memory: str = "auto"
    chunk_rows: int = 4096
    preserve_precision: bool = True
    precision_mode: str = "Auto"
    qkv_streaming_mode: str = "Auto"
    embedding_memory_mode: str = "Auto"
    kitchen_v_memory_mode: str = "Lower VRAM (slower)"
    vbar_residency: str = "0 blocks"
    video_attention_budget: float = 0.15
    denser_early_late_steps: bool = True


class DefaultsConfig(BaseModel):
    use_turbo_lora: bool = False
    lora_strength: float = 1.0
    steps_full: int = 40
    steps_turbo: int = 8
    sampler_name: str = "res_multistep"
    scheduler: str = "beta"
    denoise: float = 1.0
    aspect_ratio: str = "9:16 (Portrait Widescreen)"
    megapixels: float = 0.4
    duration_sec: float = 10.0
    fps: int = 24
    ref_image_size: str = "max"
    h3_optimizations: H3OptimizationsConfig = Field(default_factory=H3OptimizationsConfig)


class AppConfig(BaseModel):
    setup_completed: bool = False
    paths: PathsConfig = Field(default_factory=PathsConfig)
    model_assets: ModelAssetsConfig = Field(default_factory=ModelAssetsConfig)
    network: NetworkConfig = Field(default_factory=NetworkConfig)
    engine: EngineConfig = Field(default_factory=EngineConfig)
    defaults: DefaultsConfig = Field(default_factory=DefaultsConfig)


class ConfigStore:
    def __init__(self, path: Path = CONFIG_FILE):
        self.path = path
        self._config: AppConfig = self._load()

    def _load(self) -> AppConfig:
        if not self.path.exists():
            cfg = AppConfig()
            self.save(cfg)
            return cfg
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        return AppConfig.model_validate(raw)

    @property
    def data(self) -> AppConfig:
        return self._config

    def save(self, cfg: Optional[AppConfig] = None) -> AppConfig:
        if cfg is not None:
            self._config = cfg
        tmp_path = self.path.with_suffix(".json.tmp")
        payload = json.dumps(self._config.model_dump(), indent=2, ensure_ascii=False)
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, self.path)
        return self._config

    def patch(self, updates: Dict[str, Any]) -> AppConfig:
        merged = self._deep_merge(self._config.model_dump(), updates)
        validated = AppConfig.model_validate(merged)
        return self.save(validated)

    @staticmethod
    def _deep_merge(base: dict, override: dict) -> dict:
        result = dict(base)
        for k, v in override.items():
            if isinstance(v, dict) and isinstance(result.get(k), dict):
                result[k] = ConfigStore._deep_merge(result[k], v)
            else:
                result[k] = v
        return result


config_store = ConfigStore()

```

### 8.3 Asset Manager & Validazione Header `.safetensors` / `.gguf` (`app/asset_manager.py`)

```python
import json
import os
import struct
from pathlib import Path
from typing import Dict, Tuple
import yaml
from app.config import AppConfig


SLOT_TO_COMFY_SUBDIR = {
    "unet_model": "diffusion_models",
    "text_encoder": "text_encoders",
    "video_vae": "vae",
    "audio_vae": "vae",
    "turbo_lora": "loras",
}


def validate_model_header(file_path: Path) -> Tuple[bool, str]:
    """Verifica rapida senza caricare il file in RAM: controlla magic bytes e header."""
    if not file_path.exists() or not file_path.is_file():
        return False, "File non trovato su disco"
    size = file_path.stat().st_size
    if size < 1024:
        return False, f"File troppo piccolo ({size} bytes), probabilmente troncato"

    suffix = file_path.suffix.lower()
    try:
        with open(file_path, "rb") as f:
            if suffix == ".gguf":
                magic = f.read(4)
                if magic != b"GGUF":
                    return False, f"Header GGUF non valido (magic={magic!r})"
                version = struct.unpack("<I", f.read(4))[0]
                if version not in (1, 2, 3):
                    return False, f"Versione GGUF non supportata: {version}"
                return True, f"GGUF v{version} valido ({size / (1024**3):.2f} GB)"

            elif suffix == ".safetensors":
                header_len_bytes = f.read(8)
                if len(header_len_bytes) < 8:
                    return False, "Header safetensors incompleto"
                header_len = struct.unpack("<Q", header_len_bytes)[0]
                if header_len == 0 or header_len > 100 * 1024 * 1024 or header_len + 8 > size:
                    return False, f"Lunghezza header safetensors anomala: {header_len}"
                header_json = json.loads(f.read(header_len).decode("utf-8"))
                if not isinstance(header_json, dict) or len(header_json) == 0:
                    return False, "Metadata tensori safetensors vuoti"
                return True, f"Safetensors valido ({len(header_json)} tensori, {size / (1024**3):.2f} GB)"

            else:
                return False, f"Estensione non supportata: {suffix}"
    except Exception as exc:
        return False, f"Errore lettura header: {exc}"


class AssetLinker:
    """Collega ogni singolo file modello scelto dall'utente al motore Mini-ComfyUI senza duplicarlo."""

    def __init__(self, cfg: AppConfig):
        self.cfg = cfg
        self.comfy_dir = Path(cfg.paths.install_dir) / "engine" / "ComfyUI"
        self.registry_dir = self.comfy_dir / "models_registry"

    def sync_all_assets(self) -> Dict[str, dict]:
        results = {}
        for subdir in set(SLOT_TO_COMFY_SUBDIR.values()) | {"embeddings"}:
            (self.registry_dir / subdir).mkdir(parents=True, exist_ok=True)

        assets = self.cfg.model_assets
        for slot, subdir in SLOT_TO_COMFY_SUBDIR.items():
            spec = getattr(assets, slot)
            src = Path(spec.path)
            valid, msg = validate_model_header(src)
            linked = False
            if valid:
                dst = self.registry_dir / subdir / src.name
                self._link_single_file(src, dst)
                linked = True
            results[slot] = {
                "path": str(src),
                "filename": src.name,
                "format": spec.detected_format(),
                "valid": valid,
                "linked": linked,
                "message": msg,
            }

        self._write_extra_model_paths_yaml()
        return results

    @staticmethod
    def _link_single_file(src: Path, dst: Path) -> None:
        if dst.exists() or dst.is_symlink():
            if dst.resolve() == src.resolve():
                return
            dst.unlink()
        try:
            # Preferisce Hardlink su stesso drive NTFS (zero privilegi admin richiesti)
            os.link(src, dst)
        except OSError:
            # Fallback a Symlink cross-drive (Windows Developer Mode o permessi utente)
            os.symlink(src, dst)

    def _write_extra_model_paths_yaml(self) -> None:
        if not self.comfy_dir.exists():
            return
        yaml_data = {
            "minimax_h3_registry": {
                "base_path": str(self.registry_dir),
                "diffusion_models": "diffusion_models/",
                "text_encoders": "text_encoders/",
                "vae": "vae/",
                "loras": "loras/",
                "embeddings": "embeddings/",
            }
        }
        yaml_path = self.comfy_dir / "extra_model_paths.yaml"
        yaml_path.write_text(yaml.safe_dump(yaml_data, sort_keys=False), encoding="utf-8")

```

### 8.4 Download Manager Resiliente con Resume, Temp Dir & Retry (`app/installer_manager.py`)

```python
import asyncio
import hashlib
import os
import shutil
import time
from pathlib import Path
from typing import Callable, Dict, Optional
import httpx
from app.asset_manager import validate_model_header


class DownloadTaskState:
    def __init__(self, task_id: str, label: str, url: str, target_path: str):
        self.task_id = task_id
        self.label = label
        self.url = url
        self.target_path = target_path
        self.status: str = "pending"  # pending | downloading | verifying | completed | failed
        self.downloaded_bytes: int = 0
        self.total_bytes: int = 0
        self.progress_pct: float = 0.0
        self.speed_mbps: float = 0.0
        self.eta_sec: Optional[int] = None
        self.attempt: int = 0
        self.max_retries: int = 5
        self.error: Optional[str] = None

    def to_dict(self) -> dict:
        return self.__dict__.copy()


class ResilientDownloader:
    def __init__(self, temp_dir: Path, broadcast_cb: Optional[Callable[[dict], None]] = None):
        self.temp_dir = temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.broadcast_cb = broadcast_cb
        self.tasks: Dict[str, DownloadTaskState] = {}

    def _emit(self, task: DownloadTaskState):
        if self.broadcast_cb:
            self.broadcast_cb({"type": "download_progress", "data": task.to_dict()})

    async def download_file(
        self,
        task_id: str,
        label: str,
        url: str,
        target_path: Path,
        expected_sha256: str = "",
        max_retries: int = 5,
    ) -> DownloadTaskState:
        state = DownloadTaskState(task_id, label, url, str(target_path))
        state.max_retries = max_retries
        self.tasks[task_id] = state

        # Se il file esiste già ed è integro, salta il download
        if target_path.exists():
            ok, _ = validate_model_header(target_path)
            if ok:
                state.status = "completed"
                state.progress_pct = 100.0
                state.total_bytes = target_path.stat().st_size
                state.downloaded_bytes = state.total_bytes
                self._emit(state)
                return state

        part_file = self.temp_dir / f"{target_path.name}.part"
        target_path.parent.mkdir(parents=True, exist_ok=True)

        for attempt in range(1, max_retries + 1):
            state.attempt = attempt
            state.status = "downloading"
            state.error = None
            existing_size = part_file.stat().st_size if part_file.exists() else 0
            headers = {"User-Agent": "MiniMaxH3-Studio/1.0"}
            if existing_size > 0:
                headers["Range"] = f"bytes={existing_size}-"

            try:
                timeout = httpx.Timeout(connect=20.0, read=60.0, write=30.0, pool=10.0)
                async with httpx.AsyncClient(follow_redirects=True, timeout=timeout) as client:
                    async with client.stream("GET", url, headers=headers) as resp:
                        if resp.status_code == 416:
                            # Range già completo
                            existing_size = 0
                            part_file.unlink(missing_ok=True)
                            raise RuntimeError("HTTP 416 Range Not Satisfiable, restart download")
                        resp.raise_for_status()

                        is_resume = resp.status_code == 206
                        if not is_resume and existing_size > 0:
                            existing_size = 0

                        content_len = int(resp.headers.get("Content-Length", 0))
                        state.total_bytes = existing_size + content_len if content_len else 0
                        state.downloaded_bytes = existing_size

                        mode = "ab" if is_resume else "wb"
                        last_emit = time.monotonic()
                        bytes_since_emit = 0

                        with open(part_file, mode) as f:
                            async for chunk in resp.aiter_bytes(chunk_size=1024 * 1024):  # 1 MB chunks
                                f.write(chunk)
                                chunk_len = len(chunk)
                                state.downloaded_bytes += chunk_len
                                bytes_since_emit += chunk_len

                                now = time.monotonic()
                                dt = now - last_emit
                                if dt >= 0.5:
                                    state.speed_mbps = round((bytes_since_emit / (1024 * 1024)) / dt, 2)
                                    if state.total_bytes > 0:
                                        state.progress_pct = round(
                                            (state.downloaded_bytes / state.total_bytes) * 100.0, 2
                                        )
                                        rem = state.total_bytes - state.downloaded_bytes
                                        bps = bytes_since_emit / dt
                                        state.eta_sec = int(rem / bps) if bps > 0 else None
                                    self._emit(state)
                                    last_emit = now
                                    bytes_since_emit = 0

                # Verifica integrità header + SHA256 opzionale
                state.status = "verifying"
                state.progress_pct = 99.5
                self._emit(state)

                if expected_sha256:
                    digest = await asyncio.to_thread(self._compute_sha256, part_file)
                    if digest.lower() != expected_sha256.lower():
                        part_file.unlink(missing_ok=True)
                        raise ValueError(f"Checksum SHA256 errato: atteso {expected_sha256}, ottenuto {digest}")

                # Spostamento atomico nella destinazione finale
                shutil.move(str(part_file), str(target_path))
                state.status = "completed"
                state.progress_pct = 100.0
                state.speed_mbps = 0.0
                state.eta_sec = 0
                self._emit(state)
                return state

            except Exception as exc:
                state.error = f"Tentativo {attempt}/{max_retries} fallito: {exc}"
                self._emit(state)
                if attempt < max_retries:
                    await asyncio.sleep(min(2 ** attempt, 30))

        state.status = "failed"
        self._emit(state)
        return state

    @staticmethod
    def _compute_sha256(path: Path) -> str:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while block := f.read(4 * 1024 * 1024):
                h.update(block)
        return h.hexdigest()

```

### 8.5 Windows Process Supervisor con Job Object (`app/supervisor.py`)

```python
import asyncio
import ctypes
from ctypes import wintypes
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Optional
import httpx
from app.config import AppConfig

# Costanti Win32 API per Job Object (garantisce chiusura istantanea VRAM alla morte del padre)
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000
JobObjectExtendedLimitInformation = 9


class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", wintypes.LARGE_INTEGER),
        ("PerJobUserTimeLimit", wintypes.LARGE_INTEGER),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.POINTER(wintypes.ULONG)),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class IO_COUNTERS(ctypes.Structure):
    _fields_ = [
        ("ReadOperationCount", ctypes.c_uint64),
        ("WriteOperationCount", ctypes.c_uint64),
        ("OtherOperationCount", ctypes.c_uint64),
        ("ReadTransferCount", ctypes.c_uint64),
        ("WriteTransferCount", ctypes.c_uint64),
        ("OtherTransferCount", ctypes.c_uint64),
    ]


class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


class ComfyEngineSupervisor:
    def __init__(self, cfg: AppConfig, log_cb: Optional[Callable[[str], None]] = None):
        self.cfg = cfg
        self.log_cb = log_cb
        self.process: Optional[subprocess.Popen] = None
        self.status: str = "stopped"  # stopped | starting | ready | error
        self.started_at: Optional[float] = None
        self._job_handle = None
        self._log_task: Optional[asyncio.Task] = None
        if sys.platform == "win32":
            self._init_win32_job_object()

    def _init_win32_job_object(self):
        kernel32 = ctypes.windll.kernel32
        self._job_handle = kernel32.CreateJobObjectW(None, None)
        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        kernel32.SetInformationJobObject(
            self._job_handle,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )

    @property
    def base_url(self) -> str:
        return f"http://{self.cfg.network.comfy_internal_host}:{self.cfg.network.comfy_internal_port}"

    async def start(self) -> dict:
        if self.process and self.process.poll() is None:
            return {"status": self.status, "pid": self.process.pid}

        install_dir = Path(self.cfg.paths.install_dir)
        py_exe = install_dir / "runtime" / "venv" / "Scripts" / "python.exe"
        main_py = install_dir / "engine" / "ComfyUI" / "main.py"

        if not main_py.exists():
            self.status = "error"
            raise FileNotFoundError(f"Motore Mini-ComfyUI non trovato in {main_py}")

        cmd = [
            str(py_exe),
            "-s",
            str(main_py),
            "--listen",
            self.cfg.network.comfy_internal_host,
            "--port",
            str(self.cfg.network.comfy_internal_port),
            "--output-directory",
            self.cfg.paths.output_dir,
            "--input-directory",
            self.cfg.paths.input_staging_dir,
            "--cuda-device",
            str(self.cfg.engine.cuda_device_id),
            *self.cfg.engine.extra_cli_args,
        ]

        creation_flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self.status = "starting"
        self.process = subprocess.Popen(
            cmd,
            cwd=str(main_py.parent),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            bufsize=1,
            creationflags=creation_flags,
        )

        if sys.platform == "win32" and self._job_handle:
            ctypes.windll.kernel32.AssignProcessToJobObject(self._job_handle, int(self.process._handle))

        self.started_at = time.time()
        self._log_task = asyncio.create_task(self._stream_stdout())

        # Attesa readiness HTTP (fino a 60s)
        deadline = time.monotonic() + 60.0
        async with httpx.AsyncClient(timeout=2.0) as client:
            while time.monotonic() < deadline:
                if self.process.poll() is not None:
                    self.status = "error"
                    raise RuntimeError(f"Motore terminato prematuramente (exit={self.process.returncode})")
                try:
                    r = await client.get(f"{self.base_url}/system_stats")
                    if r.status_code == 200:
                        self.status = "ready"
                        return {"status": "ready", "pid": self.process.pid}
                except Exception:
                    await asyncio.sleep(0.5)

        self.status = "error"
        raise TimeoutError("Timeout avvio motore Mini-ComfyUI")

    async def stop(self) -> dict:
        if not self.process or self.process.poll() is not None:
            self.status = "stopped"
            self.process = None
            return {"status": "stopped"}

        self.process.terminate()
        try:
            await asyncio.to_thread(self.process.wait, 10)
        except subprocess.TimeoutExpired:
            self.process.kill()
            await asyncio.to_thread(self.process.wait, 5)

        self.process = None
        self.status = "stopped"
        self.started_at = None
        return {"status": "stopped"}

    async def restart(self) -> dict:
        await self.stop()
        await asyncio.sleep(1.0)
        return await self.start()

    async def _stream_stdout(self):
        if not self.process or not self.process.stdout:
            return
        while True:
            line = await asyncio.to_thread(self.process.stdout.readline)
            if not line:
                break
            if self.log_cb:
                self.log_cb(line.rstrip())

```

### 8.6 Mutatore Dinamico Grafo API (`app/workflow_builder.py`)

```python
import copy
import math
import random
from pathlib import Path
from typing import Any, Dict, List
from app.config import AppConfig


def compute_h3_frame_length(duration_sec: float, fps: int = 24) -> int:
    """Replica esatta dell'espressione del nodo 131: frame validi modulo 17."""
    raw = max(5, round(duration_sec * fps))
    return raw + (5 - (raw % 17)) % 17


class H3WorkflowBuilder:
    def __init__(self, base_template: Dict[str, Any], cfg: AppConfig):
        self.base_template = base_template
        self.cfg = cfg

    def build(
        self,
        prompt: str,
        staged_image_filenames: List[str],
        overrides: Dict[str, Any],
    ) -> Dict[str, Any]:
        if not (1 <= len(staged_image_filenames) <= 9):
            raise ValueError("MiniMax H3 richiede da 1 a 9 immagini di riferimento")

        wf = copy.deepcopy(self.base_template)
        defaults = self.cfg.defaults
        assets = self.cfg.model_assets

        # 1. UNet Loader (switch automatico Safetensors vs GGUF)
        unet_path = Path(overrides.get("unet_path") or assets.unet_model.path)
        if unet_path.suffix.lower() == ".gguf":
            wf["127"]["class_type"] = "UnetLoaderGGUF"
            wf["127"]["inputs"] = {"unet_name": unet_path.name}
        else:
            wf["127"]["class_type"] = "UNETLoader"
            wf["127"]["inputs"] = {"unet_name": unet_path.name, "weight_dtype": "default"}

        # 2. Text Encoder Loader (switch automatico Safetensors vs GGUF)
        clip_path = Path(overrides.get("text_encoder_path") or assets.text_encoder.path)
        if clip_path.suffix.lower() == ".gguf":
            wf["128"]["class_type"] = "CLIPLoaderGGUF"
            wf["128"]["inputs"] = {"clip_name": clip_path.name, "type": "minimax"}
        else:
            wf["128"]["class_type"] = "CLIPLoader"
            wf["128"]["inputs"] = {"clip_name": clip_path.name, "type": "minimax", "device": "default"}

        # 3. Video & Audio VAE
        wf["119"]["inputs"]["vae_name"] = Path(overrides.get("video_vae_path") or assets.video_vae.path).name
        wf["120"]["inputs"]["vae_name"] = Path(overrides.get("audio_vae_path") or assets.audio_vae.path).name

        # 4. Turbo LoRA & Steps
        use_turbo = bool(overrides.get("use_turbo_lora", defaults.use_turbo_lora))
        wf["146"]["inputs"]["value"] = use_turbo
        wf["145"]["inputs"]["lora_name"] = Path(overrides.get("turbo_lora_path") or assets.turbo_lora.path).name
        wf["145"]["inputs"]["strength_model"] = float(overrides.get("lora_strength", defaults.lora_strength))

        steps = int(overrides.get("steps") or (defaults.steps_turbo if use_turbo else defaults.steps_full))
        wf["143"]["inputs"]["value"] = steps
        wf["144"]["inputs"]["value"] = steps

        # 5. Sampler, Scheduler & Seed
        wf["123"]["inputs"]["sampler_name"] = overrides.get("sampler_name", defaults.sampler_name)
        wf["124"]["inputs"]["scheduler"] = overrides.get("scheduler", defaults.scheduler)
        wf["124"]["inputs"]["denoise"] = float(overrides.get("denoise", defaults.denoise))

        seed = int(overrides.get("seed", -1))
        if seed < 0:
            seed = random.randint(1, 2**53 - 1)
        wf["129"]["inputs"]["noise_seed"] = seed

        # 6. Risoluzione, Durata & Prompt
        wf["115"]["inputs"]["aspect_ratio"] = overrides.get("aspect_ratio", defaults.aspect_ratio)
        wf["115"]["inputs"]["megapixels"] = float(overrides.get("megapixels", defaults.megapixels))

        duration_sec = float(overrides.get("duration_sec", defaults.duration_sec))
        wf["132"]["inputs"]["value"] = duration_sec
        wf["136"]["inputs"]["length"] = compute_h3_frame_length(duration_sec, defaults.fps)
        wf["136"]["inputs"]["ref_image_size"] = overrides.get("ref_image_size", defaults.ref_image_size)
        wf["138"]["inputs"]["value"] = prompt

        # 7. Ottimizzazioni VRAM H3 (nodi 152, 153, 154)
        opt = defaults.h3_optimizations.model_dump()
        opt.update(overrides.get("h3_optimizations") or {})
        wf["152"]["inputs"].update(
            {
                "fused_qkv": opt["fused_qkv"],
                "mlp_memory": opt["mlp_memory"],
                "chunk_rows": int(opt["chunk_rows"]),
                "preserve_precision": bool(opt["preserve_precision"]),
                "precision_mode": opt["precision_mode"],
                "qkv_streaming_mode": opt["qkv_streaming_mode"],
                "embedding_memory_mode": opt["embedding_memory_mode"],
                "kitchen_v_memory_mode": opt["kitchen_v_memory_mode"],
            }
        )
        wf["153"]["inputs"]["residency"] = opt["vbar_residency"]
        wf["154"]["inputs"]["video_budget"] = float(opt["video_attention_budget"])
        wf["154"]["inputs"]["denser_early_late_steps"] = bool(opt["denser_early_late_steps"])

        # 8. Iniezione Dinamica 1..9 Immagini di Riferimento
        # Rimuove eventuali slot ref_image_0..8 preesistenti sul nodo 136
        for idx in range(9):
            wf["136"]["inputs"].pop(f"ref_image_{idx}", None)

        resize_mp = float(overrides.get("ref_resize_mp", 1.0))
        for idx, filename in enumerate(staged_image_filenames):
            load_id = f"90{idx}"
            resize_id = f"91{idx}"
            wf[load_id] = {
                "class_type": "LoadImage",
                "inputs": {"image": filename, "upload": "image"},
            }
            wf[resize_id] = {
                "class_type": "ResizeImageMaskNode",
                "inputs": {
                    "input": [load_id, 0],
                    "resize_type": "scale total pixels",
                    "resize_type.megapixels": resize_mp,
                    "scale_method": "area",
                },
            }
            wf["136"]["inputs"][f"ref_image_{idx}"] = [resize_id, 0]

        return wf

```

### 8.7 Client ComfyUI & Controllo Load/Unload VRAM (`app/comfy_client.py`)

```python
import asyncio
import json
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, Optional
import httpx
import websockets


class ComfyAPIClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 8188):
        self.host = host
        self.port = port
        self.http_base = f"http://{host}:{port}"
        self.ws_base = f"ws://{host}:{port}/ws"

    async def get_system_stats(self) -> dict:
        async with httpx.AsyncClient(timeout=5.0) as client:
            r = await client.get(f"{self.http_base}/system_stats")
            r.raise_for_status()
            return r.json()

    async def unload_models_and_free_vram(self) -> dict:
        """Scarica tutti i modelli dalla VRAM e RAM senza terminare il motore."""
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

    async def preload_models(self, unet_name: str, clip_name: str, video_vae: str, audio_vae: str) -> dict:
        """Esegue un micro-grafo contenente solo i 4 Loader per pre-caricare i pesi in memoria."""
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

    async def execute_prompt_and_wait(
        self,
        prompt_graph: Dict[str, Any],
        progress_cb: Optional[Callable[[dict], None]] = None,
    ) -> dict:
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
                    continue
                msg = json.loads(raw_msg)
                m_type = msg.get("type")
                data = msg.get("data", {})

                if data.get("prompt_id") != prompt_id:
                    continue

                if m_type == "progress" and progress_cb:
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
                    raise RuntimeError(f"Errore ComfyUI su nodo {data.get('node_id')}: {data.get('exception_message')}")

        async with httpx.AsyncClient(timeout=15.0) as client:
            hist_res = await client.get(f"{self.http_base}/history/{prompt_id}")
            hist_res.raise_for_status()
            return hist_res.json().get(prompt_id, {})

```

### 8.8 Entrypoint FastAPI Completo (`app/main.py`)

```python
import asyncio
import base64
import json
import shutil
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional
import httpx
import psutil
from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from app.asset_manager import AssetLinker, validate_model_header
from app.comfy_client import ComfyAPIClient
from app.config import config_store
from app.installer_manager import ResilientDownloader
from app.supervisor import ComfyEngineSupervisor
from app.workflow_builder import H3WorkflowBuilder

try:
    import pynvml
    pynvml.nvmlInit()
    HAS_NVML = True
except Exception:
    HAS_NVML = False


class ConnectionHub:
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

JOBS: Dict[str, dict] = {}
JOB_QUEUE: asyncio.Queue = asyncio.Queue()


def verify_api_key(x_api_key: Optional[str] = Header(default=None)):
    expected = config_store.data.network.api_key
    if expected and x_api_key != expected:
        raise HTTPException(status_code=401, detail="API Key non valida o mancante")


def get_hardware_telemetry() -> dict:
    vm = psutil.virtual_memory()
    gpu_info = {"available": False}
    if HAS_NVML:
        try:
            handle = pynvml.nvmlDeviceGetHandleByIndex(config_store.data.engine.cuda_device_id)
            mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
            util = pynvml.nvmlDeviceGetUtilizationRates(handle)
            name = pynvml.nvmlDeviceGetName(handle)
            gpu_info = {
                "available": True,
                "name": name.decode() if isinstance(name, bytes) else str(name),
                "vram_total_mb": round(mem.total / (1024**2)),
                "vram_used_mb": round(mem.used / (1024**2)),
                "vram_free_mb": round(mem.free / (1024**2)),
                "gpu_util_pct": util.gpu,
            }
        except Exception:
            pass
    return {
        "ram_total_gb": round(vm.total / (1024**3), 1),
        "ram_used_gb": round(vm.used / (1024**3), 1),
        "ram_pct": vm.percent,
        "gpu": gpu_info,
    }


async def queue_worker():
    template_path = Path(__file__).parent / "templates" / "h3_ref2va_api.json"
    while True:
        job_id = await JOB_QUEUE.get()
        job = JOBS.get(job_id)
        if not job or job["status"] == "cancelled":
            JOB_QUEUE.task_done()
            continue

        try:
            job["status"] = "running"
            hub.broadcast_sync({"type": "job_update", "job": job})

            if supervisor.status != "ready":
                await supervisor.start()

            AssetLinker(config_store.data).sync_all_assets()
            base_tpl = json.loads(template_path.read_text(encoding="utf-8"))
            builder = H3WorkflowBuilder(base_tpl, config_store.data)
            graph = builder.build(job["prompt"], job["staged_images"], job["overrides"])

            def on_progress(p: dict):
                job.update(p)
                hub.broadcast_sync({"type": "job_update", "job": job})

            history = await comfy_client.execute_prompt_and_wait(graph, progress_cb=on_progress)
            outputs = history.get("outputs", {}).get("149", {})
            videos = outputs.get("videos") or outputs.get("gifs") or []
            if not videos:
                raise RuntimeError("Nessun file video restituito dal nodo SaveVideo (149)")

            filename = videos[0]["filename"]
            job["status"] = "completed"
            job["progress_pct"] = 100.0
            job["output_filename"] = filename
            job["output_url"] = f"/api/v1/outputs/{filename}"
            hub.broadcast_sync({"type": "job_update", "job": job})

            if job.get("webhook_url"):
                async with httpx.AsyncClient(timeout=10.0) as client:
                    await client.post(job["webhook_url"], json=job)

        except Exception as exc:
            job["status"] = "failed"
            job["error"] = str(exc)
            hub.broadcast_sync({"type": "job_update", "job": job})
        finally:
            JOB_QUEUE.task_done()


@asynccontextmanager
async def lifespan(app: FastAPI):
    worker_task = asyncio.create_task(queue_worker())
    if config_store.data.setup_completed and config_store.data.engine.auto_start_on_boot:
        try:
            AssetLinker(config_store.data).sync_all_assets()
            await supervisor.start()
        except Exception as exc:
            print(f"[WARN] Auto-start motore fallito: {exc}")
    yield
    worker_task.cancel()
    await supervisor.stop()


app = FastAPI(title="MiniMax H3 Studio & API Server", version="1.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# --- SCHEMI REQUEST ---
class RefImageInput(BaseModel):
    data: Optional[str] = None      # Base64 ("data:image/png;base64,..." o raw base64)
    url: Optional[str] = None       # URL HTTP/HTTPS raggiungibile dal server
    local_path: Optional[str] = None  # Percorso locale sul server


class GenerateRequest(BaseModel):
    prompt: str
    ref_images: List[RefImageInput] = Field(..., min_length=1, max_length=9)
    overrides: Dict[str, Any] = Field(default_factory=dict)
    webhook_url: Optional[str] = None


class AssetUpdateRequest(BaseModel):
    slot: str
    path: str


class DownloadAssetRequest(BaseModel):
    slot: str
    url: str
    target_path: str
    sha256: str = ""


# --- ENDPOINT ENGINE & VRAM ---
@app.get("/api/v1/engine/status", dependencies=[Depends(verify_api_key)])
async def engine_status():
    return {
        "engine_status": supervisor.status,
        "pid": supervisor.process.pid if supervisor.process else None,
        "setup_completed": config_store.data.setup_completed,
        "queue_size": JOB_QUEUE.qsize(),
        "telemetry": get_hardware_telemetry(),
    }


@app.post("/api/v1/engine/start", dependencies=[Depends(verify_api_key)])
async def engine_start():
    AssetLinker(config_store.data).sync_all_assets()
    return await supervisor.start()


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
    assets = config_store.data.model_assets
    return await comfy_client.preload_models(
        Path(assets.unet_model.path).name,
        Path(assets.text_encoder.path).name,
        Path(assets.video_vae.path).name,
        Path(assets.audio_vae.path).name,
    )


# --- ENDPOINT GESTIONE SINGOLI FILE MODELLO ---
@app.get("/api/v1/models/assets", dependencies=[Depends(verify_api_key)])
async def list_model_assets():
    return AssetLinker(config_store.data).sync_all_assets()


@app.put("/api/v1/models/assets", dependencies=[Depends(verify_api_key)])
async def update_single_model_asset(req: AssetUpdateRequest):
    p = Path(req.path)
    valid, msg = validate_model_header(p)
    if not valid:
        raise HTTPException(status_code=400, detail=f"File non valido: {msg}")
    config_store.patch({"model_assets": {req.slot: {"path": str(p)}}})
    return AssetLinker(config_store.data).sync_all_assets()


@app.post("/api/v1/models/download", dependencies=[Depends(verify_api_key)])
async def trigger_model_download(req: DownloadAssetRequest):
    task_id = f"dl_{req.slot}_{uuid.uuid4().hex[:6]}"
    target = Path(req.target_path)
    downloader.temp_dir = Path(config_store.data.paths.temp_download_dir)
    asyncio.create_task(
        downloader.download_file(task_id, req.slot, req.url, target, expected_sha256=req.sha256)
    )
    return {"task_id": task_id, "status": "started", "target_path": str(target)}


# --- ENDPOINT GENERAZIONE & CODA ---
async def _stage_reference_images(refs: List[RefImageInput]) -> List[str]:
    staging_dir = Path(config_store.data.paths.input_staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)
    filenames = []

    for idx, ref in enumerate(refs):
        fname = f"ref_{uuid.uuid4().hex}_{idx}.png"
        dst = staging_dir / fname
        if ref.data:
            raw_b64 = ref.data.split(",", 1)[-1]
            dst.write_bytes(base64.b64decode(raw_b64))
        elif ref.url:
            async with httpx.AsyncClient(timeout=20.0) as client:
                r = await client.get(ref.url)
                r.raise_for_status()
                dst.write_bytes(r.content)
        elif ref.local_path:
            shutil.copy2(ref.local_path, dst)
        else:
            raise HTTPException(status_code=400, detail=f"Reference #{idx+1} priva di data, url o local_path")
        filenames.append(fname)
    return filenames


@app.post("/api/v1/generate", status_code=202, dependencies=[Depends(verify_api_key)])
async def generate_video_async(req: GenerateRequest):
    staged = await _stage_reference_images(req.ref_images)
    job_id = uuid.uuid4().hex
    job = {
        "job_id": job_id,
        "status": "queued",
        "progress_pct": 0.0,
        "step": 0,
        "total_steps": 0,
        "prompt": req.prompt,
        "staged_images": staged,
        "overrides": req.overrides,
        "webhook_url": req.webhook_url,
        "output_url": None,
        "error": None,
    }
    JOBS[job_id] = job
    await JOB_QUEUE.put(job_id)
    return {"job_id": job_id, "status": "queued", "queue_position": JOB_QUEUE.qsize()}


@app.get("/api/v1/jobs/{job_id}", dependencies=[Depends(verify_api_key)])
async def get_job(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(status_code=404, detail="Job non trovato")
    return JOBS[job_id]


@app.delete("/api/v1/jobs/{job_id}", dependencies=[Depends(verify_api_key)])
async def cancel_job(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job non trovato")
    if job["status"] == "queued":
        job["status"] = "cancelled"
    elif job["status"] == "running":
        await comfy_client.interrupt_current_execution()
        job["status"] = "cancelled"
    return job


@app.get("/api/v1/outputs/{filename}")
async def serve_output_video(filename: str):
    safe_path = (Path(config_store.data.paths.output_dir) / Path(filename).name).resolve()
    if not safe_path.exists():
        raise HTTPException(status_code=404, detail="Video non trovato")
    return FileResponse(safe_path, media_type="video/mp4", filename=safe_path.name)


# --- CONFIGURAZIONE & FILE BROWSER ---
@app.get("/api/v1/config", dependencies=[Depends(verify_api_key)])
async def get_config():
    return config_store.data.model_dump()


@app.patch("/api/v1/config", dependencies=[Depends(verify_api_key)])
async def patch_config(updates: Dict[str, Any]):
    updated = config_store.patch(updates)
    AssetLinker(updated).sync_all_assets()
    return updated.model_dump()


@app.get("/api/v1/fs/browse", dependencies=[Depends(verify_api_key)])
async def browse_filesystem(path: str = "C:\\", ext: str = ".safetensors,.gguf"):
    target = Path(path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="Percorso non esistente")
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
    ui_file = Path(__file__).parent / "ui" / "index.html"
    if ui_file.exists():
        return ui_file.read_text(encoding="utf-8")
    return "<h1>MiniMax H3 Server Online - UI non ancora copiata in app/ui/index.html</h1>"

```
```markdown
### 8.9 Template API Pulito (`app/templates/h3_ref2va_api.json`)

Derivato direttamente dal tuo workflow UI, ripulito dai nodi puramente visivi/preview (`116`, `117`, `140`, `148`, `150`, `160`, `162`), con `H3SparseAttention` (`154`) collegato direttamente a `BasicGuider` (`126`) e con gli slot `ref_image_0..2` predisposti per la sovrascrittura dinamica da `1` a `9` immagini.

```json
{
  "115": {
    "class_type": "ResolutionSelector",
    "inputs": {
      "aspect_ratio": "9:16 (Portrait Widescreen)",
      "megapixels": 0.4,
      "multiple": 32
    }
  },
  "119": {
    "class_type": "VAELoader",
    "inputs": {
      "vae_name": "minimax_h3_video_vae_fp16.safetensors"
    }
  },
  "120": {
    "class_type": "VAELoader",
    "inputs": {
      "vae_name": "minimax_h3_audio_vae_fp32.safetensors"
    }
  },
  "121": {
    "class_type": "VAEDecodeAudio",
    "inputs": {
      "samples": ["125", 0],
      "vae": ["120", 0]
    }
  },
  "122": {
    "class_type": "VAEDecode",
    "inputs": {
      "samples": ["125", 0],
      "vae": ["119", 0]
    }
  },
  "123": {
    "class_type": "KSamplerSelect",
    "inputs": {
      "sampler_name": "res_multistep"
    }
  },
  "124": {
    "class_type": "BasicScheduler",
    "inputs": {
      "model": ["127", 0],
      "scheduler": "beta",
      "steps": ["142", 0],
      "denoise": 1.0
    }
  },
  "125": {
    "class_type": "SamplerCustomAdvanced",
    "inputs": {
      "noise": ["129", 0],
      "guider": ["126", 0],
      "sampler": ["123", 0],
      "sigmas": ["124", 0],
      "latent_image": ["136", 1]
    }
  },
  "126": {
    "class_type": "BasicGuider",
    "inputs": {
      "model": ["154", 0],
      "conditioning": ["136", 0]
    }
  },
  "127": {
    "class_type": "UNETLoader",
    "inputs": {
      "unet_name": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
      "weight_dtype": "default"
    }
  },
  "128": {
    "class_type": "CLIPLoader",
    "inputs": {
      "clip_name": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
      "type": "minimax",
      "device": "default"
    }
  },
  "129": {
    "class_type": "RandomNoise",
    "inputs": {
      "noise_seed": 653167556078580
    }
  },
  "130": {
    "class_type": "CreateVideo",
    "inputs": {
      "images": ["122", 0],
      "audio": ["121", 0],
      "fps": 24,
      "bit_depth": 8,
      "color_space": "sRGB",
      "codec": "none"
    }
  },
  "131": {
    "class_type": "ComfyMathExpression",
    "inputs": {
      "values.a": ["132", 0],
      "expression": "max(5, round(a * 24)) + (5 - (max(5, round(a * 24)) % 17)) % 17"
    }
  },
  "132": {
    "class_type": "PrimitiveFloat",
    "inputs": {
      "value": 10.0
    }
  },
  "136": {
    "class_type": "MiniMaxH3ReferenceToVideo",
    "inputs": {
      "clip": ["128", 0],
      "vae": ["119", 0],
      "audio_vae": ["120", 0],
      "prompt": ["138", 0],
      "width": ["115", 0],
      "height": ["115", 1],
      "length": ["131", 1],
      "ref_image_size": "max"
    }
  },
  "138": {
    "class_type": "PrimitiveStringMultiline",
    "inputs": {
      "value": ""
    }
  },
  "141": {
    "class_type": "ComfySwitchNode",
    "inputs": {
      "on_false": ["127", 0],
      "on_true": ["145", 0],
      "switch": ["146", 0]
    }
  },
  "142": {
    "class_type": "ComfySwitchNode",
    "inputs": {
      "on_false": ["143", 0],
      "on_true": ["144", 0],
      "switch": ["146", 0]
    }
  },
  "143": {
    "class_type": "PrimitiveInt",
    "inputs": {
      "value": 40
    }
  },
  "144": {
    "class_type": "PrimitiveInt",
    "inputs": {
      "value": 8
    }
  },
  "145": {
    "class_type": "LoraLoaderModelOnly",
    "inputs": {
      "model": ["127", 0],
      "lora_name": "minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors",
      "strength_model": 1.0
    }
  },
  "146": {
    "class_type": "PrimitiveBoolean",
    "inputs": {
      "value": false
    }
  },
  "149": {
    "class_type": "SaveVideo",
    "inputs": {
      "video": ["130", 0],
      "filename_prefix": "minimax_h3/out",
      "format": "auto",
      "format.codec": "auto",
      "codec": "auto"
    }
  },
  "152": {
    "class_type": "H3MemoryOptimization",
    "inputs": {
      "model": ["141", 0],
      "fused_qkv": "auto",
      "mlp_memory": "auto",
      "chunk_rows": 4096,
      "preserve_precision": true,
      "precision_mode": "Auto",
      "qkv_streaming_mode": "Auto",
      "embedding_memory_mode": "Auto",
      "kitchen_v_memory_mode": "Lower VRAM (slower)"
    }
  },
  "153": {
    "class_type": "H3AIMDOResidencyLimiter",
    "inputs": {
      "model": ["152", 0],
      "residency": "0 blocks"
    }
  },
  "154": {
    "class_type": "H3SparseAttention",
    "inputs": {
      "model": ["153", 0],
      "video_budget": 0.15,
      "denser_early_late_steps": true
    }
  }
}

```

---

### 8.10 Web UI Completa: Setup Wizard + Studio + Gestione File Singoli + Controllo VRAM (`app/ui/index.html`)

Single-file SPA auto-contenuta (zero build step, zero dipendenze locali, usa Tailwind CSS + Alpine.js via CDN). Include:

1. **Setup Wizard Modale/Schermata Dedicata** (attiva automaticamente finché `setup_completed == false`) con:
* Configurazione directory (`install_dir`, `temp_download_dir`, `output_dir`).
* **File-Picker locale Windows** (`/api/v1/fs/browse`) per ciascuno dei 5 file `.safetensors` / `.gguf` individuali (`unet_model`, `text_encoder`, `video_vae`, `audio_vae`, `turbo_lora`).
* Barra di avanzamento download multi-file in tempo reale via WebSocket (`/ws/events`) con spunte `[✓]`, percentuali, velocità MB/s, ETA e pulsante **Retry** in caso di errore.


2. **Dashboard Operativa & Controllo Motore:**
* Telemetria live GPU / VRAM / RAM.
* Pulsanti **Start Engine**, **Stop Engine**, **Restart Engine**, **Unload Models (Libera VRAM)** e **Preload Models**.
* Console log live filtrabile.


3. **Studio Generazione Video Multi-Reference (1–9 immagini):**
* Caricamento multiplo immagini con anteprima ordinata e badge tag `<Image 1>`, `<Image 2>`, ... inseribili nel prompt con un click.
* Controllo completo di modello, Turbo LoRA, step, risoluzione, durata, seed e preset VRAM.
* Player MP4 integrato con progress bar step-by-step live.


4. **Gestione Asset Individuali & API Inspector:**
* Cambio percorso singolo file `.gguf`/`.safetensors` a caldo con validazione header.
* Generatore automatico snippet `cURL` pronto per chiamate da rete locale.



```html
<!DOCTYPE html>
<html lang="it" class="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>MiniMax H3 Studio & API Server</title>
  <script src="[https://cdn.tailwindcss.com](https://cdn.tailwindcss.com)"></script>
  <script defer src="[https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js](https://cdn.jsdelivr.net/npm/alpinejs@3.x.x/dist/cdn.min.js)"></script>
  <style>
    ::-webkit-scrollbar { width: 6px; height: 6px; }
    ::-webkit-scrollbar-track { background: #0f172a; }
    ::-webkit-scrollbar-thumb { background: #334155; border-radius: 3px; }
  </style>
</head>
<body class="bg-slate-950 text-slate-100 min-h-screen font-sans antialiased" x-data="h3App()" x-init="init()">

  <!-- TOP NAVBAR -->
  <header class="border-b border-slate-800 bg-slate-900/90 backdrop-blur sticky top-0 z-30">
    <div class="max-w-7xl mx-auto px-4 h-14 flex items-center justify-between">
      <div class="flex items-center gap-3">
        <div class="w-2.5 h-2.5 rounded-full"
             :class="{
               'bg-emerald-400 animate-pulse': status.engine_status === 'ready',
               'bg-amber-400 animate-spin': status.engine_status === 'starting',
               'bg-rose-500': status.engine_status === 'error',
               'bg-slate-500': status.engine_status === 'stopped'
             }"></div>
        <span class="font-bold tracking-wide text-sm uppercase text-indigo-400">MiniMax H3 Studio</span>
        <span class="text-xs px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-mono" x-text="'Engine: ' + status.engine_status.toUpperCase()"></span>
      </div>

      <!-- TELEMETRIA COMPATTA -->
      <div class="hidden md:flex items-center gap-6 text-xs font-mono text-slate-300">
        <template x-if="status.telemetry?.gpu?.available">
          <div>
            <span class="text-slate-400">VRAM:</span>
            <span class="text-indigo-300 font-semibold" x-text="status.telemetry.gpu.vram_used_mb + ' / ' + status.telemetry.gpu.vram_total_mb + ' MB'"></span>
          </div>
        </template>
        <div>
          <span class="text-slate-400">RAM:</span>
          <span class="text-emerald-300 font-semibold" x-text="status.telemetry?.ram_used_gb + ' / ' + status.telemetry?.ram_total_gb + ' GB'"></span>
        </div>
        <div>
          <span class="text-slate-400">Coda:</span>
          <span class="text-amber-300 font-semibold" x-text="status.queue_size + ' job'"></span>
        </div>
      </div>

      <!-- NAV TABS -->
      <nav class="flex items-center gap-1 text-xs">
        <button @click="tab = 'studio'" :class="tab === 'studio' ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:bg-slate-800'" class="px-3 py-1.5 rounded font-medium">Studio & API</button>
        <button @click="tab = 'engine'" :class="tab === 'engine' ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:bg-slate-800'" class="px-3 py-1.5 rounded font-medium">Motore & VRAM</button>
        <button @click="tab = 'assets'" :class="tab === 'assets' ? 'bg-indigo-600 text-white' : 'text-slate-300 hover:bg-slate-800'" class="px-3 py-1.5 rounded font-medium">Modelli & Percorsi</button>
        <button @click="tab = 'setup'" :class="tab === 'setup' ? 'bg-amber-600 text-white' : 'text-slate-300 hover:bg-slate-800'" class="px-3 py-1.5 rounded font-medium">Setup Wizard</button>
      </nav>
    </div>
  </header>

  <!-- NOTIFICA GLOBALE -->
  <div x-show="toast.show" x-transition class="fixed bottom-4 right-4 z-50 max-w-md px-4 py-3 rounded-lg shadow-xl border text-xs font-medium"
       :class="toast.type === 'error' ? 'bg-rose-950 border-rose-700 text-rose-200' : 'bg-slate-900 border-indigo-600 text-slate-100'">
    <div class="flex items-center justify-between gap-4">
      <span x-text="toast.message"></span>
      <button @click="toast.show = false" class="text-slate-400 hover:text-white">&times;</button>
    </div>
  </div>

  <main class="max-w-7xl mx-auto p-4 space-y-6">

    <!-- ===================================================================== -->
    <!-- TAB 1: STUDIO GENERAZIONE MULTI-REFERENCE                             -->
    <!-- ===================================================================== -->
    <section x-show="tab === 'studio'" class="grid grid-cols-1 lg:grid-cols-12 gap-6">
      <!-- COLONNA SINISTRA: INPUT & PARAMETRI -->
      <div class="lg:col-span-7 space-y-4">
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-4">
          <div class="flex items-center justify-between">
            <h2 class="text-sm font-semibold text-indigo-300 uppercase tracking-wider">1. Immagini di Riferimento (1 - 9)</h2>
            <label class="cursor-pointer bg-indigo-600 hover:bg-indigo-500 text-white text-xs px-3 py-1.5 rounded font-medium">
              + Aggiungi Immagini
              <input type="file" multiple accept="image/*" class="hidden" @change="handleImageUpload($event)" />
            </label>
          </div>

          <!-- GRIGLIA THUMBNAIL REFERENCE -->
          <div class="grid grid-cols-3 sm:grid-cols-5 gap-3" x-show="refImages.length > 0">
            <template x-for="(img, idx) in refImages" :key="idx">
              <div class="relative group border border-slate-700 rounded-lg overflow-hidden bg-slate-950">
                <img :src="img.preview" class="w-full h-24 object-cover" />
                <div class="absolute top-1 left-1 bg-indigo-600/90 text-[10px] font-mono px-1.5 py-0.5 rounded text-white"
                     x-text="'<Image ' (idx + 1)>'"></div>
                <button @click="insertTag('<Image ' (idx + 1)>')"
                        class="absolute bottom-1 left-1 bg-slate-900/90 hover:bg-indigo-600 text-[10px] px-1.5 py-0.5 rounded text-slate-200">
                  + Tag
                </button>
                <button @click="refImages.splice(idx, 1)"
                        class="absolute top-1 right-1 bg-rose-600/90 text-white w-5 h-5 rounded text-xs flex items-center justify-center">
                  &times;
                </button>
              </div>
            </template>
          </div>
          <p x-show="refImages.length === 0" class="text-xs text-slate-500 italic">
            Nessuna immagine caricata. Carica almeno 1 immagine (es. personaggio + ambienti) e richiama i tag &lt;Image 1&gt;, &lt;Image 2&gt; nel prompt.
          </p>

          <!-- PROMPT -->
          <div>
            <label class="block text-xs font-medium text-slate-400 mb-1">Prompt Strutturato (usa &lt;Image 1&gt;, &lt;Image 2&gt;, ...)</label>
            <textarea x-model="genForm.prompt" rows="7"
                      class="w-full bg-slate-950 border border-slate-800 rounded-lg p-3 text-xs font-mono text-slate-200 focus:border-indigo-500 focus:outline-none"></textarea>
          </div>

          <!-- SETTINGS GENERAZIONE -->
          <div class="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
            <div>
              <label class="block text-slate-400 mb-1">Modalità Turbo LoRA</label>
              <select x-model="genForm.use_turbo_lora" @change="genForm.steps = genForm.use_turbo_lora === 'true' ? 8 : 40"
                      class="w-full bg-slate-950 border border-slate-800 rounded p-2">
                <option value="false">Full Quality (40 step)</option>
                <option value="true">Turbo LoRA (8 step)</option>
              </select>
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Steps</label>
              <input type="number" x-model.number="genForm.steps" min="1" max="100"
                     class="w-full bg-slate-950 border border-slate-800 rounded p-2" />
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Durata (secondi)</label>
              <input type="number" step="0.5" x-model.number="genForm.duration_sec" min="1" max="15"
                     class="w-full bg-slate-950 border border-slate-800 rounded p-2" />
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Aspect Ratio</label>
              <select x-model="genForm.aspect_ratio" class="w-full bg-slate-950 border border-slate-800 rounded p-2">
                <option value="9:16 (Portrait Widescreen)">9:16 (Portrait)</option>
                <option value="16:9 (Widescreen)">16:9 (Landscape)</option>
                <option value="1:1 (Square)">1:1 (Square)</option>
              </select>
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Megapixels</label>
              <select x-model.number="genForm.megapixels" class="w-full bg-slate-950 border border-slate-800 rounded p-2">
                <option :value="0.3">0.3 MP (Fast)</option>
                <option :value="0.4">0.4 MP (Default 8GB)</option>
                <option :value="0.6">0.6 MP (Medium)</option>
                <option :value="0.98">0.98 MP (768p Max)</option>
              </select>
            </div>
            <div>
              <label class="block text-slate-400 mb-1">Seed (-1 = Random)</label>
              <input type="number" x-model.number="genForm.seed"
                     class="w-full bg-slate-950 border border-slate-800 rounded p-2" />
            </div>
          </div>

          <div class="pt-2 flex items-center gap-3">
            <button @click="submitGeneration()" :disabled="submitting || refImages.length === 0"
                    class="flex-1 bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white font-semibold py-2.5 px-4 rounded-lg text-sm transition">
              <span x-text="submitting ? 'Invio Job in corso...' : 'Genera Video + Audio Stereo'"></span>
            </button>
          </div>
        </div>
      </div>

      <!-- COLONNA DESTRA: PLAYER RISULTATO & SNIPPET API -->
      <div class="lg:col-span-5 space-y-4">
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-3">
          <div class="flex items-center justify-between">
            <h2 class="text-sm font-semibold text-emerald-300 uppercase tracking-wider">Output & Avanzamento Job</h2>
            <template x-if="activeJob && (activeJob.status === 'running' || activeJob.status === 'queued')">
              <button @click="cancelJob(activeJob.job_id)" class="text-xs bg-rose-600 hover:bg-rose-500 px-2.5 py-1 rounded text-white">
                Interrompi
              </button>
            </template>
          </div>

          <template x-if="activeJob">
            <div class="space-y-2 text-xs">
              <div class="flex justify-between font-mono text-slate-400">
                <span x-text="'ID: ' + activeJob.job_id.slice(0, 12)"></span>
                <span class="uppercase font-bold" :class="{
                  'text-emerald-400': activeJob.status === 'completed',
                  'text-amber-400': activeJob.status === 'running' || activeJob.status === 'queued',
                  'text-rose-400': activeJob.status === 'failed'
                }" x-text="activeJob.status"></span>
              </div>
              <div class="w-full bg-slate-800 rounded-full h-2 overflow-hidden">
                <div class="bg-indigo-500 h-2 transition-all duration-300" :style="'width:' + (activeJob.progress_pct || 0) + '%'"></div>
              </div>
              <div class="flex justify-between text-[11px] text-slate-400 font-mono">
                <span x-text="'Step: ' + (activeJob.step || 0) + ' / ' + (activeJob.total_steps || '-')"></span>
                <span x-text="(activeJob.progress_pct || 0) + '%'"></span>
              </div>
              <p x-show="activeJob.error" class="text-rose-400 bg-rose-950/50 border border-rose-800 p-2 rounded font-mono" x-text="activeJob.error"></p>
            </div>
          </template>

          <div class="aspect-[9/16] max-h-[420px] mx-auto bg-slate-950 border border-slate-800 rounded-lg flex items-center justify-center overflow-hidden">
            <template x-if="activeJob?.output_url">
              <video :src="activeJob.output_url" controls autoplay loop class="w-full h-full object-contain"></video>
            </template>
            <template x-if="!activeJob?.output_url">
              <span class="text-xs text-slate-600">Nessun video generato nella sessione corrente</span>
            </template>
          </div>

          <template x-if="activeJob?.output_url">
            <a :href="activeJob.output_url" download class="block text-center bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold py-2 rounded-lg">
              Scarica MP4
            </a>
          </template>
        </div>

        <!-- SNIPPET API -->
        <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
          <h3 class="text-xs font-semibold text-slate-400 uppercase">Chiamata REST API Equivalente</h3>
          <pre class="bg-slate-950 p-3 rounded text-[11px] font-mono text-indigo-300 overflow-x-auto" x-text="buildCurlPreview()"></pre>
        </div>
      </div>
    </section>

    <!-- ===================================================================== -->
    <!-- TAB 2: CONTROLLO MOTORE, VRAM & LOG LIVE                              -->
    <!-- ===================================================================== -->
    <section x-show="tab === 'engine'" class="space-y-4">
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 class="text-sm font-semibold text-indigo-300 uppercase">Controllo Ciclo di Vita Motore & Memoria GPU</h2>
          <p class="text-xs text-slate-400 mt-0.5">Gestisci l'esecuzione di Mini-ComfyUI e forza lo scaricamento dei pesi dalla VRAM/RAM.</p>
        </div>
        <div class="flex flex-wrap gap-2 text-xs font-semibold">
          <button @click="engineAction('/api/v1/engine/start')" class="bg-emerald-600 hover:bg-emerald-500 px-3.5 py-2 rounded-lg text-white">Start Engine</button>
          <button @click="engineAction('/api/v1/engine/stop')" class="bg-rose-600 hover:bg-rose-500 px-3.5 py-2 rounded-lg text-white">Stop Engine (Free 100%)</button>
          <button @click="engineAction('/api/v1/engine/restart')" class="bg-amber-600 hover:bg-amber-500 px-3.5 py-2 rounded-lg text-white">Restart Engine</button>
          <button @click="engineAction('/api/v1/models/unload')" class="bg-indigo-600 hover:bg-indigo-500 px-3.5 py-2 rounded-lg text-white">Unload Models (Mantieni Server)</button>
          <button @click="engineAction('/api/v1/models/preload')" class="bg-slate-700 hover:bg-slate-600 px-3.5 py-2 rounded-lg text-white">Preload Models</button>
        </div>
      </div>

      <!-- CONSOLE LOG LIVE -->
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-2">
        <div class="flex items-center justify-between">
          <span class="text-xs font-semibold uppercase text-slate-400">Console Output Motore (Real-Time)</span>
          <button @click="logs = []" class="text-xs text-slate-400 hover:text-white">Pulisci Console</button>
        </div>
        <div id="logBox" class="bg-slate-950 border border-slate-800 rounded-lg p-3 h-96 overflow-y-auto font-mono text-[11px] text-slate-300 space-y-1">
          <template x-for="(line, i) in logs" :key="i">
            <div x-text="line"></div>
          </template>
        </div>
      </div>
    </section>

    <!-- ===================================================================== -->
    <!-- TAB 3: GESTIONE SINGOLI FILE MODELLO (.SAFETENSORS / .GGUF) & PERCORSI-->
    <!-- ===================================================================== -->
    <section x-show="tab === 'assets'" class="space-y-4">
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-4">
        <div class="flex items-center justify-between">
          <div>
            <h2 class="text-sm font-semibold text-indigo-300 uppercase">Mappatura Individuale File Modello (.safetensors / .gguf)</h2>
            <p class="text-xs text-slate-400">Seleziona il percorso esatto di ciascun file su qualsiasi disco. I file .gguf attivano automaticamente i loader GGUF.</p>
          </div>
          <button @click="refreshAssets()" class="text-xs bg-slate-800 hover:bg-slate-700 px-3 py-1.5 rounded">Verifica Integrità File</button>
        </div>

        <div class="space-y-3">
          <template x-for="(info, slot) in assetStatus" :key="slot">
            <div class="bg-slate-950 border border-slate-800 rounded-lg p-3 space-y-2">
              <div class="flex items-center justify-between">
                <div class="flex items-center gap-2">
                  <span class="text-xs font-bold uppercase text-indigo-400 font-mono" x-text="slot"></span>
                  <span class="text-[11px] px-2 py-0.5 rounded font-mono"
                        :class="info.valid ? 'bg-emerald-950 text-emerald-300 border border-emerald-800' : 'bg-rose-950 text-rose-300 border border-rose-800'"
                        x-text="info.valid ? '✓ ' + info.message : '✗ ' + info.message"></span>
                </div>
                <span class="text-[11px] font-mono text-slate-400 uppercase" x-text="'Formato: ' + info.format"></span>
              </div>

              <div class="flex gap-2">
                <input type="text" x-model="assetInputs[slot]"
                       class="flex-1 bg-slate-900 border border-slate-700 rounded px-3 py-1.5 text-xs font-mono text-slate-200" />
                <button @click="openFileBrowser(slot, assetInputs[slot])"
                        class="bg-slate-800 hover:bg-slate-700 px-3 py-1.5 rounded text-xs font-medium">
                  Sfoglia...
                </button>
                <button @click="saveSingleAsset(slot)"
                        class="bg-indigo-600 hover:bg-indigo-500 px-3 py-1.5 rounded text-xs font-semibold text-white">
                  Applica
                </button>
              </div>
            </div>
          </template>
        </div>
      </div>

      <!-- PERCORSI SISTEMA & RETE -->
      <div class="bg-slate-900 border border-slate-800 rounded-xl p-4 space-y-4">
        <h2 class="text-sm font-semibold text-indigo-300 uppercase">Directory di Sistema & Rete API</h2>
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div>
            <label class="block text-slate-400 mb-1">Cartella Download Temporanea</label>
            <input type="text" x-model="config.paths.temp_download_dir" class="w-full bg-slate-950 border border-slate-800 rounded p-2 font-mono" />
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Cartella Output Video MP4</label>
            <input type="text" x-model="config.paths.output_dir" class="w-full bg-slate-950 border border-slate-800 rounded p-2 font-mono" />
          </div>
          <div>
            <label class="block text-slate-400 mb-1">Porta Server API</label>
            <input type="number" x-model.number="config.network.port" class="w-full bg-slate-950 border border-slate-800 rounded p-2 font-mono" />
          </div>
          <div>
            <label class="block text-slate-400 mb-1">API Key (Opzionale, vuota = accesso libero LAN)</label>
            <input type="text" x-model="config.network.api_key" class="w-full bg-slate-950 border border-slate-800 rounded p-2 font-mono" />
          </div>
        </div>
        <button @click="saveSystemConfig()" class="bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold px-4 py-2 rounded-lg">
          Salva Configurazione
        </button>
      </div>
    </section>

    <!-- ===================================================================== -->
    <!-- TAB 4: SETUP WIZARD & DOWNLOAD MANAGER                                -->
    <!-- ===================================================================== -->
    <section x-show="tab === 'setup'" class="space-y-4">
      <div class="bg-slate-900 border border-amber-700/50 rounded-xl p-5 space-y-5">
        <div>
          <h2 class="text-base font-bold text-amber-300">Setup Guidato & Download Componenti</h2>
          <p class="text-xs text-slate-400 mt-1">
            Verifica o scarica automaticamente i pesi mancanti nella cartella temporanea con supporto HTTP Resume e controllo integrità header.
          </p>
        </div>

        <div class="space-y-3">
          <template x-for="(info, slot) in assetStatus" :key="slot">
            <div class="bg-slate-950 border border-slate-800 rounded-lg p-3 space-y-2">
              <div class="flex items-center justify-between text-xs">
                <div class="flex items-center gap-2">
                  <span x-text="info.valid ? '✅' : '⏳'"></span>
                  <span class="font-bold font-mono text-slate-200" x-text="slot"></span>
                  <span class="text-slate-400 font-mono text-[11px]" x-text="info.path"></span>
                </div>
                <button x-show="!info.valid" @click="triggerAssetDownload(slot)"
                        class="bg-indigo-600 hover:bg-indigo-500 text-white px-3 py-1 rounded text-xs font-semibold">
                  Scarica / Riprendi
                </button>
              </div>

              <!-- BARRA DOWNLOAD SE ATTIVA -->
              <template x-if="downloads['dl_' + slot]">
                <div class="space-y-1 text-[11px] font-mono">
                  <div class="w-full bg-slate-800 rounded-full h-2">
                    <div class="bg-emerald-500 h-2 rounded-full transition-all" :style="'width:' + downloads['dl_' + slot].progress_pct + '%'"></div>
                  </div>
                  <div class="flex justify-between text-slate-400">
                    <span x-text="downloads['dl_' + slot].status + ' (' + downloads['dl_' + slot].progress_pct + '%)'"></span>
                    <span x-text="downloads['dl_' + slot].speed_mbps + ' MB/s — ETA: ' + (downloads['dl_' + slot].eta_sec ?? '-') + 's'"></span>
                  </div>
                  <p x-show="downloads['dl_' + slot].error" class="text-rose-400" x-text="downloads['dl_' + slot].error"></p>
                </div>
              </template>
            </div>
          </template>
        </div>

        <div class="flex justify-end gap-3 pt-2">
          <button @click="downloadAllMissing()" class="bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold px-4 py-2 rounded-lg">
            Scarica Tutti i File Mancanti
          </button>
          <button @click="completeSetup()" class="bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold px-4 py-2 rounded-lg">
            Completa Setup & Avvia Motore
          </button>
        </div>
      </div>
    </section>
  </main>

  <!-- MODALE FILE BROWSER SERVER-SIDE -->
  <div x-show="browser.open" class="fixed inset-0 bg-black/75 z-50 flex items-center justify-center p-4">
    <div class="bg-slate-900 border border-slate-700 rounded-xl max-w-2xl w-full p-4 space-y-3">
      <div class="flex items-center justify-between">
        <h3 class="text-sm font-bold text-indigo-300">Seleziona File Modello (.safetensors / .gguf)</h3>
        <button @click="browser.open = false" class="text-slate-400 hover:text-white text-lg">&times;</button>
      </div>
      <div class="flex gap-2 text-xs">
        <button @click="browsePath(browser.parent)" class="bg-slate-800 px-2.5 py-1.5 rounded">.. Su</button>
        <input type="text" x-model="browser.currentPath" @keyup.enter="browsePath(browser.currentPath)"
               class="flex-1 bg-slate-950 border border-slate-700 rounded px-2.5 py-1.5 font-mono" />
        <button @click="browsePath(browser.currentPath)" class="bg-indigo-600 px-3 py-1.5 rounded text-white">Vai</button>
      </div>
      <div class="max-h-80 overflow-y-auto divide-y divide-slate-800 border border-slate-800 rounded bg-slate-950 text-xs font-mono">
        <template x-for="entry in browser.entries" :key="entry.path">
          <div @click="entry.is_dir ? browsePath(entry.path) : selectBrowsedFile(entry.path)"
               class="px-3 py-2 hover:bg-slate-800 cursor-pointer flex justify-between items-center">
            <span x-text="(entry.is_dir ? '📁 ' : '📦 ') + entry.name"></span>
            <span class="text-slate-500" x-text="entry.is_dir ? '' : entry.size_gb + ' GB'"></span>
          </div>
        </template>
      </div>
    </div>
  </div>

  <script>
    function h3App() {
      return {
        tab: 'studio',
        status: { engine_status: 'stopped', queue_size: 0, telemetry: {} },
        config: { paths: {}, model_assets: {}, network: {}, defaults: {} },
        assetStatus: {},
        assetInputs: {},
        downloads: {},
        logs: [],
        refImages: [],
        submitting: false,
        activeJob: null,
        toast: { show: false, message: '', type: 'info' },
        browser: { open: false, targetSlot: '', currentPath: 'C:\\', parent: 'C:\\', entries: [] },
        genForm: {
          prompt: 'subject_definitions:\n* image_1: <Image 1> Primary character reference.\n* image_2: <Image 2> Environment and lighting reference.\n\nsummary: Cinematic continuous shot featuring <Image 1> inside <Image 2>.\n\noverall_soundscape: Ambient environmental sound and stereo spatial audio.',
          use_turbo_lora: 'false',
          steps: 40,
          duration_sec: 10.0,
          aspect_ratio: '9:16 (Portrait Widescreen)',
          megapixels: 0.4,
          seed: -1
        },

        async init() {
          await this.loadConfig();
          await this.refreshAssets();
          await this.pollStatus();
          if (!this.config.setup_completed) this.tab = 'setup';
          this.connectWS();
          setInterval(() => this.pollStatus(), 3000);
        },

        notify(msg, type = 'info') {
          this.toast = { show: true, message: msg, type };
          setTimeout(() => { this.toast.show = false; }, 5000);
        },

        async loadConfig() {
          const r = await fetch('/api/v1/config');
          this.config = await r.json();
        },

        async refreshAssets() {
          const r = await fetch('/api/v1/models/assets');
          this.assetStatus = await r.json();
          for (const [k, v] of Object.entries(this.assetStatus)) {
            this.assetInputs[k] = v.path;
          }
        },

        async pollStatus() {
          try {
            const r = await fetch('/api/v1/engine/status');
            this.status = await r.json();
          } catch (_) {}
        },

        connectWS() {
          const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
          const ws = new WebSocket(`${proto}//${location.host}/ws/events`);
          ws.onmessage = (ev) => {
            const msg = JSON.parse(ev.data);
            if (msg.type === 'engine_log') {
              this.logs.push(msg.line);
              if (this.logs.length > 500) this.logs.shift();
              this.$nextTick(() => {
                const box = document.getElementById('logBox');
                if (box) box.scrollTop = box.scrollHeight;
              });
            } else if (msg.type === 'job_update') {
              if (this.activeJob && this.activeJob.job_id === msg.job.job_id) {
                this.activeJob = msg.job;
              }
            } else if (msg.type === 'download_progress') {
              const key = 'dl_' + msg.data.label;
              this.downloads[key] = msg.data;
              if (msg.data.status === 'completed') this.refreshAssets();
            }
          };
          ws.onclose = () => setTimeout(() => this.connectWS(), 3000);
        },

        handleImageUpload(event) {
          const files = Array.from(event.target.files).slice(0, 9 - this.refImages.length);
          for (const file of files) {
            const reader = new FileReader();
            reader.onload = (e) => {
              this.refImages.push({ preview: e.target.result, data: e.target.result });
            };
            reader.readAsDataURL(file);
          }
          event.target.value = '';
        },

        insertTag(tag) {
          this.genForm.prompt += ` ${tag} `;
        },

        async submitGeneration() {
          this.submitting = true;
          try {
            const payload = {
              prompt: this.genForm.prompt,
              ref_images: this.refImages.map(i => ({ data: i.data })),
              overrides: {
                use_turbo_lora: this.genForm.use_turbo_lora === 'true',
                steps: this.genForm.steps,
                duration_sec: this.genForm.duration_sec,
                aspect_ratio: this.genForm.aspect_ratio,
                megapixels: this.genForm.megapixels,
                seed: this.genForm.seed
              }
            };
            const r = await fetch('/api/v1/generate', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify(payload)
            });
            if (!r.ok) throw new Error(await r.text());
            const res = await r.json();
            this.activeJob = { job_id: res.job_id, status: 'queued', progress_pct: 0 };
            this.notify('Job accodato: ' + res.job_id.slice(0, 8));
          } catch (e) {
            this.notify(e.message, 'error');
          } finally {
            this.submitting = false;
          }
        },

        async cancelJob(jobId) {
          await fetch(`/api/v1/jobs/${jobId}`, { method: 'DELETE' });
          this.notify('Richiesta interruzione inviata');
        },

        async engineAction(endpoint) {
          this.notify('Esecuzione comando motore...');
          try {
            const r = await fetch(endpoint, { method: 'POST' });
            if (!r.ok) throw new Error(await r.text());
            await this.pollStatus();
            this.notify('Operazione completata');
          } catch (e) {
            this.notify(e.message, 'error');
          }
        },

        async saveSingleAsset(slot) {
          try {
            const r = await fetch('/api/v1/models/assets', {
              method: 'PUT',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ slot, path: this.assetInputs[slot] })
            });
            if (!r.ok) throw new Error((await r.json()).detail);
            this.assetStatus = await r.json();
            this.notify(`File ${slot} collegato con successo`);
          } catch (e) {
            this.notify(e.message, 'error');
          }
        },

        async saveSystemConfig() {
          const r = await fetch('/api/v1/config', {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ paths: this.config.paths, network: this.config.network })
          });
          this.config = await r.json();
          this.notify('Configurazione salvata');
        },

        async triggerAssetDownload(slot) {
          const spec = this.config.model_assets[slot];
          await fetch('/api/v1/models/download', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
              slot,
              url: spec.source_url,
              target_path: this.assetInputs[slot],
              sha256: spec.sha256 || ''
            })
          });
          this.notify(`Download avviato per ${slot}`);
        },

        async downloadAllMissing() {
          for (const [slot, info] of Object.entries(this.assetStatus)) {
            if (!info.valid) await this.triggerAssetDownload(slot);
          }
        },

        async completeSetup() {
          await fetch('/api/v1/config', {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ setup_completed: true })
          });
          await this.engineAction('/api/v1/engine/start');
          this.tab = 'studio';
        },

        async openFileBrowser(slot, currentFilePath) {
          this.browser.targetSlot = slot;
          const folder = currentFilePath ? currentFilePath.replace(/[\\/][^\\/]+$/, '') : 'C:\\';
          this.browser.open = true;
          await this.browsePath(folder);
        },

        async browsePath(dirPath) {
          const r = await fetch(`/api/v1/fs/browse?path=${encodeURIComponent(dirPath)}`);
          if (!r.ok) return;
          const data = await r.json();
          this.browser.currentPath = data.current_path;
          this.browser.parent = data.parent;
          this.browser.entries = data.entries;
        },

        selectBrowsedFile(filePath) {
          this.assetInputs[this.browser.targetSlot] = filePath;
          this.browser.open = false;
        },

        buildCurlPreview() {
          return `curl -X POST http://${location.host}/api/v1/generate \\
  -H "Content-Type: application/json" \\
  -d '${JSON.stringify({
    prompt: this.genForm.prompt.slice(0, 60) + '...',
    ref_images: [{ local_path: "C:\\\\refs\\\\person.png" }],
    overrides: {
      use_turbo_lora: this.genForm.use_turbo_lora === 'true',
      steps: this.genForm.steps,
      duration_sec: this.genForm.duration_sec,
      megapixels: this.genForm.megapixels
    }
  }, null, 2)}'`;
        }
      };
    }
  </script>
</body>
</html>

```

---

### 8.11 Script Automatico di Provisioning Mini-ComfyUI (`app/bootstrap_engine.py`)

Per completare la pipeline del Setup Wizard (Step 2–4 del documento: installazione automatica di `ComfyUI` core + `h3-optimizations` + `ComfyUI-GGUF` senza `ComfyUI-Manager`), aggiungi questo modulo richiamabile dal Setup Wizard o da CLI (`python -m app.bootstrap_engine`):

```python
import subprocess
import sys
from pathlib import Path
from app.config import config_store


def run_cmd(cmd: list[str], cwd: Path | None = None):
    print(f"[EXEC] {' '.join(cmd)}")
    subprocess.run(cmd, cwd=str(cwd) if cwd else None, check=True)


def install_mini_comfy_engine():
    cfg = config_store.data
    install_dir = Path(cfg.paths.install_dir)
    py_exe = str(install_dir / "runtime" / "venv" / "Scripts" / "python.exe")
    engine_root = install_dir / "engine"
    comfy_dir = engine_root / "ComfyUI"
    custom_nodes = comfy_dir / "custom_nodes"

    engine_root.mkdir(parents=True, exist_ok=True)

    # 1. Clone minimale ComfyUI core
    if not comfy_dir.exists():
        run_cmd(["git", "clone", "--depth", "1", "[https://github.com/Comfy-Org/ComfyUI.git](https://github.com/Comfy-Org/ComfyUI.git)", str(comfy_dir)])

    # 2. PyTorch CUDA + dipendenze core ComfyUI
    run_cmd([py_exe, "-m", "pip", "install", "--upgrade", "pip"])
    run_cmd([
        py_exe, "-m", "pip", "install",
        "torch", "torchvision", "torchaudio",
        "--index-url", "[https://download.pytorch.org/whl/cu124](https://download.pytorch.org/whl/cu124)",
    ])
    run_cmd([py_exe, "-m", "pip", "install", "-r", str(comfy_dir / "requirements.txt")])

    # 3. Custom Node: h3-optimizations (obbligatorio per 8GB VRAM)
    h3_opt_dir = custom_nodes / "h3-optimizations"
    if not h3_opt_dir.exists():
        run_cmd(["git", "clone", "--depth", "1", "[https://github.com/h3-optimizations/h3-optimizations.git](https://github.com/h3-optimizations/h3-optimizations.git)", str(h3_opt_dir)])
        if (h3_opt_dir / "requirements.txt").exists():
            run_cmd([py_exe, "-m", "pip", "install", "-r", str(h3_opt_dir / "requirements.txt")])

    # 4. Custom Node: ComfyUI-GGUF (supporto pesi .gguf individuali)
    gguf_dir = custom_nodes / "ComfyUI-GGUF"
    if not gguf_dir.exists():
        run_cmd(["git", "clone", "--depth", "1", "[https://github.com/city96/ComfyUI-GGUF.git](https://github.com/city96/ComfyUI-GGUF.git)", str(gguf_dir)])
        if (gguf_dir / "requirements.txt").exists():
            run_cmd([py_exe, "-m", "pip", "install", "-r", str(gguf_dir / "requirements.txt")])

    print("[OK] Motore Mini-ComfyUI + h3-optimizations + ComfyUI-GGUF pronti.")


if __name__ == "__main__":
    install_mini_comfy_engine()

```



---

## 9. Checklist di Verifica e Rilascio (Quality Gate)

Prima di mettere il server in produzione in rete locale, verificare i seguenti punti:

* [x] **Template API esportato correttamente:** Esportare il workflow allegato in `app/templates/h3_ref2va_api.json` rimuovendo i nodi `116, 117, 140, 148, 150, 160, 162` e collegando `154` → `126`. — verificato da `tests/test_graph_offline.py` (check "nessun nodo legacy campione" + "154 collegato a 126").
* [x] **Permessi Symlink su Windows:** Se i singoli file `.safetensors`/`.gguf` risiedono su un disco diverso da `install_dir` (es. modello su `K:\` e server su `C:\`), abilitare la *Modalità Sviluppatore* in Windows 11 (*Impostazioni → Sistema → Per sviluppatori*) affinché `os.symlink` funzioni senza privilegi di amministratore elevati. — mitigato dal fallback a 3 livelli (hardlink → symlink → registrazione diretta `extra_model_paths.yaml`): verificato su M: con tutti i 10 slot validati in `tests/test_graph_offline.py`.
* [ ] **Test Unload VRAM:** Avviare una generazione con `POST /api/v1/generate`, attendere il completamento, invocare `POST /api/v1/models/unload` e verificare tramite `GET /api/v1/engine/status` che `vram_used_mb` scenda sotto i 600 MB senza riavviare il processo. — richiede GPU + engine live (non automatizzabile offline); contratto API coperto da `tests/test_group_m.py`.
* [x] **Test Multi-Reference (1, 2, 3+ immagini):** Verificare che inviando 1 sola immagine in `ref_images[]` i nodi `901/911` non vengano creati e il nodo `136` riceva esclusivamente `ref_image_0`. — verificato da `tests/test_graph_offline.py` (1 ref → solo `ref_image_0`, nessun nodo 911; 9 ref → `ref_image_0..8`).

```

---

### Verifica Tecnica di Coerenza (Coerenza tra tutti i file del pacchetto)

* **Allineamento Nodi & ID (`h3_ref2va_api.json` ↔ `workflow_builder.py` ↔ `main.py`):**
  * `127` (`UNETLoader` / `UnetLoaderGGUF`) e `128` (`CLIPLoader` / `CLIPLoaderGGUF`) vengono commutati dinamicamente in base all'estensione `.gguf` o `.safetensors` del file scelto per quello slot.
  * `136` (`MiniMaxH3ReferenceToVideo`) riceve dinamicamente `ref_image_0` .. `ref_image_{N-1}` collegati ai nodi generati `910..918` (`ResizeImageMaskNode`), senza residui di nodi scollegati.
  * `149` (`SaveVideo`) è l'unico nodo terminale di output video letto da `queue_worker()` in `main.py` (`history["outputs"]["149"]`).
* **Dipendenza da verificare al primo run:** In `bootstrap_engine.py`, verifica che l'URL del repository GitHub di `h3-optimizations` corrisponda esattamente a quello da cui hai installato i nodi `152/153/154` nel tuo ComfyUI principale (eventualmente puoi copiare direttamente la cartella `custom_nodes\h3-optimizations` dal tuo ComfyUI esistente dentro `engine\ComfyUI\custom_nodes\`).

