# MiniMax H3 Studio system tray companion (Windows PowerShell 5.1 / 7+).
# Mirrors the OmniMCP-Studio tray icon, status dot palette, tooltip and context menu
# with zero extra Python dependencies.

param(
  [int]$Port = 8000,
  [int]$UiPid = 0,
  [int]$ServerPid = 0,
  [string]$RootDir = "",
  [string]$PythonExe = "",
  [string]$Icon = ""
)

$ErrorActionPreference = "SilentlyContinue"
$base = "http://127.0.0.1:$Port"
$isIt = ((Get-UICulture).TwoLetterISOLanguageName -eq "it")

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

Add-Type -Namespace "H3Tray" -Name "Native" -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool ShowWindow(System.IntPtr hWnd, int nCmdShow);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool SetForegroundWindow(System.IntPtr hWnd);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool IsIconic(System.IntPtr hWnd);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool IsWindowVisible(System.IntPtr hWnd);
[System.Runtime.InteropServices.DllImport("user32.dll", SetLastError=true)] public static extern bool DestroyIcon(System.IntPtr hIcon);
[System.Runtime.InteropServices.DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(System.IntPtr hWnd, out uint processId);
[System.Runtime.InteropServices.DllImport("user32.dll")] public static extern bool PostMessage(System.IntPtr hWnd, uint msg, System.IntPtr wParam, System.IntPtr lParam);
delegate bool EnumProc(System.IntPtr hWnd, System.IntPtr lParam);
[System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool EnumWindows(EnumProc cb, System.IntPtr lParam);
[System.Runtime.InteropServices.DllImport("user32.dll", CharSet=System.Runtime.InteropServices.CharSet.Unicode)] static extern int GetWindowText(System.IntPtr hWnd, System.Text.StringBuilder s, int n);
public static string TitleOf(System.IntPtr h) { var s = new System.Text.StringBuilder(256); GetWindowText(h, s, 256); return s.ToString(); }
public static System.IntPtr[] WindowsOf(uint pid) {
  var found = new System.Collections.Generic.List<System.IntPtr>();
  EnumWindows(delegate(System.IntPtr h, System.IntPtr l) { uint p; GetWindowThreadProcessId(h, out p); if (p == pid) found.Add(h); return true; }, System.IntPtr.Zero);
  return found.ToArray();
}
"@

# Single-instance guard so two tray icons never appear for the same port.
$showEventName = "Local\MiniMaxH3TrayShow_$Port"
$first = $false
$script:single = New-Object System.Threading.Mutex($true, "Local\MiniMaxH3Tray_$Port", [ref]$first)
if (-not $first) {
  try {
    $ev = [System.Threading.EventWaitHandle]::OpenExisting($showEventName)
    [void]$ev.Set()
    $ev.Dispose()
  } catch { }
  exit 0
}
$script:showEvent = New-Object System.Threading.EventWaitHandle($false, [System.Threading.EventResetMode]::AutoReset, $showEventName)

function Get-SourceBitmap([string]$iconPath) {
  if (-not $iconPath -or -not (Test-Path $iconPath)) { return $null }
  $bytes = [System.IO.File]::ReadAllBytes($iconPath)
  # Extract the largest PNG frame directly from PNG-compressed .ico (avoids GDI+ DrawIcon corruption).
  if ($bytes.Length -ge 22 -and $bytes[0] -eq 0 -and $bytes[1] -eq 0 -and $bytes[2] -eq 1 -and $bytes[3] -eq 0) {
    $count = [BitConverter]::ToUInt16($bytes, 4)
    $bestPng = $null
    $bestSize = -1
    for ($i = 0; $i -lt $count; $i++) {
      $off = 6 + ($i * 16)
      if (($off + 16) -gt $bytes.Length) { break }
      $w = [int]$bytes[$off]; if ($w -eq 0) { $w = 256 }
      $sz = [BitConverter]::ToUInt32($bytes, $off + 8)
      $doff = [BitConverter]::ToUInt32($bytes, $off + 12)
      if (($doff + 4) -le $bytes.Length -and ($doff + $sz) -le $bytes.Length) {
        if ($bytes[$doff] -eq 0x89 -and $bytes[$doff + 1] -eq 0x50 -and $bytes[$doff + 2] -eq 0x4E -and $bytes[$doff + 3] -eq 0x47) {
          if ($w -gt $bestSize) {
            $bestSize = $w
            $bestPng = New-Object byte[] $sz
            [Array]::Copy($bytes, $doff, $bestPng, 0, $sz)
          }
        }
      }
    }
    if ($bestPng) {
      $ms = New-Object System.IO.MemoryStream(,$bestPng)
      try {
        $img = [System.Drawing.Image]::FromStream($ms)
        try { return New-Object System.Drawing.Bitmap($img) } finally { $img.Dispose() }
      } finally { $ms.Dispose() }
    }
  }
  try {
    $ic = New-Object System.Drawing.Icon($iconPath, 64, 64)
    try { return $ic.ToBitmap() } finally { $ic.Dispose() }
  } catch { return $null }
}

$script:iconStreams = New-Object System.Collections.Generic.List[System.IO.Stream]

function New-StatusIcon([string]$iconPath, [string]$hexColor) {
  $srcBmp = Get-SourceBitmap $iconPath
  $sizes = @(16, 24, 32)
  $pngFrames = New-Object System.Collections.Generic.List[byte[]]
  try {
    foreach ($size in $sizes) {
      $bmp = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
      $g = [System.Drawing.Graphics]::FromImage($bmp)
      try {
        $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
        $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
        $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::HighQuality
        $g.CompositingQuality = [System.Drawing.Drawing2D.CompositingQuality]::HighQuality
        $g.Clear([System.Drawing.Color]::Transparent)
        if ($srcBmp) {
          $g.DrawImage($srcBmp, (New-Object System.Drawing.Rectangle(0, 0, $size, $size)))
        } else {
          $appBmp = [System.Drawing.SystemIcons]::Application.ToBitmap()
          try { $g.DrawImage($appBmp, (New-Object System.Drawing.Rectangle(0, 0, $size, $size))) } finally { $appBmp.Dispose() }
        }
        $dotD = [Math]::Max(6, [int][Math]::Round($size * 0.36))
        $x = $size - $dotD - 1
        $y = $size - $dotD - 1
        $penW = [Math]::Max(1.0, [double]($size * 0.06))
        $brush = New-Object System.Drawing.SolidBrush([System.Drawing.ColorTranslator]::FromHtml($hexColor))
        $pen = New-Object System.Drawing.Pen([System.Drawing.Color]::White, $penW)
        try {
          $g.FillEllipse($brush, $x, $y, $dotD, $dotD)
          $g.DrawEllipse($pen, $x, $y, $dotD, $dotD)
        } finally {
          $brush.Dispose(); $pen.Dispose()
        }
        $pms = New-Object System.IO.MemoryStream
        try {
          $bmp.Save($pms, [System.Drawing.Imaging.ImageFormat]::Png)
          $pngFrames.Add($pms.ToArray())
        } finally { $pms.Dispose() }
      } finally {
        $g.Dispose(); $bmp.Dispose()
      }
    }
  } finally {
    if ($srcBmp) { $srcBmp.Dispose() }
  }

  # Clean multi-size PNG-in-ICO stream (planes=1, bpp=32; avoids GetHicon/DestroyIcon corruption).
  $icoMs = New-Object System.IO.MemoryStream
  $bw = New-Object System.IO.BinaryWriter($icoMs)
  $bw.Write([uint16]0)
  $bw.Write([uint16]1)
  $bw.Write([uint16]$pngFrames.Count)
  $dataOffset = 6 + (16 * $pngFrames.Count)
  for ($i = 0; $i -lt $pngFrames.Count; $i++) {
    $sz = $sizes[$i]
    $png = $pngFrames[$i]
    $bw.Write([byte]$sz)
    $bw.Write([byte]$sz)
    $bw.Write([byte]0)
    $bw.Write([byte]0)
    $bw.Write([uint16]1)
    $bw.Write([uint16]32)
    $bw.Write([uint32]$png.Length)
    $bw.Write([uint32]$dataOffset)
    $dataOffset += $png.Length
  }
  foreach ($png in $pngFrames) { $bw.Write($png) }
  $bw.Flush()
  $icoMs.Position = 0
  $script:iconStreams.Add($icoMs)
  return New-Object System.Drawing.Icon($icoMs)
}

$script:serverProc = if ($ServerPid -gt 0) { Get-Process -Id $ServerPid -ErrorAction SilentlyContinue } else { $null }
$script:uiProc = if ($UiPid -gt 0) { Get-Process -Id $UiPid -ErrorAction SilentlyContinue } else { $null }
$script:manualStop = $false
$script:restarting = $false
$script:currentState = "working"

$script:statusIcons = @{
  running  = New-StatusIcon $Icon "#10b981"
  external = New-StatusIcon $Icon "#06b6d4"
  working  = New-StatusIcon $Icon "#f59e0b"
  error    = New-StatusIcon $Icon "#ef4444"
  stopped  = New-StatusIcon $Icon "#64748b"
}

function Get-StateLabel([string]$state) {
  switch ($state) {
    "running"  { if ($isIt) { "In esecuzione" } else { "Running" } }
    "working"  { if ($isIt) { "Elaborazione / avvio..." } else { "Working / starting..." } }
    "external" { if ($isIt) { "Attivo (rete)" } else { "Online (network)" } }
    "error"    { if ($isIt) { "Errore" } else { "Error" } }
    default    { if ($isIt) { "Fermo" } else { "Stopped" } }
  }
}

# Find UI windows including hidden ones (Windows zeroes MainWindowHandle when hidden).
function Get-UiWindows($proc) {
  if (-not $proc -or $proc.HasExited) { return }
  foreach ($h in [H3Tray.Native]::WindowsOf([uint32]$proc.Id)) {
    if ([H3Tray.Native]::TitleOf($h) -match '^(MiniMax H3 Studio|127\.0\.0\.1([:_]\d*)?/?)$') { $h }
  }
}

function Close-Window([IntPtr]$h) {
  [H3Tray.Native]::PostMessage($h, 0x0010, [IntPtr]::Zero, [IntPtr]::Zero) | Out-Null   # WM_CLOSE
}

function Get-OnlyWindow($proc) {
  $all = @(Get-UiWindows $proc)
  if (-not $all.Count) { return [IntPtr]::Zero }
  $keep = $all | Where-Object { [H3Tray.Native]::IsWindowVisible($_) } | Select-Object -First 1
  if (-not $keep) { $keep = $all[0] }
  foreach ($h in $all) { if ($h -ne $keep) { Close-Window $h } }
  return $keep
}

function Close-Ui {
  foreach ($h in @(Get-UiWindows $script:uiProc)) { Close-Window $h }
}

function Show-UiWindow {
  $h = Get-OnlyWindow $script:uiProc
  if ($h -ne [IntPtr]::Zero) {
    $how = if ([H3Tray.Native]::IsIconic($h)) { 9 } else { 5 }
    [H3Tray.Native]::ShowWindow($h, $how) | Out-Null
    [H3Tray.Native]::SetForegroundWindow($h) | Out-Null
    return
  }
  if (-not $script:uiProc -or $script:uiProc.HasExited) {
    Start-Process "$base/" | Out-Null
  }
}

function Hide-UiWindow {
  $h = Get-OnlyWindow $script:uiProc
  if ($h -ne [IntPtr]::Zero) {
    [H3Tray.Native]::ShowWindow($h, 0) | Out-Null
  }
}

function Start-Server {
  if (-not $PythonExe -or -not (Test-Path $PythonExe) -or -not $RootDir) { return }
  $script:manualStop = $false
  $script:serverProc = Start-Process -FilePath $PythonExe `
    -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$Port", "--log-level", "warning") `
    -WorkingDirectory $RootDir `
    -WindowStyle Hidden `
    -PassThru
}

function Stop-Server {
  $script:manualStop = $true
  if ($script:serverProc -and -not $script:serverProc.HasExited) {
    cmd /c "taskkill /F /T /PID $($script:serverProc.Id) >nul 2>&1" | Out-Null
  } else {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) { cmd /c "taskkill /F /T /PID $($conn.OwningProcess) >nul 2>&1" | Out-Null }
  }
  $script:serverProc = $null
}

function Probe-State {
  $alive = $false
  if ($script:serverProc -and -not $script:serverProc.HasExited) { $alive = $true }
  else {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($conn) {
      $alive = $true
      $script:serverProc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
    }
  }
  if (-not $alive) { return "stopped" }
  try {
    $h = Invoke-RestMethod -Uri "$base/health" -TimeoutSec 2
    if (-not $h) { return "working" }
    try {
      $q = Invoke-RestMethod -Uri "$base/api/v1/queue" -TimeoutSec 1
      if ($q -and $q.queue) {
        $active = @($q.queue | Where-Object { $_.status -in @("running", "queued", "upscaling") })
        if ($active.Count -gt 0) { return "working" }
      }
    } catch { }
    return "running"
  } catch {
    return "working"
  }
}

$tray = New-Object System.Windows.Forms.NotifyIcon
$tray.Icon = $script:statusIcons["working"]
$menu = New-Object System.Windows.Forms.ContextMenuStrip

$miStatus  = $menu.Items.Add("MiniMax H3 Studio")
$miStatus.Enabled = $false
[void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator))
$miOpen    = $menu.Items.Add($(if ($isIt) { "Apri MiniMax H3 Studio" } else { "Open MiniMax H3 Studio" }))
$miHide    = $menu.Items.Add($(if ($isIt) { "Nascondi nella tray" } else { "Hide to tray" }))
[void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator))
$miStart   = $menu.Items.Add($(if ($isIt) { "Avvia servizio" } else { "Start service" }))
$miStop    = $menu.Items.Add($(if ($isIt) { "Ferma servizio" } else { "Stop service" }))
$miRestart = $menu.Items.Add($(if ($isIt) { "Riavvia servizio" } else { "Restart service" }))
$miCopyUrl = $menu.Items.Add($(if ($isIt) { "Copia URL" } else { "Copy URL" }))
$miOutputs = $menu.Items.Add($(if ($isIt) { "Apri cartella output" } else { "Open outputs folder" }))
$miData    = $menu.Items.Add($(if ($isIt) { "Apri cartella dati" } else { "Open data folder" }))
[void]$menu.Items.Add((New-Object System.Windows.Forms.ToolStripSeparator))
$miExit    = $menu.Items.Add($(if ($isIt) { "Esci" } else { "Exit" }))

