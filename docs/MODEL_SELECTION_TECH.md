# Selezione Modelli, LoRA, Encoder e Workflow — Documento Tecnico di Validazione

> **Scopo**: permettere a un revisore esterno (umano o AI) di validare ogni scelta di modello / VAE /
> Text Encoder / LoRA / nodo ComfyUI fatta da MiniMax H3 Studio, per fascia VRAM.
> **Base di riferimento**: repository al commit `2571d05` (Step 72), configurazione locale di `config.json`
> e file presenti su `M:\ComfyUI_windows_portable\ComfyUI\models` il 2026-12-12.
> **Metodo**: tutto ciò che è scritto come "verificato" è stato letto nel codice o nei file indicati
> (percorso + simbolo). Ciò che è "NON VERIFICATO" è dichiarato tale. Le sezioni 10–11 elencano
> **discrepanze reali trovate leggendo il codice** (non sono presentate come corrette).
> Nessuna chiave API/segreto è riportata in questo documento.

---

## 1. Fonti di verità (chi decide cosa)

| Decisione | File / simbolo | Note |
|---|---|---|
| Catalogo modelli/LoRA, preset per tier, limiti | `app/models_catalog.json` (schema `2.1`) | Letto dal builder (`H3WorkflowBuilder._load_catalog`) e da `/api/v1/catalog` |
| Profili UNet eseguibili (`standard/fast/ultra/6gb/8gb/10gb`) | `config.json → model_profiles`, `model_assets.*` (`app/config.py: ModelProfileSpec`, `ModelAssetsConfig`) | **È questo, non il catalogo, a decidere quale file UNet viene caricato** (builder passo 1) |
| Limiti per profilo GGUF (ref, frame) | `config.json → vram_tiers` (`VramTierSpec`) | Inviati dalla UI come `overrides.max_refs/max_frames` |
| Fascia VRAM efficace | `config.json → vram_override_gb` (valore attuale: `6`) | Builder: `vram_override_gb or 8`; UI/catalogo: `effective_vram_gb` (override, altrimenti VRAM rilevata) |
| Costruzione grafo ComfyUI | `app/workflow_builder.py: H3WorkflowBuilder.build` + template `app/templates/h3_ref2va_api.json` | Unica fonte del grafo inviato a ComfyUI |
| Gating UI di LoRA/profili | `app/ui/index.html`: `syncEnhCompat`, `h3SyncModelCompat`, `usableProfiles`, `applySmartPreset`, `syncKitchenVMemoryCompatibility` | Il backend ripete i controlli essenziali (vedi §9) |
| Argomenti motore | `app/supervisor.py` (`--reserve-vram`, `--use-sage-attention`, `extra_cli_args`), `config.json → engine.extra_cli_args`, `rules.*` | `comfy_args` del catalogo **non è usato da nessun file Python né dalla UI** (verificato con ricerca) |

---

## 2. Flusso decisionale (dalla richiesta al grafo)

```mermaid
flowchart TD
  A["UI: payload /api/v1/generate (overrides)"] --> B["queue_worker: AssetLinker.sync_all_assets()"]
  B --> C["H3WorkflowBuilder.build()"]
  C --> D{"quality_preset in draft/balanced/hq/cinema?"}
  D -- si --> E["tier_key da vram_override_gb: <=6.5→6gb, <=11.5→8gb, altrimenti 16gb<br/>preset: steps, megapixels, turbo 4/8/none, sampler, scheduler, Video VAE"]
  D -- no (Personalizzato) --> F["usa overrides: steps, scheduler, video_vae_path, turbo_lora_path"]
  E --> G["arch effettiva: arch_mode ref2va|fl2va|auto"]
  F --> G
  G --> H["UNet: model_profiles[profile].slot → model_assets.path<br/>(FL2VA: ricerca file fl2va, vedi §10-D3)"]
  H --> I["Text Encoder: overrides.text_encoder_path o assets.text_encoder.path"]
  I --> J["Turbo LoRA: chiave catalogo {arch}_{4|8}step, strength=defaults.lora_strength"]
  J --> K["Enhancer LoRA: filtri NSFW/arch/nodo/file/conflitti → catena LoraLoaderModelOnly 200+"]
  K --> L["Ottimizzazioni VRAM: GGUF+HeadGroupQKV oppure 152→153→154"]
  L --> M["Condizionamento: MiniMaxH3ReferenceToVideo (1-9 ref) o MiniMaxH3ImageToVideo (0-2 frame)"]
  M --> N["VAEDecode / VAEDecodeTiled → CreateVideo → SaveVideo"]
```

---

## 3. Architetture: Ref2VA vs FL2VA

| | **Ref2VA** | **FL2VA** |
|---|---|---|
| Uso | Avatar / multi-riferimento (identità da 1–9 immagini) | Testo→video, immagine singola, first/last frame |
| Nodo condizionamento (`136`) | `MiniMaxH3ReferenceToVideo` | `MiniMaxH3ImageToVideo` |
| Input immagini | chiavi piatte `ref_images.ref_image_{i}` (1–9) ← `ResizeImageMaskNode 91{i}` ← `LoadImage 90{i}` | `first_frame` ← `910`, `last_frame` ← `911` (0, 1 o 2 immagini) |
| Frame | `length` = `compute_h3_frame_length(durata)` | idem (`length` letterale) |
| Audio VAE | collegato (`audio_vae`) | **non** collegato nel nodo `136` generato dal builder (solo `clip`,`vae`,`prompt`,`width`,`height`,`length`) — *da validare con lo schema reale del nodo* |

