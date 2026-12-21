# =====================================================================
#  MiniMax H3 Studio & API Server — Setup portatile (Windows)
# =====================================================================
#  Definisce la cartella di installazione portabile e avvia il setup
#  completo: ambiente indipendente (venv), dipendenze (anche offline dal
#  wheelhouse), sincronizzazione modelli puntati a M:, provisioning
#  motore. Tutti i percorsi sono selezionabili e salvati in config.json.
#
#  Uso:
#     powershell -ExecutionPolicy Bypass -File setup\Setup.ps1
#     powershell -ExecutionPolicy Bypass -File setup\Setup.ps1 -Destination D:\Apps\MiniMaxH3
#     setup\Setup.ps1 -ModelsDir M:\ComfyUI_windows_portable\ComfyUI\models -SkipEngine
#
#     setup\Setup.ps1 -Gpu intel     (Intel Arc serie B, sperimentale)
#
#  Parametri non forniti in modalità interattiva vengono richiesti con
#  selezione cartella (file/folder picker nativo Windows).
# =====================================================================
[CmdletBinding()]
param(
    [string] $Destination = "",
    [string] $ModelsDir = "",
    [string] $CustomNodesDir = "",
    [string] $OutputDir = "",
    [string] $TempDir = "",
    [string] $StagingDir = "",
    [switch] $Offline,
    [switch] $Force,
    [switch] $NoBackup,
    [switch] $SkipEngine,
    [switch] $SkipTorch,
    [switch] $StartApp,
    [ValidateSet("", "nvidia", "intel")]
    [string] $Gpu = "",
    [switch] $NonInteractive
)

$ErrorActionPreference = "Stop"
$SourceRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path

function Write-Step([string] $Message) {
    Write-Host "[setup] $Message" -ForegroundColor Cyan
}

function Get-FolderFromDialog([string] $Description, [string] $InitialDirectory = "") {
    Add-Type -AssemblyName System.Windows.Forms -ErrorAction SilentlyContinue
    $dialog = New-Object System.Windows.Forms.FolderBrowserDialog
    $dialog.Description = $Description
    $dialog.ShowNewFolderButton = $true
    if ($InitialDirectory -and (Test-Path -LiteralPath $InitialDirectory)) {
        $dialog.SelectedPath = $InitialDirectory
    }
    if ($dialog.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        return $dialog.SelectedPath
    }
    return ""
}

function Get-PythonLauncher() {
    $candidates = @("py", "python", "python3")
    foreach ($name in $candidates) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) {
            try {
                $version = & $cmd --version 2>&1
                if ($version -match "Python 3\.(1[0-3])") { return $cmd.Source }
            } catch { }
        }
    }
    return ""
}

function Test-IntelArcOnly() {
    # Vero solo con una Arc serie B e nessuna scheda NVIDIA.
    try {
        $cards = @(Get-CimInstance Win32_VideoController -ErrorAction Stop)
    } catch { return $false }
    if ($cards | Where-Object { $_.PNPDeviceID -match "VEN_10DE" }) { return $false }
    return [bool]($cards | Where-Object { $_.PNPDeviceID -match "VEN_8086&DEV_E2[0-9A-F]{2}" })
}

function Get-Python313() {
    if (Get-Command "py" -ErrorAction SilentlyContinue) {
        try {
            $exe = & py -3.13 -c "import sys; print(sys.executable)" 2>$null
            if ($LASTEXITCODE -eq 0 -and $exe) { return "$exe".Trim() }
        } catch { }
    }
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) {
            try {
                $version = & $cmd --version 2>&1
                if ($version -match "Python 3\.13") { return $cmd.Source }
            } catch { }
        }
    }
    return ""
}

# ---------------------------------------------------------------------
# 1.Destinazione installazione portabile
# ---------------------------------------------------------------------
if (-not $Destination) {
    if ($NonInteractive) {
        $Destination = $SourceRoot
    } else {
        $default = Join-Path $env:LOCALAPPDATA "MiniMaxH3-Studio"
        Write-Host ""
        Write-Host " Cartella di installazione portabile." -ForegroundColor Yellow
        Write-Host " Invio per usare: $default" -ForegroundColor Gray
        $answer = Read-Host " Destinazione [$default]"
        $Destination = if ($answer) { $answer } else { $default }
        if (-not (Test-Path -LiteralPath $Destination)) {
            $picked = Get-FolderFromDialog "Seleziona o crea la cartella di installazione portabile" $Destination
            if ($picked) { $Destination = $picked }
        }
    }
}
if (-not (Test-Path -LiteralPath $Destination)) {
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
}
$Destination = (Resolve-Path -LiteralPath $Destination).Path
Write-Step "Installazione portabile in: $Destination"

