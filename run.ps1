# run.ps1 -- Smart Attendance System v2.7 zero-config launcher (Windows)
# ----------------------------------------------------------------------
# One command boot:
#
#   .\run.ps1               # bootstrap + run BOTH (Flask + Next.js)
#   .\run.ps1 backend       # only Flask
#   .\run.ps1 frontend      # only Next.js
#   .\run.ps1 stop          # kill anything we started under .run/
#   .\run.ps1 health        # probe endpoints, no boot
#
# Prereqs: Python 3.10+, Node 18+, npm. No other manual setup.
# Default admin: admin@school.local / change-me  (auto-seeded on first boot).
#
# If PowerShell blocks the script:
#   PowerShell -ExecutionPolicy Bypass -File .\run.ps1
# or use the run.cmd shim -- it sets bypass automatically.
# ----------------------------------------------------------------------

[CmdletBinding()]
param(
  [Parameter(Position = 0)]
  [ValidateSet(
    'all','backend','frontend','stop','restart','health','help',
    # LAN access — binds both services to 0.0.0.0, opens firewall ports,
    # and prints the URL other devices on the same WiFi should hit.
    'lan','lan-stop',
    # Data + user management -- delegates to manage.py.
    'status','backup','show-settings','set-school',
    'set-logo','clear-logo',
    'set-hero','clear-hero',
    # Calendar (v3.5)
    'set-working-days','add-holiday','mark-working',
    'clear-calendar-entry','list-calendar',
    'list-users','add-user','reset-pw','delete-user',
    'import-students','clear-students','clear-attendance',
    'delete-student','factory-reset'
  )]
  [string]$Command = 'all',
  # Remaining positional args are forwarded to manage.py.
  [Parameter(Position = 1, ValueFromRemainingArguments = $true)]
  [string[]]$Rest
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

# ---------------------------------------------------------------------
# Paths + ports
# ---------------------------------------------------------------------
$ProjectDir       = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $ProjectDir

$AttendanceHost   = if ($env:ATTENDANCE_HOST) { $env:ATTENDANCE_HOST } else { '127.0.0.1' }
$AttendancePort   = if ($env:ATTENDANCE_PORT) { $env:ATTENDANCE_PORT } else { '5000' }
$WebHost          = if ($env:WEB_HOST)        { $env:WEB_HOST }        else { '127.0.0.1' }
$WebPort          = if ($env:WEB_PORT)        { $env:WEB_PORT }        else { '3000' }

$RunDir           = Join-Path $ProjectDir '.run'
$null = New-Item -ItemType Directory -Force -Path $RunDir
$BackPidFile      = Join-Path $RunDir 'backend.pid'
$FrontPidFile     = Join-Path $RunDir 'frontend.pid'
$BackLog          = Join-Path $RunDir 'backend.log'
$FrontLog         = Join-Path $RunDir 'frontend.log'

# ---------------------------------------------------------------------
# Output helpers (ASCII only -- safe on PS 5.1 default codepage)
# ---------------------------------------------------------------------
function Write-Step { param([string]$Msg) Write-Host "-> $Msg" -ForegroundColor Cyan }
function Write-Ok   { param([string]$Msg) Write-Host "  [ok] $Msg" -ForegroundColor Green }
function Write-Bad  { param([string]$Msg) Write-Host "  [!!] $Msg" -ForegroundColor Red }
function Write-Dim  { param([string]$Msg) Write-Host "  $Msg"   -ForegroundColor DarkGray }

# ---------------------------------------------------------------------
# Tool detection
# ---------------------------------------------------------------------
function Get-PythonExe {
  # Returns the python launcher as a string array (so we can splat args).
  # Prefer the `py` launcher (ships with the Windows python.org installer),
  # then plain `python`, then `python3`.
  if (Get-Command 'py' -ErrorAction SilentlyContinue) {
    return @('py', '-3')
  }
  foreach ($name in @('python','python3')) {
    if (Get-Command $name -ErrorAction SilentlyContinue) { return @($name) }
  }
  Write-Bad 'Python 3.10+ not found on PATH. Install from https://python.org and re-run.'
  exit 2
}

# ---------------------------------------------------------------------
# Process helpers
# ---------------------------------------------------------------------
function Test-PidAlive {
  param([string]$PidFile)
  if (-not (Test-Path $PidFile)) { return $false }
  $existingPid = Get-Content $PidFile -ErrorAction SilentlyContinue
  if (-not $existingPid) { return $false }
  $existingPid = [int]$existingPid
  return [bool](Get-Process -Id $existingPid -ErrorAction SilentlyContinue)
}

function Wait-ForUrl {
  param([string]$Url, [int]$TimeoutSec, [string]$Label)
  for ($i = 0; $i -lt $TimeoutSec; $i++) {
    try {
      $r = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 2 -ErrorAction Stop
      if ($r.StatusCode -ge 200 -and $r.StatusCode -lt 600) { return $true }
    } catch {
      # A 4xx counts as "server is alive" -- the rewrite proxy returns 401
      # for /api/v1/me when not logged in. Invoke-WebRequest throws on
      # non-2xx; treat any HTTP-shaped failure as "responsive".
      if ($_.Exception.Response) { return $true }
    }
    Start-Sleep -Seconds 1
  }
  Write-Bad "$Label did not respond within $TimeoutSec seconds"
  return $false
}

# ---------------------------------------------------------------------
# Bootstrap: Python venv
# ---------------------------------------------------------------------
function Initialize-Backend {
  $py = Get-PythonExe
  if (-not (Test-Path '.venv')) {
    Write-Step 'creating .venv'
    if ($py.Length -gt 1) {
      & $py[0] $py[1..($py.Length - 1)] -m venv .venv
    } else {
      & $py[0] -m venv .venv
    }
  }
  $venvPy = Join-Path $ProjectDir '.venv\Scripts\python.exe'
  if (-not (Test-Path $venvPy)) {
    Write-Bad ".venv created but $venvPy missing. Delete .venv and retry."
    exit 2
  }

  # Reinstall only if requirements.txt changed.
  $hashFile = Join-Path $ProjectDir '.venv\.req.sha'
  $cur = (Get-FileHash 'requirements.txt' -Algorithm SHA1).Hash
  $prev = if (Test-Path $hashFile) { Get-Content $hashFile -ErrorAction SilentlyContinue } else { '' }
  if ($cur -ne $prev) {
    Write-Step 'installing Python requirements'
    & $venvPy -m pip install --upgrade pip 2>&1 | Out-Null
    & $venvPy -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { Write-Bad 'pip install failed'; exit 2 }
    Set-Content -Path $hashFile -Value $cur
  } else {
    Write-Dim 'python deps up to date'
  }
}

# ---------------------------------------------------------------------
# Bootstrap: Node deps
# ---------------------------------------------------------------------
function Initialize-Frontend {
  if (-not (Test-Path 'apps\web')) {
    Write-Bad 'apps\web missing -- skipping frontend'
    return $false
  }
  if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Bad 'Node not found on PATH. Install Node 18+ from https://nodejs.org and re-run.'
    return $false
  }
  if (-not (Test-Path 'apps\web\node_modules')) {
    Write-Step 'installing Node deps (slow on first run)'
    Push-Location 'apps\web'
    try {
      $hasLock = Test-Path 'package-lock.json'
      $ok = $false
      if ($hasLock) {
        & npm ci
        if ($LASTEXITCODE -eq 0) { $ok = $true }
      }
      if (-not $ok) {
        & npm install
        if ($LASTEXITCODE -ne 0) { Write-Bad 'npm install failed'; return $false }
      }
    } finally {
      Pop-Location
    }
  } else {
    Write-Dim 'node deps present'
  }
  return $true
}