Scelta architettura (`build()`, passo 0-bis): `arch_mode` ∈ `{auto, ref2va, fl2va}`.
In `auto`: passa a `fl2va` **solo se** ≤ 2 immagini **e** almeno una LoRA richiesta e ammessa è esclusiva FL2VA
(`compatible_arch == ["fl2va"]`, NSFW ammessa solo con `enable_nsfw`); con ≥ 3 immagini resta `ref2va`.
Se `ref2va` con numero immagini fuori da 1–9 → `ValueError`.

Formula frame (identica al nodo ComfyUI `131`): `raw = max(5, round(sec*24)); frames = raw + (5 - raw % 17) % 17` → sempre `17k+5`.
Valori validi nel catalogo (`global_rules.valid_frames`): 73, 90, 124, 158, 243. `fps = 24`, audio 32 kHz, `cfg = 1.0` (grafo con `BasicGuider`, nessun nodo CFG).

---

## 4. UNet (Diffusion Model)

### 4.1 Profili eseguibili a runtime (`config.json → model_profiles`)

| Profilo | Slot (`model_assets`) | File atteso | Dim. | Loader | `verified` | Installato su `M:` |
|---|---|---|---|---|---|---|
| `standard` | `unet_model` | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` | 19,53 GB | `UNETLoader` (`weight_dtype=default`) | true | ✅ |
| `fast` | `unet_model_fast` | `minimax_h3_ref2va_pruned_w6a8.safetensors` | 14,89 GB | `UNETLoader` | true | ✅ |
| `ultra` | `unet_model_ultra` | `minimax-h3-ref2va-nf4.safetensors` (Kijai experimental) | 15,98 GB | `UNETLoader` | true | ✅ |
| `6gb` | `unet_model_6gb` | `minimax_h3_ref2va_pruned-Q2_K.gguf` (unsloth) | 6,22 GB | `UnetLoaderGGUF` | **false** ("metadati arch mancanti") | ✅ |
| `8gb` | `unet_model_8gb` | `minimax_h3_ref2va_pruned-Q3_K.gguf` (unsloth) | 8,12 GB | `UnetLoaderGGUF` | **false** | ✅ |
| `10gb` | `unet_model_10gb` | `minimax_h3_ref2va_pruned-Q4_K.gguf` (unsloth) | — | `UnetLoaderGGUF` | **false** | ❌ **file assente** (profilo non selezionabile: `usableProfiles()` richiede slot valido) |

Il loader è scelto dall'estensione (`.gguf` → `UnetLoaderGGUF`, altrimenti `UNETLoader`) — `build()` passo 1.

### 4.2 Bundle del catalogo per tier (`models_catalog.json → tiers.*.models`)

Usati per **download/bundle e per i candidati FL2VA**, non per scegliere il profilo Ref2VA a runtime.

| Tier catalogo | Ref2VA | FL2VA | Loader |
|---|---|---|---|
| `6gb` | `minimax_h3_ref2va_pruned-Q2_K.gguf` (6,2 GB, repo `unsloth/MiniMax-H3-GGUF`) | `minimax_h3_fl2va_pruned-UD-Q2_K_XL.gguf` (7,51 GB; alt `…-Q2_K.gguf`) | `UnetLoaderGGUF` |
| `8gb` | `MiniMax-H3-Ref2VA-Q4_K_M.gguf` (18,49 GB, repo `Abiray/MiniMax-H3-GGUF`, sub `unet`; alt `…pruned-Q4_K.gguf`, `…Q3_K.gguf`, `…w6a8.safetensors`) | `MiniMax-H3-FL2VA-Q4_K_M.gguf` (18,5 GB; alt `…pruned-Q4_K.gguf`, `…w6a8.safetensors`) | `UnetLoaderGGUF` |
| `16gb` | `minimax_h3_ref2va_pruned_int8_convrot.safetensors` (21,0 GB nominali, repo `Comfy-Org/MiniMax-H3`) | `minimax_h3_fl2va_pruned_int8_convrot.safetensors` | `UNETLoader` |

FL2VA installati: `fl2va_pruned_int8_convrot` ✅, `fl2va_pruned-UD-Q2_K_XL.gguf` ✅, `MiniMax-H3-FL2VA-Q4_K_M.gguf` ✅. **Non** installato: FL2VA `w6a8`, FL2VA NF4.

---

## 5. Text Encoder (Qwen3-VL 32B)

| id catalogo | File | Loader | Tier | Installato |
|---|---|---|---|---|
| `te_nvfp4` | `qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors` (14,61 GB) | `CLIPLoader` (`type=minimax`, `device` da `rules.text_encoder_device`, ora `cpu`) | 8gb, 16gb | ✅ (default `model_assets.text_encoder`) |
| `te_int8` | `qwen3vl_32b_minimax_h3_int8_convrot.safetensors` (~25,3 GB, richiede ≥ 48 GB RAM) | `CLIPLoader` | 16gb | ❌ |
| `te_gguf_q4` | `qwen3vl_32b_minimax_h3-Q4_K_M.gguf` | `CLIPLoaderGGUF` (`type=minimax`) | 8gb | ✅ (13,58 GB, in `text_encoders\text_encoders\`) |
| `te_light` | `qwen3vl_32b_minimax_h3-Q2_K_M.gguf` (12,2 GB) | `CLIPLoaderGGUF` | 6gb | ✅ |
| `te_hq` | `qwen3vl_32b_minimax_h3-Q4_K_M.gguf` | `CLIPLoaderGGUF` | 6gb | ✅ |

Altri encoder presenti su disco **non referenziati** dal catalogo: `minimaxH3INT4Convrot_qwen3vl32bInt4.safetensors` (13,93 GB), `MiniMax-H3-encoder-mmproj-F16.gguf`, vari Qwen/T5 di altri modelli.

**Come lo sceglie la UI**: select `#f-te-mode` con due soli valori, `nvfp4` e `gguf` (la UI mappa `gguf` sempre al file fisso `qwen3vl_32b_minimax_h3-Q2_K_M.gguf`, `submitGeneration`). Il backend legge **solo** `overrides.text_encoder_path`; `text_encoder_mode` viene soltanto salvato in storico.
**Storico errore**: in una sessione precedente il caricamento di `qwen3vl_32b_minimax_h3-Q2_K_M.gguf` con `CLIPLoaderGGUF` ha dato `ValueError: This gguf file is incompatible with llama.cpp!` (segnalato dall'utente). Dopo tale errore non è stato eseguito in questa sessione un test di caricamento dei GGUF encoder → **stato attuale GGUF TE: NON VERIFICATO** (l'unico encoder usato nelle generazioni GPU riuscite documentate è NVFP4).

