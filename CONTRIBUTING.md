# Contributing / Contribuzione

Grazie per il tempo che dedichi a **MiniMax H3 Studio & API Server**.
Thanks for taking the time to help **MiniMax H3 Studio & API Server**.

Il progetto è bilingue: le modifiche che riguardano l'utente finale toccano sia
la versione italiana sia quella inglese (README, documenti in `docs/`).

---

## IT

### Ambiente

- **Python 3.12/3.13** su Windows 10/11 x64.
- Installazione di lavoro: `setup\Setup.ps1` (crea il venv isolato, installa le
  dipendenze da `requirements.txt` o dal wheelhouse `wheels/`, sincronizza i
  modelli puntati a `M:` e provisiona il motore Mini-ComfyUI).
- I file modello **non** stanno nel repository: sono puntati per percorso
  assoluto dal `config.json` (libreria `M:\ComfyUI_windows_portable\ComfyUI\models`).
  Mai copiarli o spostarli nel repo.

### Prima di aprire una pull request

```powershell
py -m compileall -q app tests
py tests/test_graph_offline.py
py -c "import json; json.load(open('config.json', encoding='utf-8'))"
```

- Nessun segreto, percorso personale, IP o file modello nel diff.
- `config.json` versionato contiene i percorsi della macchina di sviluppo:
  modificarlo solo se indispensabile e motivarlo nel messaggio di commit.
- Le modifiche al template `app/templates/h3_ref2va_api.json` vanno verificate
  contro una installazione ComfyUI reale (vedi `docs/MODELS.md`).

### Commits

Un messaggio per modifica, in stile Conventional Commits, in italiano:

```
feat(setup): selezione cartella modelli nel wizard portatile
fix(assets): fallback a registrazione diretta su volumi diversi
docs(api): contratto di /api/v1/generate/sync
```

### Rilasci

Versioning SemVer, versione in [`VERSION`](VERSION), note di rilascio bilingui in
`docs/RELEASE_NOTES/<versione>.md`, pacchetti prodotti da `tools/build_portable.ps1`
e `tools/build_installer.ps1` (vedi [`docs/RELEASE.md`](docs/RELEASE.md)).

---

## EN

### Environment

- **Python 3.12/3.13** on Windows 10/11 x64.
- Working install: `setup\Setup.ps1` (isolated venv, dependencies from
  `requirements.txt` or the bundled `wheels/` wheelhouse, model sync from `M:`,
  Mini-ComfyUI engine provisioning).
- Model files are **not** in the repository: they are referenced by absolute
  path from `config.json` (library `M:\ComfyUI_windows_portable\ComfyUI\models`).
  Never copy or move them into the repo.

### Commits

Conventional Commits, Italian language (technical terms in English), one commit
per logical change.

### Releases

SemVer, version in [`VERSION`](VERSION), bilingual release notes in
`docs/RELEASE_NOTES/<version>.md`, packages built by `tools/build_portable.ps1`
and `tools/build_installer.ps1` (see [`docs/RELEASE.md`](docs/RELEASE.md)).