# ---------------------------------------------------------------------
# Start backend
# ---------------------------------------------------------------------
function Start-Backend {
  if (Test-PidAlive $BackPidFile) {
    Write-Dim ("backend already running (pid " + (Get-Content $BackPidFile) + ")")
    return
  }
  Initialize-Backend
  $url = 'http://' + $AttendanceHost + ':' + $AttendancePort
  Write-Step ("starting Flask on " + $url)
  $venvPy = Join-Path $ProjectDir '.venv\Scripts\python.exe'

  $env:ATTENDANCE_HOST  = $AttendanceHost
  $env:ATTENDANCE_PORT  = $AttendancePort
  if (-not $env:ATTENDANCE_DEBUG) { $env:ATTENDANCE_DEBUG = '0' }

  $p = Start-Process -FilePath $venvPy `
                     -ArgumentList 'app.py' `
                     -WorkingDirectory $ProjectDir `
                     -RedirectStandardOutput $BackLog `
                     -RedirectStandardError  ($BackLog + '.err') `
                     -WindowStyle Hidden `
                     -PassThru
  Set-Content -Path $BackPidFile -Value $p.Id

  if (Wait-ForUrl ($url + '/') 30 'Flask') {
    Write-Ok ("Flask up (pid " + $p.Id + ") -- log: .run\backend.log")
  } else {
    Write-Bad 'Flask failed to start -- check .run\backend.log'
    exit 1
  }
}

