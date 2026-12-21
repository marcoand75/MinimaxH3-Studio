# BUILD.md — Build locale e packaging

Questo documento descrive come produrre i pacchetti distributivi di
**MiniMax H3 Studio & API Server** su una macchina di sviluppo Windows.

## Prerequisiti

- Windows 10/11 x64, PowerShell 5.1+ (o pwsh 7+).
- Python 3.12/3.13 (`py` launcher consigliato) con `pip`.
- [Inno Setup 6](https://jrsoftware.org/isdl.php) (solo per l'installer `.exe`);
  se assente, i build producono comunque lo zip portable.

## 1. Test pre-build

```powershell
py -m compileall -q app tests
py tests/test_graph_offline.py
py tests/test_portable_update.py
py -c "import json; json.load(open('config.json', encoding='utf-8'))"
```

## 2. Wheelhouse (dipendenze offline)

Il wheelhouse rende l'installazione **indipendente dalla rete**:

```powershell
New-Item -ItemType Directory -Path wheels -Force
py -m pip download -r requirements.txt -d wheels --only-binary=:all: --platform win_amd64 --python-version 3.12
```

Viene generato su Windows, quindi contiene le wheel `win_amd64` corrette
(comprese quelle binarie: pydantic-core, ecc.).

## 3. Pacchetto portable (zip)

```powershell
pwsh tools/build_portable.ps1 -WithWheelhouse
```

Produce:

- `dist/portable-stage/` — albero staging (esclusi runtime, engine installato,
  output, cache, dati utente);
- `dist/MiniMaxH3-Studio-<v>-portable.zip` — il pacchetto (con `wheels/` se
  `-WithWheelhouse`).

### 3b. Pacchetto portable Linux (tar.gz)

```bash
tools/build_portable.sh --with-wheelhouse
```

Produce `dist/MiniMaxH3-Studio-<v>-linux.tar.gz` (wheelhouse manylinux x86_64 per
Python 3.12 se `--with-wheelhouse`). Il formato tar.gz conserva i permessi di
`start.sh`/`setup/setup.sh` e impedisce che le installazioni Windows lo scelgano come
aggiornamento (cercano solo `.zip`). Il workflow `release.yml` lo pubblica con il job
`package-linux`, dopo il pacchetto Windows. Vedi [`LINUX.md`](LINUX.md).

## 4. Installer Windows (Inno Setup)

```powershell
pwsh tools/build_installer.ps1 -WithWheelhouse
```

Produce `dist/installer/MiniMaxH3-Studio-<v>-setup.exe` con:

- pagina di scelta **destinazione** (nessun privilegio amministratore);
- task "installa motore Mini-ComfyUI ora" e "dipendenze offline";
- post-install che esegue `setup\Setup.ps1` (creazione ambiente, sync modelli).

Se Inno Setup non è installato, lo script si interrompe con un messaggio e
lascia lo zip portable in `dist/`.

## 5. Eseguibile singolo (opzionale, PyInstaller)

Per un `<install>\MiniMaxH3Studio.exe` che avvia direttamente il server senza
venv separato:

```powershell
py -m pip install pyinstaller
py -m PyInstaller --noconfirm --onedir --name MiniMaxH3Studio ^
  --add-data "app\ui\index.html;app\ui" ^
  --add-data "app\templates\h3_ref2va_api.json;app\templates" ^
  --hidden-import uvicorn --hidden-import websockets --hidden-import aiosqlite ^
  --collect-submodules app app\__main__.py
```

con `app\__main__.py` che avvia uvicorn:

```python
import uvicorn
from app.main import app

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)
```

Note:

- l'eseguibile non include il motore ComfyUI né i modelli: restato il setup
  (`py -m app.bootstrap_engine`) per il provisioning;
- la licenza del bootloader PyInstaller (GPL-2.0 con eccezione) consente la
  redistribuzione del binario sotto licenza MIT propria — vedi
  `THIRD-PARTY-NOTICES.txt`;
- il percorso di distribuzione **raccomandato** resta portable zip + installer
  (trasparente, riparabile, aggiornabile con il setup).

## 6. Pulizia

```powershell
Remove-Item -Recurse -Force dist, wheels -ErrorAction SilentlyContinue
```

`dist/` e `wheels/` sono gitignorati: si rigenerano a ogni build.