---

## 6. Video VAE / Audio VAE

| Ruolo | File | Dim. | Uso |
|---|---|---|---|
| Video VAE FP16 | `minimax_h3_video_vae_fp16.safetensors` | 4,85 GB | Default `model_assets.video_vae`; preset con VRAM > 8,5 GB |
| Video VAE INT8 convrot | `minimax_h3_video_vae_int8_convrot.safetensors` | 2,95 GB | Preset con VRAM ≤ 8,5 GB; scelta UI `video_vae_mode=int8` |
| Audio VAE FP32 | `minimax_h3_audio_vae_fp32.safetensors` | 0,56 GB | Sempre (nodo `120`) |
| Preview TAESD | `taeh3.safetensors` (`vae_approx`) | ~0,01 GB | Solo se anteprima attiva (nodo `148`) |

Regola (`build()` passo 0): se `quality_preset` è valorizzato e `video_vae_path` non è nei parametri → INT8 se `vram_override_gb ≤ 8.5`, altrimenti FP16 (solo se il file è risolto su disco). In modalità Personalizzata la UI invia `video_vae_path` solo se `video_vae_mode==='int8'`; altrimenti il builder usa `assets.video_vae.path` (FP16).
Compatibilità VAE↔UNet: non esiste un controllo VAE↔UNet nel builder (qualsiasi UNet si abbina a entrambi i VAE video). *Non è stata verificata a livello di tensori l'incompatibilità fra VAE e specifiche quantizzazioni di UNet. Nelle due generazioni GPU documentate in §12 è stato usato solo il Video VAE INT8 (con UNet `int8_convrot` e `w6a8`); il Video VAE FP16 non è stato provato in questa sessione.*

---

## 7. Turbo LoRA (accelerazione 4/8 step)

Chiave catalogo = `{arch_effettiva}_{4|8}step`; `4` se preset `draft` o (senza preset) `steps ≤ 5`, altrimenti `8`.

| Chiave | File principale | Alternativo (`alt_filenames`) | Arch | Steps | Strength | Sampler | Scheduler | Installato |
|---|---|---|---|---|---|---|---|---|
| `ref2va_8step` | `minimax_h3_ref2v_turbo_8step_v1.1_768p_comfyui_bf16.safetensors` | `…8step_v1.0_768p…` | ref2va | 8 | 1.0 | `res_multistep` | `beta` | ✅ (v1.0, v1.1) |
| `fl2va_8step` | `minimax_h3_fl2v_turbo_8step_v1.2_768p_comfyui_bf16.safetensors` | `…8step_v1.0_comfyui…` | fl2va | 8 | 1.0 | `res_multistep` | `beta` | ✅ (v1.0, v1.2) |
| `ref2va_4step` | `minimax_h3_ref2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors` | `…4step_v0.1_comfyui…` | ref2va | 4 | 1.0 | `euler` | `simple` | ✅ (v0.1, v1.0) |
| `fl2va_4step` | `minimax_h3_fl2v_turbo_4step_v1.3_768p_comfyui_bf16.safetensors` | `…4step_v1.0_768p…` | fl2va | 4 | 1.0 | `euler` | `simple` | ✅ (v1.0, v1.3) |

Nodi: `145 LoraLoaderModelOnly` (model ← `127`), `146 PrimitiveBoolean` = `use_turbo AND file trovato`, `141 ComfySwitchNode` (true→`145`, false→`127`), `142` switch per il numero step (`143` = full, `144` = turbo; il builder scrive **lo stesso valore** `steps` in entrambi).
**Disattivazione automatica**: se il nome del file UNet contiene `nf4` o `bf16` → `use_turbo=False`, il job riceve nota "Turbo LoRA disattivata". La UI nasconde i modi `turbo/superdraft` solo quando `model_profile === 'ultra'` (`h3SyncModelCompat`). **Nessun blocco** per GGUF + Turbo (vedi §10-D6).
Strength della Turbo: `defaults.lora_strength` (`1.0`), non il valore del catalogo.
Altre LoRA turbo presenti su disco ma **non** usate dal builder: `…hyperflow_EMA600…`, `…turbo_v4_step600…`, `…turbo_4step_ema_ckpt850…`, `…10ErosMax…`.

