# Changelog

Tutte le modifiche rilevanti a questo progetto sono documentate in questo file.
Il formato è basato su [Keep a Changelog](https://keepachangelog.com/it/1.1.0/) e il progetto
aderisce al [Semantic Versioning](https://semver.org/lang/it/).

## [Unreleased]

### Aggiunto

- **Durata estesa (video oltre 15 secondi)** in tutti i template: il video viene diviso in clip che continuano una dall'altra nello spazio latente (ultimi 39 frame, video e audio), poi unito con una sola codifica. Opzione nella scheda della durata (passo 3); spenta, i grafi sono identici a prima.
- Clip parziali e latenti conservati in `outputs/long_videos/<job>/`, con manifest; dallo Storico si possono vedere, riprendere dopo un errore o un annullamento e rigenerare da una clip in poi (le versioni precedenti restano in `old/`).
- Testi facoltativi per singola clip (azione e battuta) e passaggio "continua" o "stacco".
- Nodi inclusi `app/custom_nodes/h3_long_video` (installati da soli all'avvio del motore) e sezione `long_video` in `config.json`.
- **Prolunga:** dallo Storico un video lungo già finito si allunga di altri secondi, quante volte si vuole. Si riparte dal latente dell'ultima clip, quelle già fatte non vengono rigenerate e il video precedente resta in `old/`.
- **Template «Video lungo a scene»:** elenco di scene con durata, azione, battuta e passaggio; ogni scena può superare i 15 secondi. Il pulsante **Dividi in scene con AI** ricava l'elenco da un racconto.
- API: `POST /api/v1/jobs/{id}/extended/extend`, `POST /api/v1/ai/split-scenes`, `GET /api/v1/i18n/messages`, campo `extended.scenes`.
- API: `POST /api/v1/extended/plan`, `GET`/`DELETE /api/v1/jobs/{id}/extended`, `GET /api/v1/jobs/{id}/clips/{n}`, `POST /api/v1/jobs/{id}/resume`.
- Pass 2 (upscale e RIFE) a pezzi per i video lunghi, per non tenere tutti i fotogrammi in memoria.
- **Non ancora provato su GPU con i modelli reali:** provato con i nodi di ComfyUI 0.47 su CPU e con un motore simulato.
- **Componenti facoltativi**, in Configurazione: si scaricano con un clic e si scelgono in Studio, modalità Personalizzato. Spenti, i grafi sono identici a prima; se manca qualcosa si torna alla scelta standard con un avviso nel job. **Non ancora provati su GPU.**
  - **AnyFlow 2.0**, accelerazione a 4 step alternativa alla Turbo LoRA, voce «AnyFlow (4)» di «Modalità Campionamento». Richiede ComfyUI 0.47.
- Nodo incluso `app/custom_nodes/h3_anyflow_bridge`: senza, H3-Optimizations scavalcherebbe le teste di AnyFlow senza segnalare errori.
- Messaggi di errore dell'API, errori e avvisi dei lavori in inglese quando l'interfaccia è in inglese (nei file restano salvati in italiano).
- `tools/prove_complete.py`: tutte le prove reali con un solo comando. Crea da sé immagini, video e voce di prova, controlla durata, fps, audio e giunzioni, ripete solo le prove non riuscite, si può mettere in pausa e riprendere (anche a sessioni di poche ore, con `prove.bat`) e toglie i lavori di prova dallo Storico (i video restano).
- `tools/test_componenti_facoltativi.py` per le prove reali, con picco di VRAM.

### Corretto

- **Character Swap (GGUF) a 736 px con 8 GB di VRAM:** si fermava per memoria esaurita, perché il motore riempiva la scheda di pesi senza contare il video sorgente e le foto. Il nodo incluso `app/custom_nodes/h3_swap_memory` tiene i pesi in RAM quando pesi e calcolo non ci stanno insieme.
- **Upscale 2x (Real-ESRGAN):** il Pass 2 falliva con «Value not in list» se il modello era già collegato al motore ma il percorso salvato in configurazione non esisteva più.
- Annullando il Pass 2 in corso, la coda dei lavori restava ferma fino al riavvio dell'app.
- Un job annullato e rimesso in coda non viene più eseguito due volte.
- Le fasi dei nodi di riferimento e guida (900–999) venivano mostrate come "LoRA Enhancer".

### Modificato

- La CI esegue tutti i test del progetto (prima 3 file) e l'avvio manuale di `release.yml` riceve la versione indicata.
- **Schermate della guida e del sito:** foto e nomi di persone reali sostituiti con personaggi illustrati inventati (Studio passo 2, Review, Progetti, Libreria).

## [1.4.1] — 2026-12-21

### Aggiunto

- **Supporto Intel Arc serie B, sperimentale e solo su richiesta ([app/gpu_backend.py](app/gpu_backend.py), [docs/INTEL_ARC.md](docs/INTEL_ARC.md), issue #10):** mai provato su una scheda Intel reale. Il backend predefinito resta `cuda` e il percorso NVIDIA è invariato.
  - Attivazione con `setup\Setup.ps1 -Gpu intel` o `python -m app.bootstrap_engine --gpu xpu` (Windows 11, Python 3.13); ritorno con `--gpu cuda`. Nuovo campo `engine.gpu_backend` in `config.json`, modificato solo a installazione riuscita.
  - Versioni bloccate di ComfyUI, PyTorch XPU ed estensione ComfyUI-Intel-Arc-XPU, con verifica di commit e SHA-256.
  - Rilevamento della scheda, limiti prudenti della fascia 8 GB sotto i 20 GB di VRAM, DynamicVRAM attivo, telemetria VRAM letta dal motore, riavvio automatico dopo la perdita del dispositivo.
  - Grafi senza nodi H3-Optimizations; Character Swap con modello INT8.
- **Test [tests/test_gpu_backend.py](tests/test_gpu_backend.py):** fissano comandi di installazione, argomenti del motore, profilo hardware e grafo NVIDIA della 1.4.0.
- **Panoramica tecnica ([docs/TECHNICAL.md](docs/TECHNICAL.md), [docs/TECHNICAL.en.md](docs/TECHNICAL.en.md)):** struttura, slot modello ed endpoint, prima nel README.

### Modificato

- **README italiano e inglese** riscritti come presentazione delle funzionalità, con linguaggio non tecnico.
- **Home del sito** ([web/index.html](web/index.html)) allineata al nuovo README: cosa si può creare, funzioni dell'app, piattaforme supportate. Pagine Download, Installazione e Documentazione aggiornate con Intel Arc.

### Risolto

- **Nuove installazioni bloccate sul download di H3-Optimizations ([app/config.py](app/config.py)):** l'indirizzo configurato non era accessibile pubblicamente; ora punta a `Zironic/H3-Optimizations`. Chi copia i custom node da una libreria locale non era interessato.
- **`setup\Setup.ps1` ([setup/Setup.ps1](setup/Setup.ps1)):** il setup si fermava con un errore se la cartella di destinazione non esisteva ancora; ora la crea. Corretto anche il messaggio con la versione di Python.
- **Documentazione e sito:** la FAQ indicava una UI dipendente da CDN, che invece è locale; la pagina Installazione elencava PyTorch e xformers nel pacchetto offline, che contiene solo le dipendenze dell'app; rimossa la stima «Installazione 5 min».
- **Menu del sito su schermi stretti:** Installazione, Documentazione e GitHub restavano fuori dal menu a scomparsa e allargavano la pagina oltre lo schermo.

## [1.4.0] — 2026-12-21

> **Linux è una novità di questa versione ed è ancora da testare e verificare** su hardware reale: il codice e la CI sono pronti, ma setup, motore e generazione non sono ancora stati provati su una macchina Linux con GPU NVIDIA. Windows resta la piattaforma principale e il suo comportamento è invariato.

### Aggiunto

- **Supporto Linux (x86_64 + GPU NVIDIA), con Windows invariato ([app/platform_utils.py](app/platform_utils.py), [start.sh](start.sh), [setup/setup.sh](setup/setup.sh), [docs/LINUX.md](docs/LINUX.md)):**
  - Nuovo modulo `app/platform_utils.py` che concentra il codice dipendente dal sistema: interprete del venv (`Scripts\python.exe` / `bin/python`), avvio dei processi in background (`CREATE_NO_WINDOW` / gruppo di processi + `PR_SET_PDEATHSIG`), chiusura dell'albero dei processi, apertura cartelle (`os.startfile` / `xdg-open`), cartella iniziale del selettore file (`C:\` / home), percorsi Windows letti su Linux. Su Windows ogni funzione restituisce i valori di prima.
  - `start.sh` (equivalente di `start.bat`: venv, dipendenze, finestra pywebview o browser con scelta della porta), `setup/setup.sh` (equivalente di `Setup.ps1`, con `--desktop` per `pywebview[qt]`) e lanciatore `packaging/linux/minimax-h3-studio.desktop` aggiunto al menu applicazioni.
  - Auto-aggiornamento: il pacchetto viene scelto per sistema (`select_release_asset`): Windows continua a scaricare lo zip, Linux il nuovo `*-linux.tar.gz` (estrazione sicura, permessi degli script conservati).
  - Build e CI: `tools/build_portable.sh`, job `package-linux` nel workflow di release (dopo quello Windows), CI su `windows-latest` e `ubuntu-latest`; `.gitattributes` mantiene LF per i file `.desktop`.
  - Setup: cartelle modelli/custom node candidate tipiche di Linux (`~/ComfyUI/models`, `/opt/ComfyUI/models`); finestra desktop su Linux con conferma di chiusura nativa di pywebview.

- **Durata video libera e "durata originale" (Step 3 · M4) ([app/ui/index.html](app/ui/index.html), [app/ui/static/i18n.json](app/ui/static/i18n.json), [app/workflow_builder.py](app/workflow_builder.py), [app/main.py](app/main.py)):**
  - Campo **Durata personalizzata (s)** accanto ai preset 5/10/15 s in tutti i template (1–15 s; Character Swap: 3,75 s → lunghezza del sorgente), con anteprima immediata di frame e secondi effettivi dopo l'arrotondamento di produzione `17n+5` a 24 fps; il budget tagli delle durate libere segue la fascia preset inferiore.
  - Template **Character Swap**: nuova opzione **Durata originale del video** (max `17n+5` ≤ frame reali del sorgente, cap 345 frame) che si riallinea automaticamente quando si sostituisce il video sorgente; `duration_mode` (`preset`/`custom`/`source`) salvato nel job, ripristinato da Storico e progetti.
  - Backend: `duration_mode = "source"` supportato dal builder Character Swap; il worker rileva i frame reali del sorgente (`video_frames_24fps`) e riporta `frames` entro la lunghezza del video (evita l'assert di `RemakeConditioning`); `_probe_video_stats` conta i frame per difetto.
- **Reference video/audio M3 reali ([app/main.py](app/main.py), [app/workflow_builder.py](app/workflow_builder.py), [app/ui/index.html](app/ui/index.html)):** i file vengono caricati con il nuovo `POST /api/v1/staging/media` e collegati al nodo Ref2VA come `ref_videos.ref_video_N` (`VHS_LoadVideo` a 24 fps, max 15 s) e `ref_audios.ref_audio_N` (`LoadAudio`); fino a 3 video e 3 audio, salvati anche nei progetti. Prima al modello arrivava solo il nome del file nel prompt.
- **Keyframe M1 reali:** primo, ultimo o primo+ultimo fotogramma vengono agganciati con `MiniMaxH3AddGuide` (nodi `97x`, conditioning del nodo 126 in catena); con una sola immagine in FL2VA l'opzione «ultimo frame» usa l'immagine come fotogramma finale.
- **Prompt Director AI più preciso:** lo spec inviato all'AI usa i tag reali `<Picture N>` (ordinati per ruolo), i testi della libreria per camera/luci/stile/musica, durata e frame effettivi, limiti del tier, le reference `<Video N>`/`<Audio N>` e il prompt composto localmente come base (`baseline_prompt`); rimossi dati interni ridondanti. Il prompt di sistema Ref2VA include le regole ufficiali H3 e quello Character Swap è ora configurabile in **Configurazione → AI** (`compose_char_swap`).
- Anteprima durata M4: avviso immediato quando la durata supera il limite di frame della GPU, con i secondi a cui verrà ridotta.

- **Nuove Enhancer LoRA NSFW (BYOM 18+) da `euro63000/mes-loras-minimax-H3` ([app/models_catalog.json](app/models_catalog.json), [THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt), [docs/MODEL_SELECTION_TECH.md](docs/MODEL_SELECTION_TECH.md)):**
  - Aggiunte in catalogo entrambe le LoRA `.safetensors` del repository (`FELL - Blowjob V1.5 - Minimax - v1.5.safetensors` rank 32 / 295.8 MB e `MAST - MiniMax H3 - Fingering LORA - Fingering V1.safetensors` rank 16 / 147.9 MB), scaricate e verificate SHA-256 in `M:\ComfyUI_windows_portable\ComfyUI\models\loras\minimax-h3\nsfw\` (nessun file binario nel repo Git).
  - Configurate come `fl2va` + `ref2va`, `strength_full=0.80` / `strength_turbo=0.70`, `modality_audio=0.0`, `modality_text=0.0`, `evict_model=true`, con incompatibilità simmetriche dichiarate verso `camera_crossview`, `nsfw_aio`, `nsfw_realism` e mutua esclusione tra `nsfw_mes_fell` e `nsfw_mes_mast`.
- **Supporto `H3ModalityLoraLoader` con fallback automatico ([app/workflow_builder.py](app/workflow_builder.py), [app/main.py](app/main.py), [app/bootstrap_engine.py](app/bootstrap_engine.py), [app/config.py](app/config.py), [app/ui/index.html](app/ui/index.html)):**
  - Installato `ComfyUI-H3-Modality-Lora-Loader` v1.3.2 (MIT, zero dipendenze pip extra) in `engine/ComfyUI/custom_nodes/` e registrato nel bootstrap del motore.
  - Il builder raggruppa le LoRA con `preferred_loader: "H3ModalityLoraLoader"` per maschera `(audio, text, evict_model)` con fallback sicuro a `LoraLoaderModelOnly` se il custom node manca.
  - Compatibilità verificata con `H3-Optimizations`: quando `H3ModalityLoraLoader` è attiva, il builder forza automaticamente `qkv_streaming_mode="Off"` e `mlp_memory="off"` sul nodo `152` (`H3MemoryOptimization`) così i kernel fusi/streamed non bypassano i wrapper `.forward()` delle LoRA.
  - Esteso `/api/v1/catalog/download` per rispettare `local_subdir`, verificare opzionalmente `sha256` post-download e aggiornare `/object_info/LoraLoaderModelOnly` quando il motore è pronto; aggiornato `_resolved.enhancer_loras` e i badge UI (catalogo, wizard e storico).

### Risolto

- Riallineamento portabile di `config.json` (`_self_heal`): i percorsi relativi con `\` di un'installazione Windows diventavano `.../data\inputs` su Linux, e uno spostamento tra cartelle Linux non veniva riconosciuto.
- Builder: i nomi dei file modello configurati con percorsi Windows (`D:\...\file.gguf`) ora vengono letti correttamente anche su Linux (es. switch a `CLIPLoaderGGUF`).
- `tests/test_portable_update.py` confrontava la versione con `1.2.0` scritta fissa e falliva a ogni rilascio: ora usa `VERSION`.
- **Arrotondamento frame UI ≠ motore:** `h3FrameCount` e `h3CalcCharSwapFrames` usavano il modulo JavaScript negativo e arrotondavano **per difetto** quando `raw % 17 > 5` (es. 6 s → 141 frame in UI contro 158 generati); ora replicano esattamente il nodo 131 / `compute_h3_frame_length` (per eccesso).
- **Prompt allineati alla guida ufficiale MiniMax H3:** `subject_definitions` nel formato `<Picture N>: …`; `summary` con il tipo di task (`[reference generation]`, `+ keyframe completion`, `+ audio reuse/reference`); righe di retention `<Picture N> (appears in [Shot 1]): valore - testo` con soli valori ammessi (`reference` della scena → `partially_preserved`, stile → `attribute_transfer`, identità senza flag → `weak_reference`); shot successivi `[Shot N] At MM:SS.mmm, …` con tempi calcolati sulla durata reale; parlante `(S1)` nei dialoghi; M2 decide sempre la retention della scena. Preset della libreria convertiti al nuovo formato.
- Template multi-shot: rimosso il marcatore duplicato `[Shot 1] [Shot 1]` nel `detailed_description`.
- **Character Swap:** `short_edge` 720 non valido per Viggle Remake (480–736 a passi di 32) sostituito da 736; il pin «0» con più foto faceva fallire `RemakeConditioning` ed è ora disattivato in UI e corretto dal backend (con avviso); text encoder su CPU (`CLIPLoader` `device=cpu`) come nel Ref2VA.
- **RIFE 60 fps:** il moltiplicatore 3 produceva 72 fps scritti a 60 (video più lento e fuori sync con l'audio); ora 24 → 120 fps (×5) e un frame ogni 2 (`VHS_SelectEveryNthImage`) → 60 fps reali.
- Integrazione AI: rimossi i blocchi `<think>…</think>` dei modelli di ragionamento locali, errore esplicito se il prompt composto viene troncato (`finish_reason=length`), `max_completion_tokens` senza `temperature` per i modelli OpenAI o*/gpt-5, limite token del Prompt Director portato a 2400.
- `/api/v1/staging/video` rifiuta video senza frame leggibili; etichette dei nodi nel monitoraggio nella lingua della UI.
- Documentazione: tag `<Picture N>` al posto di `<Image N>` in API/FAQ/guida, limiti frame applicati per fascia VRAM in `docs/RULES.md`, M1/M3, RIFE e Character Swap descritti in `docs/guide/studio.md`.
- Prompt composer: i tempi dei cambi di focus prodotto usano la durata effettiva di produzione (`17n+5`) invece del valore digitato.
- Documentazione Studio: descrizione M1–M4 corretta (M1 keyframe, M2 ambiente, M3 audio/motion, M4 durata e tagli).
- Test: `tests/test_platform_utils.py` aveva due asserzioni valide solo su Linux (percorsi con `/`) che fallivano su Windows; ora sono indipendenti dal sistema.
- Sito e documentazione: Linux indicato come piattaforma sperimentale, pulsante di download del pacchetto `*-linux.tar.gz` nella pagina Download, versione della UI allineata a 1.4.0.

## [1.3.2] — 2026-12-18

### Aggiunto & Risolto

- **Copertura multilingua completa IT/EN su tutta la UI e i cataloghi ([app/ui/index.html](app/ui/index.html), [app/ui/static/i18n.json](app/ui/static/i18n.json), [app/data/prompt_library.json](app/data/prompt_library.json), [app/models_catalog.json](app/models_catalog.json), [app/hardware.py](app/hardware.py)):**
  - Tradotti dinamicamente al cambio lingua tutti i menu a tendina di Studio (camera, luce, musica, stile visivo, uso scena, layout/modalità/inquadratura/sfondo Avatar, selettori frame `17n+5` e preview TAESD), template, preset, flag di identità, modificatori M1–M4 e relative note di vincolo.
  - Tradotti i nomi/descrizioni dei bundle hardware, slot modello, Text Encoder, VAE, 13 Enhancer LoRA, toast AI Assistant, messaggi di blocco/errore, modali, esportazione progetti, dettagli Storico e intera vista **Libreria Risorse** (`#view-library`).
- **Verifica automatica aggiornamenti GitHub & Notifica in-app ([app/ui/index.html](app/ui/index.html), [app/ui/static/i18n.json](app/ui/static/i18n.json)):**
  - Controllo automatico non bloccante all'avvio sulle GitHub Releases (con toggle dedicabile in **Configurazione → Aggiornamenti & Info**).
  - Toast interattivo con azioni rapide (**Scarica e Installa** / **Apri Config**), badge di notifica su tab Configurazione e sottotab Info, barra di avanzamento localizzata IT/EN e link diretto alle Release GitHub.

## [1.3.1] — 2026-12-18

### Aggiunto & Risolto

- **Multilingua completo IT/EN in App UI ([app/ui/index.html](app/ui/index.html), [app/ui/static/i18n.json](app/ui/static/i18n.json)):**
  - Aggiunte tutte le chiavi IT/EN mancanti per l'intera sezione **Configurazione** (`#view-settings`: subtab, Hardware/VRAM/RAM/NSFW, Bundle/LoRA catalogo, Motore AIMDO e H3-Optimizations, AI Assistant AIMODE, Scanner modelli/Percorsi/Setup, Versione & Aggiornamenti GitHub), **Studio Step 2/4/5** (Qualità & Preset, Comportamento Motore, Character Swap, Post-Processing Pass 2, Parametri Tecnici Avanzati, pulsanti AI, Console), **Storico Pass 2** e modale **Task & Download**.
  - Aggiornato `setLang()` per ri-renderizzare anche catalogo Hardware/LoRA (`renderSetupCatalog`), Enhancer Step 4 (`renderStep4Enhancers`) e `applySmartPreset` al cambio lingua.
- **Fix durata Character Swap (`17n+5`) & Storico ([app/ui/index.html](app/ui/index.html), [app/workflow_builder.py](app/workflow_builder.py)):**
  - Sincronizzato automaticamente `char_swap_frames` con `duration_sec` da Step 3 (`M4`), caricamento video sorgente (`Step 2`) e apertura progetti salvati (`csFramesManual`), e sincronizzato `Durata (s)` al cambio manuale di `#f-cs-frames` (es. `10 s` → `243 frame` su video da `11 s`).
  - Ripristinati `sourceVideo` e parametri Character Swap in `reloadJob()`; corretta l'etichetta architettura (`Character Swap`) e la durata reale nello Storico.
  - Supportato il calcolo `duration_sec` → `17n+5` fino a `345` frame in `H3WorkflowBuilder.build` quando `frames` non è specificato esplicitamente.
- **Sito Web live GitHub Releases & Sync Versione ([web/](web/), [app/main.py](app/main.py)):**
  - Aggiunta lettura live dell'ultima release tramite GitHub API in `web/assets/site.js` (`initGitHubRelease`) su `index.html` e `download.html`, eliminando le versioni statiche hardcoded.
  - Aggiornate tutte le pagine tecniche del sito (`h3model.html`, `architecture.html`, `comfyui.html`, `models.html`, `api.html`, `assets/i18n.js`) con `Character Swap`, `Post-Processing Pass 2`, custom nodes ed endpoint REST.
  - Sincronizzato `FastAPI` e `/api/v1/config` (`app_version`) con `VERSION` via `get_current_version()`.
- **Git & Test:**
  - Aggiunta `models/` in [`.gitignore`](.gitignore) per evitare il tracciamento di file modello locali scaricati; sostituiti `font-size` inline con token CSS del design system e rese robuste le opzioni DOM nei test JS (`7/7` file JS e `46/46` unittest Python passati).

## [1.3.0] — 2026-12-18

### Aggiunto

- **Character Swap (Viggle Remake GGUF) & Post-Processing Globale (Pass 2 Dual-Output):**
  - Aggiunti i template API [h3_char_swap_api.json](app/templates/h3_char_swap_api.json) e [h3_postprocess_api.json](app/templates/h3_postprocess_api.json).
  - Esteso [app/models_catalog.json](app/models_catalog.json) e [app/config.py](app/config.py) (`ModelAssetsConfig`) con i nuovi slot configurabili in Settings e scaricabili (`char_swap_unet`, `char_swap_unet_int8`, `upscale_fast_2x`).
  - Esteso [app/asset_manager.py](app/asset_manager.py) con la categoria `upscale_models` e la validazione header per `.pth`/`.pt`/`.ckpt`.
  - Aggiunti `compute_h3_char_swap_frames`, `build_char_swap_graph`, `build_postprocess_graph` e il supporto `arch_mode == "char_swap"` in [app/workflow_builder.py](app/workflow_builder.py), con limite dinamico fino a `345` frame (`~14.38s` in step `17n+5`, `90..345`) vincolato alla lunghezza del video sorgente.
  - Estesa la tabella `jobs` in [app/job_queue.py](app/job_queue.py) con le colonne Dual-Output (`output_video_path`, `postprocessed_video_path`, `postprocess_config`, `postprocess_status`).
  - Implementati in [app/main.py](app/main.py) il flusso automatico Pass 1 → `POST /free` → Pass 2, `POST /api/v1/staging/video`, `POST /api/v1/jobs/{job_id}/postprocess`, `POST /api/v1/jobs/{job_id}/postprocess/cancel`, `DELETE /api/v1/jobs/{job_id}/postprocess` e `GET /api/v1/jobs/{job_id}/export` (ZIP Dual-Output); esposto il video sorgente dei job `char_swap` anche nello Storico con anteprima modale.
  - Serializzazione coda GPU unica in [app/job_queue.py](app/job_queue.py): stato job `upscaling` visibile in coda durante Pass 2, blocco avvio nuovi job finché l'upscale è in esecuzione e coda FIFO rispettata.
  - Aggiunti in [app/ui/index.html](app/ui/index.html) e [app/data/prompt_library.json](app/data/prompt_library.json) il tier `T11_character_swap`, upload video sorgente visibile solo nello Step 2 con calcolo `17n+5` (fino a 345 frame), controlli Post-Processing globali, barra progresso percentuale Upscale/RIFE con annullamento e rigenerazione/eliminazione enhanced, anteprima affiancata Originale vs Enhanced nello Storico senza flicker, persistenza del video sorgente nei progetti salvati (inclusa sostituzione pulita) e i nuovi slot modello in Settings.
  - Migliorata l'esecuzione desktop: conferma esplicita alla chiusura dell'app e avvio silenzioso senza finestra console DOS persistente tramite `MiniMaxH3Studio.vbs` (e chiusura pulita da `start.bat`).
  - Aggiornati documentazione (`README.md`, `README.en.md`, `docs/USER_GUIDE.md`, `THIRD-PARTY-NOTICES.txt`), note di rilascio bilingue (`docs/RELEASE_NOTES/1.3.0.md`) e tutte le pagine del sito GitHub Pages (`web/`), includendo i template `Character Swap` e `Post-Processing Pass 2`, i nuovi custom nodes ed endpoint API e la lettura dinamica dell'ultima release direttamente dalle GitHub API in `web/assets/site.js`.
  - Sincronizzato `/api/v1/config` (`app_version`) e la UI interna ([app/ui/index.html](app/ui/index.html)) con `VERSION` tramite `get_current_version()`.
  - Risolto disallineamento durata in Character Swap: `duration_sec` da Step 3 / progetti salvati / REST API e `#f-cs-frames` in Step 4 ora restano sincronizzati (es. `10 s` → `243 frame` su video da 11s), corrette etichetta architettura (`Character Swap`) e durata reale nei dettagli e nella tabella dello Storico.
  - Aggiunti test unitari in [tests/test_char_swap_and_postprocess.py](tests/test_char_swap_and_postprocess.py).

### Aggiunto — 2026-12-17

- Sito di progetto statico bilingue (IT/EN) in `web/`, conforme a `SITE_STANDARD.md` v2.1: homepage user-oriented (potenziale GPU + 6 passi + screenshot Studio), pagina download con pulsanti release (link da definire), pagine tecniche (API, architettura, modelli), installazione e indice documentazione. Analytics reali configurati (`GTM-PN75LZSK`/`G-NYQWMM5BNX`) su tutte le pagine. `.github/workflows/pages.yml` ora pubblica `web/` su GitHub Pages.
- Migliorato sito (v2): componenti dinamici (stats animati, tabs API/docs, pipeline, diagramma topologia, scale-chart porte, process lifecycle), eco-map, FAQ, grafica moderna (hero ampio, badge, chips, card hover, lightbox su screenshot), dizionario i18n esteso IT/EN. Tutte le pagine verificate in browser: i18n completo, immagini caricate, nav/lang/theme funzionanti.
- Aggiunto `web/models.html`: 5 slot modello con link Hugging Face (UNet, Text Encoder Qwen3-VL, Video/Audio VAE, Turbo LoRA), LoRA extra community dietro agegate 18+ (conferma obbligatoria), testo grande e parole chiave evidenziate.
- Aggiunto `web/engine.html`: pagina "motore sotto il cofano" con Mini-ComfyUI headless, workflow Ref2VA, ottimizzazioni VRAM, audio stereo nativo, 5 modelli nel motore, perché è invisibile e super utilizzato. Font grandi e descrizioni semplici.
- Aggiunto `nav.engine` al menu Tecnica e classe CSS `.big`, `.kw`, `.hl-para`, `.callout-lg`, `.agegate-wrap`.
- Aggiunto `web/comfyui.html`: pagina dedicata a ComfyUI (motore di workflow più usato al mondo), nodi, workflow, modelli, custom nodes, perché headless, integrazione in MiniMax H3 Studio. Link ufficiali.
- Aggiunto `web/h3model.html`: pagina dedicata al modello MiniMax H3 (joint video-audio nativo), architettura unificata, capacità (Ref2V 9 ref, first/last frame, camera, dialogue sync), varianti (H3-Ref2VA, FL2VA, T2VA), licenza, quantizzazioni GGUF (Q4/Q5/Q8/BF16), ottimizzazioni (H3-Optimizations, Turbo LoRA 8-step, Int8 ConvRot, nvfp4 AWQ). Link ufficiali.
- Aggiornato `web/engine.html` con riferimenti incrociati a ComfyUI e H3 Model, tabella workflow Ref2VA 7 fasi, tabella VRAM per configurazione, feature grid audio stereo.
- Rivisto design completo di tutte le pagine (11): hero gradient, badge, feature card con icone, step card con numeri, highlight box, compare table, cta-section, link card enhanced, tech badges, nuovi componenti CSS (.hero-gradient, .feature-grid, .step-grid, .model-grid, .stats-grid, .compare-table, .tech-badges, .cta-section, .highlight-box, .topo-grid).
- Nuova icona favicon SVG con gradiente, testo H3, anello accent, sparkle animate.
- Navigazione aggiornata: menu Tecnica ora include API, Architettura, Modelli, Motore, ComfyUI, Modello H3.
- Dizionario i18n esteso: +150 chiavi per ComfyUI, H3 Model, Engine seealso, flow steps, download steps, install details.
- Rifacimento completo del sito (v4): `web/assets/style.css` riscritto come design system moderno (token chiaro/scuro, componenti unificati — hero, card, step, tab, table, callout, topo, lightbox —, animazioni reveal/hover, focus-visible WCAG AA, `prefers-reduced-motion`, stampa). Homepage riorganizzata come hub chiaro: hero, 4 statistiche animate, "Perché in locale", 6 passi con screenshot, "Dentro l'app", "Dentro il cofano" con i 3 link tecnici, FAQ, CTA finale. Breadcrumb su 10 pagine, `data-section` contestuale, nav attiva per pagina.
- Aggiornato `web/sitemap.xml` con le 10 pagine pubbliche; aggiunti `og:image`/`twitter:image` con path assoluto su tutte le pagine.

### Risolto — 2026-12-18

- Sito (menu Tecnica): rifattorizzata la navigazione tecnica. Il gruppo "Tecnica" non era un doppio target ambiguo (link ad `api.html` + freccetta separata per il dropdown) ma un **trigger unico** (`<button>` con `aria-haspopup`, caret che ruota, `aria-expanded` sincronizzato). Il sottomenu è ora raggruppato in 3 sezioni logiche — **Come funziona** (Motore, Architettura, ComfyUI), **Il modello** (Modello H3, Modelli), **Sviluppo** (API) — con intestazione, icone per voce e una descrizione breve. Rimossa la voce "Documentazione" duplicata nel dropdown (resta nel menu principale).
- Sito: accessibilità del sottomenu completa — navigazione a frecce (`ArrowUp`/`ArrowDown`/`Home`/`End`) tra le voci, `Escape` chiude il gruppo e riporta il focus al trigger, stato attivo per pagina con `aria-current` sulla voce corrente.
- Sito (CSS): riscritte le regole del dropdown desktop (centrato, 3 gruppi separati da divisori, icone in chip colorato che si scala all'hover) e mobile (trigger full-width, dropdown inline con intestazione nascosta). Aggiunta chiave `nav.techMenu`/`nav.techHead`/`nav.techGroup.*`/`*.desc` al dizionario i18n IT/EN.

### Risolto — 2026-12-17

- Sito: ripristinato il testo bilingue su tutte le pagine — mancavano le regole `html[lang="en"] .it` / `html[lang="it"] .en` nel CSS riscritto, quindi i contenuti `.it`/`.en` restavano invisibili e i titoli hero risultavano vuoti.
- Sito: `site.js` non crashava più — `scroll-progress` era creato senza il `<span>` interno e il `TypeError` su `firstElementChild.style` bloccava `init()` prima di `applyLang()`, lasciando l'intera pagina senza traduzioni. Ora ogni `init*` è eseguito in `try/catch` isolato e `applyLang()`/`applyTheme()` partono per primi.
- Sito: dropdown del menu "Tecnica" di nuovo visibile — il CSS si basava su `.nav-dropdown.open` mentre `site.js` applica `.is-open` al `.nav-group`.
- Sito: ripristinate le classi CSS `.hero-face-wrap`, `.dark-screen`, `.fit-contain`, `.fit-top`, gradiente sui titoli hero, header `.is-scrolled`, separatori di sezione e l'intero blocco lightbox (zoom immagini con focus trap, navigazione tastiera e swipe).
- Sito: aggiunte 68 chiavi i18n IT/EN per la nuova homepage (hero, badge, "Perché in locale", "Dentro il cofano", "Dentro l'app"), allineate le chiavi `steps`/`why` esistenti e corretti i titoli hero bilingui (prima il testo italiano e inglese convergevano sulla stessa chiave e si duplicavano).
- Sito: gli screenshot WebP in `web/assets/img/` erano **untracked**: il sito pubblicato avrebbe avuto tutte le immagini rotte. Ora sono versionati (17 file, ~800 KB).

- Step 116: documentazione dell'assistente AI completata in tutte le sedi — help interno dell'app, guide per vista, API, architettura, FAQ, guida utente, indici e README — e le descrizioni AI delle reference ora sopravvivono al salvataggio del progetto e al reload dallo storico.
  - `app/ui/index.html`: nuova sezione «Assistente AI» nella guida rapida in-app, con i 7 punti operativi (attivazione, Vision in libreria, descrizione nello slot, composizione e miglioramento del prompt, contesto passato all'AI, ripristino dei prompt di sistema);
  - `app/ui/static/i18n.json`: 7 nuove chiavi `help.ai_*` (IT/EN);
  - `app/ui/index.html`: le descrizioni AI delle reference ora vengono **salvate con il progetto** (`description` negli `ref_images`) e **ripristinate** all'apertura (`libDesc` per asset). Prima riaprendo un progetto il prompt composto veniva ricomposto senza le descrizioni delle immagini, cambiando il testo finale senza che l'utente avesse toccato nulla;
  - `app/ui/index.html`: gli `overrides` del job ora salvano `ref_descriptions`, allineate all'ordine di invio come `ref_roles` e `ref_slots`, e il caricamento dallo storico le ripristina — il prompt ricaricato è identico a quello originale;
  - `app/projects.py`: gli asset del progetto salvano il campo `description`;
  - `docs/API.md`: nuova sezione «D. Assistente AI (AIMODE)» con le 6 endpoint, i body `DescribeImageRequest` / `EnhanceRequest` / `ComposePromptRequest` e la regola della guardia `aimode` (con l'eccezione di `/ai/test`);
  - `docs/ARCHITECTURE.md`: nuovo «Flusso dell'assistente AI» con diagramma UI → endpoint → `ai_client.py` → provider, le 4 invarianti (contesto obbligatorio, descrizione per-foto, prompt non sovrascritto, prompt di sistema persistiti) e i componenti;
  - `docs/FAQ.md`: nuova sezione «Assistente AI» con 6 domande frequenti (pulsanti non visibili, provider supportati, diagnostica con AIMODE spento, stabilità del prompt, prompt di sistema vecchi dopo l'aggiornamento, costo in tempo, possibilità di invenzioni);
  - `docs/USER_GUIDE.md`: nuova sezione «Assistente AI (opzionale)» con la tabella dei 6 pulsanti e del loro comportamento;
  - `docs/guide/index.md`: nuova sezione «Assistente AI (opzionale)» con la mappa di dove trovare ogni funzione;
  - `docs/guide/projects.md`, `docs/guide/history.md`: documentata la persistenza delle descrizioni AI nel progetto e nel job;
  - `docs/index.md`: rimandi alla guida AI e voce nell'elenco delle funzionalità;
  - `README.md`, `README.en.md`: rimando alla guida per vista e sezione dedicata all'assistente AI (IT/EN);
  - `tests/test_ai_ui.js`: 5 nuove regressioni sulla persistenza delle descrizioni (salvataggio progetto, apertura progetto, overrides del job, reload dallo storico, backend);
  - `tests/test_project_export.py`: nuova regressione `test_asset_description_is_persisted` — la descrizione AI della reference sopravvive al salvataggio.

- Step 115: integrazione AI verificata e completata. L'AI riceve ora il contesto completo della scena e le descrizioni delle immagini, così i testi generati combaciano con i contenuti effettivamente passati al generatore. Tutto subordinato all'opzione «Attiva AIMODE» nei Settings.
  - `app/ui/index.html`: nuovo helper `h3AiContext()` che compone il contesto condiviso da tutte le chiamate AI — tier, template, uso della scena, camera, luci, stile, musica, azione, note extra, dialogo, testo sovrapposto, titoli e l'elenco delle immagini di riferimento con ruolo, nome e descrizione. Prima `aiEnhanceField()` passava solo l'ID del tier (`context: state.tier`), quindi l'AI migliorava il testo alla cieca;
  - `app/ui/index.html`: `aiEnhanceField()` usa ora il contesto completo; `aiComposePrompt()` invia uno spec con chiavi in chiaro (`scene`, `action`, `extra_notes`, `spoken_dialogue`, `text_overlay`, `title_tracks`, `current_prompt`) oltre al blob `pb`, così il modello non deve indovinare la struttura;
  - `app/ui/index.html`: nuovo pulsante **✨ Migliora prompt** (`#pe-ai-enhance`) che migliora il prompt **già composto** — mantenendo le 6 sezioni obbligatorie, i tag `<Picture N>` e il dialogo `<d>…</d>` — e lo segna come modificato per non essere sovrascritto dalla ricomposizione automatica. Prima non esisteva alcun modo di migliorare il prompt finale;
  - `app/ui/index.html`: `aiDescribeLibPhoto()` descrive con Vision **tutte** le foto della risorse, non solo la primaria, e salva la descrizione **per singola immagine**;
  - `app/ui/index.html`: la descrizione per-foto viene propagata allo slot che usa quell'immagine e **segue il cambio foto** con le frecce ‹ › — prima restava quella della foto precedente;
  - `app/ui/index.html`: il dettaglio dell'item di libreria viene caricato anche quando ha una sola immagine (serviva per la descrizione per-foto);
  - `app/ui/index.html`: nuovo pulsante **✨ Descrivi** nello slot per le immagini caricate dal disco: la descrizione Vision entra nel prompt accanto al ruolo;
  - `app/ui/index.html`: badge **AI ✓** sulla miniatura della foto descritta, in Libreria;
  - `app/ui/index.html`: nuovo pulsante **Ripristina default prompt** nei Settings + `resetAIPrompts()`. Il config salvato su disco conserva i prompt di sistema vecchi, quindi i default aggiornati non si applicavano da soli a un utente già configurato;
  - `app/resource_library.py`: le immagini dell'item salvano il campo `description` (descrizione AI della singola foto) accanto a `filename` e `rel_path`;
  - `app/ai_client.py`: `enhance_text()` presenta il contesto in blocchi separati («Scene context» / «Text to improve») e usa 2000 token per un prompt completo contro 500 per un singolo campo;
  - `app/ai_client.py`: `describe_image()` comunica al vision model che la descrizione finisce verbatim nel prompt e che si deve descrivere solo ciò che è visibile;
  - `app/config.py`: i prompt di sistema di default ora impongono di non contraddire il contesto ricevuto, di preservare le 6 sezioni e i tag `<Picture N>` nel prompt completo, e di non inventare dettagli assenti dalla foto;
  - `app/main.py`: nuova rotta `GET /api/v1/ai/default-prompts` che espone i prompt di default per il ripristino;
  - `app/main.py`: il comportamento di `/api/v1/ai/test` (nessuna guardia AIMODE) è ora esplicitato: è la diagnostica usata per configurare il provider, quindi deve funzionare a modo disattivato;
  - `app/ui/static/i18n.json`: nuove chiavi `ai.enhance_prompt`, `ai.reset_prompts`, `media.describe_ai` (IT/EN);
  - `app/ui/static/design-system.css`: stili per il badge `AI ✓` delle foto descritte e per il pulsante «Descrivi» nello slot;
  - `tests/test_ai_integration.py`: nuovo file con 12 regressioni — il contesto arriva all'AI, il vision model riceve il ruolo, il prompt completo ottiene più token, le 4 endpoint di contenuto rifiutano le chiamate con AIMODE disattivato mentre la diagnostica resta disponibile, i prompt di sistema impongono la fedeltà al contesto, l'endpoint dei default espone le istruzioni correnti;
  - `tests/test_ai_ui.js`: nuovo file con 58 regressioni — il contesto contiene scena, setting, azione, dialogo e descrizioni delle immagini; il pulsante «Migliora prompt» esiste ed è cablato; la descrizione Vision finisce **misurata sul codice reale** nel prompt composto; il reset dei prompt di sistema è disponibile; badge e stili dedicati;
  - `docs/guide/settings.md`, `docs/guide/library.md`, `docs/guide/studio.md`: sezioni su AIMODE, descrizioni per-foto in Libreria e pulsanti AI del prompt composto.

- Step 114: review di sicurezza e qualità su export/import progetti, splash desktop e flusso di caricamento. Corretti i casi in cui l'utente restava bloccato o vedeva dati incoerenti.
  - `app/ui/index.html`: nuovo dialog di naming del progetto (`#name-modal`), fuori da `#view-studio` e quindi raggiungibile da Studio, Progetti e Storico. Prima il box per il nome esisteva solo nello Studio: dal Storico la richiesta di conferma terminava con un avviso («assegna un nome nella barra in alto») senza alcun modo per completare l'operazione. Il dialog restituisce il nome inserito e il flusso di caricamento riprende automaticamente;
  - `app/ui/index.html`: `api()` non riusa più il body della risposta: `text()`/`json()` e `blob()` ora usano promise separati. In precedenza l'export .zip poteva fallire con «body has already been consumed» perché la risposta veniva letta come testo e poi come blob;
  - `app/ui/index.html`: `openProject()` chiede conferma prima di sovrascrivere un progetto con modifiche non salvate, come già faceva `loadJob()`. L'importazione di un archivio non chiede la conferma (l'utente ha già scelto di importare);
  - `app/desktop.py`: lo splash desktop è servito via HTTP (`/splash`) invece che con `NavigateToString`. L'origine `about:blank` non può leggere `localStorage`, quindi il tema e la lingua salvati dall'utente non venivano applicati e lo splash restava sempre scuro;
  - `app/desktop.py`: splash e menu adottano i token tipografici e di ombra del design system (`--fs-2xs`…`--fs-xl`, `--shadow-glow`, `--accent-cyan-soft`), con variante chiara completa e animazioni ridotte già rispettate;
  - `app/projects.py`: l'export esclude i file nascosti e di sistema (`.gitignore`, `Thumbs.db`, `desktop.ini`, `.DS_Store`) che non fanno parte del progetto;
  - `app/projects.py`: l'import normalizza gli archivi legacy (`ref_images` con immagini inline) nel formato `assets`, ricostruisce lo `slot` mancante e converte le immagini inline in file sotto `assets/`. Senza questa normalizzazione le reference tornavano sugli slot sbagliati al reload e il selettore della libreria mostrava la categoria sbagliata (scene al posto di props);
  - `app/main.py`: nuova rotta `GET /splash` che espone la splash desktop sulla stessa origine del menu;
  - `app/ui/static/i18n.json`: rimosse 89 chiavi non più referenziate (deadweight); il messaggio `projects.name_required` non rimanda più alla barra in alto ma al dialog di naming; nuove chiavi `projects.name_modal_title` e `projects.name_modal_hint`;
  - `app/ui/static/i18n.json` / `app/ui/index.html`: il titolo del pannello step 4 ora è «4 · Parametri», coerente con lo stepper;
  - `docs/RULES.md`: il riferimento al profilo qualità punta al passo 4 (Parametri), non al vecchio passo 1;
  - `tests/test_history_ui.js`: regressioni 34.x (dialog di naming, conferma su progetto dirty, import senza conferma) e 35.x (ogni chiave i18n referenziata nel markup esiste nel dizionario); aggiornati i test 28.2 e 33.6 al nuovo comportamento;
  - `tests/test_project_export.py`: nuove regressioni per l'esclusione dei file di sistema e per il ripristino degli slot negli archivi legacy;
  - `tests/test_desktop_splash.py`: nuove regressioni per la rotta `/splash` e per il caricamento della finestra via URL;
  - `tests/test_dialog_and_api_ui.js`: nuovo file con 18 regressioni eseguite sul codice reale estratto dal markup — 13 scenari del dialog di naming (apertura, trim, annullamento, nome vuoto con notifica, precompilazione, richieste concorrenti, Enter, backdrop, X) e 5 sulla lettura monouso del body in `api()` (`json()`/`text()`/`blob()` non si consumano a vicenda).

- Step 113: documentazione utente completa con screenshot (tema chiaro), sito di documentazione navigabile e pannello di guida in-app.
  - `docs/guide/`: nuove pagine per sezione con screenshot — `index.md` (panoramica), `studio.md` (flusso 6 step), `projects.md`, `library.md`, `history.md`, `settings.md`;
  - `docs/UI/screenshots/`: 16 screenshot in tema chiaro (boot overlay, Studio step 1-6, Progetti, Libreria, Storico, Configurazione, help modal);
  - `mkdocs.yml`: nav aggiornata con la sotto-sezione «Guida utente» che punta alle nuove pagine;
  - `docs/USER_GUIDE.md`: aggiornato al flusso a 6 step (prima 5), al banner rosso dei blocchi, alle azioni dello storico (Ricarica→Review, Esegui senza cambio schermata) e alla conferma sul progetto non salvato;
  - `docs/index.md`: collegamenti alle guide per sezione;
  - `app/ui/index.html`: pannello di guida in-app (`#help-modal`) con il flusso in 6 passaggi, le 5 viste e i suggerimenti; bottone «?» nell'header; chiusura con Escape e click sul backdrop; link alla documentazione completa;
  - `app/ui/static/i18n.json`: 31 nuove chiavi `help.*` (IT/EN);
  - `tests/test_history_ui.js`: regressioni 33.x (bottone help, modal, 6 step, 5 viste, Escape, backdrop, chiavi i18n).

- Step 112: nello Storico «Esegui» ora resta sulla schermata storico, «Carica» chiede conferma se il progetto corrente non è salvato e atterra su Review, l'esportazione .zip chiede dove salvare il file.
  - `app/ui/index.html`: `rerunJob()` non cambia più schermata — il job rieseguito viene accodato e la lista storico si aggiorna restando sulla vista corrente;
  - `app/ui/index.html`: `loadJob()` chiede conferma con `projects.confirm_overwrite` quando `state.projectDirty` è vero; rispondendo sì salva il progetto prima di caricare il job, rispondendo no carica comunque;
  - `app/ui/index.html`: `loadJob()` atterra sullo step 6 (Review e conferma) invece che sullo step 5 (Stile);
  - `app/ui/index.html`: `saveCurrentProject()` restituisce `true` (salvato), `false` (fallito) o `'needs-name'` (manca il nome): in quest'ultimo caso il caricamento viene interrotto con un avviso invece di sovrascrivere il progetto;
  - `app/ui/index.html`: l'export .zip usa la File System Access API (`showSaveFilePicker`) per chiedere il percorso di destinazione, con `suggestedName` `mmh3s-<progetto>.zip` e filtro `application/zip`; l'annullamento dell'utente non genera errori e il download classico con `<a download>` resta come ripiego per i browser senza API;
  - `app/ui/static/i18n.json`: nuove chiavi `projects.confirm_overwrite`, `projects.save_failed`, `projects.name_required` (IT/EN);
  - `tests/test_history_ui.js`: regressioni 31.x (rerun senza cambio schermata, conferma sul progetto non salvato, arrivo su Review, ritorni di `saveCurrentProject`) e 32.x (export con picker, gestione annullamento, fallback download).

- Step 111: l'app appariva vuota per qualche secondo dopo il caricamento e la schermata di avvio non era allineata al design system. L'overlay di bootstrap ora copre l'intera UI finché i dati non sono pronti, i caricamenti partono in parallelo e la splash desktop usa gli stessi token del design system.
  - `app/ui/index.html`: aggiunto overlay `#boot-overlay` nel body (prima di `.app-shell`) con logo, titolo, versione, barra di avanzamento e stato; l'overlay è rimosso dal DOM solo dopo che tutti i dati sono caricati e la UI è renderizzata;
  - `app/ui/index.html`: `init()` ora usa `Promise.all` per avviare i 9 caricamenti in parallelo invece di await seriali; ogni passo passa da `bootStep()` che gestisce l'avanzamento e gli errori senza bloccare gli altri;
  - `app/ui/index.html`: `bootDone()` e `bootFail()` gestiscono rispettivamente la chiusura e l'errore dell'overlay; `init().catch(bootFail)` garantisce che l'app non resti bloccata dietro l'overlay;
  - `app/ui/static/i18n.json`: nuove chiavi `boot.loading`, `boot.ready` e `boot.failed` (IT/EN);
  - `app/desktop.py`: `SPLASH_CSS` estratto come stringa condivisa; `SPLASH_HTML` e `MENU_HTML` usano gli stessi token del design system (`--bg-canvas`, `--bg-surface-1`, `--text-primary`, ecc.) invece di colori hardcoded; aggiunto il supporto al tema chiaro (`[data-theme="light"]`); il menu traduce ora anche il pulsante «Gestione Avatar / Oggetti» in inglese; il testo del menu elenca i 6 step reali (Tier, Immagini, Modificatori, Parametri, Stile, Review);
  - `app/desktop.py`: `background_color` della finestra desktop aggiornato a `#0e121a` (coerente con `--bg-canvas`);
  - `tests/test_boot_ui.js`: nuovo file con 46 regressioni (overlay presente e visibile durante il caricamento, barra di avanzamento, parallelizzazione, gestione errori, chiavi i18n, stile allineato ai token, nessun colore hardcoded, reduced-motion);
  - `tests/test_desktop_splash.py`: nuovo file con 8 regressioni Python (CSS valido, token presenti, nessuna graffa doppia, tema light, testo 6 step, traduzione completa, reduced-motion).

- Step 110: nel template «Soggetto + Ambiente» i selettori della libreria proponevano la categoria sbagliata: lo slot *scene* offriva gli oggetti (*props*) e lo slot *secondary prop* offriva le scene (*scenes*). La causa era il riordino delle reference per priorità di ruolo: `submitGeneration()` invia le immagini nell'ordine `character, prop, scene` (ordine in cui il motore le numera come `<Picture N>`) e salvava `ref_roles` in quell'ordine, ma il reload li ripristinava posizionalmente. I ruoli finivano quindi sugli slot sbagliati rispetto alla semantica del tier.
  - `app/ui/index.html`: `submitGeneration()` salva anche `ref_slots`, l'indice dello slot di origine di ogni reference; `loadJob()` usa questi indici per ricollocare le immagini e i ruoli nel loro slot (i job storici senza `ref_slots` mantengono il ripristino posizionale);
  - `app/ui/index.html`: `saveCurrentProject()` invia lo slot di origine di ogni reference e `openProject()` ricostruisce la griglia e la mappa ruoli usando quello slot, invece dell'indice compatto della lista salvata (gli slot vuoti non vengono salvati e spostavano i ruoli);
  - `app/ui/index.html`: `h3ApplyTierDefinition()` riallinea i ruoli ai nuovi slot: se il ruolo precedente non è più ammesso dallo slot (per esempio un `character` rimasto da un tier che lo aveva in terza posizione) si torna al default del tier. I default applicati da un tier precedente non ereditano al tier successivo: i ruoli scelti esplicitamente dall'utente sono tenuti separati in `state.pb.userRoles`;
  - `app/ui/index.html`: `h3SlotRoleOptions()` non ripete più le opzioni di ruolo (`animal` e `vehicle` mappano entrambe su `prop`);
  - `app/projects.py`: `save_project()` conserva lo slot di origine nell'asset salvato (`slot`), con fallback all'indice compatto per i progetti privi del campo;
  - `tests/test_media_slots_ui.js`: regressioni 31.x-35.x (slot di origine, abbinamento libreria per tutti gli 11 template, riallineamento dei ruoli, opzioni univoche, non ereditanza dei default fra tier);
  - `tests/test_history_ui.js`: regressioni 21.8.x aggiornate al ripristino basato su `ref_slots`;
  - `tests/test_project_export.py`: regressioni sullo slot di origine degli asset e sul fallback dei progetti vecchi.

- Step 109: l'esportazione `.zip` dei progetti non produceva alcun effetto. `api()` leggeva subito il body della risposta con `resp.text()`; la chiamata successiva a `resp.blob()` rilanciava quindi «body stream already read» e l'eccezione non gestita non mostrava nulla all'utente. Ora il body viene letto in modo lazy (una sola promise, riusata fra `json()` e `text()`), così `blob()` funziona.
  - `app/ui/index.html`: `api()` differisce la lettura del body; il handler di esportazione è protetto da `try/catch`, disabilita il bottone durante il download, segnala gli errori con una notifica e usa il nome file restituito dal server (`Content-Disposition`);
  - `app/ui/index.html`: introdotto `tOr()`, che fornisce un fallback reale quando una chiave i18n non esiste (`t()` restituisce la chiave stessa);
  - `app/ui/static/i18n.json`: nuove chiavi `projects.exporting`, `projects.export_empty` e `projects.export_failed` (IT/EN);
  - `tests/test_history_ui.js`: regressioni 27.6-27.8 e 28.x sulla lettura lazy del body e sulla robustezza dell'handler di esportazione.

- Step 109: motivo del blocco sempre visibile in alto. Quando non era possibile procedere al passo successivo per un campo mancante o non confermato, il pulsante «Avanti» restava semplicemente disabilitato senza spiegare il perché. Ora un banner rosso, collocato tra la barra dei passaggi e i pannelli, riporta il motivo del blocco e si aggiorna in tempo reale a ogni modifica.
  - `app/ui/index.html`: aggiunti `#step-blocker` (con `role="alert"` e `aria-live="assertive"`) e la funzione `h3StepBlockerReason()`, che calcola il motivo per ciascun passo: tier non selezionato, slot obbligatori mancanti (con i nomi dei slot), M1 che richiede più reference, modello o durata mancanti, dialogo assente, immagini assenti e generazione in corso;
  - `app/ui/index.html`: `h3AllowNoImg()` centralizza la regola «generazione senza immagini», prima duplicata e divergente fra la UI e `submitGeneration()`: il pulsante di generazione non si abilitava più su un invio che il motore avrebbe rifiutato;
  - `app/ui/static/design-system.css`: stili del banner (bordo rosso, sfondo tenue, testo in `--status-danger`);
  - `app/ui/static/i18n.json`: nuovo blocco `blocker.*` con i motivi del blocco (IT/EN);
  - `tests/test_media_slots_ui.js`: regressioni 29.x-30.x che verificano la comparsa e la scomparsa del banner in tempo reale e la regola condivisa `h3AllowNoImg()`.

### Risolto — 2026-12-15

- Step 108: dropdown categoria dei selettori libreria — personaggio e scena scambiati. Nei selettori dello Step 2 il filtro della libreria (avatar / scene / props) dipende dal ruolo associato allo slot (`state.pb.roles[idx]`): dopo il caricamento di un task dallo Storico o di un progetto salvato la mappa ruoli non era allineata alle immagini caricate, quindi il dropdown proponeva la categoria sbagliata (tipicamente Personaggio al posto di Scena). Cause e correzioni:
  - `app/ui/index.html`: `submitGeneration()` salva nel job i ruoli nell'ordine effettivo di invio (`ref_roles`, lo stesso ordine prioritario usato da `h3OrderedRefs`) e `loadJob()` li ripristina, ricostruendo la corrispondenza slot → ruolo → categoria;
  - `app/ui/index.html`: `openProject()` ricostruisce la mappa ruoli dagli asset del progetto (ruolo salvato per immagine) e applica la definizione del tier per completare gli slot vuoti, preservando template e slot extra del progetto;
  - `app/ui/index.html`: il selettore della libreria inizializza il ruolo dello slot con il default del tier quando l'immagine viene scelta da libreria (prima restava vuoto e il salvataggio degradava tutto a «character»);
  - `tests/test_media_slots_ui.js`: nuove regressioni 27.x-28.x che riproducono il flusso «riordino ruoli → invio → reload» e verificano che lo slot personaggio mostri la categoria `avatars` e lo slot scena la categoria `scenes`;
  - `tests/test_history_ui.js`: nuove regressioni 21.8.x sulla persistenza e il ripristino dei ruoli.

### Modificato — 2026-12-15

- Step 107: Review ricostruita attorno al diagramma di flusso e generazione diretta dallo Step 6:
  - `app/ui/index.html`: il pannello «Diagramma del flusso» (schema visivo con le fasi Input → Regia → Modificatori → Avatar & Titoli → Qualità → Output) è subito sotto i pulsanti di navigazione ed è sempre visibile in Review; le immagini di riferimento entrano come blocchi singoli collegati al blocco Input, e dialogo, titoli, descrizione azione e testo su schermo entrano come blocchi feeder verso la fase di destinazione; aggiunti al diagramma i dati mancanti (motore Ref2VA/FL2VA risolto e numero di LoRA Enhancer attive); rimossi il vecchio riepilogo a card 1-4 e le anteprime fotografiche duplicate (i dati sono nel diagramma); il prompt composto è in un pannello dedicato sotto il diagramma, con contatore caratteri;
  - `app/ui/index.html`: il pulsante dello Step 6 diventa «▶ Esegui generazione» e lancia direttamente il job con la stessa logica di abilitazione del pulsante di generazione;
  - `app/ui/static/design-system.css`: stili dei blocchi feeder (fan-in) con connettore verso il blocco di destinazione e del pannello prompt dedicato;
  - `app/ui/static/i18n.json`: chiavi `gen.execute`, `params.arch`, `params.enhancers` (IT/EN); rimosse le chiavi non più usate (`steps.6.next_generate`, `review.mermaid_hint`, `review.mermaid_auto`, `gen.ready_title`);
  - `tests/test_history_ui.js` e `tests/test_media_slots_ui.js`: regressioni aggiornate su struttura della Review, feeder, pannello prompt, generazione dallo Step 6 e nuove chiavi i18n.

### Risolto — 2026-12-15

- Step 108: esportazione `.zip` dei progetti non funzionante. Il pulsante «Esporta .zip» era un link `<a href>` che non poteva inviare l'intestazione `X-API-Key`: con una API key configurata la richiesta terminava con errore 401 e nessun file veniva scaricato. Ora l'esportazione passa dalla chiamata API autenticata (che restituisce il `Content-Disposition` con il nome file) e il download avviene come blob. Il file esportato si chiama `mmh3s-<nome-progetto>.zip` (prima `<slug>.h3proj.zip`).
  - `app/ui/index.html`: `api()` espone il metodo `blob()`, il pulsante di esportazione diventa un bottone con handler dedicato e mostra una notifica di conferma;
  - `app/projects.py`: `export_zip()` restituisce `mmh3s-<slug>.zip`; aggiornate le docstring di modulo e metodi;
  - `app/ui/static/i18n.json`: nuova chiave `projects.exported_ok` (IT/EN);
  - `tests/test_project_export.py`: nuovi test backend su nome file, contenuto dell'archivio e round-trip export → import con conservazione di ruoli e asset;
  - `tests/test_history_ui.js`: nuove regressioni 27.x sulla chiamata API autenticata e sul nome file.

### Modificato — 2026-12-15

- Step 108: workflow a 6 step — lo Step 7 «Generazione» è stato rimosso. Con la generazione lanciata direttamente dallo Step 6, il pannello del Step 7 duplicava il monitoraggio già presente nel pannello a destra (stato del job, avanzamento, output video e coda) e mostrava un riepilogo della definizione del job ormai ridondante con il diagramma di flusso della Review. Il workflow ora è composto da 6 step e l'avvio del job lascia l'utente sulla Review, con l'avanzamento monitorato a destra.
  - `app/ui/index.html`: rimossi il pannello `#step7`, la funzione `renderJobDefinition()`, il tasto «Nuovo job» (la funzione `resetStudioNew()` resta raggiungibile dai pulsanti «Nuovo» della barra progetto e dell'archivio) e i riferimenti residui a `btn-generate` / `btn-generate-side`; `submitGeneration()` e `rerunJob()` restano sullo Step 6 con `maxStep=6`; il navigatore step elenca 6 tappe e i limiti di navigazione (`step<6`) sono stati allineati;
  - `app/ui/static/design-system.css`: rimossi gli stili di `.jobdef-card`, `.jobdef-*`, `.generation-callout`, `.flow-summary` e `.flow-node-*`, non più usati dal markup;
  - `app/ui/static/i18n.json`: rimossa la sezione `steps.7` e le chiavi `gen.title`, `gen.queued_title`, `gen.new`, `gen.cta_hint`, `gen.note` e l'intero blocco `jobdef.*`; `steps.6` ora è «Review e conferma»;
  - `tests/test_history_ui.js`: regressioni aggiornate al workflow a 6 step e nuove verifiche sull'assenza dei residui dello Step 7.

### Modificato — 2026-12-15

- Step 106: tipografia unificata — scala unica, font coerente e zoom testo a 5 livelli:
  - `app/ui/static/design-system.css`: introdotta la scala tipografica a 7 step (`--fs-2xs` 10px, `--fs-xs` 11px, `--fs-sm` 12px, `--fs-md` 13px, `--fs-lg` 14.5px, `--fs-xl` 17px, `--fs-2xl` 21px), tutti moltiplicati da `--fs-scale`; ogni dichiarazione `font-size` del CSS e del markup (incluse quelle generate via JS) ora usa i token, quindi il pulsante di zoom testo scala uniformemente tutta l'interfaccia; i controlli (`button, input, select, textarea`) ereditano la famiglia del documento e tutte le famiglie monospace sono unificate su `var(--font-mono)`;
  - `app/ui/index.html`: `.app-shell` usa `var(--font-sans)`; il gruppo di zoom testo nell'header passa da 3 a 5 livelli (`XS, S, M, L, XL` → scala 0.85 / 1 / 1.15 / 1.3 / 1.5) con etichette e aria-label IT/EN;
  - `app/ui/static/i18n.json`: chiavi `top.font_xs` e `top.font_xl` (IT/EN);
  - `tests/test_history_ui.js`: regressioni 25.x su token della scala, assenza di dimensioni font esplicite residue, 5 livelli di zoom, ereditarietà del font e assenza di famiglie mono hardcoded.

### Modificato — 2026-12-15

- Step 105: superfici curate — tema scuro più leggibile, card con ombra e micro-interazioni, stepper più evidente:
  - `app/ui/static/design-system.css`: tema scuro schiarito (`--bg-canvas` #090b10 → #0e121a, superfici e bordi leggermente più chiari, gutter editor più leggibile, `theme-color` allineato); nuovo token `--shadow-card-hover` per entrambi i temi; le card del workflow (tier, slot immagini, modificatori, preset qualità, definizione job) hanno ombra leggera, transizione e sollevamento al passaggio del mouse, con anello d'accento sulle selezioni; i pulsanti hanno micro-interazione hover/active (translateY) oltre a filter/background; lo stepper evidenzia il passo corrente (nome in accento) e i passaggi completati (nome pieno, puntino verde già presente) con ingrandimento del puntino all'hover;
  - `app/ui/index.html`: `renderStepper()` espone `data-state` sul pulsante del passo (done/current/pending) per la nuova evidenza CSS.

### Risolto — 2026-12-15

- Step 104: nuovo progetto — Step 2 Immagini bloccato. In un progetto nuovo, dopo la scelta del tier, lo Step 2 mostrava il titolo con area slot vuota e i pulsanti di navigazione nello stato precedente: la costruzione dell'anteprima `<img>` era uscita dal ramo condizionale dello slot pieno (regressione introdotta dalla navigazione tra le foto di libreria), quindi `renderMediaSlots()` lanciava `Cannot read properties of undefined (reading 'preview')` sul primo slot vuoto e non popolava mai `#media-slots`; con un progetto caricato (slot pieni) il difetto non si manifestava. L'anteprima è ora costruita solo quando lo slot contiene un'immagine.
- `tests/test_media_slots_ui.js`: nuovo test di regressione headless che esegue l'app con un mock DOM minimo e riproduce il flusso «nuovo progetto» per ogni tier di `app/data/prompt_library.json`: nessuna eccezione nella selezione e nello Step 2, slot vuoti con pulsante «Aggiungi immagine», `s2-next` correttamente disabilitato/abilitato, anteprima e frecce/contatore per le risorse di libreria con più foto, slot vuoti intermedi tollerati.

### Modificato — 2026-12-15

- Step 103: wizard più leggibile — selezione del tier sempre visibile, navigazione in alto e anteprime da libreria navigabili:
  - `app/ui/index.html`: la barra di navigazione «← Indietro / Avanti →» di tutti e 7 gli step è spostata in alto (subito dopo titolo e descrizione), dove era in fondo e quindi non visibile senza scorrere; il pulsante dello Step 3 ora dice «Avanti → Parametri»;
  - `app/ui/index.html`: nello Step 1 la categoria (accordion) che contiene il tier selezionato resta aperta dopo la scelta, l'handler `toggle` ignora i dettagli ormai sostituiti nel DOM (`isConnected`) e la selezione viene mostrata in una barra sempre visibile con nome del tier;
  - `app/ui/index.html`: nello Step 2, quando una risorsa di libreria (personaggio, foto o scena) contiene più foto, l'anteprima mostra una freccia a destra (e una a sinistra) per passare alla foto successiva o precedente, con contatore `n/totale`; la foto selezionata è quella inviata al motore come riferimento;
  - `app/ui/index.html`: nello Step 3 il budget di inquadratura e durata (M4) è spostato in cima alla griglia dei modificatori e spiegato con una riga dedicata; nella card «Ancoraggio temporale (keyframe)» (M1) è evidenziato che i flussi sono progettati per il Ref2VA puro, cioè con «Comportamento Motore» su Ref2VA come da impostazione predefinita;
  - `app/ui/index.html`: nello Step 4 «Qualità & Velocità» è proposta come serie di card a tutta larghezza con icone SVG (Bozza, Bilanciato, Alta Qualità, Cinema Master, Personalizzato) al posto del menu a tendina; il formato 9:16 / 16:9 / 1:1 mostra l'icona del formato; la durata è riportata in una card elegante non modificabile, con l'indicazione che è quella definita nello Step 3 · Modificatori; il banner delle LoRA Enhancer chiarisce che sono ottimizzazioni non testate, da sperimentare e verificare;
  - `app/ui/static/design-system.css`: stili della barra «tier selezionato», della navigazione in alto, dei controlli sovrapposti all'anteprima (frecce e contatore foto), delle note in evidenza del Step 3 (budget M4 e nota Ref2VA), delle card «Qualità & Velocità» con icone, delle icone formato e della card durata non modificabile;
  - `app/ui/static/i18n.json`: chiavi `tier.selected_label`, `media.lib_next`, `media.lib_prev`, `modifier.m4_intro`, `modifier.ref2va_note`, `params.quality_*`, `params.duration_from_modifiers` (IT/EN), label `steps.3.next_quality` aggiornata a «Avanti → Parametri / Next → Parameters» e warning enhancer riformulato;
  - `tests/test_history_ui.js`: regressioni 21.x/22.x/23.x/24.x su posizione della navigazione nei 7 pannelli, barra del tier selezionato, apertura della categoria, navigazione tra le foto di libreria, ordine dei modificatori, card qualità con icone, durata non modificabile e nuove chiavi i18n.

### Modificato — 2026-12-14

- Step 101: storico job duraturo con data/ora creazione e fine, associazione progetto e azione contestuale sugli stati:
  - `app/job_queue.py`: tabella `jobs` con colonne `created_at`, `updated_at`, `finished_at`, `project_id`, `project_name`; `create_job` preserva `created_at` originale su ricreazione; `update_job` fissa `finished_at` solo alla prima transizione terminale (`completed`, `failed`, `cancelled`, `interrupted`) senza sovrascriverla; migrazione additiva `ALTER TABLE jobs ADD COLUMN` per `project_id`, `project_name`, `finished_at` sui database preesistenti, in modalità WAL con `busy_timeout`;
  - `app/main.py`: `_set_finished_at()` valorizza `finished_at` solo se assente; `_resolve_project_snapshot()` risolve il progetto attivo al lancio e conserva uno snapshot del nome (`project_name`, max 120 caratteri) con fallback validato se il progetto è stato eliminato; `DELETE /api/v1/jobs/{job_id}` annulla (`cancelled`) i job `queued`/`running` conservando il record ed elimina definitivamente i job in stati terminali;
  - `app/ui/index.html`: `formatHistoryDateTime()` visualizza data/ora creazione e fine in italiano/inglese (`toLocaleString`); `historyActionForStatus()` restituisce azione `cancel` (⊗) per `queued`/`running` e `delete` (×) per stati terminali, con conferma esplicita; tabella storico con colonne data creazione, data fine e progetto;
  - `tests/test_job_history.py`: test di migrazione additiva, preservazione progetto e `finished_at`, snapshot progetto con fallback, cancel vs delete, rerun preserva associazione progetto;
  - `tests/test_history_ui.js`: 14 check su formattazione date/ora IT/EN, etichetta progetto, azione contestuale cancel/delete e chiavi i18n `history.*`.

### Risolto — 2026-12-14

- Step 102: batch frontend completato e verificato — video muto per impostazione predefinita, icona cestino sulle azioni distruttive, tempo di elaborazione nello storico e workflow a 7 step:
  - `app/ui/index.html`: player `<video>` con `muted` di default e controllo mute/unmute; icona cestino sulle azioni distruttive con conferma esplicita; storico con colonne creazione, fine, progetto, durata video e tempo di elaborazione (`finished_at − started_at`, tempo in coda escluso); workflow separato in Step 5 Stile, Step 6 Review e Step 7 Generazione;
  - `app/ui/static/design-system.css`: stili per player muto, icona cestino e banner warning;
  - `app/ui/static/i18n.json`: chiavi IT/EN per workflow a 7 step, warning e colonne storico;
  - `tests/test_history_ui.js`: verifiche su date/ora, progetto, azioni cancel/delete, calcolo del tempo di elaborazione, chiavi i18n e regressione DOM: i sette pannelli sono fratelli dentro `#step-panels` e il monitor è figlio diretto di `#view-studio`, così occupa correttamente la colonna destra;
  - `tests/test_video_player.js`: verifiche su mutedness, assenza autoplay, toggle audio e idempotenza del render.
- Corretto il markup introdotto dallo split dello Step 4: la chiusura del pannello `#step4` era incompleta e annidava gli step 5–7, spostando il pannello di monitoraggio fuori dalla seconda colonna della griglia Studio.
- Corretti i difetti residui dello split in 7 step emersi dal collaudo:
  - il `<select id="f-light">` conteneva il `<span id="light-hint">`: markup non valido che il parser scartava, con perdita dell'indicatore di luce bloccata; il suggerimento è tornato sibling del select;
  - la colonna destra sticky era agganciata a `.grid-2>div:last-child` mentre il monitor è un `<aside>`: ora la regola punta a `.grid-2>aside:last-child` come da `docs/UI` §4;
  - il pulsante «Avanti → Stile» era bloccato quando il tier richiede un dialogo, ma i campi del dialogo si trovano nello Step 5: il blocco spostato sul pulsante «Avanti → Review» per evitare il dead-lock sui tier avatar parlante;
  - i campi liberi (durata, step, modello, seed, ecc.) venivano sincronizzati solo nello Step 5 e restavano scollegati nello Step 4;
  - `loadJob()` e `openProject()` riportavano il workflow allo Step 4: ora l'atterraggio è sullo Step 5 (Stile) con Review raggiungibile, come nel workflow a 6 step;
  - il bottone mute del player usava `onclick="toggleVideoMute(this)"`, non risolvibile perché lo script è una IIFE: il pulsante è ora agganciato in JavaScript e i label sono tradotti (IT/EN);
  - il banner di compatibilità enhancer è mostrato solo con enhancer attivi e il warning NSFW, iniettato dinamicamente, è tradotto con `t()` (`data-i18n` non viene applicato all'HTML creato a runtime);
  - lo storico non applica più `deleteJob()` alle azioni sconosciute: ogni `data-act` è gestito esplicitamente;
  - rimosse le chiavi i18n root `action`/`confirm`, non referenziate da nessun elemento.
- `tests/test_history_ui.js`: aggiunte le regressioni 19.x/20.x su markup del select luce, colonna sticky, gate del pulsante di avanzamento, sincronizzazione dei campi, navigazione dopo reload/apertura progetto, aggancio del mute, banner condizionali e chiavi i18n.
- `tests/test_video_player.js`: il mock riflette il markup reale (`<video>` dentro `.video-inner`) e verifica che il bottone mute sia agganciato programmaticamente e privo di handler inline.

### Risolto — 2026-12-13

- Step 100: consolidato l'hardening del runtime MiniMax H3 prima del prossimo avvio operativo:
  - centralizzate le connessioni SQLite con `busy_timeout` e timeout esplicito, aggiungendo checkpoint di annullamento del job che ne preservano lo stato persistito;
  - verificati nel smoke test anche i nodi `MiniMaxH3ImageToVideo` e `VAEDecodeTiled`, ripuliti gli slot modello legacy e disabilitato il preload non supportato dal protocollo `/prompt`;
  - terminato il processo del motore anche in caso di timeout di avvio, impedendo processi ComfyUI orfani;
  - reso robusti il profilo modello e gli override H3 vuoti nel workflow builder, allineato `ModelPreviewOverrideKJ` all'input `tiny_vae` dello schema KJNodes reale e aggiornata la selezione testuale/troncamento nello Storico;
  - allineata `config.json` ai profili, ai tier VRAM e agli slot correnti, mantenendo le credenziali locali fuori dal commit.

### Risolto — 2026-12-12

- Step 77: applicati i fix dell'audit tecnico su `app/workflow_builder.py` (B2–B15 e hardening):
  - centralizzata la risoluzione `video_vae_mode`/`video_vae_path` al Passo 3 (`int8` default su `6gb`/`8gb` e su `16gb` draft/balanced, `fp16` su `16gb` hq/cinema), eliminando l'override precoce del Passo 0 e castando `vram = float(vram)`;
  - attivato `VAEDecodeTiled` su `6gb`/`8gb` indipendentemente da `qpreset` e su `16gb` con `target_frames > 243`;
  - regex word-boundary (`\b...\b`) per `trigger_word` (es. `DY`) e `HMPenis` (`front`/`back`/`side`);
  - priorità `turbo_spec` su `assets.turbo_lora` in Custom 4-step, fallback sicuro a `20` step (`res_multistep/simple`) se NF4 disattiva la Turbo LoRA, e rimozione nodi `145/146/141` se nessuna Turbo LoRA è su disco;
  - `arch_mode="auto"` con 0 immagini ora instrada su `fl2va` (`MiniMaxH3ImageToVideo`), `ImageScale` (`lanczos`, `crop="center"`) su max 2 frame, pulizia chiavi `ref_images.*` residue, hard-cap a `362` frame, verifica `taeh3.safetensors` per `ModelPreviewOverrideKJ`, e rispetto esplicito di `overrides.h3_optimizations`.

### Modificato — 2026-12-12

- Step 74: refactoring completo selezione modelli, LoRA, Text Encoder e ottimizzazioni VRAM per fascia (`6gb`/`8gb`/`16gb`):
  - `app/config.py` e `config.json`: rinominato `fast` → `compact_w6a8`, rimossi `ultra` (NF4) e profili GGUF non supportati, aggiunto `fl2va_asset` per profilo, aggiunto slot `text_encoder_int4` (`minimaxH3INT4Convrot_qwen3vl32bInt4.safetensors`) e unificati i 3 tier VRAM (`6gb`, `8gb`, `16gb`).
  - `app/models_catalog.json` (v2.2): aggiornato `valid_frames` (`73..362`), rimossi TE GGUF Unsloth e `Abiray Q4_K_M`, allineati i preset per fascia, aggiunta `priority` e corretti trigger/strength delle Enhancer LoRA (`r34l1sm`, `perfe8ct`, `DY`, `hmmotion`, `pussy`, rimosso trigger obsoleto su `HMBreastsV2`, `anatomy_detail` a `0.50/0.40`, `camera_crossview` disabilitata in attesa pipeline V2V).
  - `app/workflow_builder.py` e `app/main.py`: unificato `effective_vram_gb`, selezione FL2VA legata al profilo, fail-safe 20 step se manca Turbo LoRA, ordinamento Enhancer per `priority`, override sampler/scheduler solo fuori da 4-step draft, `H3AIMDOResidencyLimiter` e `H3SparseAttention` per fascia/regime, `ImageScale` center-crop su FL2VA, `ref_image_size` (`match`/`max`) su Ref2VA, rispetto `text_encoder_mode`/`video_vae_mode` e tracciamento `warnings` in `_resolved`.
  - `app/ui/index.html`: `applySmartPreset` su `standard`, `#f-te-mode` (`nvfp4` | `int4_convrot`), disabilitazione `camera_crossview` e retrocompatibilità `loadJob`.

### Aggiunto — 2026-12-12

- Step 73: nuovo documento tecnico `docs/MODEL_SELECTION_TECH.md` per validazione esterna di modelli, Text Encoder, VAE, Turbo LoRA, enhancer LoRA, preset per fascia VRAM e costruzione del grafo ComfyUI (`app/workflow_builder.py`, `app/models_catalog.json`, `config.json`), con inventario dei file installati e 13 discrepanze/punti aperti (D1–D13) individuati leggendo il codice.

### Modificato — 2026-12-12

- Step 72: estesi i controlli di conferma alla chiusura (`_on_closing` in `app/desktop.py` e `h3CheckBeforeClose` / `beforeunload` in `app/ui/index.html`) per verificare lavori in coda/esecuzione (`/api/v1/queue`), download o task in background (`/api/v1/system/tasks`) e modifiche non salvate nello Studio/progetto (`state.projectDirty`).
- Step 71: sincronizzato il pannello `Workflow in esecuzione` (`state.activeJob`) con la coda lavori (`/api/v1/queue` e WebSocket `job_update` in `app/ui/index.html`): aggiunta `syncActiveJobFromQueue()` in `loadQueue()` e aggiornamento automatico al job `running` in `connectWS()`, così lo stato di generazione resta visibile e aggiornato anche su più lavori in coda, esecuzioni successive o ricaricamento pagina.
- Step 70: riallineato lo stile grafico del tab `Percorsi, Slot & Rete` (`#set-pane-paths` in `app/ui/index.html`) allo stile di `Hardware, Modelli & LoRA` con card numerate, header con azioni `.btn-sm` a destra, griglia `.big-selector-box` per directory/rete e griglia a schede leggibili per `.assets-list` e `.setup-list`.

### Risolto — 2026-12-12

- Step 69: risolti i crash CUDA/VRAM (`Fatal Python error: Aborted`, errori warp `nvlddmkm`) e il conseguente fallimento su `SaveVideo` (`avcodec_send_frame() returned 22` con frame neri o corrotti `NaN`/`Inf`):
  - riattivato DynamicVRAM AIMDO (`H3AIMDOResidencyLimiter`) rimuovendo i flag statici `--disable-dynamic-vram`, `--disable-async-offload`, `--disable-pinned-memory`, `--lowvram` (mantenendo `--disable-cuda-graphs`) e ripristinato il preset H3 del workflow originale in `app/config.py` (`vbar_residency="2 blocks"`, `qkv_streaming_mode="Auto"`, `kitchen_v_memory_mode="Lower VRAM (slower)"`, `chunk_rows=4096`, `video_attention_budget=0.15`, `denser_early_late_steps=True`);
  - impostate di default in `ComfyEngineSupervisor.start()` (`app/supervisor.py`) le variabili ambiente `TORCH_COMPILE_DISABLE=1` e `TORCHINDUCTOR_COMPILE_THREADS=0` come nello script originale `run_nvidia_gpu.bat`, oltre alla sincronizzazione automatica dei custom node bundled tramite `sync_bundled_custom_nodes` (`app/bootstrap_engine.py`);
  - tracciato il custom node `app/custom_nodes/h3_audio_fix/__init__.py` con chunking `av.AudioFifo` su `AudioStream.encode` e `[H3 Integrity Guard]` su `AudioStream.encode` / `VideoFromComponents.save_to` per rifiutare con errore esplicito i tensori non finiti (`NaN`/`±Inf`) prima della scrittura su disco;
  - esteso il trigger di riavvio pulito del motore in `queue_worker` (`app/main.py`) agli errori `h3 integrity guard` e `avcodec_send_frame`, e aggiunti il selettore `#e-h3-qkv` (`QKV Streaming Mode`) e i nuovi default DynamicVRAM in `app/ui/index.html`;
  - aggiunta la suite offline `tests/test_h3_audio_fix.py`.

### Aggiunto — 2026-12-12

- Step 68: arricchiti i dettagli Storico Job (`renderHistoryDetailHtml` in `app/ui/index.html`): aggiunta card dedicata *Enhancement & LoRA attivi*, persistenza completa dei parametri effettivi eseguiti da ComfyUI (`_resolved` in `app/main.py` con UNet, Text Encoder, VAE, Turbo LoRA, Sampler/Scheduler, Architettura, Frame, VRAM Opt e LoRA applicate con relativo peso), salvataggio/ripristino di `camera`, `lighting`, `music`, `video_vae_mode` e `text_encoder_mode`, miniature cliccabili delle reference (`staged_images`), azione/note extra, prompt completo espandibile con copia rapida e durata esecuzione.
- Step 67: aggiunta verifica payload/offset Safetensors e conteggio tensori GGUF in `validate_model_header` (`app/asset_manager.py`), nuovi endpoint `GET /api/v1/system/tasks` (con normalizzazione `slot_downloads` lista), `DELETE /api/v1/system/tasks/partial` e `POST /api/v1/models/verify` (`app/main.py`) con pulsante topbar `#btn-tasks-open`, badge attivo `#tasks-badge` e modale `#tasks-modal` per monitorare download in corso, file parziali su disco, coda motore e integrità modelli (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`).
- Step 66: corretto `_resolve_model_ref` in `app/workflow_builder.py` per restituire i percorsi relativi dei modelli/LoRA in sottocartella con separatore nativo OS (`os.sep` / `\\` su Windows al posto di `/` POSIX, risolvendo gli errori `Value not in list` su `UNETLoader 127` e `LoraLoaderModelOnly 201..204`), aggiunto vincolo `>= 3` reference su `arch_mode="auto"` (`app/workflow_builder.py`, `app/ui/index.html`) e test di regressione (`tests/test_graph_offline.py`).
- Step 65: riorganizzazione topbar in due gruppi (area lavoro `Studio | Progetti | Libreria | Storico` e area sistema unificata `Configurazione` con 5 sub-tab `hardware`/`engine`/`ai`/`paths`/`info` e alias retrocompatibili in `setTab` e `?mode=manage`), nuova vista dedicata `#view-projects` con ricerca live e gestione archivio, `#proj-bar` compatto nello Studio con allineamento di `#s6-new` a `resetStudioNew`, nota `#enhancer-prompt-note` allo Step 5, rimozione chiave duplicata in `app/ui/static/i18n.json` e fix switch `auto`/Turbo LoRA in `app/workflow_builder.py` (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `app/workflow_builder.py`).
- Step 64: catalogo modelli/LoRA verificato su Hugging Face (`app/models_catalog.json` v2.1), redesign pagina Setup con selettori grandi VRAM/RAM/NSFW, Wizard Step 4 semplificato (`#step4-advanced-wrap` nascosto se non `Personalizzato`), supporto duale `Ref2VA`/`FL2VA`, `MiniMaxH3HeadGroupQKV` automatico per GGUF e `h3_audio_fix` per PyAV/AAC (`app/asset_manager.py`, `app/main.py`, `app/workflow_builder.py`, `app/ui/index.html`, `app/ui/static/design-system.css`).

### Aggiunto — 2026-12-11

- Step 63: impostato `format: "mp4"` e `codec: "h264"` su `SaveVideo` (nodo 149) in `app/templates/h3_ref2va_api.json` per prevenire l'errore PyAV `avcodec_send_frame() returned 22` in fase di muxing finale.
- Step 62: stato elaborazione live in topbar, rimozione tasto generazione laterale, barra animata workflow, errori selezionabili e grafici CPU/GPU/Disco 1s (`app/telemetry.py`, `app/ui/index.html`, `app/ui/static/design-system.css`) — aggiunto campionamento `cpu_pct` e `disk_mbps` ogni 1s, stato `Elaborazione...`/`In coda...` animato in topbar, linea animata nel pannello workflow, `user-select: text` su `#job-error` e barre risorse CPU/GPU/Disco.
- Step 61: fix cambio lingua per barra progetti e dropdown ruoli immagini (`app/ui/index.html`) — aggiunti `renderProjectBar()` e `renderProjects()` in `setLang()`, e traduzione tramite `t('roles.' + id)` in `h3SlotRoleOptions()`.
- Step 60: console motore real-time spostata in popup modale accessibile dalla topbar (`app/ui/index.html`) — aggiunto pulsante `>_` accanto a VRAM/RAM nella barra superiore, modale scrollabile con selezione testo, copia log, pulisci e chiusura `×`, rimossa la card dalla vista Motore.
- Step 59: matrice di compatibilità modelli/VAE/LoRA verificata su `config.json` (`app/workflow_builder.py`, `app/ui/index.html`) — consentito `Lower VRAM (slower)` per `standard` (`int8_convrot`) e `fast` (`w6a8`), bloccato per `ultra` (`nf4`) e GGUF (`Q2_K`, `Q3_K`, `Q4_K`).
- Step 58: blocco combinazione incompatibile `kitchen_v_memory_mode = Lower VRAM (slower)` con modelli non-`fast` (`app/workflow_builder.py`, `app/ui/index.html`) — disabilitata in UI e forzata a `Standard` lato backend quando il modello selezionato non è `fast` (`w6a8`), prevenendo `ConvRotINT8BindingError`.
- Step 57: gestione release, verifica update GitHub, auto-aggiornamento, rilevamento hardware e scanner cartella modelli (`app/updater.py`, `app/hardware.py`, `app/main.py`, `app/ui/index.html`) — aggiunti endpoint `/api/v1/system/version`, `/api/v1/system/updates`, `/api/v1/system/updates/apply`, `/api/v1/system/updates/status`, `/api/v1/system/hardware` e `/api/v1/models/scan-folder`, con card UI per aggiornamento automatico e onboarding guidato su hardware e mappatura modelli portable/custom.
- Step 56: integrazione AI opzionale (`AIMODE`) con provider OpenAPI multipli, Vision/Enhance testi e diagramma Mermaid (`app/ai_client.py`, `app/config.py`, `app/main.py`, `app/ui/index.html`, `app/ui/static/design-system.css`) — aggiunta gestione provider OpenAI-compatible (endpoint, API key, modello chat e vision, prompt di sistema configurabili), pulsanti AI subordinati al flag `AIMODE` per descrizione foto da libreria, miglioramento testi/prompt e generazione del diagramma di flusso Mermaid in fase di review.
- Step 55: modalità stabilità GPU ≤ 8 GB VRAM (`config.json`, `app/ui/index.html`) —
  - Aggiunti a `engine.extra_cli_args` i flag di stabilità del `.bat` originale (`--disable-dynamic-vram`, `--disable-async-offload`, `--disable-pinned-memory`, `--disable-cuda-graphs`, `--lowvram`) e impostato `attention_backend: "default"`.
  - Aggiunto nella scheda **Motore** il selettore `#e-lowvram` (*Modalità stabilità 8 GB VRAM o inferiore*) con spiegazione esplicita.

- Step 54: tag espressivi dialogo, risoluzioni consigliate e scheduler `simple` (`config.json`, `app/config.py`, `app/ui/index.html`) —
  - Aggiunti pulsanti rapidi in `#speech-tags-bar` sopra `#f-speech` per inserire tag nativi (`<chuckle>`, `<sighs>`, `<inhale>`, `<exhale>`, `<emm>`, `<whisper></whisper>`), preservati da `h3SanitizeDialogue()`.
  - Aggiornate le opzioni di `#f-mp` con le risoluzioni consigliate (`0.2 ~512×288` fino a `0.98 ~1280×720`).
  - Impostato `scheduler: "simple"` come default (con `res_multistep`) e aggiunto selettore `#f-scheduler` (`simple` / `beta`) in Step 4.

- Step 53: fix sblocco coda dopo annullamento job `running` (`app/main.py`) —
  - Tracciato `CURRENT_EXEC_TASK` in `queue_worker()` e cancellato esplicitamente in `cancel_job()` dopo `interrupt_current_execution()`, evitando che `queue_worker()` resti bloccato su `ws.recv()` impedendo l'avvio dei job successivi in coda.

- Step 52: layout a 2 colonne per **Libreria** con filtro di ricerca in tempo reale (`app/ui/index.html`, `app/ui/static/design-system.css`) —
  - Colonna sinistra: form creazione/modifica risorsa (Avatar, Oggetto/Accessorio, Scena).
  - Colonna destra: barra di ricerca in tempo reale (`#lib-search`) per nome e descrizione con contatore (`#lib-count`) e griglia card.

- Step 50: selettore Text Encoder `NVFP4` / `GGUF Q2_K_M` (`app/asset_manager.py`, `app/ui/index.html`) —
  - Collegato automaticamente `qwen3vl_32b_minimax_h3-Q2_K_M.gguf` in `models_registry/text_encoders/` tramite `_sync_optional_variants()`.
  - Aggiunto selettore `#f-te-mode` in Step 4 (*Qwen3-VL NVFP4* vs *Qwen3-VL GGUF Q2_K_M*) e inoltro `text_encoder_path` in `submitGeneration()` verso `CLIPLoaderGGUF` in `app/workflow_builder.py`.

- Step 49: fix `AttributeError` su `taeh3.safetensors` con `--preview-method` (`app/supervisor.py`, `app/ui/index.html`) —
  - Impostato `--preview-method latent2rgb` al posto di `taesd` in `app/supervisor.py` e `#f-kj-preview` per evitare il crash `taesd.first_stage_model.show_progress_bar` su `taeh3.safetensors`.

- Step 48: conferme su azioni distruttive e chiusura con lavori attivi (`app/ui/index.html`, `app/desktop.py`, `app/ui/static/i18n.json`) —
  - Aggiunta conferma esplicita su annullamento lavoro in coda/esecuzione (`cancelJob`) e su eliminazione singolo job dallo storico (`deleteJob`).
  - Aggiunta protezione chiusura (`beforeunload` in browser + `window.events.closing` con `MessageBoxW` in PyWebView) quando ci sono lavori `running` o `queued`.

- Step 47: selezione/copia log motore e fix input `ModelPreviewOverrideKJ` (`app/ui/index.html`, `app/workflow_builder.py`) —
  - Resa selezionabile la console log in **Motore** (`user-select: text`) e aggiunto pulsante `📋 Copia log` (`#e-copy`).
  - Corretti i nomi degli input di `ModelPreviewOverrideKJ` in `app/workflow_builder.py` (`suppress_default_preview`, `max_resolution`, `preview_fps`, `preview_frames`, `jpeg_quality`).

- Step 46: Libreria Risorse (Avatar · Oggetti · Scene) su filesystem e menu di avvio (`app/resource_library.py`, `app/main.py`, `app/desktop.py`, `app/ui/index.html`, `app/ui/static/design-system.css`, `.gitignore`) —
  - Menu iniziale (`app/desktop.py`): aggiunto il terzo pulsante *Gestione Avatar / Oggetti* (`/menu/library` → `/?mode=library`).
  - Storage su filesystem (`data/library/{avatars,props,scenes}/<id>/` con `item.json` + `assets/`, ignorato in `.gitignore`) e API REST `/api/v1/library*`.
  - Nuova scheda **Libreria** (`#view-library`): creazione/modifica di Avatar, Oggetti/Accessori e Scene con nome obbligatorio, descrizione opzionale, audio opzionale e 1+ immagini con selezione della foto `★ Primaria`.
  - Integrazione in Step 2 (`renderMediaSlots`) con selettore rapido `📚 Da Libreria...` per ogni slot e iniezione automatica della descrizione della risorsa in `subject_definitions` dentro `buildComposedPrompt()`.

- Step 45: compatibilità dinamica Modello/LoRA e `ModelPreviewOverrideKJ` opzionale (`app/workflow_builder.py`, `app/supervisor.py`, `app/ui/index.html`) —
  - Collegato `ComfyUI-KJNodes` in `engine/ComfyUI/custom_nodes/ComfyUI-KJNodes` (junction verso `M:\`).
  - `app/workflow_builder.py` e `app/supervisor.py`: supporto opzionale a `ModelPreviewOverrideKJ` (`enable_kj_preview`, `preview_frames` 8/12/20, `taeh3.safetensors`) + `--preview-method taesd`, attivo solo su richiesta dell'utente in Step 4 (`#f-kj-preview`, `#f-kj-frames`).
  - Compatibilità dinamica UI (`h3SyncModelCompat`): selezionando `ultra` (NF4) nasconde/disabilita automaticamente `Turbo (8)` e `SuperDraft (4)` bloccando su `Full (20)`.

- Step 44: riorganizzazione Step 4 (*Qualità e durata*) e controlli `H3-Optimizations` in scheda **Motore** (`app/ui/index.html`, `app/ui/static/design-system.css`) —
  - Step 4 diviso in due gruppi ordinati (`.step4-group` / `.step4-grid` con `minmax(200px, 1fr)`): *Motore, Qualità & Formato* e *Regia & Stile*, eliminando la griglia a 7 colonne schiacciate e il troncamento dei pulsanti `Full (20)` / `Turbo (8)` / `SuperDraft (4)`.
  - Scheda **Motore** (`#view-engine`): aggiunti i 5 controlli `H3-Optimizations` con spiegazione inline (`vbar_residency`, `video_attention_budget`, `denser_early_late_steps`, `kitchen_v_memory_mode`, `chunk_rows`), salvati in `defaults.h3_optimizations` tramite `PATCH /api/v1/config`.

### Rimosso — 2026-12-11

- Step 43: rimossa la gestione dell'anteprima live durante la generazione (`app/supervisor.py`, `app/ui/index.html`, rimosso `tests/test_preview_gallery.js`) —
  - Rimossi i flag `--preview-method` e `--preview-size` dall'avvio di ComfyUI in `app/supervisor.py` per evitare overhead e rallentamenti durante il campionamento.
  - Rimossi dalla UI i controlli live di Step 4 (`#btn-preview`, `#f-preview-seq`, `#f-preview-method`), il box `#preview-wrap` nel pannello job attivo e il listener WS `preview` (resta intatta l'anteprima video e l'estrazione 3 frame nello Storico job).

### Aggiunto — 2026-12-12

- Step 68: arricchiti i dettagli Storico Job (`renderHistoryDetailHtml` in `app/ui/index.html`): aggiunta card dedicata *Enhancement & LoRA attivi*, persistenza completa dei parametri effettivi eseguiti da ComfyUI (`_resolved` in `app/main.py` con UNet, Text Encoder, VAE, Turbo LoRA, Sampler/Scheduler, Architettura, Frame, VRAM Opt e LoRA applicate con relativo peso), salvataggio/ripristino di `camera`, `lighting`, `music`, `video_vae_mode` e `text_encoder_mode`, miniature cliccabili delle reference (`staged_images`), azione/note extra, prompt completo espandibile con copia rapida e durata esecuzione.
- Step 67: aggiunta verifica payload/offset Safetensors e conteggio tensori GGUF in `validate_model_header` (`app/asset_manager.py`), nuovi endpoint `GET /api/v1/system/tasks` (con normalizzazione `slot_downloads` lista), `DELETE /api/v1/system/tasks/partial` e `POST /api/v1/models/verify` (`app/main.py`) con pulsante topbar `#btn-tasks-open`, badge attivo `#tasks-badge` e modale `#tasks-modal` per monitorare download in corso, file parziali su disco, coda motore e integrità modelli (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`).
- Step 66: corretto `_resolve_model_ref` in `app/workflow_builder.py` per restituire i percorsi relativi dei modelli/LoRA in sottocartella con separatore nativo OS (`os.sep` / `\\` su Windows al posto di `/` POSIX, risolvendo gli errori `Value not in list` su `UNETLoader 127` e `LoraLoaderModelOnly 201..204`), aggiunto vincolo `>= 3` reference su `arch_mode="auto"` (`app/workflow_builder.py`, `app/ui/index.html`) e test di regressione (`tests/test_graph_offline.py`).
- Step 65: riorganizzazione topbar in due gruppi (area lavoro `Studio | Progetti | Libreria | Storico` e area sistema unificata `Configurazione` con 5 sub-tab `hardware`/`engine`/`ai`/`paths`/`info` e alias retrocompatibili in `setTab` e `?mode=manage`), nuova vista dedicata `#view-projects` con ricerca live e gestione archivio, `#proj-bar` compatto nello Studio con allineamento di `#s6-new` a `resetStudioNew`, nota `#enhancer-prompt-note` allo Step 5, rimozione chiave duplicata in `app/ui/static/i18n.json` e fix switch `auto`/Turbo LoRA in `app/workflow_builder.py` (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `app/workflow_builder.py`).
- Step 64: catalogo modelli/LoRA verificato su Hugging Face (`app/models_catalog.json` v2.1), redesign pagina Setup con selettori grandi VRAM/RAM/NSFW, Wizard Step 4 semplificato (`#step4-advanced-wrap` nascosto se non `Personalizzato`), supporto duale `Ref2VA`/`FL2VA`, `MiniMaxH3HeadGroupQKV` automatico per GGUF e `h3_audio_fix` per PyAV/AAC (`app/asset_manager.py`, `app/main.py`, `app/workflow_builder.py`, `app/ui/index.html`, `app/ui/static/design-system.css`).

### Aggiunto — 2026-12-11

- Step 42: persistenza impostazioni UI in app desktop PyWebView (`app/desktop.py`, `.gitignore`) —
  - Impostati `private_mode=False` e `storage_path="data/webview_profile"` in `webview.start()` (ignorato in `.gitignore`) così `localStorage` (tema chiaro/scuro, lingua IT/EN, dimensione testo `A-`/`A`/`A+`) resta salvato tra i riavvii dell'app desktop.

- Step 41: dettagli job nello Storico, parlato/titoli a destra ed estrazione 3 frame (`app/main.py`, `app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `.gitignore`) —
  - Storico job (`#view-history`): aggiunto pulsante `ℹ Dettagli` anche su job falliti/annullati/interrotti; layout a 2 colonne con riassunto schematico impostazioni, testo parlato (`<d>`), testi/titolazioni a video ed eventuale errore nella colonna destra.
  - Estrazione 3 frame (Inizio, Metà, Fine) tramite `ffmpeg` (`POST /api/v1/jobs/{id}/extract-frames`, `GET /api/v1/jobs/{id}/frames`): salvataggio in `data/frames/<job_id>/` (ignorato in `.gitignore`), caricamento automatico se già estratti, griglia miniature con zoom (`#frame-zoom-modal`) e download PNG singolo; risolto il percorso con sottocartella `minimax_h3/` da `output_url`.
  - Dettagli job con chip schematiche (`.hist-chips`): mostra Tier, Modello, LoRA (`4-step` / `8-step` / `Nessuna`), Modalità/Steps, Video VAE, Durata, Risoluzione/Formato, Seed, Immagini, Stile, Camera, Luce, Musica e Modificatori `M1`/`M2`.

- Step 40: anteprima live a sequenza di frame (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `app/asset_manager.py`, `app/supervisor.py`, `tests/test_preview_gallery.js`) —
  - Galleria frame: ogni frame di anteprima ricevuto via WS viene accumulato (ultimi 1/4/8/16 step, selettore `#f-preview-seq`), con didascalia `Step N/M · LIVE`, miniature cliccabili per rivedere gli step precedenti e messaggio di attesa del primo frame.
  - Metodo anteprima selezionabile (`#f-preview-method`): *Latent2RGB* (veloce) o *TAESD* (fedele, più pesante); il cambio salva la config e riavvia il motore se l'anteprima è attiva.
  - Fix: `--preview-size` non veniva passato al motore (restava il default 512 invece di `preview.max_size`); ora il supervisor lo imposta.
  - Fix: il decoder `taeh3.safetensors` (`vae_approx`) non era visibile al motore, quindi `taesd` ripiegava in silenzio su Latent2RGB; ora viene collegato dalla libreria `M:\` (hardlink/symlink, nessuna copia) in `models_registry/vae_approx`.
  - Nuovo test `tests/test_preview_gallery.js` (10 PASS).

- Step 39: gestione errori CUDA "sticky" e base per anteprima a sequenza (`app/main.py`, `app/config.py`, `app/supervisor.py`, `app/ui/static/i18n.json`) —
  - Se un job fallisce con `illegal memory access` / `Sticky error` (CUDA 700) il contesto CUDA del motore resta corrotto: ora il worker lo rileva, aggiunge un suggerimento operativo all'errore e riavvia automaticamente ComfyUI.
  - Anteprima live (lavoro parziale, UI sequenza non ancora implementata): `PreviewConfig` accetta `method` e `sequence_limit`, il supervisor usa `--preview-method` configurabile e l'evento WS `preview` include `step`/`total_steps`; aggiunte le chiavi i18n `params.preview_seq*` e `params.preview_method` (non ancora usate dalla UI).

- Step 38: pulsante *Apri cartella* nella barra Gestione Progetti (`app/main.py`, `app/ui/index.html`, `app/ui/static/i18n.json`) —
  - Aggiunto endpoint `POST /api/v1/projects/open-folder` per aprire `data/projects` in Esplora Risorse su Windows (`os.startfile`).
  - Aggiunto pulsante `📁 Cartella` (`#btn-proj-folder`) in `#proj-bar` con traduzioni IT/EN.

- Step 37: audit completo traduzioni i18n (`app/ui/static/i18n.json`, `app/ui/index.html`) —
  - Ripristinate in `queue` le chiavi mancanti (`cancel`, `queued`, `running`, `completed`, `failed`, `cancelled`, `interrupted`) e rimosse le chiavi di `history` duplicate dentro `queue`.
  - Corretto `data-i18n="app.subtitle.it"` in `data-i18n="app.subtitle"` nell'header per il cambio lingua IT/EN.
  - Verificata la copertura di tutte le 331 chiavi statiche + prefissi dinamici su entrambi gli idiomi (`it`/`en`).

- Step 36: fix WebSocket ping timeout su caricamenti lunghi ComfyUI (`app/comfy_client.py`) —
  - Impostati `ping_interval=None, ping_timeout=None` su `websockets.connect()` verso ComfyUI (`127.0.0.1:8188/ws`) per evitare disconnessioni premature (`no close frame received or sent`) durante il caricamento sincrono di `Qwen3-VL` o UNet su generazioni lunghe.

- Step 35: Avatar Parlante opzionale con layout di sovraimpressione su presentazioni, schede tecniche e workflow generali (`app/data/prompt_library.json`, `app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `tests/test_compose_prompt.js`) —
  - Aggiunti 7 layout di posizionamento e sovraimpressione (`avatar_settings.overlay_layouts`: schermo intero, PiP basso-destra/sinistra, bolla circolare Loom/Reel, PiP alto-destra, split-screen sinistra/destra) tradotti in regole di regia MiniMax H3.
  - Abilitato il ruolo `character` anche negli slot opzionali di `T9_animated_slideshow` (oltre a `T10_tech_spec_promo`).
  - Step 4 (`#avatar-details`): nuovo toggle *Attiva Avatar Parlante in sovraimpressione* (`#f-avatar-enabled`), selettore `#f-avatar-layout`, avviso intelligente se manca una foto `character` nello Step 2, e attivazione automatica della regola `talking_avatar_lip_sync` su qualsiasi tier quando è inserito un testo `<d>...</d>`.
  - Aggiunto test di regressione 20 in `tests/test_compose_prompt.js` (35/35 PASS).

- Step 34: accordion Step 1, titoli sezione evidenti e card tier schematiche (`app/ui/index.html`, `app/ui/static/design-system.css`) —
  - Step 1 (`renderTierGrid`): tutte le macrocategorie `.tier-cat` partono collassate di default (tranne quella del tier eventualmente già selezionato) e si comportano da accordion esclusivo (aprire una sezione chiude automaticamente l'altra).
  - Titoli `.tier-cat-head` / `.tier-cat-title` resi più evidenti con bordo laterale attivo, badge conteggio evidenziato e contrasto migliorato.
  - Card tier (`renderTierCard`): layout schematico `Input` / `Output` con etichette localizzate leggibili (es. `1. Soggetto *`, `2. Scena *`, `2–4 immagini · max 3 tagli · 🎙️ Lip-Sync`).

- Step 33: barra superiore responsiva, selettore dimensione testo UI e fix troncamenti (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`) —
  - Riorganizzata `.app-header` (rimossa altezza fissa `48px` e `overflow: auto` su `.app-tabs`): sotto i `1380px` i tab passano su una riga dedicata sotto brand e telemetria, eliminando sovrapposizioni e scrollbar orizzontali in finestra non fullscreen.
  - Aggiunto selettore dimensioni testo UI `#font-scale-grp` (`A-` / `A` / `A+` → `--fs-scale` `0.9` / `1` / `1.15`) persistito in `localStorage` (`h3-font-scale`).
  - Rimossa la troncatura `ellipsis` da `.stepbar .step-desc` così le descrizioni dello stepper vanno a capo in modo leggibile senza tagli.

- Step 32: Storico job (preview inline & eliminazione multipla) e Gestore Progetti completi (`app/projects.py`, `app/main.py`, `app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `.gitignore`) —
  - Storico job (`#view-history`): aggiunta selezione multipla con checkbox per riga + *Seleziona tutto* + pulsante *Elimina selezionati (N)*, pulsante diretto `⬇ MP4` e pulsante `▶ Anteprima` che apre un player `<video>` in linea direttamente nella tabella.
  - Gestore Progetti (`app/projects.py` + API `/api/v1/projects*`): salvataggio autoconsistente in `data/projects/<id>/` con `project.json` (tier, pb, titolazioni, modificatori M1–M4, parametri, prompt) e cartella `assets/` (copie locali di immagini e risorse M3 video/audio), più export/import `.h3proj.zip`.
  - UI Studio: barra progetto persistente in cima allo Studio (*Salva*, *Salva come...*, *Nuovo*, *Importa .zip*) e pannello *Progetti salvati* in Step 1 con anteprima, apertura istantanea (ripristino completo di immagini e impostazioni), export ed eliminazione.

- Step 31: aggiornamento e redesign pagina Info (`app/main.py`, `app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`) —
  - Aggiunto endpoint sicuro `GET /api/v1/docs/{doc_name:path}` con whitelist dei file Markdown consentiti (`docs/*.md`, `README*.md`, `CHANGELOG.md`) per evitare link 404.
  - Rinnovata la vista `#view-about` con `.about-shell`: header con badge live (versione app, libreria prompt, stato motore), griglia 2 colonne (*Funzionalità principali* aggiornate a T0–T10/M1–M4/titolazioni/SuperDraft e *Architettura & Motore*), griglia documentazione con viewer Markdown integrato e barra metadati.

- Step 30: sequenziamento multi-slide (`prop`), titolazioni a tempo, tier `T9`/`T10`, modalità `SuperDraft` e selettore Video VAE `FP16`/`INT8` (`app/data/prompt_library.json`, `app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `tests/test_compose_prompt.js`) —
  - Fix multi-slide / multi-prop in `buildComposedPrompt()` e `h3ResolveIdx()`: rimosso il limite di 2 elementi per i `prop`, inserita la prima slide/oggetto in `[Shot 1]` e generate transizioni temporizzate esplicite (`At 00:05.000, the visual focus transitions cleanly to highlight <Picture i> clearly in frame.`) per tutte le slide successive.
  - Titolazioni a tempo (`#titles-details` in Step 4): gestione dinamica di tracce titolo con inizio, fine (sec), testo e posizione (`lower-third`, `center-screen`, `top-banner`) tradotte nel prompt nel formato `At HH:MM.mmm to HH:MM.mmm, display crisp on-screen title text reading "..." at <pos>.`.
  - Nuovi rami prompt e categoria `presentation_specs`: `T9_animated_slideshow` (Presentazione animata 2–6 slide) e `T10_tech_spec_promo` (Scheda Tecnica / Specs & Feature Promo con callout a tempo), con 2 nuovi preset dedicati.
  - Modalità `SuperDraft (4)` (Turbo LoRA 4-step `minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors` + risoluzione `0.2 MP`) e selettore Video VAE (`FP16` 4.85 GB vs `INT8` `minimax_h3_video_vae_int8_convrot.safetensors` 2.95 GB già disponibile in `M:\`).
  - Fix linking in `app/asset_manager.py` (`_sync_optional_variants`): collega automaticamente in `models_registry/vae` e `models_registry/loras` anche le varianti opzionali (`minimax_h3_video_vae_int8_convrot.safetensors` e i LoRA 4-step) presenti nella stessa cartella sorgente su `M:\`, risolvendo l'errore ComfyUI `Value not in list`.
  - Fix `aimdo memory compile error` sul nodo 125 (`SamplerCustomAdvanced`): aggiunto `--disable-comfy-compiler` a `engine.extra_cli_args` in `config.json` e `app/config.py` per disabilitare `MallocGraph` incompatibile con `vbar_residency: "0 blocks"` e LoRA 4-step su UNet INT8.
  - Test di regressione `17`, `18`, `19` aggiunti a `tests/test_compose_prompt.js` (34/34 PASS) e verifica E2E browser completa.

### Aggiunto — 2026-12-10

- Step 29: macrocategorie collassabili, `T6_avatar_reel_overlay`, `T7_avatar_dialogue_duo`, `T8_product_showcase` e riassunto schematico a flusso (`app/data/prompt_library.json`, `app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `tests/test_compose_prompt.js`) —
  - Step 1: 3 macrocategorie collassabili (`Scena & Soggetto`, `Avatar Parlante & Social`, `Trasferimento Attributi, Stile & Prodotto`) con `<details class="tier-cat">`, conteggio e auto-apertura sul tier selezionato.
  - Nuovi Tier: `T6_avatar_reel_overlay` (2–4 ref: avatar + contenuto/prodotto + scena opzionale + 2º oggetto stile Reel/TikTok), `T7_avatar_dialogue_duo` (2–3 ref: intervista/podcast a 2 soggetti) e `T8_product_showcase` (1–3 ref: vetrina prodotto); aggiunti template `avatar_reel`/`avatar_duo` e 2 preset dedicati (`Avatar Reel TikTok (Prodotto)`, `Intervista Podcast (2 Avatar)`).
  - Step 4 progressive disclosure: `#avatar-details` si apre automaticamente per i tier con dialogo (`requires_dialogue`) e resta collassato sugli altri workflow; integrazione automatica di `scene` e `character` opzionali in `buildComposedPrompt()`.
  - Step 5 & 6: riassunto schematico stile flusso a 4 nodi (`.flow-summary` / `.flow-node`: `1 Input & Tier` → `2 Regia & Modificatori` → `3 Stile & Avatar` → `4 Output & Prompt`).
  - Verifica: `node tests/test_compose_prompt.js` (31 PASS, 0 FAIL), `node tests/test_video_player.js` (5 PASS, 0 FAIL), `test_prompt_library.py` PASS, verifica E2E browser su `http://127.0.0.1:18890/` (0 errori console/rete).

### Aggiunto — 2026-12-10

- Step 28: icone app, splash/menu desktop 2026, audit e fix impostazioni/storico/download (`app/ui/static/icon.svg`, `app/ui/static/icon.ico`, `app/desktop.py`, `packaging/MiniMaxH3Studio.spec`, `packaging/installer/MiniMaxH3Studio.iss`, `app/main.py`, `app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`) —
  - Icone `icon.svg` + `icon.ico` (multi-size 16–256px) collegate a favicon Web UI, finestra `pywebview`, spec PyInstaller e installer Inno Setup; rinnovati `LOGO_SVG`, `SPLASH_HTML` e `MENU_HTML` su palette 2026 (`#090b10` / `#0f131c` / `#6366f1`→`#06b6d4`), testo aggiornato a 6 passaggi e supporto IT/EN.
  - Backend: abilitati slot `unet_model_6gb/8gb/10gb` su `PUT /api/v1/models/assets`; `DELETE /api/v1/jobs/{id}` elimina ora i job terminati dallo storico SQLite; aggiunto `GET /api/v1/models/downloads`.
  - Frontend: controllo `!r.ok` con `h3ApiErr()` su salvataggio asset, regole, config, download, anteprima e controlli motore; link `MP4` e bottoni allineati `.history-actions` in Storico; `queue.interrupted` in `i18n.json`; fix rendering link documentazione in Info (`about.docs_links`); `rerunJob` atterra su Step 6; banner `setup.all_ready` in Setup.
  - Verifica: `node tests/test_compose_prompt.js` (30 PASS, 0 FAIL), `node tests/test_video_player.js` (5 PASS, 0 FAIL), `py_compile` OK, verifica browser su `/menu`, `Storico`, `Motore`, `Modelli`, `Setup` e `Info` (0 errori console/rete).

### Aggiunto — 2026-12-10

- Step 27: revisione grafica generale (Design System 2026), Tier `T5_talking_avatar` (Avatar parlante / Lip-Sync), preset e robustezza prompt (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `app/data/prompt_library.json`, `app/main.py`, `tests/test_compose_prompt.js`, `tests/test_prompt_library.py`) —
  - Refactor grafico UI (`design-system.css` + `index.html`): eliminati stili inline duplicati/conflittuali; pipeline status `.flowbar` orizzontale a 5 colonne; controlli `segmented` (`role="radiogroup"`) per Modalità e Formato; componente completo `.prompt-editor` con toolbar (`Rigenera`, `Formatta`, `Copia`, `Valida`, `Espandi`, `Schermo intero`) e contatori; altezza corretta per `textarea.fld`, `.video-player` compatto quando vuoto, `.review-thumb` senza clipping, barra destra compatta entro viewport 1280×800 e `setLang()` esteso a header/status/flow/queue.
  - Nuovo Tier `T5_talking_avatar` + template `talking_avatar` + `avatar_settings` (`backgrounds`, `framings`, `modes`) + supporto universale dialogo `<d>...</d>` e fallback sfondo/inquadratura negli altri workflow.
  - Robustezza `prompt_library.json` e `buildComposedPrompt`: corretti ID camere nei vincoli tier (`push`, `handheld`, `orbit`, `pan`), filtraggio `#f-camera` per tier, integrazione `prop` slot 3 in `detailed_description`, applicazione `compose.prompt_rules` per tier, aggiunti 4 nuovi preset (`Avatar parlante (Studio)`, `Avatar podcast (Conversazionale)`, `Trasferimento stile anime`, `Sequenza narrativa 2 shot`) e pannello `Preset rapidi` in Step 4.
  - Backend (`app/main.py`): header `Cache-Control: no-store` su `GET /` e flag `H3_SKIP_ENGINE_BOOT=1` per test isolati.
  - Verifica finale dopo l'ultima modifica: `node tests/test_compose_prompt.js` (30 PASS, 0 FAIL), `node tests/test_video_player.js` (5 PASS, 0 FAIL), suite Python (`test_graph_offline.py`, `test_group_m.py`, `test_preview_frame.py`, `test_prompt_library.py`, `test_portable_update.py`) tutti PASS; verifica E2E browser su `http://127.0.0.1:18888/` per T5 Avatar parlante, segmented controls, prompt-editor, preset, temi dark/light e lingua IT/EN (0 errori console/rete).

### Aggiunto — 2026-12-10

- Step 26: completamento workflow a 6 passaggi Tier/Modificatori (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`, `app/data/prompt_library.json`, `app/prompt_library.py`) —
  - `prompt_library.json`: aggiunti `styles` (8 stili visivi) e `slot_role_map`; `prompt_library.py` con auto-reload basato su `mtime_ns`.
  - Step 2 (`renderMediaSlots`): selettore ruolo per slot, slot extra dinamici per T2 (`dynamic_extra_slots`), fix doppio file-chooser tramite `<button>` + `<input class="sr-file">`.
  - Step 3 (`renderModifierGrid`): tutti i 4 modificatori M1 (`keyframe`), M2 (`env_mode`), M3 (`audio_motion` fino a 2 video + 2 audio ref con retention, senza consumare `<Picture N>`), M4 (`shot_budget`).
  - Step 4: aggiunti `#f-style`, `#f-action`, `#f-text`, `#f-extra`, `#f-prompt` editabile con auto-composizione e blocco `#f-light` su M2=`fully_preserved`.
  - Step 5 (`renderReview`) & Step 6 (`#s6-jobdef`): riepilogo completo tier/modificatori/stile/azione/budget, fix duplicato `#btn-generate` (`#btn-generate-side`), invio `overrides` completi in `submitGeneration()` e fetch blob per job ricaricati.
  - `i18n.json`: corretto annidamento `top` (`monitor`/`output`/`a11y` spostati a root), aggiunte tutte le chiavi mancanti (`summary.live`, `params.*`, `review.*`, `modifier.*`, `jobdef.*`, `media.*`), risolto `&lt;Picture N&gt;` in `media.desc`.
  - `design-system.css`: fix overlap `.stepbar` e `.tier-name`, stili `.sr-file`, `.media-role`, `.m3-*`, `.jobdef-*`, `.step4-fields`.
  - Verifica: `node tests/test_compose_prompt.js` (18 PASS), `node tests/test_video_player.js` (5 PASS), suite Python (`test_graph_offline.py`, `test_group_m.py`, `test_preview_frame.py`, `test_prompt_library.py`, `test_portable_update.py`) PASS, verifica E2E browser su `http://127.0.0.1:8000/` (Steps 1–6, 0 errori console, 0 errori rete).

### Aggiunto — 2026-12-10

- Step 25: UI workflow a 6 passaggi su `app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json` — selezione tier (T0–T4) con griglia carte, slot immagine per tipo richiesto (step 2), modificatori ortogonali M1/M2 (step 3), qualità/durata (step 4), review con riepilogo tier/modificatore/immagini (step 5), generazione CTA (step 6). Stato `tier` e `modifiers` aggiunti allo stato UI; `renderTierGrid()`, `renderMediaSlots()`, `renderModifierGrid()`, `mediaSlotsComplete()` per validazione passo 2; `renderReview()` esteso con tier e modificatore. `stepbar` a 6 colonne. Verifica: `node tests/test_compose_prompt.js` 18 PASS, `node tests/test_video_player.js` 5 PASS, `node --check` su JS estratto OK, JSON valido.

### Aggiunto — 2026-12-10

- Step 24: modello template di workflow a 5 Tier + modificatori ortogonali (`app/data/prompt_library.json`) — sostituisce i template piatti sovrapposti con una tassonomia estendibile: T0 soggetto singolo/ancoraggio identità, T1 soggetto+ambiente, T2 multi-soggetto interazione, T3 trasferimento attributi/vesti soggetto, T4 trasferimento stile/look; modificatori M1 ancoraggio temporale I2VA/L2VA, M2 modalità conservazione ambiente (weak_reference/partially_preserved/fully_preserved), M3 riferimento audio/motion (slot video/audio che non consumano indici <Picture N>), M4 budget inquadrature/durata. Schema normalizzato con slot, ruoli consentiti, retention di default, vincoli camera/luce e regole del compilatore prompt. Mapping ai template esistenti preservato, nessuna rottura della logica di composizione. Verifica: JSON valido, `node tests/test_compose_prompt.js` 18 PASS, `node tests/test_video_player.js` 5 PASS.

### Aggiunto — 2026-12-10

- Step 22: restyle UI completo su `docs/UI/UX Design System & Architectural Standard (2026)` (`app/ui/index.html`,
  `app/ui/static/design-system.css`, `app/ui/static/i18n.json`) — design token doc
  (`--bg-canvas`, `--surface-*`, `--accent-*`, `--status-*`, `--chart-*`, `--editor-*`,
  `--control-h=36px`, `--cta-h=46px`, `--radius-*`, `--shadow-card/glow`, `--font-sans/mono`)
  più alias `--app-*` retro-compatibili; top bar 48px con tab navigazione centrati,
  telemetria, toggle tema/lingua e contatore coda; footer 28px con stato motore/coda/job;
  tabella storico uniformata a `.table-wrap`/`.data-table` (header 38px ordinabili
  `aria-sort`, righe 44px, `tabular-nums`, status pill, azioni riga); editor prompt con
  toolbar `Formatta/Copia/Valida/Espandi/Schermo intero`; doppio tema dark/light e
  bilingue IT/EN con persistenza, zero hex hardcoded; unica CTA primaria per vista;
  `:focus-visible`, stati vuoti, sanitizzazione input. Verifica:
  `node tests/test_compose_prompt.js` 18 PASS, `tests/test_video_player.js` 5 PASS,
  smoke test HTTP 200 su porta 18124.

### Aggiunto — 2026-12-10

- Step 23: adeguamento UI screenshot desiderati e Design System 2026 (`app/ui/index.html`, `app/ui/static/design-system.css`, `app/ui/static/i18n.json`) — griglia studio 60/40 con pannello monitoraggio sticky, monitor risorse con due valori e sparkline VRAM/RAM, pipeline status, output video con anteprima e CTA primaria unica a destra, coda avanzamento in pannello espandibile, CTA generazione spostata dal passo 5 al pannello output, campi form con `for`/`name`, label aria su pulsanti/icona, tabelle storiche ordinabili con `<button>`, modal picker `role="dialog"`/chiusura Esc, toast `role=status|alert`, tema selezionabile anche con `?theme=light|dark`, contatore caratteri/righe editor, zero colori hardcoded fuori dai token. Verifica: `node tests/test_compose_prompt.js` 18 PASS, `node tests/test_video_player.js` 5 PASS.

### Aggiunto — 2026-12-05

- Step 0: analisi del piano (`PLAN.md`, 2666 righe) e verifica delle verità tecniche contro
  l'installazione ComfyUI reale (`M:\ComfyUI_windows_portable\ComfyUI`):
  - confermato `MiniMaxH3ReferenceToVideo` come nodo **nativo del core** (`comfy_extras/nodes_minimax_h3.py`),
    con autogrow `ref_image_0..9`, `ref_image_size` (`match`/`max`) e presentazione `<Picture i>: `;
  - confermati i flag CLI reali (`--disable-auto-launch`, `--disable-metadata`, `--listen`, `--port`,
    `--output-directory`, `--input-directory`, `--cuda-device`);
  - verificati gli schema di `H3MemoryOptimization` / `H3AIMDOResidencyLimiter` / `H3SparseAttention`
    (`custom_nodes/H3-Optimizations`) e di `UnetLoaderGGUF` / `CLIPLoaderGGUF` (`ComfyUI-GGUF`, type `minimax`);
  - verificati i widget/input di `ResolutionSelector`, `ComfyMathExpression`, `CreateVideo`, `SaveVideo`
    usati nel template API.
- Step 1: scaffolding progetto e documentazione — `.gitignore`, `AGENTS.md`, `CHANGELOG.md`,
  `docs/DECISIONS.md`, `docs/ARCHITECTURE.md`, `docs/API.md`, `docs/MODELS.md`, `docs/DEPLOYMENT.md`,
  struttura directory (`engine/ComfyUI/models_registry/{diffusion_models,text_encoders,vae,loras,embeddings}`,
  `data/inputs`, `outputs`, `temp_downloads`, `runtime`).
- Step 2: `config.json` con puntamento diretto dei 5 slot a `M:\ComfyUI_windows_portable\ComfyUI\models`
  (verificati su disco: UNet 19,53 GB, Text Encoder 14,61 GB, VAE video 4,85 GB, VAE audio 0,56 GB,
  Turbo LoRA 1,82 GB); `app/config.py` (Pydantic v2 + `LinkingConfig` + scrittura atomica);
  `app/asset_manager.py` (validazione header safetensors/GGUF, linker a livelli hardlink→symlink
  → registrazione diretta, `extra_model_paths.yaml`); `app/installer_manager.py` (download con
  HTTP Range resume, retry backoff, verifica header/SHA256).
- Step 3: `app/supervisor.py` (Job Object KILL_ON_JOB_CLOSE, readiness, watchdog stdout),
  `app/comfy_client.py` (HTTP/WS, `/free`, preload, smoke test nodi richiesti),
  `app/workflow_builder.py` (mutatore grafo con switch GGUF e 1..9 reference),
  `app/telemetry.py` (pynvml/psutil, campionamento 2s), `app/job_queue.py` (SQLite WAL).
- Step 4: `app/templates/h3_ref2va_api.json` (template derivato dal workflow campione, verificato
  nodo-per-nodo contro l'installazione reale), `app/bootstrap_engine.py` (copia custom node da
  libreria locale `M:` con fallback git clone, `--check`), `app/main.py` (server FastAPI completo:
  engine lifecycle, asset, generazione async/sync, jobs, config, fs/browse, WS, UI),
  `start.bat` (bootstrapper runtime + uvicorn), `tests/test_graph_offline.py` (test offline:
  **37 check PASS**, inclusa validazione header reale dei 5 file su `M:` e generazione grafo 1/9 ref).
- Step 5: `app/ui/index.html` (SPA Setup Wizard + Studio + Motore & VRAM + Asset, Tailwind/Alpine
  via CDN); corretti gli errori di sintassi Alpine del piano sui tag reference; aggiunto header
  `X-API-Key` opzionale nella UI.
- Step 6: verifica finale — `py_compile` OK su tutti i moduli, test offline 37 check PASS,
  bilanciamento tag HTML, cross-check simboli `main.py` ↔ moduli, `config.json`/template JSON
  validi, registry symlink funzionante verso `M:`.
- Step 7: licenza e attribuzioni — `LICENSE` (MIT, marcoand75 2026),
  `THIRD-PARTY-NOTICES.txt` con licenze verificate (ComfyUI GPL-3.0, ComfyUI-GGUF Apache-2.0,
  modelli `minimax-h3-community-license-agreement`, dipendenze lette da PyPI, nota GPL-2.0+
  exception di PyInstaller), `.gitattributes`, `VERSION` 1.0.0.
- Step 8: setup portabile e packaging GitHub — `app/portable_setup.py` (rilevamento
  installazione esistente, confronto versione semver, backup config, delta sync SHA256,
  preservazione dati utente, venv isolato, dipendenze incrementali/offline da wheelhouse,
  sync asset, motore solo se assente), `setup/Setup.ps1` (destinazione + folder picker per
  ogni percorso + banner upgrade), installer Inno Setup, `tools/build_portable.ps1` e
  `tools/build_installer.ps1`, `.github/` (CI, Pages mkdocs, release workflow, issue/PR
  template, dependabot), `CONTRIBUTING`/`CODE_OF_CONDUCT`/`SECURITY` bilingui,
  `requirements.txt`, `app/__main__.py`; `tests/test_portable_update.py` 15/15 PASS.
- Step 9: documentazione utente/GitHub — `docs/INSTALLER.md`, `docs/USER_GUIDE.md`,
  `docs/FAQ.md`, `docs/BUILD.md`, `docs/RELEASE.md`, `docs/RELEASE_NOTES/1.0.0.md`,
  `docs/index.md`, `mkdocs.yml`, `README.en.md`, badge in `README.md`, nota embeddings e
  licenza modelli in `docs/MODELS.md`, ADR-008/009 in `docs/DECISIONS.md`.
- Step 10: UI production-grade e quality gate — `tests/test_group_m.py` (venv isolato, install
  dipendenze da `requirements.txt`, avvio uvicorn, test endpoint `/health`, `/api/v1/config`
  GET+PATCH, `/api/v1/models/assets`, `/api/v1/fs/browse`, `bootstrap_engine.check_engine`);
  corretti i test `test_graph_offline.py` al formato autogrow reale del nodo 136
  (`ref_image_N` come dict, non lista `ref_images`: `ref_image_size` escluso dal match) e
  `test_prompt_library.py` (ricerca template per id, robusto all'ordine); aggiunto check
  "nessun nodo legacy campione" (116/117/140/148/150/160/162) a copertura della checklist
  `PLAN.md` §9; tutti i test suite PASS.
- Step 11: redesign UI — `app/main.py` mount StaticFiles `/static` (design-system.css, i18n.json);
  `app/ui/static/i18n.json` esteso (`flow`, `summary`, formati/megapixel/turbo); `app/ui/index.html`
  riscritto in vanilla JS (no CDN Tailwind/Alpine): design-system.css, tema light-first con toggle
  dark in localStorage, i18n IT/EN, stepper 5 passi, pannello riepilogo con sparkline canvas
  VRAM (indigo)/RAM (emerald); tutte le funzionalità preservate (storico, motore, asset, setup,
  about, WS, coda FIFO, composizione prompt).
- Step 12: fix regressioni UI dal browser test (playwright) — corretta sintassi JS
  (`usableProfiles` object literal, ternario parentesi in `renderFlow`), rimosso shadowing
  della funzione `t()` in `renderTemplates`, `api()` riscritto per restituire un oggetto
  Response-compatibile (i chiamanti usavano `.ok`/`.json()` su JSON già parsato: config,
  profili, asset e template non venivano popolati), render iniziali in `init()`
  (stepper, riepilogo, flusso, template, preset, identità, select camera/luci/musiche/scena),
  `renderAssets`/`renderSetup` ora iterano gli slot reali dell'API (`unet_model`... non `unet`),
  bottoni Sfoglia/Applica distinti via `data-act`, `setTab` con nomi funzione corretti,
  `t()` esteso (indici numerici `features_list.0` e suffisso lingua esplicito `.it`/`.en`),
  fetch i18n con `cache:'no-store'`; `start.bat` apre la root `/` (UI) invece di `/health`.
- Step 13: finestra desktop nativa — `start.bat` lancia `app.desktop` (pywebview: splash
  auto-chiudente + menu Inizia/Configura che carica la UI con `?mode=start|manage`),
  con fallback automatico al browser se pywebview manca o crasha; `app/main.py` serve le
  route `/menu`, `/menu/start`, `/menu/manage` (prima il menu puntava a una route inesistente);
  `index.html` onora `?mode=manage` (apre il pannello motore); `app/desktop.py` pulito
  (rimosso router morto, finestra menu ridimensionabile 1180x800); USER_GUIDE aggiornata.
- Step 14: fix staging reference immagini (`app/main.py`) — decodifica base64 robusta
  (padding corretto, gestione dataURL), HTTP 400 pulito con messaggio esplicativo invece di
  500 su dati corrotti, estensione reale dal magic number (png/jpg/webp): prima il file veniva
  forzato a `.png` anche per immagini JPEG, facendo fallire `LoadImage` nel grafo ComfyUI;
  `local_path` conserva l'estensione originale.
- Step 15: boot del motore in background (`app/main.py` lifespan) — `await supervisor.start()`
  prima di `yield` bloccava il boot del server per minuti (caricamento ~19 GB di pesi):
  `/health` e la UI non rispondevano; ora `sync_all_assets()` + `supervisor.start()` girano
  in un task asincrono in background (`_boot_engine_bg`), con lo stesso warning su fallimento.
- Step 16: finestra desktop nativa (`app/desktop.py`, `start.bat`) — `start.bat` lancia
  `python -m app.desktop`: splash HTML inline, menu Inizia/Configura (`/menu`, redirect a
  `/?mode=start|manage`), lock single-instance (evita conflitti WebView2 a finestra nera),
  uvicorn avviato come sottoprocesso separato (nel thread del processo pywebview il message
  loop COM/GUI di Windows blocca il server: health/UI non rispondevano), menu caricato con
  `load_url` invece di distruggere/ricreare finestre (E_ABORT WebView2), errori del launcher
  catturati in `runtime\desktop-error-*.log`, fallback browser se pywebview manca (o con
  `H3_NO_DESKTOP`).
- Step 24: restyle conforme allo standard `docs/UI` (Design System 2026) —
  `app/ui/static/design-system.css` riscritto con i token doc (`--bg-canvas`,
  `--bg-surface-1/2/3`, `--border-subtle/default/focus`, `--text-*`, `--accent-*`,
  `--status-*`, `--chart-series-*`, `--editor-*`, `--control-h` 36px, `--cta-h` 46px,
  `--radius-*`, `--shadow-card/glow`) in doppio tema + alias retro-compatibili
  `--app-*`; componenti standard aggiunti (`:focus-visible`, `.status-pill`,
  `.data-table` header 38px/righe 44px/tabular-nums, `.segmented`, `.prompt-editor`
  con toolbar 40px e area mono 13px); layout allineato (top bar 48px, colonna di
  monitoraggio sticky, breakpoint 1024px, `.btn-primary/CTA` su gradiente+glow);
  toolbar editor prompt in `index.html` (Copia, Valida — verifica le 6 sezioni
  obbligatorie — ed Espandi) con chiavi i18n IT/EN, toast auto-dismiss 4s,
  sparkline ridisegnata al cambio tema e su `ResizeObserver` (DPI cosciente);
  tabelle history portate agli standard (12px, mono, `tabular-nums`, nowrap).
  Test allineati (`test_compose_prompt.js`: lighting/extra ora inline nello shot
  secondo l'evoluzione del builder; 18 check PASS).
- Step 22: fix reference non passate al modello (`app/workflow_builder.py`) — le ref
  venivano iniettate come dict annidato `{"ref_images": {"ref_image_0": [link]}}`, ma il
  prompt API vuole **chiavi piatte puntate** `"ref_images.ref_image_0": [link]`
  (`execution.py` → `_io.build_nested_inputs` raggruppa le chiavi `base.name` nel dict
  di `execute()`): il dict annidato non corrispondeva a nessun input atteso e
  `execute()` riceveva `ref_images=None` — **nessuna reference usata, senza errori nel
  log**. Verificato end-to-end con 2 immagini distintive: log del nodo
  `n=2 keys=['ref_image_0','ref_image_1']` e video completato.
  Fix preview live (`app/comfy_client.py`) — i frame di anteprima del motore sono eventi
  binari WS `BinaryEventTypes` tipo 4 `PREVIEW_IMAGE_WITH_METADATA`
  (`[4B len metadata][json][immagine]`) e tipo 1 `PREVIEW_IMAGE` (`[4B tipo][immagine]`):
  il client riconosceva solo i vecchi frame VHS tipo 1 e li scartava tutti; nuovo
  decoder `decode_preview_frame()` (mime da magic number) inoltrato come evento WS
  `preview` — verificato: 8 frame JPEG ricevuti (uno per step di sampling).
  Video in player senza autoplay/loop (`app/ui/index.html` `renderVideo()`): `controls
  preload="metadata" playsinline`, l'utente decide se fare play (audio non forzato).
  Test: `tests/test_preview_frame.py` (8 check sui formati binari, eseguito con il
  python del venv); `tests/test_graph_offline.py` aggiornato al formato puntato;
  AGENTS.md §4 corretto (il dict annidato è ignorato in silenzio dal nodo).
- Step 21: logica di composizione prompt riscritta (`app/ui/index.html`,
  `buildComposedPrompt()` pura e testabile, wrapper `composePrompt()` con gestione
  errori esplicita) — (1) mappa esplicita ruolo→immagini: i ruoli duplicati
  producono liste di tag (`<Picture i> and <Picture j>`) invece di sovrascrivere
  in silenzio; (2) fallback dinamici: ruolo → ruolo affine → prima immagine
  libera, con errore esplicito se manca un ruolo dichiarato obbligatorio dal
  template (niente più fallback fissi `{outfit}`→Picture 2 / `{prop}`→Picture 1);
  (3) retention identità dinamica per priorità
  (fully_preserved > partially_preserved > weak_reference > reference) letta dal
  campo `retention` dei flag attivi, testi uniti; (4) retention scena dal ruolo
  `scene` (`partially_preserved` di default, `retention_text`), sovrascrivibile
  dalla scelta `scene_usage` quando esiste una Picture con ruolo scene;
  (5) `lightings[id].text` iniettato in `detailed_description` e
  `shot_separator` attivo solo con più shot espliciti (`[Shot N]` multipli);
  (6) sanitizzazione spazi/a capo nei campi liberi, coerenza di tutti i
  placeholder `{...}` contro le chiavi note e verifica delle 6 sezioni
  obbligatorie prima di restituire il prompt. Validazione server estesa
  (`app/prompt_library.py`: placeholder ignoti rifiutati); test aggiornati
  (18 check con node su `buildComposedPrompt` estratta da index.html,
  `test_prompt_library.py` esteso); libreria prompt portata a 1.2.0 con testi
  retention per ruolo.
- Step 20: fix passaggio reference al grafo (`app/workflow_builder.py`) — le reference
  venivano iniettate come input top-level `ref_image_0..N` sul nodo 136, ma il nodo
  nativo le riceve come parametro unico `ref_images` (Autogrow `dict[str, Any]`):
  il motore falliva con `TypeError: unexpected keyword argument 'ref_image_0'`.
  Ora il builder popola il dict `inputs["136"]["ref_images"]` con le chiavi espanse
  `ref_image_N` (test `test_graph_offline.py` aggiornati al formato dict reale).
  Verificato end-to-end: generazione completata con 1 reference, output video servito
  (774 KB mp4), 12 job_update con sample telemetria e nodi (`Caricamento Audio VAE`,
  `Salvataggio MP4`).
- Step 19: UI (`app/ui/index.html`, `design-system.css`, `i18n.json`) — tema e tipografia
  curata (rimosse le ridefinizioni inline 9-10px che sovrascivevano il design system:
  label/hint/review/step portati a 11-12px), anteprima step 4 funzionante
  (`renderReview()` chiamata all'ingresso nello step), pulsante "Genera Video + Audio
  Stereo" evidenziato come CTA (`.btn-cta`, icona ▶, ombra) con nota esplicativa,
  fix `i18n.json` preesistente (graffa mancante dopo `gen`: tutte le sezioni successive
  non erano raggiungibili) e fix `submitGeneration` (`r.job_id` senza `.json()` →
  `undefined`: i `job_update` non corrispondevano mai al job attivo, pannello destro
  vuoto durante l'esecuzione e nessun video a fine job). Verificato end-to-end via
  client WS: job_update corrispondenti, sample telemetria, `output_url` a completamento.
- Step 18: fix splash bloccato (`app/desktop.py`) — il callback `_open_menu` chiamava
  `win.restore()`/`win.on_top` dopo `load_url()`: manipolare la finestra dal thread del
  callback pywebview (fuori dal message loop COM/GUI) bloccava l'app con finestra
  "Non risponde" e morte del launcher, lasciando uvicorn orfano sulla porta; ora dal
  callback si chiama solo `load_url`. Inoltre il sottoprocesso uvicorn è assegnato a un
  Job Object KILL_ON_JOB_CLOSE (strutture Win32 riusate da `app/supervisor.py`): se il
  launcher termina, anche il server termina — verificato: nessun processo orfano sulle
  porte 8000-8006 e 8188.
- Step 17: diagnosi motore (`app/supervisor.py`) — quando il motore esce con la porta
  occupata (`already in use` / WinError 10048), il log ora lo dice esplicitamente invece di
  riportare solo "terminato inaspettatamente (exit=None)"; il watchdog attende il returncode
  reale prima di chiudere il messaggio d'errore.