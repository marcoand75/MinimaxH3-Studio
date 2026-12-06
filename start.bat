@echo off
setlocal EnableDelayedExpansion
title MiniMax H3 Studio & API Server

cd /d "%~dp0"
set "INSTALL_DIR=%cd%"
set "RUNTIME_DIR=%INSTALL_DIR%\runtime"
set "VENV_DIR=%RUNTIME_DIR%\venv"
set "APP_DIR=%INSTALL_DIR%\app"

echo ============================================================================
echo  MiniMax H3 Studio ^& API Server
echo ============================================================================

if not exist "%APP_DIR%" (
    echo [ERRORE] Cartella app non trovata in %APP_DIR%.
    echo          Esegui prima setup\Setup.ps1.
    pause
    exit /b 1
)
if not exist "%RUNTIME_DIR%" mkdir "%RUNTIME_DIR%"
if not exist "%INSTALL_DIR%\data\inputs" mkdir "%INSTALL_DIR%\data\inputs"

:: 1. Ambiente Python isolato (venv) — creato dal setup; in caso di prima
::    esecuzione diretta viene creato al volo (nessuna dipendenza esterna).
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo [1/3] Ambiente isolato non trovato: avvio setup portatile minimale...
    where python >nul 2>&1
    if !errorlevel! neq 0 (
        echo       Python non trovato: installa Python 3.12/3.13 oppure
        echo       esegui setup\Setup.ps1 dalla cartella del pacchetto.
        pause
        exit /b 1
    )
    python -m app.portable_setup --install-dir "%INSTALL_DIR%" --non-interactive --skip-engine
    if not exist "%VENV_DIR%\Scripts\python.exe" (
        echo [ERRORE] Creazione ambiente fallita.
        pause
        exit /b 1
    )
)

:: 2. Dipendenze (marker; installa da requirements.txt se mancante)
if not exist "%VENV_DIR%\.orchestrator_ready" (
    echo [2/3] Installazione dipendenze orchestratore...
    "%VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip
    "%VENV_DIR%\Scripts\python.exe" -m pip install -r "%INSTALL_DIR%\requirements.txt"
    if errorlevel 1 (
        echo       Installazione dipendenze fallita.
        pause
        exit /b 1
    )
    echo ready > "%VENV_DIR%\.orchestrator_ready"
)

:: 3. Scelta porta libera (8000 -> 8001 -> ... ) e avvio server
set "PORT="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$p=8000; while ($p -lt 8100) { $busy = (Test-NetConnection -ComputerName 127.0.0.1 -Port $p -WarningAction SilentlyContinue -InformationLevel Quiet); if (-not $busy) { $p; break }; $p++ }"`) do set "PORT=%%P"
if not defined PORT set "PORT=8000"

echo [3/3] Avvio MiniMax H3 Server sulla porta !PORT! ...
start "" /min powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$u='http://127.0.0.1:!PORT!/health'; for($i=0;$i -lt 120;$i++){ try { $r=Invoke-WebRequest -Uri $u -UseBasicParsing -TimeoutSec 2; if($r.StatusCode -eq 200){ Start-Process $u; break } } catch {}; Start-Sleep -Milliseconds 500 }"

"%VENV_DIR%\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port !PORT! --log-level info

pause