---

## 8. Enhancer LoRA (15 voci del catalogo)

Ordine catena: `141` (base/Turbo) → LoRA enhancer nell'ordine di `enabled_enhancers` (nodi `200, 201, …`: `LoraLoaderModelOnly`, oppure `H3ModalityLoraLoader` per gli add-on con `preferred_loader: "H3ModalityLoraLoader"`, con fallback automatico a `LoraLoaderModelOnly` se `ComfyUI-H3-Modality-Lora-Loader` non è installato) → `152`.
Se è attivo almeno un nodo `H3ModalityLoraLoader`, il builder imposta automaticamente `qkv_streaming_mode = "Off"` e `mlp_memory = "off"` sul nodo `152` (`H3MemoryOptimization`), poiché i kernel fusi/streamed di `H3-Optimizations` leggono i pesi grezzi tramite `comfy.ops.uncast_bias_weight` saltando i wrapper `.forward()` applicati da `H3ModalityLoraLoader`. `H3AIMDOResidencyLimiter` (153) e `H3SparseAttention` (154) restano attivi e compatibili.
Strength: `strength_turbo` se Turbo attiva, altrimenti `strength_full`. Se **entrambe** `physics_motion` e `better_motion` sono attive: `0.35` (turbo) / `0.45` (full) ciascuna.
Filtri applicati dal builder (nell'ordine): NSFW disabilitata→scartata, arch non compatibile→scartata, `requires_node` mancante (cartella in `custom_nodes`)→scartata, file LoRA non trovato→scartata; poi `incompatible_with` blocca le successive. **Gli scarti sono silenziosi** (nessun errore al backend; la UI previene la maggior parte dei casi).
Prompt: `trigger_word` anteposto se assente; `prompt_append` aggiunto se assente; `prompt_override_mode=trigger_only` sostituisce l'intero prompt con il trigger; `HMPenis` aggiunge `front view` se mancano `front/back/side`. `sampler_override`/`scheduler_override` scrivono sui nodi `123`/`124` (l'ultima LoRA vince e **sovrascrive anche** i valori del preset/Turbo).

| id | Categoria | NSFW | Arch | File (installato) | Trigger | Str. full/turbo | Incompatibile con | Note |
|---|---|---|---|---|---|---|---|---|
| `avatar_realism` | avatar | no | fl2va, ref2va | `h3-realism-people-t2v-i2v-r2v.safetensors` (alt `minimax_h3-realism-people-…` ✅) | — | 0.80/0.65 | `camera_crossview` | ✅ |
| `avatar_speech` | avatar | no | fl2va, ref2va | `nafasp_h3_lora_v2_500.safetensors` ✅ | — | 0.80/0.65 | `camera_crossview` | ✅ |
| `anatomy_detail` | avatar | no | **fl2va** | `polyhedron_minimax_h3_image_lora_v2__perfe8ct.safetensors` ✅ | — | 0.75/0.65 | — | forza `fl2va` in `auto` con ≤ 2 immagini |
| `physics_motion` | motion | no | fl2va, ref2va | `wushu_spatial_physics_v2_1000_pruned.safetensors` ✅ | — | 0.70/0.60 | `camera_crossview` | pesi dimezzati con `better_motion` |
| `better_motion` | motion | no | fl2va, ref2va | `mvmt_h3_lora_v1_500.safetensors` ✅ | — | 0.70/0.55 | `camera_crossview` | idem |
| `cinematic_look` | style | no | fl2va, ref2va | `Minimax H3 Cinematic Look (No Tensor Errors).safetensors` ✅ | — | 0.65/0.55 | `camera_crossview`, `nsfw_realism` | |
| `camera_crossview` | camera | no | **ref2va** | `MiniMax-H3_Ref2VA-LoRA-CrossView-Warp_v1_3500.safetensors` ✅ | `crossview` (prompt = solo trigger) | 0.90/0.80 | tutti gli enhancer non-NSFW sopra | richiede cartella `ComfyUI-CrossViewWarp` ✅ presente — **vedi §10-D7** |
| `nsfw_unlocked` | nsfw | sì | fl2va, ref2va | `Minimax_H3_Unlocked_V2_MiniMax H3 NSFW Unlocked.safetensors` ✅ (repo vuoto nel catalogo: nessun download) | — | 0.85/0.70 | — | |
| `nsfw_aio` | nsfw | sì | **fl2va** | `HMNSFW-AIO-V2.5.safetensors` ✅ | — (override `euler`/`beta`) | 0.85/0.70 | `nsfw_realism` | |
| `nsfw_realism` | nsfw | sì | **fl2va** | `HMNSFW-Extreme-Realism.safetensors` ✅ | — (override `euler`/`beta`) | 0.85/0.70 | `nsfw_aio`, `cinematic_look` | |
| `nsfw_anatomy_breasts` | nsfw_anatomy | sì | fl2va, ref2va | `HMBreastsV2.safetensors` ✅ | `HMBreasts` | 0.90/0.75 | — | |
| `nsfw_anatomy_penis` | nsfw_anatomy | sì | fl2va, ref2va | `HMPenis_v2_e35.safetensors` ✅ | `HMPenis` (+`front view`) | 0.90/0.75 | — | |
| `nsfw_anatomy_pussy` | nsfw_anatomy | sì | fl2va, ref2va | `HMPussyV2.safetensors` ✅ | — | 0.90/0.75 | — | |
| `nsfw_mes_fell` | nsfw | sì | fl2va, ref2va | `minimax-h3/nsfw/FELL - Blowjob V1.5 - Minimax - v1.5.safetensors` ✅ | — (rank 32, BF16, 208 layer ai-toolkit) | 0.80/0.70 (`video`, `audio=0.0`, `text=0.0`) | `camera_crossview`, `nsfw_aio`, `nsfw_realism`, `nsfw_mes_mast` | `H3ModalityLoraLoader` (`evict_model=true`), BYOM senza licenza |
| `nsfw_mes_mast` | nsfw | sì | fl2va, ref2va | `minimax-h3/nsfw/MAST - MiniMax H3 - Fingering LORA - Fingering V1.safetensors` ✅ | — (rank 16, BF16, 208 layer ai-toolkit) | 0.80/0.70 (`video`, `audio=0.0`, `text=0.0`) | `camera_crossview`, `nsfw_aio`, `nsfw_realism`, `nsfw_mes_fell` | `H3ModalityLoraLoader` (`evict_model=true`), BYOM senza licenza |

