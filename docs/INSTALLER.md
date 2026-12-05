# Installazione portabile e aggiornamento

MiniMax H3 Studio si distribuisce come **app portabile**: un pacchetto che
include tutto il codice e, opzionalmente, il *wheelhouse* delle dipendenze per
installare l'ambiente **senza rete**. Il setup chiede la cartella di
destinazione, crea l'ambiente indipendente, sincronizza i modelli puntati a
`M:` e (opzionale) provisiona il motore Mini-ComfyUI.

## 1. Pacchetti disponibili

| Pacchetto | Contenuto | Uso |
| --- | --- | --- |
| `MiniMaxH3-Studio-<v>-portable.zip` | app completa (codice, UI, template, documentazione) | estrai dove vuoi e lancia `setup\Setup.ps1` |
| `MiniMaxH3-Studio-<v>-wheels.zip` | wheelhouse offline delle dipendenze Python | estrailo nella cartella dell'app come `wheels\` prima del setup |
| `MiniMaxH3-Studio-<v>-setup.exe` | installer Windows (Inno Setup) | doppio click: chiede la destinazione e avvia il setup |

## 2. Installazione nuova (pacchetto zip)

```powershell
# 1. estrai il pacchetto, es. in C:\MiniMaxH3-Studio
Expand-Archive .\MiniMaxH3-Studio-1.0.0-portable.zip -DestinationPath C:\MiniMaxH3-Studio

# 2. (opzionale, installazione offline) estrai il wheelhouse
Expand-Archive .\MiniMaxH3-Studio-1.0.0-wheels.zip -DestinationPath C:\MiniMaxH3-Studio\wheels

# 3. avvia il setup (scegli destinazione, modelli, cartelle)
powershell -ExecutionPolicy Bypass -File C:\MiniMaxH3-Studio\setup\Setup.ps1
```

Se lanci `Setup.ps1` dalla cartella appena estratta, la destinazione predefinita
è la cartella stessa (vera app portatile). Con `-Destination` puoi invece
installare/copiare l'app in un'altra cartella:

```powershell
powershell -ExecutionPolicy Bypass -File setup\Setup.ps1 -Destination D:\Apps\MiniMaxH3
```

## 3. Installazione da installer (.exe)

1. Doppio click su `MiniMaxH3-Studio-<v>-setup.exe`.
2. Scegli la **cartella di destinazione** (default: `%ProgramFiles%\MiniMaxH3-Studio`
   o cartella utente — nessun privilegio amministratore richiesto).
3. Seleziona i componenti:
   - **Installa il motore Mini-ComfyUI ora** (~3 GB, clone di ComfyUI + PyTorch
     CUDA; richiede rete — deseleziona per farlo dopo);
   - **Installa dipendenze dal wheelhouse incluso** (offline, se il wheelhouse
     è stato incluso nel pacchetto);
   - **Avvia al termine**.
4. Il setup rileva la libreria modelli (`M:\ComfyUI_windows_portable\ComfyUI\models`
   per default) e precompila i 5 slot nel `config.json`.

## 4. Aggiornamento di una installazione esistente

Se la cartella di destinazione contiene già un'installazione, il setup:

1. **lo rileva e lo segnala** con versione installata e versione del pacchetto
   (confronto semver);
2. salva un **backup** della configurazione (`config.json.bak-<timestamp>`);
3. **installa solo le modifiche reali**: confronto hash SHA256 file per file —
   aggiorna i cambiati, aggiunge i nuovi, rimuove quelli non più presenti nel
   pacchetto;
4. **preserva** configurazioni, dati utente, output, immagini di riferimento e
   impostazioni (inclusi `output_dir`/`temp_download_dir` personalizzati e
   l'API Key);
5. aggiorna l'ambiente solo se necessario: le dipendenze vengono reinstallate
   solo se `requirements.txt` è cambiato; il motore solo se assente;
6. aggiorna il versioning (`app_version` in `config.json` e `VERSION`).

Aggiornare è quindi sempre idempotente: rilanciare il setup della stessa
versione non modifica nulla.

```powershell
# aggiornamento dallo stesso pacchetto o da uno nuovo
powershell -ExecutionPolicy Bypass -File setup\Setup.ps1 -Destination C:\MiniMaxH3-Studio
```

Parametri avanzati: `-Force` (reinstalla dipendenze anche se invariate),
`-NoBackup` (salta il backup), `-Offline` (usa il wheelhouse locale).

## 5. Tutti i percorsi sono selezionabili e salvati

Il setup accetta (e la UI/API permette di modificare in ogni momento):

| Percorso | Parametro | Default |
| --- | --- | --- |
| Cartella installazione portabile | `-Destination` / `--install-dir` | cartella del pacchetto |
| Libreria modelli | `-ModelsDir` / `--models-dir` | `M:\...\ComfyUI\models` (auto-rilevata) |
| custom_nodes sorgente | `-CustomNodesDir` / `--comfy-nodes-dir` | `M:\...\ComfyUI\custom_nodes` (auto-rilevata) |
| Output video | `-OutputDir` / `--output-dir` | `<install>\outputs` |
| Download temporanei | `-TempDir` / `--temp-dir` | `<install>\temp_downloads` |
| Staging reference | `-StagingDir` / `--staging-dir` | `<install>\data\inputs` |

In modalità interattiva i parametri non forniti vengono richiesti con
selezione cartella nativa di Windows. Tutto viene salvato in `config.json`
(scrittura atomica) e resta modificabile da UI/API dopo l'installazione.

I **file modello** restano sempre su `M:` con puntamento diretto: nessuna copia,
nessuno spostamento (vedi `docs/MODELS.md`).

## 6. Requisiti e portabilità

- Windows 10/11 x64; Python 3.12/3.13 di sistema solo per il primo setup
  (dopo, l'app usa il proprio venv in `runtime\venv`).
- Installazione **senza privilegi di amministratore** (cartella utente o
  unità rimovibile: l'app è portabile).
- Spostando l'intera cartella su un altro percorso, al primo avvio i percorsi
  derivati vengono **riallineati automaticamente** alla nuova posizione; i
  percorsi personalizzati dall'utente restano intatti.

## 7. Creare i pacchetti

Vedi [`docs/BUILD.md`](BUILD.md) (wheelhouse, portable zip, installer) e
[`docs/RELEASE.md`](RELEASE.md) (processo di rilascio e versioning).