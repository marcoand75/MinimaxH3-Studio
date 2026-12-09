@echo off
setlocal EnableDelayedExpansion
title MiniMax H3 Studio ^& API Server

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

:: 3. Avvio applicazione: finestra desktop nativa (pywebview) con menu
::    Inizia/Configura; se pywebview non è disponibile, fallback browser.
echo [3/3] Avvio MiniMax H3 Studio...
set "PYTHONW=%VENV_DIR%\Scripts\pythonw.exe"
if not exist "%PYTHONW%" set "PYTHONW=%VENV_DIR%\Scripts\python.exe"

if defined H3_NO_DESKTOP (
    echo       H3_NO_DESKTOP impostata: avvio in modalita browser.
    goto :browser
)
"%VENV_DIR%\Scripts\python.exe" -c "import importlib.util,sys; sys.exit(0 if importlib.util.find_spec('webview') else 1)" >nul 2>&1
if errorlevel 1 (
    echo       pywebview non disponibile: avvio in modalita browser.
    goto :browser
)

echo       Apertura finestra applicazione ^(splash + menu Inizia/Configura^)...
set "DLOG=%RUNTIME_DIR%\desktop-error-%RANDOM%%RANDOM%.log"
"%PYTHONW%" -m app.desktop >"%DLOG%" 2>&1
if errorlevel 1 (
    echo       Finestra nativa non avviata. Errore rilevato:
    if exist "%DLOG%" type "%DLOG%"
    if exist "%DLOG%" del "%DLOG%" >nul 2>&1
    echo       Fallback al browser.
    goto :browser
)
if exist "%DLOG%" del "%DLOG%" >nul 2>&1
pause
exit /b 0

:browser
:: 3b. Porta TCP: valuto se 8000 è occupato; se sì passo a una porta nuova
::     casuale libera (test bind reale, istantaneo — niente scan lento).
echo [3/3] Selezione porta TCP...
set "PORT="
for /f "usebackq delims=" %%P in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "function Test-Free($port){try{$l=New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Any,$port);$l.Start();$l.Stop();return $true}catch{return $false}}; if(Test-Free 8000){Write-Output 8000}else{$c=0; $tries=0; do{$c=Get-Random -Minimum 8001 -Maximum 65536; $tries++}while((-not (Test-Free $c)) -and ($tries -lt 40)); if(Test-Free $c){Write-Output $c}}"`) do set "PORT=%%P"
if not defined PORT (
    echo [ATTENZIONE] Selezione porta non riuscita: utilizzo 8000.
    set "PORT=8000"
)
if "%PORT%"=="8000" (
    echo       Porta 8000 libera: avvio MiniMax H3 Server...
) else (
    echo       Porta 8000 occupata: proseguo sulla porta nuova casuale !PORT!...
    > "%RUNTIME_DIR%\last_port.txt" echo !PORT!
)

:: 4. Apertura browser: attende che il server risponda su /health, poi apre la UI
start "" /min powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$h='http://127.0.0.1:!PORT!/health'; $u='http://127.0.0.1:!PORT!/'; for($i=0;$i -lt 120;$i++){ try { $r=Invoke-WebRequest -Uri $h -UseBasicParsing -TimeoutSec 2; if($r.StatusCode -eq 200){ Start-Process $u; break } } catch {}; Start-Sleep -Milliseconds 500 }"

:: 5. Server in foreground (la console mostra il log; CTRL+C o chiusura finestra termina)
echo       Avvio MiniMax H3 Server sulla porta !PORT! ...
"%VENV_DIR%\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port !PORT! --log-level info
pause