# Copia dell'albero se la destinazione differisce dalla cartella del setup
if ($Destination -ne $SourceRoot) {
    Write-Step "Copia dei file dell'app nella destinazione..."
    New-Item -ItemType Directory -Path $Destination -Force | Out-Null
    $robocopyArgs = @(
        $SourceRoot, $Destination,
        "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NC", "/NP",
        "/XD", "$SourceRoot\runtime", "$SourceRoot\engine\ComfyUI",
        "$SourceRoot\outputs", "$SourceRoot\temp_downloads",
        "$SourceRoot\data", "$SourceRoot\.git", "$SourceRoot\__pycache__"
    )
    $null = & robocopy @robocopyArgs
    if ($LASTEXITCODE -ge 8) { throw "Copia nella destinazione fallita (robocopy exit=$LASTEXITCODE)" }
    Write-Step "Copia completata."
}

# ---------------------------------------------------------------------
# 2.Percorsi selezionabili (modelli, output, temp, staging)
# ---------------------------------------------------------------------
if (-not $ModelsDir -and -not $NonInteractive) {
    $auto = $env:COMFYUI_MODELS_DIR
    if (-not $auto) { $auto = "M:\ComfyUI_windows_portable\ComfyUI\models" }
    if (-not (Test-Path -LiteralPath $auto)) { $auto = "" }
    $answer = Read-Host " Cartella libreria modelli ComfyUI [invio = $auto]"
    $ModelsDir = if ($answer) { $answer } else { $auto }
    if (-not $ModelsDir) {
        $picked = Get-FolderFromDialog "Seleziona la cartella models di ComfyUI"
        if ($picked) { $ModelsDir = $picked }
    }
}

if (-not $NonInteractive) {
    foreach ($pair in @(
        @{ Name = "CustomNodesDir"; Label = "custom_nodes di un ComfyUI esistente (invio = auto)"; Value = $CustomNodesDir; Default = "M:\ComfyUI_windows_portable\ComfyUI\custom_nodes" },
        @{ Name = "OutputDir";     Label = "cartella output video (invio = <install>\outputs)";        Value = $OutputDir;     Default = "" },
        @{ Name = "TempDir";       Label = "cartella download temporanei (invio = <install>\temp_downloads)"; Value = $TempDir; Default = "" },
        @{ Name = "StagingDir";    Label = "cartella staging immagini reference (invio = <install>\data\inputs)"; Value = $StagingDir; Default = "" }
    )) {
        if (-not $pair.Value) {
            $answer = Read-Host " $($pair.Label)"
            if ($answer) { Set-Variable -Name $pair.Name -Value $answer }
        }
    }
}

# ---------------------------------------------------------------------
# 2b.Rilevamento installazione esistente (upgrade incrementale)
# ---------------------------------------------------------------------
$ExistingConfig = Join-Path $Destination "config.json"
$ExistingApp = Join-Path $Destination "app\main.py"
$PackageVersion = (Get-Content (Join-Path $SourceRoot "VERSION") -Raw).Trim()
if (Test-Path -LiteralPath $ExistingApp) {
    $InstalledVersion = ""
    if (Test-Path -LiteralPath $ExistingConfig) {
        try {
            $ExistingCfg = Get-Content -LiteralPath $ExistingConfig -Raw | ConvertFrom-Json
            $InstalledVersion = $ExistingCfg.app_version
        } catch { }
    }
    if (-not $InstalledVersion -and (Test-Path -LiteralPath (Join-Path $Destination "VERSION"))) {
        $InstalledVersion = (Get-Content (Join-Path $Destination "VERSION") -Raw).Trim()
    }
    if (-not $InstalledVersion) { $InstalledVersion = "(sconosciuta)" }
    Write-Host ""
    Write-Host " ============================================================" -ForegroundColor Yellow
    Write-Host "  INSTALLAZIONE ESISTENTE RILEVATA in $Destination" -ForegroundColor Yellow
    Write-Host "  Versione installata : $InstalledVersion" -ForegroundColor Yellow
    Write-Host "  Versione pacchetto  : $PackageVersion" -ForegroundColor Yellow
    Write-Host "  L'aggiornamento installa solo i file realmente cambiati," -ForegroundColor Yellow
    Write-Host "  preserva configurazioni, dati utente, output e impostazioni." -ForegroundColor Yellow
    Write-Host "  (backup di config.json prima della modifica)" -ForegroundColor Yellow
    Write-Host " ============================================================" -ForegroundColor Yellow
    if (-not $NonInteractive) {
        $answer = Read-Host " Procedere con l'aggiornamento? [S/n]"
        if ($answer -eq "n" -or $answer -eq "N") {
            Write-Host " Aggiornamento annullato." -ForegroundColor Gray
            exit 0
        }
    }
}

