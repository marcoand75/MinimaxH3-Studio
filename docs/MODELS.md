# Asset Modello — Inventario Verificato e Convenzioni

> Verifica effettuata il 2026-12-05 contro `M:\ComfyUI_windows_portable\ComfyUI\models`.
> I file **non** vengono copiati né spostati: i path assoluti sono registrati in `config.json`
> e resi visibili al motore via `engine/ComfyUI/extra_model_paths.yaml` (ADR-001).

## Slot obbligatori (preconfigurati)

| Slot | Categoria ComfyUI | Path assoluto | Dimensione | Nodo |
| --- | --- | --- | --- | --- |
| `unet_model` | `diffusion_models` | `M:\ComfyUI_windows_portable\ComfyUI\models\diffusion_models\MINIMAX-H3\minimax_h3_ref2va_pruned_int8_convrot.safetensors` | 19,53 GB | `UNETLoader` (127) |
| `text_encoder` | `text_encoders` | `M:\ComfyUI_windows_portable\ComfyUI\models\text_encoders\qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | 14,61 GB | `CLIPLoader` (128) |
| `video_vae` | `vae` | `M:\ComfyUI_windows_portable\ComfyUI\models\vae\minimax_h3_video_vae_fp16.safetensors` | 4,85 GB | `VAELoader` (119) |
| `audio_vae` | `vae` | `M:\ComfyUI_windows_portable\ComfyUI\models\vae\minimax_h3_audio_vae_fp32.safetensors` | 0,56 GB | `VAELoader` (120) |
| `turbo_lora` | `loras` | `M:\ComfyUI_windows_portable\ComfyUI\models\loras\minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors` | 1,82 GB | `LoraLoaderModelOnly` (145) |

Nota: l'UNet risiede nella sottocartella `MINIMAX-H3\` di `diffusion_models`. La modalità `direct`
del linker registra esattamente quella cartella, quindi il nome file passato al loader è il
basename (ComfyUI scansiona le cartelle registrate).

## Varianti disponibili su `M:` (per switch a caldo)

### UNet / Diffusion Models — `models\diffusion_models\MINIMAX-H3\`

| File | Dimensione | Note |
| --- | --- | --- |
| `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | 19,53 GB | **Standard** (default) |
| `minimax_h3_ref2va_pruned_w6a8.safetensors` | 14,89 GB | **Fast** — w6a8, per GPU da 8 GB (ComfyUI 0.38+) |
| `minimax-h3-ref2va-nf4.safetensors` | 15,98 GB | variante NF4 |
| `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | 19,53 GB | first/last-frame-to-video (fl2va) |

### Profilo modello (Standard / Fast / Ultra)

Nel pannello **Parametri** della UI (o `overrides.model_profile` via API) si sceglie il checkpoint UNet. La UI mostra **solo i profili con file presente** e la **VRAM consigliata**:

| Profilo | Slot | Checkpoint | VRAM consigliata | Quando |
| --- | --- | --- | --- | --- |
| `standard` | `unet_model` | `pruned_int8_convrot` (19,5 GB) | **12 GB+** | qualità massima |
| `fast` | `unet_model_fast` | `pruned_w6a8` (14,9 GB) | **8 GB** | GPU 8 GB (consigliato) |
| `ultra` | `unet_model_ultra` | `nf4` (16,0 GB) | **6 GB · offload** | GPU 6 GB con offload accettabile |

I modelli sono **opzionali**: basta che almeno uno sia presente e valido. Quelli configurati in `config.json` (`model_profiles` → `slot`) e con file esistente appaiono automaticamente come usabili nel frontend.

Entrambi i file stanno su `M:` e sono puntati direttamente: nessun download all'avvio.

### Text Encoder — `models\text_encoders\`

| File | Dimensione | Note |
| --- | --- | --- |
| `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` | 14,61 GB | default del progetto |
| `qwen3vl_32b_minimax_h3-Q2_K_M.gguf` | 12,20 GB | GGUF Q2 (richiede `ComfyUI-GGUF` + type `minimax`) |
| `MiniMax-H3-encoder-mmproj-F16.gguf` | 1,12 GB | mmproj associato all'encoder GGUF |
| `qwen3vl_4b_int4_convrot.safetensors` | 2,62 GB | profilo leggero (solo H3-Image/4B) |
| `qwen3vl_8b_w4a8.safetensors` | 5,88 GB | profilo intermedio |

Per usare un encoder GGUF impostare `text_encoder` al file `.gguf` (copia opzionale del relativo
mmproj nella stessa cartella `text_encoders`): `workflow_builder.py` commuta il nodo 128 su
`CLIPLoaderGGUF` con `type: "minimax"`.

### VAE — `models\vae\`

| File | Dimensione | Uso |
| --- | --- | --- |
| `minimax_h3_video_vae_fp16.safetensors` | 4,85 GB | video (slot `video_vae`) |
| `minimax_h3_video_vae_int8_convrot.safetensors` | 2,95 GB | video INT8 (VRAM ridotta) |
| `minimax_h3_audio_vae_fp32.safetensors` | 0,56 GB | audio (slot `audio_vae`) |

### Turbo LoRA — `models\loras\`

| File | Dimensione | Note |
| --- | --- | --- |
| `minimax_h3_ref2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors` | 1,82 GB | default (8 step) |
| `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors` | 1,82 GB | 4 step |
| `minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors` | 1,82 GB | fl2v |
| `minimax_h3_turbo_4step_ema_ckpt850.safetensors` | 0,73 GB | variante pruned |
| `minimax_h3_hyperflow_EMA600_pruned_r128_fro0995_turbo_lora.safetensors` | 0,84 GB | HyperFlow |

Con LoRA turbo attiva gli step passano a `defaults.steps_turbo` (8) tramite il nodo switch 146.

### Componenti facoltativi — CrispVAE e AnyFlow 2.0

Si installano da **Configurazione → Componenti facoltativi** (nodo a un commit fisso e file del modello), poi si
riavvia il motore. Sono alternative: finché non si scelgono, il grafo non cambia. Se manca il nodo, il file o la
versione di ComfyUI richiesta, il job usa la scelta standard e lo scrive negli avvisi. Non disponibili su Intel Arc.

| Componente | File | Dimensione | Cartella | Scelta in Studio (Personalizzato) |
| --- | --- | --- | --- | --- |
| CrispVAE | `minimax_h3_crispvae_enc_int8_convrot.safetensors` | 2,23 GB | `vae` | Video VAE → CrispVAE |
| AnyFlow 2.0 con immagini | `AnyFlow2-H3-Ref2VA-33B-4step.pt` | 2,8 GB | `loras` | Modalità Campionamento → AnyFlow (4) |
| AnyFlow 2.0 solo testo | `AnyFlow2-H3-T2VA-33B-4step.pt` | 2,8 GB | `loras` | Modalità Campionamento → AnyFlow (4) |

- **CrispVAE** è più nitido del VAE standard ma usa più VRAM del VAE INT8 (misure dell'autore a 1280×736 per 5 s:
  4,7 GB contro 3,3 GB). Non va caricato con il normale `VAELoader`, che ignora parte del decoder. In Character Swap
  sostituisce solo la decodifica. Non è usato oltre 15 secondi: il taglio fra le clip è esatto solo con il VAE standard.
- **AnyFlow 2.0** sostituisce la Turbo LoRA: sempre 4 step, sampler `euler`, CFG 1, sigma dal nodo `AnyFlow2Sigmas`.
  La LoRA per FL2VA è addestrata solo da testo: con immagini di inizio o fine il job riporta un avviso. Serve
  ComfyUI 0.47. Il nodo `H3AnyFlowBridge` (155) lo rende compatibile con `H3MemoryOptimization`.

### Embeddings — `models\embeddings\`

File come `minimax_h3_art_is_explosion.safetensors` (stessa licenza community
del set MiniMax-H3). Si invocano nel prompt con la sintassi
`embedding:<nome_file_senza_estensione>` (es.
`embedding:minimaxh3_art_is_explosion`). Aggiungendoli al catalogo
(`model_assets.extra_models_catalog` in `config.json`) il linker li espone al
motore nella categoria `embeddings`.

## Licenza dei modelli

I pesi MiniMax H3 su HuggingFace (`Comfy-Org/MiniMax-H3`, base
`MiniMaxAI/MiniMax-H3`, Turbo LoRA `lightx2v/Minimax-h3-Turbo`) sono rilasciati
sotto **minimax-h3-community-license-agreement**: verificare il testo completo
prima di usi commerciali o redistribuzioni. Dettagli in
`THIRD-PARTY-NOTICES.txt`.

## Custom node obbligatori (installati nel mini-engine)

| Custom node | Nodi | Fonte |
| --- | --- | --- |
| `H3-Optimizations` | `H3MemoryOptimization` (152), `H3AIMDOResidencyLimiter` (153), `H3SparseAttention` (154) | `M:\...\custom_nodes\H3-Optimizations` (copia via bootstrap, ADR-003) |
| `ComfyUI-GGUF` | `UnetLoaderGGUF`, `CLIPLoaderGGUF` | `M:\...\custom_nodes\ComfyUI-GGUF` |

`MiniMaxH3ReferenceToVideo` (136) è **nativo del core** (`comfy_extras/nodes_minimax_h3.py`):
nessun custom node aggiuntivo richiesto.

## Convenzioni prompt

- Il nodo 136 presenta le reference al tokenizer **in ordine di caricamento** come
  `<Picture 1>: ` + blocco vision (1-based per tipo: `<Picture i>`, `<Video k>`, `<Audio j>`).
- I tag `<Image N>` scritti nel prompt sono testo semplice: restano la convenzione usata nel
  workflow campione dell'utente e sono supportati come shorthand dalla UI, ma non vengono
  interpretati come ancore visive dal core (ADR-004).
- Lunghezza frame: `raw = max(5, round(sec*24)); frames = raw + (5 - (raw % 17)) % 17`
  (replica del nodo `ComfyMathExpression` 131; 10s → 243 frame, 5s → 124 frame).

## Validazioneheader

`asset_manager.validate_model_header` verifica prima di ogni caricamento/registrazione:

- `.safetensors`: 8 byte di lunghezza header JSON (little-endian), parse del metadata tensori,
  coerenza header vs dimensione file;
- `.gguf`: magic `GGUF` + versione (1..3).