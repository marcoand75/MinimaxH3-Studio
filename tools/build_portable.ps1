# =====================================================================
#  Build del pacchetto PORTABLE (zip auto-contenente)
# =====================================================================
#  - stages l'albero dell'app eseguendo i file generati (runtime, engine
#    installato, output, cache)
#  - opzionalmente scarica il wheelhouse (wheels/) per installazione
#    offline delle dipendenze
#  - produce dist/MiniMaxH3-Studio-<versione>-portable.zip
#
#  Uso:
#     pwsh tools/build_portable.ps1
#     pwsh tools/build_portable.ps1 -WithWheelhouse
# =====================================================================
[CmdletBinding()]
param(
    [string] $Version = "",
    [switch] $WithWheelhouse
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $Version) { $Version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim() }

$DistDir = Join-Path $Root "dist"
$Stage = Join-Path $DistDir "portable-stage"
$ZipPath = Join-Path $DistDir "MiniMaxH3-Studio-$Version-portable.zip"

Write-Host "[build] Versione: $Version"

if (Test-Path -LiteralPath $Stage) { Remove-Item -LiteralPath $Stage -Recurse -Force }
New-Item -ItemType Directory -Path $Stage -Force | Out-Null
New-Item -ItemType Directory -Path $DistDir -Force | Out-Null

# --- 1. staging albero applicativo ---
$excludes = @(
    (Join-Path $Root "runtime"),
    (Join-Path $Root "engine\ComfyUI"),
    (Join-Path $Root "outputs"),
    (Join-Path $Root "temp_downloads"),
    (Join-Path $Root "data"),
    (Join-Path $Root ".git"),
    (Join-Path $Root "dist"),
    (Join-Path $Root "site"),
    (Join-Path $Root "__pycache__")
)
$roboArgs = @($Root, $Stage, "/E", "/NFL", "/NDL", "/NJH", "/NJS", "/NC", "/NP")
foreach ($x in $excludes) { if (Test-Path -LiteralPath $x) { $roboArgs += @("/XD", $x) } }
$null = & robocopy @roboArgs
if ($LASTEXITCODE -ge 8) { throw "staging fallito (robocopy=$LASTEXITCODE)" }
Write-Host "[build] staging completato: $Stage"

# --- 2. wheelhouse opzionale (installazione offline) ---
if ($WithWheelhouse) {
    $Python = (Get-Command python -ErrorAction SilentlyContinue).Source
    if (-not $Python) { $Python = (Get-Command py -ErrorAction SilentlyContinue).Source }
    if (-not $Python) { throw "Python non trovato: necessario per il wheelhouse" }
    $Wheels = Join-Path $Stage "wheels"
    New-Item -ItemType Directory -Path $Wheels -Force | Out-Null
    & $Python -m pip download -r (Join-Path $Root "requirements.txt") -d $Wheels --only-binary=:all: --platform win_amd64 --python-version 3.12
    Write-Host "[build] wheelhouse: $((Get-ChildItem $Wheels -Filter *.whl).Count) wheel in wheels/"
}

# --- 3. zip ---
if (Test-Path -LiteralPath $ZipPath) { Remove-Item -LiteralPath $ZipPath -Force }
Compress-Archive -Path (Join-Path $Stage "*") -DestinationPath $ZipPath -CompressionLevel Optimal
$sizeMb = [math]::Round((Get-Item $ZipPath).Length / 1MB, 1)
Write-Host "[build] pacchetto: $ZipPath ($sizeMb MB)"