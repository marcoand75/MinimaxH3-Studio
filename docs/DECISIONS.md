# Decisioni Architetturali (ADR)

Questo documento registra le decisioni strutturali del progetto, incluse le deviazioni motivate
rispetto a `PLAN.md` e le verifiche effettuate contro l'installazione ComfyUI reale.

## ADR-001 — Asset modello con puntamento diretto a `M:\ComfyUI_windows_portable\ComfyUI\models`

- **Stato:** accettata
- **Contesto:** i 5 file modello obbligatori sono già presenti nella libreria `M:` (~37 GB totali),
  verificati su disco il 2026-12-05. Il piano prevede uno staging con symlink/hardlink.
- **Decisione:** `config.json` punta direttamente ai path assoluti su `M:`. Nessuna copia, nessuno
  spostamento, nessun rename. Il collegamento al motore usa una strategia a livelli (`linking.mode`):
  1. `registry`: hardlink/symlink nello staging `engine/ComfyUI/models_registry/<categoria>/`
     (stesso volume NTFS, zero privilegi);
  2. fallback `direct`: registrazione della cartella sorgente in `engine/ComfyUI/extra_model_paths.yaml`
     (`base_path: <cartella del file>`, `<categoria>: .`), zero scritture su file, zero privilegi.
- **Conseguenze:** su volumi diversi (`M:` vs `E:`) la modalità `auto` usa sempre la registrazione
  diretta: il nome file visibile al loader resta il basename, garantendo la commutazione
  Safetensors/GGUF di `workflow_builder.py` senza modifiche. La Developer Mode non è obbligatoria.

## ADR-002 — Motore dedicato Mini-ComfyUI invece del riuso dell'installazione `M:`

- **Stato:** accettata
- **Contesto:** `M:\ComfyUI_windows_portable\ComfyUI` è un'installazione completa con decine di
  custom node. Il piano richiede un motore dedicato, headless, senza ComfyUI-Manager.
- **Decisione:** engine isolato in `engine/ComfyUI` (clone `--depth 1` + `H3-Optimizations` +
  `ComfyUI-GGUF`), avviato su loopback `127.0.0.1:8188` dentro un Windows Job Object
  (`KILL_ON_JOB_CLOSE`).