# ---------------------------------------------------------------------
# Start frontend
# ---------------------------------------------------------------------
function Start-Frontend {
  if (Test-PidAlive $FrontPidFile) {
    Write-Dim ("frontend already running (pid " + (Get-Content $FrontPidFile) + ")")
    return
  }
  if (-not (Initialize-Frontend)) { return }
  $url = 'http://' + $WebHost + ':' + $WebPort
  Write-Step ("starting Next.js on " + $url)

  # Backend origin the Next dev rewrite proxies to. When the operator
  # asked us to bind Flask on 0.0.0.0 we still want the proxy to go to
  # 127.0.0.1 — Next runs on the same machine as Flask, so localhost is
  # always the right answer for the in-process proxy. The 0.0.0.0 bind
  # only matters for inbound connections from other devices.
  $proxyTarget = 'http://127.0.0.1:' + $AttendancePort
  $env:FLASK_ORIGIN = $proxyTarget
  $env:PORT         = $WebPort
  $env:HOSTNAME     = $WebHost

  # Pass -H / -p directly to `next dev` so the env vars are not the
  # only signal — Next sometimes ignores HOSTNAME in recent versions
  # but always honours -H. We invoke through cmd.exe so Start-Process
  # gives us a real PID for npm.cmd (which is otherwise a quick shim).
  $p = Start-Process -FilePath 'cmd.exe' `
                     -ArgumentList '/c', 'npm', 'run', 'dev', '--', `
                                   '-H', $WebHost, '-p', $WebPort `
                     -WorkingDirectory (Join-Path $ProjectDir 'apps\web') `
                     -RedirectStandardOutput $FrontLog `
                     -RedirectStandardError  ($FrontLog + '.err') `
                     -WindowStyle Hidden `
                     -PassThru
  Set-Content -Path $FrontPidFile -Value $p.Id

  if (Wait-ForUrl ($url + '/') 90 'Next.js') {
    Write-Ok ("Next.js up (pid " + $p.Id + ") -- log: .run\frontend.log")
  } else {
    Write-Bad 'Next.js failed to start within 90s -- check .run\frontend.log'
  }
}

# ---------------------------------------------------------------------
# Stop
# ---------------------------------------------------------------------
function Stop-All {
  $stopped = 0
  foreach ($f in @($BackPidFile, $FrontPidFile)) {
    if (Test-Path $f) {
      $procId = [int](Get-Content $f)
      try {
        # Kill the process tree -- npm spawns node as a child.
        $kids = Get-CimInstance Win32_Process -Filter ("ParentProcessId = " + $procId)
        foreach ($k in $kids) {
          Stop-Process -Id $k.ProcessId -Force -ErrorAction SilentlyContinue
        }
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        $stopped++
      } catch {
        Write-Dim ("could not stop pid " + $procId + ": " + $_.Exception.Message)
      }
      Remove-Item $f -ErrorAction SilentlyContinue
    }
  }
  Write-Ok ("stopped " + $stopped + " process(es)")
}

# ---------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------
function Invoke-Health {
  $venvPy = Join-Path $ProjectDir '.venv\Scripts\python.exe'
  if (-not (Test-Path $venvPy)) {
    $venvPy = (Get-PythonExe)[0]
  }
  & $venvPy (Join-Path $ProjectDir '.dashboard\health-check.py') `
    --backend  ('http://' + $AttendanceHost + ':' + $AttendancePort) `
    --frontend ('http://' + $WebHost + ':' + $WebPort)
}

# ---------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------
switch ($Command) {
  'all' {
    Start-Backend
    Start-Frontend
    Write-Host ''
    Write-Host '========================================================' -ForegroundColor Green
    Write-Host '  Attendance System ready'                                 -ForegroundColor Green
    Write-Host '========================================================' -ForegroundColor Green
    Write-Host ("  Open:     http://" + $WebHost + ":" + $WebPort)
    Write-Host ("  API:      http://" + $AttendanceHost + ":" + $AttendancePort + "/api/v1")
    Write-Host  '  Login:    admin@school.local / change-me   (auto-seeded)'
    Write-Host  '  Stop:     .\run.ps1 stop'
    Write-Host  '  Health:   .\run.ps1 health'
    Write-Host ''
  }
  'backend'  { Start-Backend;  Write-Host ("Open: http://" + $AttendanceHost + ":" + $AttendancePort) }
  'frontend' { Start-Frontend; Write-Host ("Open: http://" + $WebHost + ":" + $WebPort) }
  'stop'     { Stop-All }
  'restart'  {
    Stop-All
    Start-Sleep -Seconds 1
    Start-Backend
    Start-Frontend
    Write-Host ''
    Write-Host '  Restarted. Hard-refresh the browser (Ctrl+Shift+R) to' -ForegroundColor Green
    Write-Host '  pick up the latest backend code + assets.'              -ForegroundColor Green
    Write-Host ''
  }
  'health'   { Invoke-Health }
  'lan' {
    # ---------------------------------------------------------------
    # LAN mode — bind Flask + Next.js to 0.0.0.0 so other devices on
    # the same WiFi can hit them, add inbound firewall rules for both
    # ports, and print the URL the operator should share.
    #
    # SECURITY: this exposes the admin UI on every interface. The site
    # still requires sign-in + CSRF, but credentials cross the wire in
    # plain HTTP. For real over-the-air access prefer Tailscale,
    # Cloudflare Tunnel, or a reverse proxy with TLS — see the
    # SECURITY_AUDIT.md / PACKAGING_AND_UPGRADES.md docs.
    # ---------------------------------------------------------------
    # Adding firewall rules requires admin. If we don't have it, ask
    # the OS for elevation (single UAC prompt) and re-launch THIS
    # script in the new elevated PowerShell with `lan` as the argument.
    # When the operator already runs elevated we skip the relaunch.
    $isAdmin = ([Security.Principal.WindowsPrincipal] `
                [Security.Principal.WindowsIdentity]::GetCurrent()
              ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)

    if (-not $isAdmin) {
      Write-Host ''
      Write-Host '  LAN mode needs admin once to open ports 3000 + 5000 in' -ForegroundColor Yellow
      Write-Host '  Windows Firewall. Re-launching elevated...'             -ForegroundColor Yellow
      try {
        Start-Process powershell.exe `
          -ArgumentList @(
            '-NoExit',
            '-ExecutionPolicy', 'Bypass',
            '-File', $MyInvocation.MyCommand.Path,
            'lan'
          ) `
          -Verb RunAs -WorkingDirectory $ProjectDir | Out-Null
      } catch {
        Write-Host '  ! UAC declined. Either accept the prompt or open' -ForegroundColor Red
        Write-Host  '    Windows Terminal as Administrator and re-run' -ForegroundColor Red
        Write-Host  '    `.\run.ps1 lan` from there.'                  -ForegroundColor Red
      }
      return
    }

    $AttendanceHost = '0.0.0.0'
    $WebHost        = '0.0.0.0'
    $env:ATTENDANCE_HOST = $AttendanceHost
    $env:WEB_HOST        = $WebHost

    # Stop anything that's already running so we re-bind cleanly.
    Stop-All
    Start-Sleep -Seconds 1

    # Add inbound firewall rules. `-ErrorAction Stop` flips the
    # non-terminating Access-Denied error into something `try/catch`
    # will actually catch, so we never falsely report "added" on a
    # PermissionDenied response.
    function Add-LanFirewallRule([string]$name, [int]$port) {
      try {
        $existing = Get-NetFirewallRule -DisplayName $name -ErrorAction SilentlyContinue
        if ($null -ne $existing) {
          Write-Host ("  - firewall rule already present: " + $name)
          return
        }
        New-NetFirewallRule `
          -DisplayName $name `
          -Direction Inbound -Protocol TCP -LocalPort $port `
          -Action Allow -Profile Private,Domain `
          -Description 'Smart Attendance System - LAN access' `
          -ErrorAction Stop | Out-Null
        Write-Host ("  + firewall rule added: " + $name + " (TCP " + $port + ")") -ForegroundColor Green
      } catch {
        Write-Host ("  ! could not add firewall rule '" + $name + "': " + $_.Exception.Message) -ForegroundColor Red
        Write-Host  '    Run this in an elevated prompt once:'
        Write-Host ('      New-NetFirewallRule -DisplayName "' + $name + '" -Direction Inbound -Protocol TCP -LocalPort ' + $port + ' -Action Allow -Profile Private,Domain') -ForegroundColor Yellow
      }
    }
    Add-LanFirewallRule 'Smart Attendance - Web'  ([int]$WebPort)
    Add-LanFirewallRule 'Smart Attendance - API'  ([int]$AttendancePort)

    Start-Backend
    Start-Frontend

    # Pick the first non-loopback IPv4 on a connected interface as the
    # LAN address to share. If anything goes wrong (no NICs found,
    # WMI throws, etc.) we fall back to a generic message.
    $lanIp = $null
    try {
      $lanIp = (Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred `
                                 -ErrorAction SilentlyContinue |
                Where-Object { $_.PrefixOrigin -ne 'WellKnown' -and $_.IPAddress -notmatch '^127\.' -and $_.IPAddress -notmatch '^169\.254\.' } |
                Sort-Object -Property InterfaceMetric |
                Select-Object -First 1 -ExpandProperty IPAddress)
    } catch { $lanIp = $null }
    if (-not $lanIp) { $lanIp = '<your-pc-IP>' }

    Write-Host ''
    Write-Host '========================================================' -ForegroundColor Green
    Write-Host '  Smart Attendance System — LAN access ready'             -ForegroundColor Green
    Write-Host '========================================================' -ForegroundColor Green
    Write-Host ('  On this PC:        http://127.0.0.1:' + $WebPort)
    Write-Host ('  From the network:  http://' + $lanIp + ':' + $WebPort)  -ForegroundColor Yellow
    Write-Host  '  (Share that URL with phones / tablets on the same WiFi.)'
    Write-Host  ''
    Write-Host  '  Heads-up: credentials traverse plain HTTP on the LAN.'
    Write-Host  '  For long-term remote access set up Tailscale or a' -ForegroundColor DarkYellow
    Write-Host  '  Cloudflare Tunnel with TLS (see PACKAGING_AND_UPGRADES.md).' -ForegroundColor DarkYellow
    Write-Host  ''
    Write-Host  '  Stop:              .\run.ps1 stop'
    Write-Host  '  Remove firewall:   .\run.ps1 lan-stop'
    Write-Host  ''
  }
  'lan-stop' {
    # Same elevation dance as `lan` — Remove-NetFirewallRule also
    # needs admin to touch the system store.
    $isAdmin = ([Security.Principal.WindowsPrincipal] `
                [Security.Principal.WindowsIdentity]::GetCurrent()
              ).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    if (-not $isAdmin) {
      Write-Host '  Re-launching elevated to remove firewall rules...' -ForegroundColor Yellow
      try {
        Start-Process powershell.exe `
          -ArgumentList @(
            '-NoExit', '-ExecutionPolicy', 'Bypass',
            '-File', $MyInvocation.MyCommand.Path, 'lan-stop'
          ) `
          -Verb RunAs -WorkingDirectory $ProjectDir | Out-Null
      } catch { Write-Host '  ! UAC declined.' -ForegroundColor Red }
      return
    }
    Stop-All
    # Remove both the new and the legacy (en-dash) rule names so we
    # don't leave stragglers behind after an upgrade.
    foreach ($n in 'Smart Attendance - Web',
                   'Smart Attendance - API',
                   'Smart Attendance — Web',
                   'Smart Attendance — API') {
      try {
        $hit = Get-NetFirewallRule -DisplayName $n -ErrorAction SilentlyContinue
        if ($null -ne $hit) {
          Remove-NetFirewallRule -DisplayName $n -ErrorAction Stop
          Write-Host ("  - firewall rule removed: " + $n)
        }
      } catch {
        Write-Host ("  ! could not remove firewall rule '" + $n + "': " + $_.Exception.Message) -ForegroundColor Yellow
      }
    }
  }
  'help' {
    Get-Content $MyInvocation.MyCommand.Path | Select-Object -First 20 |
      ForEach-Object { Write-Host $_ }
  }
  default {
    # ---------------------------------------------------------------
    # Forward to manage.py (data + user management). Boots Python via
    # the project venv if it exists, otherwise falls back to the
    # system interpreter so the user can run 'list-users' / 'status'
    # without doing the full bootstrap first.
    # ---------------------------------------------------------------
    $venvPy = Join-Path $ProjectDir '.venv\Scripts\python.exe'
    if (-not (Test-Path $venvPy)) {
      Initialize-Backend
    }
    $manage = Join-Path $ProjectDir 'manage.py'
    if ($Rest) {
      & $venvPy $manage $Command @Rest
    } else {
      & $venvPy $manage $Command
    }
    exit $LASTEXITCODE
  }
}
