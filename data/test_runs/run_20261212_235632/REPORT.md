# Report Validazione End-to-End Tier 8 GB VRAM — MiniMax H3 Studio

## 1. Preflight Ambiente
- **GPU**: None (None MiB)
- **Driver**: None
- **SageAttention**: NOT_INSTALLED
- **TAEH3**: True
- **W6A8**: True

## 2. Fase 1 — Matrice Setting Motore (S0..S7)
| ID | Config | Stato | Pass | Tempo (s) | VRAM Picco (MiB) | RAM Picco (GB) |
| --- | --- | --- | --- | --- | --- | --- |
| S0 | `{"lowvram_mode": false, "disable_dynamic_vram": true, "async_offload": false, "disable_pinned_memory": true, "attention_backend": "auto", "reserve_vram_gb": 1.0}` | completed | False | 267.55 | None | 56.6 |
| S1 | `{"lowvram_mode": false, "disable_dynamic_vram": false, "async_offload": false, "disable_pinned_memory": true, "attention_backend": "auto", "reserve_vram_gb": 1.0}` | completed | False | 267.4 | None | 56.58 |
| S2 | `{"lowvram_mode": false, "disable_dynamic_vram": false, "async_offload": true, "disable_pinned_memory": false, "attention_backend": "auto", "reserve_vram_gb": 1.0}` | completed | False | 265.64 | None | 56.8 |
| S3 | `{"lowvram_mode": true, "disable_dynamic_vram": false, "async_offload": true, "disable_pinned_memory": false, "attention_backend": "auto", "reserve_vram_gb": 1.0}` | completed | False | 265.55 | None | 56.52 |
| S4 | `{"lowvram_mode": false, "disable_dynamic_vram": false, "async_offload": true, "disable_pinned_memory": false, "attention_backend": "auto", "reserve_vram_gb": 0.6}` | completed | False | 274.64 | None | 56.9 |
| S5 | `{"lowvram_mode": false, "disable_dynamic_vram": false, "async_offload": true, "disable_pinned_memory": false, "attention_backend": "auto", "reserve_vram_gb": 1.5}` | completed | False | 302.39 | None | 58.16 |
| S6 | `{"lowvram_mode": false, "disable_dynamic_vram": false, "async_offload": true, "disable_pinned_memory": false, "attention_backend": "pytorch_sdpa", "reserve_vram_gb": 1.0}` | unknown | False | 2.11 | None | 20.52 |

## 3. Fase 2 — Matrice Completa Studio (T01..T14)
| ID | Stato | Pass | Tempo (s) | VRAM Picco (MiB) | Note / Errore |
| --- | --- | --- | --- | --- | --- |
| T01 | completed | False | 238.57 | None |  |
| T02 | completed | False | 362.96 | None |  |
| T03 | completed | False | 731.69 | None |  |
| T03_safe | completed | False | 585.91 | None |  |
| T04 | completed | False | 353.88 | None |  |
| T05 | completed | False | 363.85 | None |  |
| T06 | completed | False | 234.2 | None |  |
| T07 | completed | False | 375.08 | None |  |
| T08 | completed | False | 713.93 | None |  |
| T08_safe | completed | False | 583.11 | None |  |
| T09 | completed | False | 460.27 | None |  |
| T10 | completed | False | 276.39 | None |  |
| T11 | completed | False | 190.5 | None |  |
| T12 | completed | False | 324.57 | None |  |
| T13 | unexpected_accept | False | - | - | {"job_id":"7ef526fcf2ea4826a8a05133d951d606","status":"queued","queue_position": |
| T14 |  | False | - | - |  |

## 4. Verifica Integrità Media
Controlli `ffprobe` (video+audio) e luma frame centrale (`mean_luma > 5`, `std_luma > 3`) registrati in `report.json`.

## 5. Stato Finale & Ripristino
- `config.json` ripristinato da `config.backup.json`.
- Stato finale `nvidia-smi`: `{"error": "invalid literal for int() with base 10: '54.33'"}`

## 6. Raccomandazioni
- Vedere `report.json` e i log in `logs/` per i dettagli completi di ogni step.