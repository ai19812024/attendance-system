# build.ps1 -- Package the Smart Attendance System for distribution.
# ------------------------------------------------------------------
# What this produces under dist\AttendanceSystem\:
#
#   attendance-backend.exe   PyInstaller-frozen Flask + JSON API.
#   web\                     Next.js standalone build (server.js + .next + assets).
#   templates\               Jinja templates for the legacy admin UI.
#   static\                  QR + CSS assets.
#   manage.exe               PyInstaller-frozen manage.py CLI.
#   run.bat                  Launches both processes hidden, opens browser.
#   stop.bat                 Kills both processes.
#   README.txt               End-user run instructions.
#   VERSION.txt              Build SHA + timestamp.
#
# Then (optionally) builds an Inno Setup installer under dist\setup\:
#   AttendanceSystem-Setup-<version>.exe   Single-file Windows installer.
#
# Prereqs on the build machine:
#   * Python 3.10+ with pip (installs PyInstaller + project deps).
#   * Node 18+ with npm (compiles the Next.js bundle).
#   * (Optional) Inno Setup 6+   for the final installer.
#   * (Optional) Windows SDK signtool.exe + a code-signing cert for
#     authenticode signature.
#
# Usage:
#   .\build.ps1                       # full build + installer if Inno Setup is present
#   .\build.ps1 -SkipInstaller        # just the dist\ tree
#   .\build.ps1 -Clean                # wipe dist\ first
#   .\build.ps1 -Version 1.2.3        # stamp explicit version into VERSION.txt
# ------------------------------------------------------------------

[CmdletBinding()]
param(
  [switch]$Clean,
  [switch]$SkipInstaller,
  [string]$Version = ''
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Root      = Split-Path -Parent $MyInvocation.MyCommand.Path
$DistDir   = Join-Path $Root 'dist'
$AppDir    = Join-Path $DistDir 'AttendanceSystem'
$WebDir    = Join-Path $AppDir 'web'

Set-Location $Root

function Write-Step { param([string]$m) Write-Host "==> $m" -ForegroundColor Cyan }
function Write-Ok   { param([string]$m) Write-Host "    [ok] $m" -ForegroundColor Green }
function Write-Bad  { param([string]$m) Write-Host "    [!!] $m" -ForegroundColor Red }
function Require-Tool { param([string]$Name, [string]$Hint)
  if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
    Write-Bad "$Name not found. $Hint"
    exit 2
  }
}

# -- 1. Sanity check tools -------------------------------------------------
Write-Step 'checking build prerequisites'
Require-Tool 'python' 'Install Python 3.10+ from https://python.org.'
Require-Tool 'node'   'Install Node 18+ from https://nodejs.org.'
Require-Tool 'npm'    'npm ships with Node.'
Write-Ok 'python, node, npm available'

# Resolve version: explicit -Version > git short SHA > timestamp.
if (-not $Version) {
  $sha = ''
  if (Get-Command git -ErrorAction SilentlyContinue) {
    try { $sha = (git rev-parse --short HEAD 2>$null).Trim() } catch {}
  }
  $Version = if ($sha) { "0.0.0+$sha" } else { 'dev-' + (Get-Date -Format 'yyyyMMddHHmm') }
}
Write-Ok "version = $Version"

# -- 2. Optional clean -----------------------------------------------------
if ($Clean -and (Test-Path $DistDir)) {
  Write-Step "cleaning $DistDir"
  Remove-Item -Recurse -Force $DistDir
}
$null = New-Item -ItemType Directory -Force -Path $AppDir

# -- 3. Python venv + PyInstaller bundle -----------------------------------
Write-Step 'preparing Python build venv'
$BuildVenv = Join-Path $Root '.venv-build'
if (-not (Test-Path $BuildVenv)) {
  python -m venv $BuildVenv
}
$venvPy  = Join-Path $BuildVenv 'Scripts\python.exe'
$venvPip = Join-Path $BuildVenv 'Scripts\pip.exe'
& $venvPy -m pip install --upgrade pip | Out-Null
& $venvPip install -r requirements.txt | Out-Null
& $venvPip install pyinstaller         | Out-Null
Write-Ok 'venv + PyInstaller ready'

