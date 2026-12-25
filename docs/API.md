# Contratto API

Base URL: `http://<host>:<port>` (default `http://127.0.0.1:8000`).
Autenticazione: header `X-API-Key` opzionale (obbligatoria se `network.api_key` non è vuoto).
OpenAPI interattivo: `/docs`.

## A. Controllo motore & modelli

| Metodo | Endpoint | Payload | Descrizione |
| --- | --- | --- | --- |
| `GET` | `/api/v1/engine/status` | — | stato motore (`stopped`/`starting`/`ready`/`error`), PID, uptime, telemetria GPU/VRAM/RAM, job in coda, setup completato |
| `POST` | `/api/v1/engine/start` | — | avvia il motore headless e attende readiness |
| `POST` | `/api/v1/engine/stop` | — | termina il processo motore (libera il 100% VRAM) |
| `POST` | `/api/v1/engine/restart` | — | stop + risync asset + start |
| `POST` | `/api/v1/models/preload` | — | micro-grafo con i 4 loader per pre-caricare i pesi |
| `POST` | `/api/v1/models/unload` | `{"unload_models": true, "free_memory": true}` | `POST /free` + gc: scarica UNet/CLIP/VAE mantenendo il server |
| `GET` | `/api/v1/models/assets` | — | per-slot: path, formato, validità header, dimensione, tipo link |
| `PUT` | `/api/v1/models/assets` | `{"slot": "unet_model", "path": "K:\\...\\m.gguf"}` | aggiorna un singolo percorso file, valida header, aggiorna i link |
| `POST` | `/api/v1/models/download` | `{"url": "...", "target_path": "...", "slot": "...", "sha256": ""}` | download resiliente in background |

### Esempio: cambio file UNet a un `.gguf`

```bash
curl -X PUT http://127.0.0.1:8000/api/v1/models/assets \
  -H "Content-Type: application/json" \
  -d "{\"slot\": \"unet_model\", \"path\": \"M:\\\\ComfyUI_windows_portable\\\\ComfyUI\\\\models\\\\diffusion_models\\\\MINIMAX-H3\\\\minimax-h3-ref2va-nf4.safetensors\"}"
```

Il builder commuta automaticamente `UNETLoader` → `UnetLoaderGGUF` per le estensioni `.gguf`.

## B. Generazione & coda

| Metodo | Endpoint | Descrizione |
| --- | --- | --- |
| `POST` | `/api/v1/generate` | asincrono: `202` + `{"job_id", "status", "queue_position"}` |
| `POST` | `/api/v1/generate/sync` | sincrono: attende il completamento; `Accept: video/mp4` → stream MP4 |
| `GET` | `/api/v1/jobs` | lista paginata `?status=running&limit=50&offset=0` |
| `GET` | `/api/v1/queue` | coda attiva (`queued` + `running`) con `queue_position` |
| `GET` | `/api/v1/jobs/{job_id}` | stato puntuale: `progress_pct`, `step`, `total_steps`, `started_at`, `finished_at`, `output_url`, `error` |
| `DELETE` | `/api/v1/jobs/{job_id}` | rimuove da coda (`queued`) o interrompe (`running`) |
| `POST` | `/api/v1/jobs/{job_id}/rerun` | riesegue un job dello storico (nuovo job, `202`) |
| `GET` | `/api/v1/inputs/{filename}` | immagine di riferimento già caricata (anteprima/ricarica) |
| `POST` | `/api/v1/staging/media?kind=video\|audio` | carica una reference M3 (multipart `file`); risponde `{filename, warning}`. Video < 2 s rifiutati, > 15 s segnalati |
| `GET` | `/api/v1/prompt-library` | libreria parametrica di testi/prompt (`app/data/prompt_library.json`) |
| `GET` | `/api/v1/outputs/{filename}` | download/stream MP4 con Range |

### Body `GenerateRequest`

```json
{
  "prompt": "subject_definitions:\n<Picture 1>: ...\n\nsummary: [reference generation] ... <Picture 1> ...",
  "ref_images": [
    {"data": "data:image/png;base64,..."},
    {"local_path": "M:\\refs\\env.png"},
    {"url": "http://..."}
  ],
  "overrides": {
    "use_turbo_lora": false,
    "steps": 40,
    "duration_sec": 10.0,
    "aspect_ratio": "9:16 (Portrait Widescreen)",
    "megapixels": 0.4,
    "seed": -1,
    "ref_image_size": "max",
    "ref_resize_mp": 1.0,
    "h3_optimizations": {"video_attention_budget": 0.15}
  },
  "webhook_url": null
}
```