$tray.ContextMenuStrip = $menu

function Update-TrayState([string]$state = "") {
  if ($state) { $script:currentState = $state }
  $st = $script:currentState
  $stLabel = Get-StateLabel $st
  $alive = ($st -in @("running", "working", "external"))
  if ($script:statusIcons.ContainsKey($st)) { $tray.Icon = $script:statusIcons[$st] }
  $tip = "MiniMax H3 Studio - $stLabel`n$base/"
  if ($tip.Length -gt 63) { $tip = $tip.Substring(0, 63) }
  $tray.Text = $tip
  $miStatus.Text = "MiniMax H3 Studio — $stLabel"
  $miStart.Enabled   = (-not $alive -and -not $script:restarting -and [bool]$PythonExe)
  $miStop.Enabled    = ($alive -and -not $script:restarting)
  $miRestart.Enabled = ($alive -and -not $script:restarting -and [bool]$PythonExe)
}

function Dispose-AndExit {
  $timer.Stop()
  $tray.Visible = $false
  $tray.Dispose()
  foreach ($ic in $script:statusIcons.Values) { try { $ic.Dispose() } catch { } }
  foreach ($ms in $script:iconStreams) { try { $ms.Dispose() } catch { } }
  try { $script:showEvent.Dispose() } catch { }
  try { $script:single.ReleaseMutex(); $script:single.Dispose() } catch { }
  [System.Windows.Forms.Application]::Exit()
}