Write-Step 'freezing backend with PyInstaller'
$pyinstallerArgs = @(
  '--onefile',
  '--name', 'attendance-backend',
  # Hidden imports -- openpyxl + PIL pull modules lazily.
  '--hidden-import', 'openpyxl',
  '--hidden-import', 'PIL._tkinter_finder',
  # Bundle non-Python data files into the exe.
  '--add-data', "templates;templates",
  '--add-data', "static;static",
  '--distpath', $AppDir,
  '--workpath', (Join-Path $Root '.build\pyinstaller-work'),
  '--specpath', (Join-Path $Root '.build'),
  '--clean',
  '--noconfirm',
  'app.py'
)
& $venvPy -m PyInstaller @pyinstallerArgs
if ($LASTEXITCODE -ne 0) { Write-Bad 'PyInstaller failed for backend'; exit 1 }

# manage.py CLI as its own frozen exe.
& $venvPy -m PyInstaller `
  --onefile --name 'manage' `
  --hidden-import 'openpyxl' `
  --distpath $AppDir `
  --workpath (Join-Path $Root '.build\pyinstaller-work-manage') `
  --specpath (Join-Path $Root '.build') `
  --clean --noconfirm `
  'manage.py'
if ($LASTEXITCODE -ne 0) { Write-Bad 'PyInstaller failed for manage.py'; exit 1 }
Write-Ok 'attendance-backend.exe + manage.exe frozen'

# -- 4. Next.js standalone bundle ------------------------------------------
Write-Step 'building Next.js standalone bundle'
Push-Location (Join-Path $Root 'apps\web')
try {
  if (-not (Test-Path 'node_modules')) { & npm ci }
  if ($env:NEXT_PUBLIC_FLASK_ORIGIN) {
    $env:FLASK_ORIGIN = $env:NEXT_PUBLIC_FLASK_ORIGIN
  }
  & npm run build
  if ($LASTEXITCODE -ne 0) { Write-Bad 'next build failed'; exit 1 }
} finally {
  Pop-Location
}

# Copy the three trees Next standalone needs:
#   .next/standalone   -> web/   (server.js + minimal node_modules)
#   .next/static       -> web/.next/static  (client chunks)
#   public/            -> web/public        (static assets)
$null = New-Item -ItemType Directory -Force -Path $WebDir
Copy-Item -Recurse -Force "$Root\apps\web\.next\standalone\*"  $WebDir
$null = New-Item -ItemType Directory -Force -Path (Join-Path $WebDir 'apps\web\.next')
Copy-Item -Recurse -Force "$Root\apps\web\.next\static" `
                          (Join-Path $WebDir 'apps\web\.next\static')
if (Test-Path "$Root\apps\web\public") {
  Copy-Item -Recurse -Force "$Root\apps\web\public" (Join-Path $WebDir 'apps\web\public')
}
Write-Ok 'Next.js standalone bundle copied'

# -- 5. Static assets + launcher scripts -----------------------------------
Write-Step 'staging launcher scripts'

@'
@echo off
REM run.bat -- launches the frozen Flask backend and the Next standalone
REM server, then opens the default browser. Both processes run hidden.

setlocal
set "HERE=%~dp0"
set "ATTENDANCE_HOST=127.0.0.1"
set "ATTENDANCE_PORT=5000"
set "WEB_HOST=127.0.0.1"
set "WEB_PORT=3000"
set "FLASK_ORIGIN=http://%ATTENDANCE_HOST%:%ATTENDANCE_PORT%"

REM Spawn backend (PyInstaller exe -- self-contained Python).
start "AttendanceBackend" /B "%HERE%attendance-backend.exe"

REM Spawn frontend (Node + Next standalone).
REM Requires node.exe on PATH. The installer drops a portable node next
REM to web\, so we prefer the bundled copy first.
set "NODE=node"
if exist "%HERE%web\node\node.exe" set "NODE=%HERE%web\node\node.exe"

cd /d "%HERE%web"
start "AttendanceFrontend" /B "%NODE%" server.js