- `ref_images`: da 1 a 9 elementi; ciascuno con uno tra `data` (base64), `url`, `local_path`.
- `overrides`: ogni chiave di `defaults` in `config.json` è sovrascrivibile; `seed = -1` = random.
- `duration_sec`: qualsiasi valore (UI: 1–15 s); il builder lo converte in frame con la regola H3
  `raw = max(5, round(s*24)); frame = raw + (5 - raw % 17) % 17` (griglia `17n+5`, per eccesso) e lo
  riduce al limite `max_frames` del profilo VRAM. `duration_mode` (`preset` | `custom` | `source`) è
  informativo per Ref2VA/FL2VA; con `arch_mode = "char_swap"` il valore `source` usa la durata del
  video sorgente (max `17n+5` ≤ frame reali, cap 345) se `frames` non è indicato. In Character Swap
  `frames` viene comunque riportato entro la lunghezza reale del video sorgente.
- `video_vae_mode`: `int8` | `fp16`. `accelerator`: `anyflow2` usa AnyFlow 2.0 a 4 step al
  posto della Turbo LoRA. È un componente facoltativo: `POST /api/v1/catalog/download` con
  `{"addon": "anyflow2"}` lo scarica; con `restart_required: true` nella risposta va riavviato il motore. Lo stato è in
  `optional_addons` di `GET /api/v1/catalog`.
- L'intestazione `X-UI-Lang: en` restituisce in inglese il campo `detail` degli errori HTTP.
- `modifiers.m3.video_refs[]` / `audio_refs[]` (max 3 + 3): `{name, file, retention}`, dove `file` è il nome
  restituito da `/api/v1/staging/media`; diventano `<Video N>` / `<Audio N>` sul nodo Ref2VA.
  `modifiers.m1` (`first_frame` | `last_frame` | `first_and_last`) aggancia le immagini al primo/ultimo frame
  con `MiniMaxH3AddGuide`.
- Character Swap: `short_edge` viene riportato a 480–736 a passi di 32 e `pins` viene svuotato se non c'è
  esattamente un pin per foto; le correzioni compaiono negli avvisi del job.
- `ui_lang` (`it` | `en`): lingua delle etichette dei nodi nel monitoraggio.

### Esempio cURL

```bash
curl -X POST http://127.0.0.1:8000/api/v1/generate \
  -H "Content-Type: application/json" \
  -d '{"prompt":"summary: cinematic shot of <Picture 1> in <Picture 2>","ref_images":[{"local_path":"M:\\\\refs\\\\person.png"},{"local_path":"M:\\\\refs\\\\cave.png"}]}'
```

## B2. Video lunghi (durata estesa)

Si attiva con `overrides.duration_mode = "extended"`; tutto il resto della richiesta è quello di sempre.

```json
"overrides": {
  "duration_mode": "extended",
  "extended": {
    "total_sec": 45,
    "method": "auto",
    "max_clip_frames": 192,
    "segments": [
      {},
      {"transition": "continue", "action": "she opens an umbrella", "speech": "It is raining."},
      {"transition": "cut", "prompt": "prompt completo per questa clip"}
    ]
  }
}
```

- `total_sec` non ha un limite fisso; viene arrotondato alla griglia `17n+5`.
- `method`: `auto` | `mask` (coda bloccata nei latenti) | `guide` (coda come keyframe). `auto` usa `guide` quando ci sono video di riferimento M3; Character Swap usa sempre `mask`.
- `segments` è facoltativo, una voce per clip. Senza, il prompt viene diviso automaticamente.
- `scenes`, in alternativa a `total_sec` e `segments`: `[{"sec": 20, "action": "...", "speech": "...", "transition": "cut"}]`. Ogni scena viene divisa in clip se serve; la durata totale è la somma.
- Se basta una sola clip il lavoro segue il percorso normale.

| Metodo | Endpoint | Descrizione |
| --- | --- | --- |
| `POST` | `/api/v1/extended/plan` | `{prompt, overrides}` → clip, durate, prompt per clip e spazio necessario, senza generare |
| `GET` | `/api/v1/jobs/{job_id}/extended` | stato delle clip (`url`, `seed`, `seconds`, `revision`, `prompt`) |
| `GET` | `/api/v1/jobs/{job_id}/clips/{n}` | MP4 della clip `n` (da 1) |
| `POST` | `/api/v1/jobs/{job_id}/resume` | riprende; con `{"from_clip": n, "prompt"?, "seed"?}` rigenera da quella clip |
| `POST` | `/api/v1/jobs/{job_id}/extended/extend` | prolunga un video lungo finito: `{"add_sec": 15, "action"?, "speech"?, "transition"?: "continue"\|"cut"}`; 409 se manca il latente dell'ultima clip |
| `POST` | `/api/v1/ai/split-scenes` | `{story, total_sec, context?, provider_id?}` → `{scenes}` |
| `GET` | `/api/v1/i18n/messages` | tabella italiano → inglese di errori e avvisi |
| `DELETE` | `/api/v1/jobs/{job_id}/extended` | elimina clip parziali e latenti (il video finale resta) |

