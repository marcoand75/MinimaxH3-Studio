@echo off
setlocal EnableDelayedExpansion
title MiniMax H3 Studio & API Server

cd /d "%~dp0"
set "INSTALL_DIR=%cd%"
set "RUNTIME_DIR=%INSTALL_DIR%\runtime"
set "PYTHON_DIR=%RUNTIME_DIR%\python"
set "VENV_DIR=%RUNTIME_DIR%\venv"
set "APP_DIR=%INSTALL_DIR%\app"

echo ============================================================================
echo  MiniMax H3 Studio ^& API Server
echo ============================================================================

if not exist "%APP_DIR%" (
    echo [ERRORE] Cartella app non trovata in %APP_DIR%.
    echo          Esegui prima setup\Setup.ps1 dalla cartella del pacchetto.
    pause
    exit /b 1
)
if not exist "%RUNTIME_DIR%" mkdir "%RUNTIME_DIR%"
if not exist "%INSTALL_DIR%\data\inputs" mkdir "%INSTALL_DIR%\data\inputs"

:: 1. Ambiente Python isolato (venv) — creato dal setup; in caso di prima
::    esecuzione diretta di start.bat viene creato al volo con il modulo
::    di setup portabile (nessuna dipendenza esterna richiesta).
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo [1/3] Ambiente isolato non trovato: avvio setup portatile minimale...
    where python >nul 2>&1
    if !errorlevel! neq 0 (
        echo       Python non trovato: installa Python 3.12/3.13 oppure
        echo       esegui setup\Setup.ps1 con il pacchetto portable completo.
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

:: 2. Dipendenze (verifica marker; installa via requirements.txt se mancante)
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

:: 3. Avvio server (apre la Web UI: Setup Wizard se configurazione incompleta)
echo [3/3] Avvio MiniMax H3 Server su http://127.0.0.1:8000 ...
start "" "http://127.0.0.1:8000"
"%VENV_DIR%\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --log-level info

pause