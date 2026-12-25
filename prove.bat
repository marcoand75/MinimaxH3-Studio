@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul <nul
set "PYTHONIOENCODING=utf-8"
title Prove MiniMax H3 Studio
set "PY=runtime\venv\Scripts\python.exe"
if not exist "%PY%" (
    echo Ambiente Python non trovato: avvia prima setup\Setup.ps1
    pause
    exit /b 1
)
:menu
echo.
echo   PROVE MINIMAX H3 STUDIO
echo   1. Avvia o continua, con pausa automatica dopo le ore che scegli
echo   2. Avvia o continua fino alla fine
echo   3. Metti in pausa subito (le clip gia' fatte restano)
echo   4. Metti in pausa alla fine della prova in corso
echo   5. Cosa e' fatto e cosa manca
echo   0. Esci
echo   Mentre le prove girano, apri di nuovo questo file per metterle in pausa.
set "SCELTA="
set /p "SCELTA=Scelta: "
if "%SCELTA%"=="1" goto ore
if "%SCELTA%"=="2" "%PY%" tools\prove_complete.py --run all
if "%SCELTA%"=="3" "%PY%" tools\prove_complete.py --ferma
if "%SCELTA%"=="4" "%PY%" tools\prove_complete.py --ferma dopo
if "%SCELTA%"=="5" "%PY%" tools\prove_complete.py --stato
if "%SCELTA%"=="0" exit /b 0
goto menu
:ore
set "ORE=2"
set /p "ORE=Quante ore? [2] "
"%PY%" tools\prove_complete.py --run all --ore %ORE%
goto menu