- **Conseguenze:** avvio più prevedibile, nessun conflitto di versione; costo di bootstrap una tantum.
  Alternativa (puntare `engine.comfy_dir` all'installazione `M:`) documentata ma non scelta: i
  custom node di terze parti presenti su `M:` allungano l'avvio e aumentano il rischio di regressioni.

## ADR-003 — Provenienza dei custom node: copia dalla libreria locale, clone come fallback

- **Stato:** accettata
- **Contesto:** il piano indica l'URL GitHub `h3-optimizations/h3-optimizations.git` come "da verificare"
  (nota di verifica nella checklist del piano). L'installazione `M:` contiene già
  `custom_nodes\H3-Optimizations` e `custom_nodes\ComfyUI-GGUF` funzionanti.
- **Decisione:** `bootstrap_engine.py` copia i custom node da un percorso locale candidato
  (`engine.local_custom_nodes_source`, default `M:\ComfyUI_windows_portable\ComfyUI\custom_nodes`)
  se presente, escludendo `.git`, `__pycache__`, `tests`, `example_workflows`, `.github`; in assenza,
  esegue il clone git dagli URL documentati. `--check` verifica la presenza finale.
- **Conseguze:** zero dipendenza da URL incerti; i binari/header nativi (`native/`, 53 MB) viaggiano con
  la copia. URL di `H3-Optimizations` corretto a
  dicembre 2026: `https://github.com/Zironic/H3-Optimizations`.

## ADR-004 — Convenzione tag reference nel prompt

- **Stato:** accettata
- **Contesto:** il tokenizer MiniMax H3 (`comfy/text_encoders/minimax.py`) costruisce la presentazione
  ref2va automaticamente: per ogni riferimento in ordine `<Picture i>: ` (+ blocco vision), poi il
  testo del prompt. I tag `<Image N>` scritti dall'utente restano testo semplice (convenzione UI),
  coerente con il workflow campione dell'utente.
- **Decisione:** la UI mantiene i tag `<Image N>` come shorthand testuali (allineati al workflow
  campione) e la documentazione dichiara che l'ancoraggio visivo effettivo è automatico e ordinato.
- **Conseguenze:** nessuna trasformazione del prompt lato server; l'ordine delle immagini caricate
  determina `<Picture 1..N>`.

## ADR-005 — Coda job: runtime in-memory + persistenza SQLite WAL

- **Stato:** accettata
- **Contesto:** il piano elenca `job_queue.py` (SQLite WAL) nell'alberatura ma l'implementazione di
  `main.py` usa una coda asincrona in-memory.
- **Decisione:** entrambe. `job_queue.py` fornisce `JobStore` (SQLite WAL: `jobs`, `download_tasks`)
  come registro durevole (list/get/update, storico paginato); la coda di esecuzione resta la
  `asyncio.Queue` FIFO single-worker del piano, con bridge di persistenza su ogni transizione.
- **Conseguenze:** contratto API completo (`GET /api/v1/jobs` paginato) e ripresa dello storico dopo
  il riavvio, senza rinunciare al vincolo single-GPU FIFO.

## ADR-006 — Aggiunte al contratto API rispetto all'implementazione guida del piano

- **Stato:** accettata
- **Contesto:** il contratto API del piano (§6) elenca `GET /api/v1/jobs` e `POST /api/v1/generate/sync`
  che non compaiono nello snippet di `main.py`.
- **Decisione:** implementare anche questi due endpoint, coerenti con il contratto documentato.
- **Conseguenze:** allineamento specifica/implementazione; `/generate/sync` supporta `Accept: video/mp4`
  per lo streaming diretto.

## ADR-007 — Template API derivato e verificato nodo-per-nodo

- **Stato:** accettata
- **Contesto:** il template del piano (8.9) è stato riconciliato con l'export reale del workflow
  `MINIMAX H3 - R2V 10SEC - 20MIN.json` presente in `M:`.
- **Decisione:** mantenere gli ID nodo 115-155 del piano; rimuovere i nodi solo-preview
  (`ModelPreviewOverrideKJ` 148, `LoadImageOutput` 150, `ResizeImageMaskNode` 155 orig.) collegando
  `H3SparseAttention` (154) direttamente a `BasicGuider` (126).
- **Conseguze:** il template è validabile contro `/object_info` reale; gli input `values.a` (131),
  `format.codec`/`codec` (149) e `multiple` (115) corrispondono agli schema verificati.

## ADR-008 — Setup portabile con destinazione selezionabile e ambiente indipendente

- **Stato:** accettata
- **Contesto:** il piano prevede `start.bat` + bootstrapper runtime; l'utente richiede un setup
  che permetta di definire la destinazione dell'app portabile, avvii l'ambiente indipendente
  (venv) e salvi in configurazione ogni percorso selezionato.
- **Decisione:** `app/portable_setup.py` (motore, testabile) + `setup/Setup.ps1` (UX Windows:
  folder picker, banner, conferme) + installer Inno Setup 6 (pagina destinazione, task
  motore/offline, privilegi lowest, `config.json` escluso dal payload). Il venv
  `runtime/venv` è l'ambiente indipendente; il wheelhouse `wheels/` consente
  l'installazione **offline** (`--offline`, `--no-index --find-links`).
- **Conseguenze:** nessun privilegio amministratore; percorsi derivati dalla base directory
  portabile ma tutti sovrascrivibili; auto-riparazione dei percorsi allo spostamento
  dell'albero (`ConfigStore._self_heal`). `MINIMAX_CONFIG` permette al setup di operare
  sulla configurazione della destinazione diversa dal sorgente.

## ADR-009 — Aggiornamento incrementale con preservazione dei dati utente

- **Stato:** accettata
- **Contesto:** in caso di aggiornamento il setup deve segnalare l'installazione esistente,
  installare solo le modifiche reali e mantenere configurazioni/dati utente.
- **Decisione:** rilevamento esistenza (`app/main.py` + `app_version`), confronto versione
  semver (`compare_versions`), backup `config.json.bak-<timestamp>`, delta sync via hash
  SHA256 (`sync_changed_files`) con esclusione permanente dei dati utente
  (`config.json`, `data/`, `models/`, `runtime/`, `engine/`, `outputs/`, `temp_downloads/`),
  reinstallazione dipendenze solo se `requirements.txt` è cambiato (marker hash), motore
  provisionato solo se assente.
- **Conseguenze:** upgrade idempotente (verificato: seconda esecuzione = 0 file modificati),
  nessuna perdita di API Key o percorsi personalizzati, versioning tracciato in `VERSION`
  e `app_version`. Test automatizzato: `tests/test_portable_update.py`.