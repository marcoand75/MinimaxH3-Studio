# Libreria parametrica dei prompt

Tutti i testi dei prompt (template, sezioni, ruoli, camere, illuminazioni,
musiche, preset, flag di conservazione) stanno in **un solo file JSON**:

```
app/data/prompt_library.json
```

La UI lo legge all'avvio via `GET /api/v1/prompt-library`: modificando il JSON
si cambia la composizione dei prompt **senza toccare il codice**.

## Struttura del file

| Chiave | Contenuto |
| --- | --- |
| `version`, `updated` | versioning della libreria |
| `sources` | documentazione ufficiale di riferimento |
| `tag_syntax` | sintassi dei tag (`<Picture N>`, `<Subject N>`, `<d>`, testo a schermo) |
| `sections` | le 6 sezioni Ref2VA in ordine fisso |
| `roles` | definizione e conservazione per ruolo immagine |
| `cameras` | inquadratura + movimento camera |
| `lightings` | illuminazione |
| `musics` | musica (`non_diegetic_music`) e paesaggio sonoro (`overall_soundscape`) |
| `templates` | modelli di scena (soggetto, riepilogo, conservazione, shot) |
| `presets` | prompt pronti completi |
| `compose` | flag identità granulari e testi di composizione |

## Le 6 sezioni Ref2VA (ordine fisso)

1. `subject_definitions` — etichette e definizioni dei riferimenti
2. `summary` — tipo di task e cosa accade
3. `retention_analysis` — cosa viene conservato/trasferito da ogni riferimento
4. `detailed_description` — timeline shot-by-shot (`[Shot 1]`, `At 00:05.000, ...`)
5. `overall_soundscape` — ambiente/SFX/non-verbale (1–4 frasi, `N/A` solo se silenzio)
6. `non_diegetic_music` — sola colonna sonora (1–3 frasi, `N/A` se assente)

## Flag di conservazione (granulari)

Selezionabili singolarmente nella UI; il prompt si adatta:

| Flag | Effetto sul prompt |
| --- | --- |
| **Volto** | `fully_preserved` — volto e tratti invariati |
| **Indumenti** | `partially_preserved` — abiti/accessori coerenti |
| **Corporatura** | `fully_preserved` — proporzioni e fisico invariati |

Nessun flag selezionato → `identity_none` (riferimento usato come guida libera).

## Uso della scena (`compose.scene_usage`)

| Modalità | Conservazione | Effetto |
| --- | --- | --- |
| **Riferimento/spunto** | `reference` | la scena è un punto di partenza, adattabile liberamente |
| **Conserva fedelmente** | `fully_preserved` | layout, palette e luci fedeli al riferimento |
| **Solo atmosfera** | `weak_reference` | solo mood e colori, ambientazione libera |

## Ruoli per template

Selezionando un template (es. *Personaggio + scena*) ogni immagine può assumere
**solo** i ruoli previsti da quel template: il menu a tendina di ciascuna
miniatura mostra esclusivamente quei ruoli.

## Placeholder nei template

| Placeholder | Sostituito con |
| --- | --- |
| `{character}` | `<Picture N>` del ruolo personaggio |
| `{scene}` | `<Picture N>` del ruolo ambientazione |
| `{outfit}` | `<Picture N>` del ruolo abiti |
| `{prop}` | `<Picture N>` del ruolo oggetto |
| `{style}` | `compose.style_default` |
| `{shot}` | inquadratura della camera scelta |
| `{movement}` | movimento della camera scelta |
| `{action}` | `compose.action_default` |

## Aggiungere un template

1. Apri `app/data/prompt_library.json`.
2. Aggiungi un oggetto in `templates` con `id`, `name`, `desc`, `roles`,
   `summary`, `retention`, `shots`.
3. (Opzionale) aggiungi il preset corrispondente in `presets`.
4. Riavvia il server (o ricarica la pagina): la UI mostra il nuovo template.

## Validazione

```powershell
py tests/test_prompt_library.py      # 17 check strutturali
py -m app.prompt_library             # riepilogo JSON della libreria
```

## Fonti

- <https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_ref_en.md>
- <https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/docs/VIDEO_PROMPT_WRITING_GUIDE_base_en.md>
- <https://docs.comfy.org/tutorials/video/minimax/minimax-h3-prompt-guide>
- <https://github.com/MiniMax-AI/MiniMax-H3/blob/main/skills/h3-prompt-writing/SKILL.md>

> Nota licenza: l'uso commerciale degli output generati localmente richiede una
> licenza MiniMax (community gratuita in alcuni territori/condizioni). Vedi
> `THIRD-PARTY-NOTICES.txt`.