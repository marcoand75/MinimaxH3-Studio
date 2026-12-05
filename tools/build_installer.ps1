# =====================================================================
#  Build dell'INSTALLER Windows (Inno Setup) dal pacchetto portable
# =====================================================================
#  1. crea lo staging portable (tools/build_portable.ps1)
#  2. opzionalmente scarica il wheelhouse per l'installazione offline
#  3. compila packaging/installer/MiniMaxH3Studio.iss con Inno Setup 6
#
#  Richiede Inno Setup 6 (https://jrsoftware.org/isdl.php) — ISCC.exe.
#
#  Uso:
#     pwsh tools/build_installer.ps1
#     pwsh tools/build_installer.ps1 -WithWheelhouse
# =====================================================================
[CmdletBinding()]
param(
    [string] $Version = "",
    [switch] $WithWheelhouse
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
if (-not $Version) { $Version = (Get-Content (Join-Path $Root "VERSION") -Raw).Trim() }

# 1-2. staging portable + wheelhouse
& (Join-Path $PSScriptRoot "build_portable.ps1") -Version $Version -WithWheelhouse:$WithWheelhouse
if ($LASTEXITCODE -ne 0) { throw "build_portable.ps1 fallito" }

# 3. Inno Setup
$Issc = $env:ISCC_PATH
if (-not $Issc) {
    $candidates = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
    )
    foreach ($c in $candidates) { if (Test-Path -LiteralPath $c) { $Issc = $c; break } }
}
if (-not $Issc -or -not (Test-Path -LiteralPath $Issc)) {
    Write-Warning "Inno Setup 6 non trovato (ISCC.exe). Installa Inno Setup 6 oppure imposta ISCC_PATH."
    Write-Warning "Il pacchetto portable zip è comunque disponibile in dist\."
    exit 2
}

$Iss = Join-Path $Root "packaging\installer\MiniMaxH3Studio.iss"
& $Issc "/DMyAppVersion=$Version" $Iss
if ($LASTEXITCODE -ne 0) { throw "compilazione Inno Setup fallita (exit=$LASTEXITCODE)" }
$SetupExe = Join-Path $Root "dist\installer\MiniMaxH3-Studio-$Version-setup.exe"
if (Test-Path -LiteralPath $SetupExe) {
    $sizeMb = [math]::Round((Get-Item $SetupExe).Length / 1MB, 1)
    Write-Host "[build] installer: $SetupExe ($sizeMb MB)"
} else {
    Write-Warning "Installer non trovato nel percorso atteso: $SetupExe"
}