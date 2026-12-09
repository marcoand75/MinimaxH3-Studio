# AGENTS.md — Regole operative per agenti AI e sviluppatori

Questo file definisce le convenzioni vincolanti per chi lavora (umano o agente) su questo repository.

## 1. Percorsi modello (regola assoluta)

- Tutti i file modello (`.safetensors` / `.gguf`) **puntano sempre e solo** alla libreria esistente:
  `M:\ComfyUI_windows_portable\ComfyUI\models`
- **Mai copiare, spostare o rinominare** i file modello. Nessuna duplicazione su disco.
- Il collegamento al motore avviene esclusivamente tramite:
  1. hardlink (`os.link`) quando sorgente e destinazione sono sullo stesso volume NTFS;
  2. symlink (`os.symlink`) come fallback (richiede Windows Developer Mode per volumi diversi);
  3. registrazione diretta della cartella sorgente in `engine/ComfyUI/extra_model_paths.yaml`
     (modalità `linking.mode = "auto"`: zero scrittura su file, zero privilegi).
- `config.json` deve contenere percorsi assoluti per-slot (un file per slot: UNet, Text Encoder,
  Video VAE, Audio VAE, Turbo LoRA).

## 2. Convenzioni di progetto

- Linguaggio documentazione e commit message: **italiano** (termini tecnici in inglese).
- Python 3.12/3.13, stile type hints, docstring in italiano.
- Nessuna dipendenza da rete per il funzionamento runtime (eccetto download opzionali dei pesi).
- Prima di modificare `app/templates/h3_ref2va_api.json`, verificare gli schema dei nodi contro
  una installazione ComfyUI reale (vedi `docs/MODELS.md` per le fonti di verità usate).

## 3. Git

- Commit frequenti e atomici per gruppo logico di file, con messaggio che riporti step e implementazione.
- Non committare mai: `runtime/`, `engine/ComfyUI/` (contenuto installato), `outputs/`, `temp_downloads/`,
  `models/`, `data/*.db`.
- Non modificare `.kilo/`/`AGENTS.md`/`.gitignore` rigorosamente: ogni modifica è consentita ma va motivata nel messaggio di commit.

## 4. Verità tecniche accertate (da non reinventare)

- Nodo `MiniMaxH3ReferenceToVideo` è **nativo del core ComfyUI** (`comfy_extras/nodes_minimax_h3.py`),
  con input Autogrow `ref_images` (`io.Autogrow.TemplatePrefix`, prefix `ref_image_`, min 0 max 9).
  Nel prompt API va passato come **dict** `{"ref_images": {"ref_image_0": [link], ...}}`
  (`Autogrow.Type = dict[str, Any]`; `execute()` riceve `ref_images` come dict). Passare
  `ref_image_0` come input top-level genera `TypeError: ... unexpected keyword argument
  'ref_image_0'. Did you mean 'ref_images'?`.
- Le reference image sono presentate automaticamente al tokenizer come `<Picture i>: ` (+ blocco vision);
  i tag `<Image N>` scritti nel prompt dell'utente sono testo semplice e restano convenzione UI/utente.
- `H3MemoryOptimization`, `H3AIMDOResidencyLimiter`, `H3SparseAttention` provengono dal custom node
  `H3-Optimizations` (obbligatorio). `UnetLoaderGGUF`/`CLIPLoaderGGUF` da `ComfyUI-GGUF`.
- Lunghezza frame H3: `raw = max(5, round(sec*24)); frames = raw + (5 - (raw % 17)) % 17`
  (replica esatta dell'espressione del nodo `ComfyMathExpression` 131 del workflow campione).

## 5. Comportamento agenti

- Analizzare prima il codice esistente; modifiche minimali e mirate, senza refactor non richiesti.
- Dopo ogni modifica sostanziale: verificare sintassi/JSON e aggiornare `CHANGELOG.md`.