Le coppie di `incompatible_with` dichiarate sono tutte **simmetriche** (verificato leggendo il catalogo), quindi l'esito non dipende dall'ordine di selezione. Compatibilità fra `camera_crossview` e `nsfw_*` **non** è dichiarata (le NSFW non la elencano e viceversa): sono combinabili.
LoRA presenti su disco ma non nel catalogo: `flymy_realism`, `M3_Unlocked_V2`, `Minimax H3 Authentic cinematic texture`.
Gating NSFW: `enable_nsfw` (ora `true` in `config.json`) filtra sia backend (`build()`), sia `/api/v1/catalog` (non elenca le NSFW), sia download (`403`).

---

## 9. Regole di compatibilità applicate (e dove)

| Regola | Backend | Frontend |
|---|---|---|
| LoRA NSFW solo con `enable_nsfw` | `build()` scarta; `/catalog/download` → 403 | lista nascosta |
| LoRA compatibile con l'arch effettiva | `build()` scarta silenziosamente | `syncEnhCompat`: disabilita (`lockedArch` da `arch_mode`, ≥ 3 immagini → `ref2va`, LoRA esclusiva) |
| Conflitti `incompatible_with` | `build()` (blocked set) | `syncEnhCompat` (`blocked[]`) |
| `requires_node` | `build()` controlla la cartella in `custom_nodes` | `node_installed` dal catalogo |
| Turbo non su NF4/bf16 | `build()` (`incompatible_turbo`) + nota job | `h3SyncModelCompat` solo per profilo `ultra` |
| `kitchen_v_memory_mode` | vedi sotto | `syncKitchenVMemoryCompatibility`: "Lower VRAM" solo per `standard`/`fast` |
| N° reference | `build()`: Ref2VA 1–9; `max_refs` > 0 → `ValueError` | `max_refs` da `vram_tiers[model_profile]` |
| Frame massimi | `build()`: riduce la durata di 0,5 s finché `frames ≤ max_frames` (solo se `max_frames > 0`) | idem sorgente del limite |
| Resize reference | `ResizeImageMaskNode` `scale total pixels`: `min(tier.max_ref_megapixels, rules.ref_resize.max_megapixels)` (config: `0.7`; tier 6gb `0.6`, 8gb `0.7`, 16gb `1.0`) | — |

`kitchen_v_memory_mode` effettivo (`build()`): `"Standard"` se Turbo attiva; oppure se (`Auto` o `Lower VRAM`) e profilo **non** in (`standard`,`fast`); oppure se `Auto`; altrimenti il valore configurato. Quindi *con Turbo è sempre `Standard`*, e senza Turbo solo `standard`/`fast` possono usare `Lower VRAM (slower)`.

---

## 10. Matrice per fascia VRAM (come funziona oggi)

### 10.1 Preset per tier (catalogo `tiers.*.presets`) — applicati dal backend se `quality_preset` è valorizzato

| Tier (`vram_override_gb`) | Preset | Steps | MP | Turbo | Sampler | Scheduler |
|---|---|---|---|---|---|---|
| `6gb` (≤ 6,5) | draft | 4 | 0.2 | 4step | euler | simple |
| | balanced | 8 | 0.3 | 8step | res_multistep | beta |
| | hq | 20 | 0.3 | — | res_multistep | simple |
| `8gb` (≤ 11,5) | draft | 4 | 0.2 | 4step | euler | simple |
| | balanced | 8 | 0.4 | 8step | res_multistep | beta |
| | hq | 20 | 0.6 | — | res_multistep | simple |
| `16gb` (> 11,5) | draft | 4 | 0.3 | 4step | euler | simple |
| | balanced | 8 | 0.6 | 8step | res_multistep | beta |
| | hq | 20 | 0.98 | — | res_multistep | simple |
| | cinema | 28 (forzati) | 0.98 | — | res_multistep | simple |