Gli eventi `job_update` hanno in più il campo `chain` (clip in corso, clip pronte, `eta_sec`). `/generate/sync` aspetta fino a 24 ore per i video estesi. Lo ZIP di `/export` include `clips/` e `long_video.json`.

## C. Sistema & configurazione

| Metodo | Endpoint | Descrizione |
| --- | --- | --- |
| `GET` | `/api/v1/config` | intero `config.json` |
| `PATCH` | `/api/v1/config` | patch parziale (`paths`/`network`/`engine`/`defaults`/`model_assets`) con salvataggio atomico |
| `GET` | `/api/v1/fs/browse` | `?path=K:\\Models&ext=.safetensors,.gguf` — lista directory + file con dimensione |
| `GET` | `/health` | health check |
| `GET` | `/` | Web UI (SPA) |
| `WS` | `/ws/events` | eventi: `telemetry` (2s), `engine_log`, `job_update`, `download_progress`, `setup_progress` |

### Eventi WebSocket

```json
{"type": "telemetry",      "data": {"gpu": {...}, "ram_used_gb": 12.4, ...}}
{"type": "engine_log",     "line": "..."}
{"type": "job_update",     "job": {"job_id": "...", "status": "running", "progress_pct": 42.0, ...}}
{"type": "download_progress", "data": {"task_id": "...", "status": "downloading", "progress_pct": 61.2, "speed_mbps": 38.4, "eta_sec": 120}}
{"type": "preview", "job_id": "...", "image": "data:image/jpeg;base64,..."}
```

### Anteprima di generazione

Con `preview.enabled = true` in `config.json` (o toggle nella UI) il motore viene avviato con
`--preview-method latent` e VideoHelperSuite emette frame JPEG a bassa risoluzione (~300 px)
durante i passi: l'orchestratore li inoltra come eventi `preview` e la UI li mostra nel pannello
di avanzamento. Il riavvio del motore applica il flag.

## D. Assistente AI (AIMODE)

Le endpoint generative richiedono `ai.aimode = true` in `config.json`; se è disattivato
rispondono `400`. `/api/v1/ai/test` è l'eccezione: resta disponibile perché serve a
configurare il provider iniziale.

| Metodo | Endpoint | Descrizione |
| --- | --- | --- |
| `GET` | `/api/v1/ai/default-prompts` | prompt di sistema di default (Vision, Enhance, Director, Mermaid) |
| `POST` | `/api/v1/ai/test` | verifica la raggiungibilità del provider e elenca i modelli |
| `POST` | `/api/v1/ai/describe-image` | descrive una foto con il vision model |
| `POST` | `/api/v1/ai/enhance` | migliora un campo di testo o il prompt completo |
| `POST` | `/api/v1/ai/compose-prompt` | compone il prompt Ref2VA a 6 sezioni |
| `POST` | `/api/v1/ai/mermaid` | genera il diagramma Mermaid del flusso |

### Body `DescribeImageRequest`

```json
{
  "image": "data:image/jpeg;base64,...",
  "role": "character"
}
```

La risposta contiene `description`: la descrizione della singola foto. Nell'app viene
salvata **per immagine** nella libreria e finisce nel prompt accanto al ruolo.

### Body `EnhanceRequest`

```json
{
  "text": "testo da migliorare",
  "kind": "action",
  "context": "T1_subject_environment\nscene.use: reference\n..."
}
```

`kind` è `action`, `speech`, `extra`, `description` o `prompt`. Il `context` è il
contesto strutturato della scena: tier, uso scena, camera, luci, stile, musica,
azione, dialogo, overlay, titoli e l'elenco delle reference con ruolo, nome e
descrizione. `kind = "prompt"` opera sul prompt completo e usa un budget di token
maggiore.

### Body `ComposePromptRequest`

```json
{
  "spec": {
    "tier": "T1_subject_environment",
    "scene": {"use": "reference", "camera": "push_in", "lighting": "volumetric", "style": "live_action", "music": "ambient"},
    "action": "walks forward",
    "extra_notes": "",
    "spoken_dialogue": "",
    "text_overlay": "",
    "title_tracks": [],
    "current_prompt": "...",
    "refs": [{"index": 1, "role": "character", "name": "marco.png", "description": "..."}]
  }
}
```

Le chiavi top-level sono esplicite; `pb` completo è comunque incluso per
compatibilità.

## Errori

- `400` body non valido o file modello con header invalido (`PUT /models/assets`).
- `401` API Key mancante/errata (se configurata).
- `404` job/output non trovato.
- `502`-ish: errori motore propagati come `failed` sul job con `error_detail`
  (nodo ComfyUI interessato + messaggio eccezione).