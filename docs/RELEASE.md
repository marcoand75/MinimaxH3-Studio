# RELEASE.md — Processo di rilascio

Versioning **SemVer** (`MAJOR.MINOR.PATCH`). La versione canonica è in
[`VERSION`](../VERSION); ogni installazione la espone anche come `app_version`
nel proprio `config.json` (aggiornata dal setup).

## 1. Preparazione

1. Aggiorna `CHANGELOG.md` nel repository (sezione `Unreleased` → nuova
   versione con la data).
2. Crea le note di rilascio **bilingui** in
   `docs/RELEASE_NOTES/<versione>.md` (italiano +English summary).
3. Verifica i test:

```powershell
py -m compileall -q app tests
py tests/test_graph_offline.py
py tests/test_portable_update.py
```

## 2. Tag

```powershell
$version = (Get-Content VERSION -Raw).Trim()
git commit -am "release: $version"
git tag -a "v$version" -m "MiniMax H3 Studio $version"
git push origin main --tags
```

## 3. Build e pubblicazione (automatica)

Il push del tag attiva `.github/workflows/release.yml` nel repository:

1. verifica che `VERSION` corrisponda al tag;
2. esegue i test offline;
3. costruisce il wheelhouse (`win_amd64`) e il pacchetto portable;
4. crea la GitHub Release con le note `docs/RELEASE_NOTES/<v>.md` e carica:
   - `MiniMaxH3-Studio-<v>-portable.zip`
   - `MiniMaxH3-Studio-<v>-wheels.zip`
5. il job `package-linux` (dopo quello Windows) esegue i test su Ubuntu, costruisce
   `tools/build_portable.sh --with-wheelhouse` e aggiunge alla stessa release
   `MiniMaxH3-Studio-<v>-linux.tar.gz`.

L'installer `.exe` (Inno Setup) si builda in locale con
`pwsh tools/build_installer.ps1 -WithWheelhouse` e si allega manualmente alla
release (Inno Setup non è disponibile nel runner GitHub).

## 4. Post-release

- Verifica che il download del portable zip + setup funzioni su una macchina
  pulita (test "fresh install" → Wizard → generazione 2s).
- Verifica l'aggiornamento da una installazione precedente (banner upgrade,
  backup config, delta file).
- Chiudi la milestone; eventuale annuncio nelle discussioni.

## 5. Aggiornamento del versioning

| Cambio | Bump | Esempio |
| --- | --- | --- |
| Fix retrocompatibili | PATCH | 1.0.0 → 1.0.1 |
| Nuove funzionalità retrocompatibili | MINOR | 1.0.1 → 1.1.0 |
| Rottura config/API/grafo | MAJOR | 1.1.0 → 2.0.0 |

Modifiche allo schema di `config.json` o al template API
(`app/templates/h3_ref2va_api.json`) richiedono sempre un MAJOR o una nota di
migrazione nelle release notes.