`width/height` dei preset **non sono letti dal builder**: la risoluzione reale è il nodo `115 ResolutionSelector` (`aspect_ratio`, `megapixels`, `multiple=32`). Valori `aspect_ratio` accettati da ComfyUI (dall'errore di validazione registrato): `1:1 (Square)`, `2:3 (Portrait Photo)`, `3:2 (Photo)`, `3:4 (Portrait Standard)`, `4:3 (Standard)`, `9:16 (Portrait Widescreen)`, `16:9 (Widescreen)`, `21:9 (Ultrawide)`.

### 10.2 Parametri per tier usati dal builder

| Tier | `head_groups` | `ffn_chunk_size` | `vae_tiled` (tile/overlap) | `max_ref_megapixels` | `max_ref_images` (catalogo) |
|---|---|---|---|---|---|
| 6gb | 14 | 2048 | sì (256/64) | 0.6 | 2 |
| 8gb | 14 | 4096 | sì (512/64) | 0.7 | 3 |
| 16gb | 14 | 4096 | no (768/64 non usato) | 1.0 | 5 |

`VAEDecodeTiled` (nodo `122`) sostituisce `VAEDecode` **solo** se `vae_tiled` e preset ∈ {draft, balanced, hq} (`temporal_size=64`, `temporal_overlap=8`). `head_groups`/`ffn_chunk_size` sono usati **solo** nel ramo GGUF+HeadGroupQKV.

### 10.3 Limiti per profilo GGUF (`config.json → vram_tiers`, inviati come `max_refs`/`max_frames`)

| Chiave | Risoluzione | MP | Max ref | Max frame | Durata max dichiarata | Frame effettivi dalla formula |
|---|---|---|---|---|---|---|
| `6gb` | 768x432 | 0.33 | 2 | 97 | 4,0 s | 4 s = 107 frame > 97 → durata ridotta a 3,5 s = **90** frame |
| `8gb` | 864x480 | 0.4 | 3 | 158 | 6,5 s | 6,5 s → 158 frame |
| `10gb` | 1280x720 | 0.98 | 5 | 192 | 8,0 s | 192 frame |
| `12gb` | 1344x768 | 0.98 | 5 | 192 | 8,0 s | 192 frame (`profile:"12gb"` non esiste in `model_profiles`) |

I limiti si applicano **solo** quando `model_profile` ∈ {`6gb`,`8gb`,`10gb`} (la UI cerca `vram_tiers[model_profile]`); per `standard/fast/ultra` `max_refs=max_frames=0` ⇒ nessun limite.

### 10.4 Scelta automatica "Smart preset" lato UI (`applySmartPreset`)

`vram = effective_vram_gb` → `≤ 6.5`: `ultra` (se installato); `≤ 11.5`: `fast`; altrimenti `standard` (fallback: primo profilo utilizzabile). `video_vae_mode = int8` se `vram ≤ 11.5`, altrimenti `fp16`.
Aggiorna anche steps/MP/scheduler lato UI (draft 4 step MP 0.2 o 0.3; balanced 8 step MP 0.4 o 0.6; hq 20 step MP 0.4 o 0.98), **ma il backend, ricevendo `quality_preset`, ricalcola tutto dal catalogo** (valori diversi in §10.1).

### 10.5 Catena di ottimizzazione memoria nel grafo

| Condizione | Nodi |
|---|---|
| UNet `.gguf` **e** cartella `ComfyUI-H3-HeadGroupQKV` presente | `152 = MiniMaxH3HeadGroupQKV` (`head_groups` e `chunk_tokens` dal tier, `block_input="recompute (lowest VRAM)"`, `chunk_feed_forward=true`, `final_layer="chunked norm (bit-exact)"`); i nodi `153`/`154` vengono **rimossi** (nessun Sparse Attention né AIMDO limiter) |
| altrimenti | `152 H3MemoryOptimization` → `153 H3AIMDOResidencyLimiter` (`residency`) → `154 H3SparseAttention` (`video_budget`, `denser_early_late_steps`) |

Default attuali (`config.json → defaults.h3_optimizations`, allineati al workflow originale funzionante): `fused_qkv=auto`, `mlp_memory=auto`, `chunk_rows=4096`, `preserve_precision=true`, `precision_mode=Auto`, `qkv_streaming_mode=Auto`, `embedding_memory_mode=Auto`, `kitchen_v_memory_mode=Lower VRAM (slower)`, `vbar_residency=2 blocks`, `video_attention_budget=0.15`, `denser_early_late_steps=true`.
Argomenti motore: `--disable-auto-launch --disable-metadata --disable-comfy-compiler --disable-cuda-graphs`, `--reserve-vram 0.90` e `--use-sage-attention` (da `rules`), env `TORCH_COMPILE_DISABLE=1`, `TORCHINDUCTOR_COMPILE_THREADS=0` (supervisor). DynamicVRAM è attivo (nessun `--lowvram`/`--disable-dynamic-vram` di default).

---

## 11. Grafo ComfyUI generato (nodi e collegamenti)

| Nodo | `class_type` | Input rilevanti |
|---|---|---|
| `115` | `ResolutionSelector` | `aspect_ratio`, `megapixels`, `multiple=32` |
| `119` / `120` | `VAELoader` | video VAE / audio VAE |
| `127` | `UNETLoader` oppure `UnetLoaderGGUF` | `unet_name` (relativo con separatore OS), `weight_dtype=default` (solo safetensors) |
| `128` | `CLIPLoader` / `CLIPLoaderGGUF` | `type=minimax`, `device` (solo CLIPLoader) |
| `145` | `LoraLoaderModelOnly` | Turbo LoRA, `model ← 127` |
| `146` / `141` / `142` / `143` / `144` | `PrimitiveBoolean` / `ComfySwitchNode` / `PrimitiveInt` | switch Turbo e step |
| `200+` | `LoraLoaderModelOnly` | catena enhancer, primo `model ← 141` |
| `152`→`153`→`154` (o `152` HeadGroup) | `H3MemoryOptimization` / `H3AIMDOResidencyLimiter` / `H3SparseAttention` | vedi §10.5 |
| `148` (opz.) | `ModelPreviewOverrideKJ` | `max_resolution=480`, `jpeg_quality=80`, `suppress_default_preview=true`, `preview_frames`, `preview_fps=2`, `taesd=taeh3.safetensors`; `126.model ← 148` |
| `123` / `124` | `KSamplerSelect` / `BasicScheduler` | sampler, scheduler, `denoise`; **`124.model ← 127`** (UNet base) |
| `126` | `BasicGuider` | `model ← ultima catena`, `conditioning ← 136:0` |
| `129` | `RandomNoise` | seed (se `< 0` → casuale) |
| `136` | `MiniMaxH3ReferenceToVideo` / `MiniMaxH3ImageToVideo` | vedi §3 |
| `125` | `SamplerCustomAdvanced` | `latent_image ← 136:1` |
| `122` | `VAEDecode` / `VAEDecodeTiled` | `samples ← 125:0` |
| `121` | `VAEDecodeAudio` | `samples ← 125:0`, `vae ← 120` |
| `130` | `CreateVideo` | `fps=24`, `images ← 122`, `audio ← 121` |
| `149` | `SaveVideo` | `format=mp4`, `codec=h264` |
| custom node di sicurezza | `h3_audio_fix` | chunking AudioFifo + Integrity Guard NaN/Inf prima di scrivere l'MP4 |

---

## 12. Discrepanze e punti aperti (da validare — trovati leggendo il codice)

Priorità: **A** = può produrre risultati sbagliati/silenziosi; **B** = incoerenza di configurazione; **C** = pulizia.

| ID | Pr. | Descrizione | Evidenza |
|---|---|---|---|
| D1 | A | **Tre scale di VRAM diverse**: builder → 3 tier da `vram_override_gb or 8` (`≤6.5`/`≤11.5`/altro; *non* usa la VRAM rilevata se l'override è assente); UI Smart preset → profili `ultra/fast/standard` con `effective_vram_gb`; `config.json vram_tiers` → 4 chiavi (6/8/10/12). Stesso GPU può avere tier/preset diversi fra UI e backend. | `workflow_builder.py` riga `vram = getattr(...)or 8`; `index.html applySmartPreset`; `main.py` `effective_vram_gb` |
| D2 | A | **Catalogo ≠ profili runtime**: il tier catalogo `8gb` indica Ref2VA/FL2VA `Q4_K_M` (≈ 18,5 GB) ma il profilo runtime `8gb` usa `…Q3_K.gguf` (8,12 GB); `ultra` NF4 e `fast` w6a8 non compaiono nel catalogo tier. | §4.1 vs §4.2 |
| D3 | A | **Selezione del modello FL2VA non legata al profilo**: se l'arch è `fl2va` e il file UNet del profilo non contiene `fl2v`, il builder prende il **primo file esistente** in ordine `[tier_key, 16gb, 8gb, 6gb]` (catalogo + alt) e poi una lista fissa. Con `vram_override_gb=6` il primo candidato è `…fl2va_pruned-UD-Q2_K_XL.gguf` (installato) ⇒ **ogni job FL2VA usa Q2_K_XL**, anche selezionando `standard`/`fast`. | `build()` passo 1 |
| D4 | A | `CLIPLoaderGGUF` con `qwen3vl_32b_minimax_h3-Q2_K_M.gguf` ha prodotto in passato `incompatible with llama.cpp`; la UI lo espone ancora (`#f-te-mode=gguf`) e il catalogo lo propone per il tier 6gb. Nessun controllo compat TE↔UNet/arch nel builder. | §5; `index.html` riga con `qwen3vl_32b_minimax_h3-Q2_K_M.gguf` |
| D5 | B | `text_encoder_mode` e `video_vae_mode` inviati dalla UI **non sono letti dal builder** (contano `text_encoder_path` e `video_vae_path`/regola VRAM). | `build()` passi 2–3 |
| D6 | A | Turbo LoRA: blocco solo per nomi UNet con `nf4`/`bf16`; **nessuna verifica** su GGUF (`Q2_K/Q3_K/Q4_K`) né su `w6a8`. Inoltre se il file LoRA Turbo non viene trovato, `146=false` ma gli step restano 4/8 ⇒ job con pochi step **senza** LoRA (qualità degradata, silenziosa). | `build()` passo 4 |
| D7 | A | `camera_crossview`: il builder applica la LoRA e imposta il prompt `crossview`, ma **non inserisce alcun nodo di `ComfyUI-CrossViewWarp`** (nessun `class_type` di quel pacchetto nel grafo). Il catalogo dichiara il nodo come requisito (depth warp). Funzionamento reale della LoRA senza pre-warp: **NON VERIFICATO**. | `build()` passo 6; `models_catalog.json requires_node` |
| D8 | B | `max_refs/max_frames` (vram_tiers) valgono solo per profili `6gb/8gb/10gb`; con `standard/fast/ultra` sono 0 ⇒ nessun limite di frame/reference per VRAM (es. 6 GB + `ultra` + 15 s). `vram_tiers.12gb.profile="12gb"` non esiste in `model_profiles` (il default in `config.py` è `"10gb"`). | `index.html submitGeneration`; `config.json` |
| D9 | B | `models_catalog.json → tiers.*.comfy_args` e `max_ref_images` non risultano usati da codice Python/UI (verificato: nessun riferimento a `comfy_args`). `width/height` dei preset non sono usati. | ricerca nel repo |
| D10 | B | Profilo `10gb` (`Q4_K`) non installato ⇒ non selezionabile; profili GGUF `6gb/8gb/10gb` marcati `verified:false` (metadati architettura GGUF mancanti). Nessuna generazione GPU con questi file è documentata in questa sessione. | `config.json`; §4.1 |
| D11 | B | Un LoRA con `sampler_override/scheduler_override` (`nsfw_aio`, `nsfw_realism`: `euler`+`beta`) sovrascrive anche il preset Turbo (es. 8-step usa `beta` ma 4-step prevede `simple`). Combinazione non verificata con test GPU. | `build()` passo 6 |
| D12 | C | Scarto silenzioso lato backend di LoRA incompatibili/mancanti (nessun errore o avviso nel job). Il dettaglio dei LoRA effettivamente applicati è salvato in `overrides._resolved.enhancer_loras`. | `main.py queue_worker` |
| D13 | C | `nsfw_unlocked.repo` è vuoto: non scaricabile dall'app (solo uso del file già presente). | catalogo |

**Test GPU effettivamente eseguiti e documentati in questa sessione (esito OK, video h264+aac, audio finito)**:
1. `standard` (`int8_convrot`, 19,53 GB), Ref2VA, Turbo 8-step, VAE INT8, Text Encoder NVFP4, KJ preview on, 5 s, `vram_override=6`: 8 step, 15,1 s/it, picco VRAM 5892 MiB / 8188 MiB.
2. `fast` (`w6a8`, 14,89 GB), Ref2VA, Turbo 4-step, 5 s: 4 step, 26,1 s/it, VRAM in sampling ≈ 4966 MiB.
Tutte le altre combinazioni (GGUF UNet, UNet NF4, FL2VA, GGUF TE, singole LoRA enhancer, CrossView, NSFW) **non sono state eseguite in questa sessione**: la loro compatibilità è basata su metadati di catalogo e sulle regole sopra, non su prova GPU.

---

## 13. Stato attuale dell'installazione (inventario)

`config.json`: `vram_override_gb=6`, `ram_override_gb=64`, `enable_nsfw=true`, `rules.text_encoder_device=cpu`, `rules.attention_backend=sage`, `rules.ref_resize.max_megapixels=0.7`, `preview.enabled=false`.
Custom node in `engine/ComfyUI/custom_nodes`: `ComfyUI-GGUF`, `ComfyUI-KJNodes`, `ComfyUI-VideoHelperSuite`, `h3-optimizations`, `ComfyUI-H3-HeadGroupQKV`, `ComfyUI-CrossViewWarp`, `h3_audio_fix`.
File modello (libreria `M:\ComfyUI_windows_portable\ComfyUI\models`, mai copiati — regola `AGENTS.md` §1):
- UNet: vedi §4.1/§4.2 (`ref2va` int8, w6a8, nf4, Q2_K, Q3_K, Q4_K_M; `fl2va` int8, UD-Q2_K_XL, Q4_K_M).
- Text encoder: NVFP4, Q2_K_M, Q4_K_M, INT4 convrot (non in catalogo), mmproj F16.
- VAE: video FP16 + INT8, audio FP32 (più VAE di altri modelli, non usati).
- LoRA: tutte le Turbo 4/8-step (ref2v e fl2v) e le 13 enhancer del catalogo (§8).

---

## 14. Checklist per il revisore esterno

1. Confermare, per ogni coppia `UNet ↔ Text Encoder ↔ VAE`, la compatibilità effettiva (specie **GGUF UNet + NVFP4/GGUF TE** e **VAE INT8 + UNet GGUF/NF4**): oggi non esiste un controllo programmatico.
2. Confermare che le LoRA Turbo `…_768p_comfyui_bf16` siano valide per UNet `int8_convrot`, `w6a8` **e GGUF** (D6), e che `strength=1.0` sia corretto per ciascuna.
3. Validare `kitchen_v_memory_mode`, `vbar_residency`, `video_attention_budget` per fascia VRAM (oggi: stessi valori per tutte le fasce; sul ramo GGUF sono sostituiti da `MiniMaxH3HeadGroupQKV`).
4. Validare i preset per tier (§10.1) e se unificare le tre scale VRAM (D1).
5. Decidere come legare la scelta FL2VA al profilo selezionato (D3) e se esporre `fl2va` per `standard/fast/ultra` con i file equivalenti (FL2VA `w6a8`/NF4 non installati).
6. Valutare se `camera_crossview` richieda i nodi `CrossViewWarp` nel grafo (D7).
7. Valutare i limiti frame/ref per i profili non-GGUF (D8).

*Documento generato dall'analisi del codice sorgente e dell'inventario file; riportare nel `CHANGELOG.md` ogni correzione futura alle discrepanze D1–D13.*
