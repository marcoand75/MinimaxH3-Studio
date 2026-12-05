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
echo  MiniMax H3 Studio ^& API Server - Bootstrapper Production
echo ============================================================================

if not exist "%RUNTIME_DIR%" mkdir "%RUNTIME_DIR%"
if not exist "%APP_DIR%" mkdir "%APP_DIR%"
if not exist "%INSTALL_DIR%\data" mkdir "%INSTALL_DIR%\data"
if not exist "%INSTALL_DIR%\data\inputs" mkdir "%INSTALL_DIR%\data\inputs"

:: 1. Verifica o crea l'ambiente Python isolato (venv) se non presente
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo [1/3] Rilevamento ambiente Python isolato...
    where python >nul 2>&1
    if !errorlevel! equ 0 (
        echo       Python di sistema trovato. Creazione venv in %VENV_DIR%...
        python -m venv "%VENV_DIR%"
    ) else (
        echo       Python non trovato. Download Python 3.12.8 Embeddable + virtualenv...
        if not exist "%PYTHON_DIR%" mkdir "%PYTHON_DIR%"
        powershell -NoProfile -ExecutionPolicy Bypass -Command ^
            "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip' -OutFile '%RUNTIME_DIR%\py.zip'; Expand-Archive -Path '%RUNTIME_DIR%\py.zip' -DestinationPath '%PYTHON_DIR%' -Force; Remove-Item '%RUNTIME_DIR%\py.zip'"
        powershell -NoProfile -ExecutionPolicy Bypass -Command ^
            "(Get-Content '%PYTHON_DIR%\python312._pth') -replace '#import site','import site' | Set-Content '%PYTHON_DIR%\python312._pth'"
        powershell -NoProfile -ExecutionPolicy Bypass -Command ^
            "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest -Uri 'https://bootstrap.pypa.io/get-pip.py' -OutFile '%PYTHON_DIR%\get-pip.py'"
        "%PYTHON_DIR%\python.exe" "%PYTHON_DIR%\get-pip.py" --no-warn-script-location
        "%PYTHON_DIR%\python.exe" -m pip install --no-warn-script-location virtualenv
        "%PYTHON_DIR%\python.exe" -m virtualenv "%VENV_DIR%"
    )
)

:: 2. Installazione dipendenze dell'Orchestratore FastAPI (veloce, < 30MB)
if not exist "%VENV_DIR%\.orchestrator_ready" (
    echo [2/3] Installazione dipendenze Server Orchestratore...
    "%VENV_DIR%\Scripts\python.exe" -m pip install --upgrade pip
    "%VENV_DIR%\Scripts\python.exe" -m pip install fastapi "uvicorn[standard]" pydantic pydantic-settings httpx aiofiles aiosqlite psutil nvidia-ml-py pyyaml websockets python-multipart
    echo ready > "%VENV_DIR%\.orchestrator_ready"
)

:: 3. Avvio Server Orchestratore (apre automaticamente Setup Wizard o Dashboard)
echo [3/3] Avvio MiniMax H3 Server su http://127.0.0.1:8000 ...
start "" "http://127.0.0.1:8000"
"%VENV_DIR%\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --log-level info

pause