$miOpen.add_Click({ Show-UiWindow })
$miHide.add_Click({ Hide-UiWindow })
$miStart.add_Click({
  Update-TrayState "working"
  Start-Server
  Update-TrayState (Probe-State)
})
$miStop.add_Click({
  Update-TrayState "working"
  Stop-Server
  Update-TrayState "stopped"
})
$miRestart.add_Click({
  if ($script:restarting) { return }
  $script:restarting = $true
  Update-TrayState "working"
  Stop-Server
  Start-Sleep -Milliseconds 400
  Start-Server
  $script:restarting = $false
  Update-TrayState (Probe-State)
})
$miCopyUrl.add_Click({
  try {
    [System.Windows.Forms.Clipboard]::SetText("$base/")
    $tray.ShowBalloonTip(1800, "MiniMax H3 Studio", $(if ($isIt) { "URL copiato: $base/" } else { "URL copied: $base/" }), [System.Windows.Forms.ToolTipIcon]::Info)
  } catch { }
})
$miOutputs.add_Click({
  $p = Join-Path $RootDir "outputs"
  if (Test-Path $p) { Start-Process explorer.exe $p | Out-Null }
})
$miData.add_Click({
  $p = Join-Path $RootDir "data"
  if (Test-Path $p) { Start-Process explorer.exe $p | Out-Null }
})
$miExit.add_Click({
  try { $script:showEvent.Dispose() } catch { }
  Close-Ui
  Stop-Server
  Dispose-AndExit
})
$tray.add_MouseClick({
  param($sender, $e)
  if ($e.Button -eq [System.Windows.Forms.MouseButtons]::Left) { Show-UiWindow }
})

Update-TrayState (Probe-State)
$tray.Visible = $true

$script:tick = 0
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 1000
$timer.add_Tick({
  $script:tick++
  try {
    if ($script:showEvent.WaitOne(0)) { Show-UiWindow }
  } catch { }
  if ($UiPid -gt 0 -and ($script:uiProc -eq $null -or $script:uiProc.HasExited)) {
    Dispose-AndExit
    return
  }
  if (($script:tick % 3) -eq 0) {
    Update-TrayState (Probe-State)
    [void](Get-OnlyWindow $script:uiProc)
  }
})
$timer.Start()
[System.Windows.Forms.Application]::Run()
