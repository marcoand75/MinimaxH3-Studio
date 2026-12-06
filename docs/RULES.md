# Regole di generazione MiniMax H3

Queste regole sono **fisse nel motore** (config `rules` + `vram_tiers`) e selezionabili dalla UI
(tab **Motore → Regole di generazione**). Documentano le best practice per Ref2VA su GPU consumer.

## Regole base comuni

| Regola | Valore | Implementazione |
| --- | --- | --- |
| Variante DiT | **Ref2VA (pruned)** | slot `unet_model*` (tutti i profili sono ref2va pruned) |
| Text Encoder | **sempre su CPU/RAM** | `CLIPLoader.device = "cpu"` (GGUF: CPU di default) |
| Audio VAE | `minimax_h3_audio_vae_fp32.safetensors` | slot `audio_vae` |
| CFG | **1.0** (distillato) | `BasicGuider` a cfg 1 (nessun ramo negativo) |
| Attention backend | **SageAttention** | flag `--use-sage-attention` (evita ComfyKitchen su `int8_convrot`) |
| Reserve VRAM | **0.9 GB** | flag `--reserve-vram 0.90` |
| Resize reference | **obbligatorio** | `ResizeImageMaskNode` con megapixel ≤ limite profilo (max 1 MP / 1024 px lato lungo) |

## Profili per fascia VRAM

| Fascia | DiT consigliato | Repo | Video VAE | Risoluzione | Max ref | Max frame |
| --- | --- | --- | --- | --- | --- | --- |
| **6 GB** | `minimax_h3_ref2va_pruned-Q2_K.gguf` (6,22 GB) | `unsloth/MiniMax-H3-GGUF` | `minimax_h3_video_vae_int8_convrot` (+ LightVAE Lite se OOM) | 640×368 / 768×432 (~0,33 MP) | 1–2 | 81–97 (~3,5–4 s) |
| **8 GB** | `minimax_h3_ref2va_pruned-Q3_K.gguf` (8,12 GB) | `unsloth/MiniMax-H3-GGUF` | `minimax_h3_video_vae_int8_convrot` | 864×480 / 960×544 (~0,52 MP) | 2–3 (+1 audio) | 124–158 (~5–6,5 s) |
| **>8–12 GB** | `minimax_h3_ref2va_pruned-Q4_K.gguf` (10,60 GB) | `unsloth/MiniMax-H3-GGUF` | `minimax_h3_video_vae_int8_convrot` (o fp16) | 1280×720 / 1344×768 (1 MP) | 3–5 | 192 (8 s) |
| **12 GB** | `Q4_K` (solo config, non scaricato) | — | `int8_convrot` | 1344×768 | 5 | 192 |

## Accorgimenti per caso d'uso

- **6 GB**: il rischio è la **decodifica VAE** (il VAE standard da 5,21 GB manda in OOM). Usare `LightVAE Lite` (`DeepBeepMeep/MiniMax-H3`) o VAE Tiling. A 2-bit i volti piccoli si deformano: inquadrature ravvicinate e max 2 reference ben illuminate.
- **8 GB**: `Q3_K` (8,12 GB) eccede leggermente gli 8 GB: ComfyUI mantiene ~6,8 GB residenti e streamma ~1,3 GB dalla RAM con penalità minima. Se la velocità crolla 10× (shared GPU memory di Windows) ridurre i frame (158→124) o la risoluzione (960×544→864×480).
- **10 GB**: con >3 reference o 1280×720 a 192 frame `Q4_K` può saturare: ridurre a 1024×576 (144 frame) o scendere a `Q3_K`.
- **12 GB**: `Q4_K` gira quasi interamente residente: miglior rapporto velocità/fedeltà.

## Come si applicano nella UI

1. Tab **Motore → Regole di generazione**: text encoder (CPU/auto), attention backend, reserve VRAM, resize reference + max megapixel; **Salva regole e riavvia motore**.
2. Tab **Studio → 1 Qualità**: il profilo selezionato mostra VRAM consigliata e limiti (ref/frame); i limiti vengono applicati al job (`max_refs`, `max_frames`).
3. Il resize delle reference è automatico e limitato al max del profilo.

## File modello

- GGUF DiT: `M:\ComfyUI_windows_portable\ComfyUI\models\diffusion_models\MINIMAX-H3\` (Q2_K, Q3_K scaricati; Q4_K solo in `config.json`).
- Text encoder GGUF: `M:\...\models\text_encoders\qwen3vl_32b_minimax_h3-Q2_K_M.gguf` (12,20 GB).
- Video VAE int8: `M:\...\models\vae\minimax_h3_video_vae_int8_convrot.safetensors`.
- Audio VAE: `M:\...\models\vae\minimax_h3_audio_vae_fp32.safetensors`.

> I modelli restano su `M:`: puntamento diretto, nessuna copia.