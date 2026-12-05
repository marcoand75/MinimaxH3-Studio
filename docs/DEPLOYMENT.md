# Deployment

## Prerequisiti

- Windows 10 (build 19045+) / 11 x64.
- GPU NVIDIA ≥ 8 GB VRAM (CC ≥ 8.0 consigliata per nvfp4/int8), driver CUDA ≥ 12.4.
- RAM ≥ 32 GB (64 GB consigliati per offloading aggressivo).
- Connettività di rete solo per la fase di installazione (download pesi opzionale:
   i modelli sono già puntati da `M:` e non vengono riscaricati).
- Spazio su disco: ~10 GB per runtime Python + engine ComfyUI (i modelli restano su `M:`).

## Installazione

```bat
start.bat
```

1. **Runtime**: verifica/crea `runtime\venv` (Python di sistema o embed 3.12.8 portable) e installa
   `fastapi uvicorn pydantic httpx aiofiles aiosqlite psutil nvidia-ml-py pyyaml websockets
   python-multipart`.
2. **Primo avvio**: si apre il Setup Wizard (`setup_completed = false`). I 5 slot modello sono
   preconfigurati verso `M:`: la UI mostra "File locale rilevato — Download saltato".
   Premere **Completa Setup & Avvia Motore**: genera `extra_model_paths.yaml`, effettua lo smoke
   test su `/object_info` e abilita la Dashboard.
3. **Provisioning motore** (automatico allo start, oppure manuale):

```bat
runtime\venv\Scripts\python.exe -m app.bootstrap_engine
```

Clona ComfyUI core (`--depth 1`), installa PyTorch CUDA + requirements, installa `H3-Optimizations`
e `ComfyUI-GGUF` (copia da `M:` se disponibile, altrimenti git clone). `--check` esegue solo la
verifica delle componenti.

## Permessi e linking cross-volume

- Sorgente modelli su `M:`, progetto su `E:` → volumi diversi: la modalità `linking.mode = "auto"`
  usa la **registrazione diretta** delle cartelle in `extra_model_paths.yaml` (nessun privilegio
  richiesto, zero scritture sui file modello). Nessuna necessità di Developer Mode.
- Se in futuro i modelli venissero spostati sullo stesso volume dell'engine, `AssetLinker` crea
  hardlink (zero privilegi) nello staging `engine/ComfyUI/models_registry/`.

## Smoke test post-installazione

1. `GET /api/v1/engine/status` → `engine_status: ready` (il log motore è visibile nella UI).
2. `POST /api/v1/models/preload` → carica UNet+CLIP+2 VAE (primo load può richiedere minuti).
3. `POST /api/v1/generate` con 1 reference e `duration_sec: 2` → job `completed`, output in
   `outputs/minimax_h3/`.
4. `POST /api/v1/models/unload` → `vram_used_mb` scende sotto ~600 MB senza riavvio del processo.

## Aggiornamento

- Configurazione: mai editare `config.json` a motore spento a mano se evitabile — usare
  `PATCH /api/v1/config` (scrittura atomica).
- Engine: `engine/ComfyUI` è rigenerabile; aggiornare il core con
  `git -C engine\ComfyUI pull --ff-only` usando il git di sistema (opzionale).

## Troubleshooting

| Sintomo | Causa probabile | Rimedio |
| --- | --- | --- |
| Start engine fallisce con "motore non trovato" | bootstrap non eseguito | `python -m app.bootstrap_engine` |
| Errore "unet_name not found" | modello spostato/rinominato su `M:` | aggiornare lo slot via `PUT /api/v1/models/assets` |
| VRAM non cala dopo `unload` | processo motore non risponde | `POST /api/v1/engine/restart` (libera il 100%) |
| `xformers`/Attenzione warning nei log | warning non bloccanti | ignorare; controllare `engine_log` per errori reali |
| Job fallisce su nodo 136 | numero ref images fuori 1..9 o prompt vuoto | verificare payload |