REM Give the servers a moment to come up, then open the browser.
timeout /t 4 /nobreak >nul
start "" "http://%WEB_HOST%:%WEB_PORT%"
endlocal
'@ | Set-Content -Encoding UTF8 -Path (Join-Path $AppDir 'run.bat')

@'
@echo off
REM stop.bat -- kills the two attendance processes we started.
taskkill /F /IM attendance-backend.exe >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq AttendanceFrontend" /T >nul 2>&1
echo Attendance System stopped.
'@ | Set-Content -Encoding UTF8 -Path (Join-Path $AppDir 'stop.bat')

@"
Smart Attendance System -- v$Version

Run:
  Double-click run.bat (or AttendanceSystem from Start Menu after installation).

Stop:
  Double-click stop.bat.

First-boot login:
  admin@school.local / change-me      (CHANGE IMMEDIATELY in Settings)

Data + user management (run from this folder):
  manage.exe status
  manage.exe list-users
  manage.exe add-user <email> <password> <role> [--name "Full Name"]
  manage.exe set-school "Your School Name"
  manage.exe import-students path\to\students.xlsx
  manage.exe clear-students --yes
  manage.exe factory-reset --yes

Data location:
  Excel workbooks + users.json live next to attendance-backend.exe.
  Snapshots are written to .backups\<timestamp>_<label>\ before every
  destructive command.

Security notes:
  * Bind only to 127.0.0.1 by default. Set ATTENDANCE_HOST=0.0.0.0 in
    run.bat to expose on the LAN -- combine with the firewall rules in
    SECURITY.txt.
  * Sign in is rate-limited to 8 attempts / 60s per IP+email.
  * Sessions are HttpOnly + SameSite=Lax.
  * Never share users.json -- it contains password hashes.
"@ | Set-Content -Encoding UTF8 -Path (Join-Path $AppDir 'README.txt')

"$Version`r`n" + (Get-Date -Format 'yyyy-MM-ddTHH:mm:sszzz') |
  Set-Content -Encoding UTF8 -Path (Join-Path $AppDir 'VERSION.txt')

Write-Ok 'launcher + README staged'

# -- 6. Optional Inno Setup installer --------------------------------------
if (-not $SkipInstaller) {
  $isccPath = $null
  foreach ($p in @(
    "$Env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "${Env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
  )) { if (Test-Path $p) { $isccPath = $p; break } }
  if ($isccPath) {
    Write-Step 'building Inno Setup installer'
    $iss = Join-Path $Root 'installer\setup.iss'
    if (-not (Test-Path $iss)) {
      Write-Bad "installer\setup.iss missing -- skipping installer"
    } else {
      $setupOut = Join-Path $DistDir 'setup'
      $null = New-Item -ItemType Directory -Force -Path $setupOut
      & $isccPath "/DAppVersion=$Version" "/O$setupOut" $iss
      if ($LASTEXITCODE -ne 0) { Write-Bad 'Inno Setup failed' }
      else { Write-Ok "installer in $setupOut" }
    }
  } else {
    Write-Host '    (Inno Setup 6 not installed -- skipping installer build)' -ForegroundColor DarkGray
    Write-Host '    download: https://jrsoftware.org/isinfo.php' -ForegroundColor DarkGray
  }
}

# -- 7. Done ---------------------------------------------------------------
Write-Host ''
Write-Host '========================================================' -ForegroundColor Green
Write-Host '  Build complete'                                         -ForegroundColor Green
Write-Host '========================================================' -ForegroundColor Green
Write-Host ("  Distributable: " + $AppDir)
Write-Host ("  Version:       $Version")
$installer = Get-ChildItem -Path (Join-Path $DistDir 'setup') -Filter '*.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($installer) { Write-Host ("  Installer:     " + $installer.FullName) }
Write-Host ''
Write-Host '  Next steps for high-security distribution:'
Write-Host '    1. Sign attendance-backend.exe + manage.exe + the installer'
Write-Host '       with signtool.exe (instructions in SECURITY.md).'
Write-Host '    2. Verify the SHA-256 of the installer:'
Write-Host '       Get-FileHash dist\setup\*.exe -Algorithm SHA256'
Write-Host '    3. Publish the hash next to the download link.'
Write-Host ''