# ---------------------------------------------------------------------
# 3.Interprete Python di sistema (il setup gira prima del venv)
# ---------------------------------------------------------------------
if (-not $Gpu -and -not $NonInteractive -and -not $SkipEngine -and (Test-IntelArcOnly)) {
    Write-Host ""
    Write-Host " Rilevata una Intel Arc serie B: il supporto e' SPERIMENTALE e usa" -ForegroundColor Yellow
    Write-Host " componenti di terze parti (vedi docs\INTEL_ARC.md)." -ForegroundColor Yellow
    $answer = Read-Host " Installare il motore per Intel Arc? [s/N]"
    if ($answer -eq "s" -or $answer -eq "S") { $Gpu = "intel" }
}
$PythonExe = if ($Gpu -eq "intel") { Get-Python313 } else { Get-PythonLauncher }
if ($Gpu -eq "intel" -and -not $PythonExe) {
    Write-Host " Intel Arc richiede Python 3.13: installarlo da python.org e riprovare." -ForegroundColor Red
    exit 1
}
if (-not $PythonExe) {
    Write-Host ""
    Write-Host " Python 3.12+ non trovato. Installa Python 3.12/3.13 da python.org" -ForegroundColor Red
    Write-Host " (oppure estrai il pacchetto portable che include Python embedded)." -ForegroundColor Red
    exit 1
}
Write-Step "Interprete: $PythonExe ($(& $PythonExe --version))"

# ---------------------------------------------------------------------
# 4.Setup completo (ambiente indipendente + percorsi + modelli + motore)
# ---------------------------------------------------------------------
$setupArgs = @(
    "-m", "app.portable_setup",
    "--install-dir", $Destination,
    "--non-interactive"
)
if ($ModelsDir)      { $setupArgs += @("--models-dir", $ModelsDir) }
if ($CustomNodesDir) { $setupArgs += @("--comfy-nodes-dir", $CustomNodesDir) }
if ($OutputDir)      { $setupArgs += @("--output-dir", $OutputDir) }
if ($TempDir)        { $setupArgs += @("--temp-dir", $TempDir) }
if ($StagingDir)     { $setupArgs += @("--staging-dir", $StagingDir) }
if ($Offline)        { $setupArgs += "--offline" }
if ($Force)          { $setupArgs += "--force" }
if ($NoBackup)       { $setupArgs += "--no-backup" }
if ($SkipEngine)     { $setupArgs += "--skip-engine" }
if ($SkipTorch)      { $setupArgs += "--skip-torch" }
if ($Gpu -eq "intel")  { $setupArgs += @("--gpu", "xpu") }
if ($Gpu -eq "nvidia") { $setupArgs += @("--gpu", "cuda") }
if ($StartApp)       { $setupArgs += "--start-app" }

Write-Step "Avvio setup ambiente (venv, dipendenze, modelli, motore)..."
Push-Location $Destination
try {
    & $PythonExe @setupArgs
    if ($LASTEXITCODE -ne 0) { throw "portable_setup terminato con exit=$LASTEXITCODE" }
}
finally {
    Pop-Location
}

# ---------------------------------------------------------------------
# 5.Riepilogo e avvio
# ---------------------------------------------------------------------
Write-Host ""
Write-Step "Setup completato."
Write-Step "  Configurazione: $Destination\config.json"
Write-Step "  Output video:   $Destination\outputs"
Write-Step "  Avvio:          $Destination\start.bat"
if (-not $StartApp -and -not $NonInteractive) {
    $answer = Read-Host " Avviare ora MiniMax H3 Studio? [S/n]"
    if ($answer -ne "n" -and $answer -ne "N") {
        & cmd /c start "" "$Destination\start.bat"
    }
}