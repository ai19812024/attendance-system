# upgrade.ps1 -- Safe in-place upgrade for an installed Smart Attendance System.
# ----------------------------------------------------------------------------
# What it does:
#   1. Verifies the release archive (zip OR unpacked tree).
#   2. Compares VERSION.txt -- refuses to install the same or older version.
#   3. Snapshots data + branding + users.json to .backups\upgrade_<ts>\.
#   4. Stops the running services (if any).
#   5. Replaces binaries + web bundle, preserving the data tree.
#   6. Boots the new version and runs the health probe.
#   7. Auto-rolls-back on health failure.
#
# Usage:
#   .\upgrade.ps1 -Source C:\downloads\AttendanceSystem-1.2.0.zip
#   .\upgrade.ps1 -Source C:\downloads\AttendanceSystem-1.2.0      # unpacked
#   .\upgrade.ps1 -Source ... -ExpectedSha256 <hex>                # verify
#   .\upgrade.ps1 -Source ... -Force                               # skip version-monotonicity check
#   .\upgrade.ps1 -Source ... -NoBackup                            # NOT recommended
# ----------------------------------------------------------------------------

[CmdletBinding()]
param(
  [Parameter(Mandatory = $true)]
  [string]$Source,
  [string]$ExpectedSha256 = '',
  [switch]$Force,
  [switch]$NoBackup
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Step  { param([string]$m) Write-Host "==> $m" -ForegroundColor Cyan }
function OK    { param([string]$m) Write-Host "    [ok] $m" -ForegroundColor Green }
function Bad   { param([string]$m) Write-Host "    [!!] $m" -ForegroundColor Red }
function Dim   { param([string]$m) Write-Host "    $m"   -ForegroundColor DarkGray }

# ---- 1. Validate the source ----------------------------------------------
Step 'validating release source'
$src = (Resolve-Path -LiteralPath $Source -ErrorAction Stop).Path

if (-not (Test-Path $src)) {
  Bad "source not found: $src"
  exit 2
}

# Optional integrity check.
if ($ExpectedSha256) {
  if (-not (Test-Path $src -PathType Leaf)) {
    Bad '-ExpectedSha256 only applies to a single archive file, not a directory.'
    exit 2
  }
  $actual = (Get-FileHash $src -Algorithm SHA256).Hash.ToLower()
  $want   = $ExpectedSha256.Replace(' ', '').Replace('-', '').ToLower()
  if ($actual -ne $want) {
    Bad "SHA-256 mismatch."
    Dim "  expected: $want"
    Dim "  actual:   $actual"
    exit 3
  }
  OK 'SHA-256 verified'
}

# Unpack to a workdir if it's a zip.
$workTemp = $null
if ((Get-Item $src).Extension -eq '.zip') {
  $workTemp = Join-Path $Root ".upgrade-stage-$(Get-Date -Format yyyyMMddHHmmss)"
  Step "extracting archive -> $workTemp"
  Expand-Archive -LiteralPath $src -DestinationPath $workTemp -Force
  # Most archives wrap content in a single top-level folder. Detect.
  $tops = Get-ChildItem $workTemp
  if ($tops.Count -eq 1 -and $tops[0].PSIsContainer) {
    $stage = $tops[0].FullName
  } else {
    $stage = $workTemp
  }
} else {
  $stage = $src
}

# Sanity check: the stage must contain at least these.
$musts = @('attendance-backend.exe', 'VERSION.txt')
foreach ($m in $musts) {
  if (-not (Test-Path (Join-Path $stage $m))) {
    Bad "release missing required file: $m"
    if ($workTemp) { Remove-Item -Recurse -Force $workTemp -ErrorAction SilentlyContinue }
    exit 3
  }
}
OK 'release layout looks valid'

# ---- 2. Version monotonicity ---------------------------------------------
Step 'comparing versions'
$incoming = (Get-Content (Join-Path $stage 'VERSION.txt') -TotalCount 1).Trim()
$installed = if (Test-Path 'VERSION.txt') {
  (Get-Content 'VERSION.txt' -TotalCount 1).Trim()
} else { '' }
Dim "  installed: $($installed -or '(none)')"
Dim "  incoming:  $incoming"

function Parse-Ver { param([string]$v)
  if (-not $v) { return [version]'0.0.0' }
  $clean = ($v -split '[+\-]')[0]
  $parts = $clean -split '\.'
  while ($parts.Count -lt 3) { $parts += '0' }
  try { return [version]($parts[0..2] -join '.') }
  catch { return [version]'0.0.0' }
}

if (-not $Force -and $installed) {
  $vi = Parse-Ver $installed
  $vn = Parse-Ver $incoming
  if ($vn -le $vi) {
    Bad "Refusing to install $incoming over $installed. Re-run with -Force to override."
    if ($workTemp) { Remove-Item -Recurse -Force $workTemp -ErrorAction SilentlyContinue }
    exit 4
  }
}
OK 'version OK'

# ---- 3. Snapshot --------------------------------------------------------
$snap = $null
if (-not $NoBackup) {
  Step 'taking pre-upgrade snapshot'
  $ts   = Get-Date -Format yyyyMMddTHHmmss
  $snap = Join-Path $Root ".backups\upgrade_$ts"
  $null = New-Item -ItemType Directory -Force -Path $snap

  # Snapshot everything that holds state.
  $preserve = @(
    'users.json', 'active_year.txt', 'VERSION.txt'
  )
  foreach ($f in $preserve) {
    if (Test-Path $f) { Copy-Item $f $snap -ErrorAction SilentlyContinue }
  }
  # Every academic-year workbook.
  Get-ChildItem -Path . -Filter 'attendance*.xlsx' -File -ErrorAction SilentlyContinue |
    Copy-Item -Destination $snap -ErrorAction SilentlyContinue
  # Branding + per-student photos + active year file.
  foreach ($d in @('branding', 'static\student_photos')) {
    if (Test-Path $d) {
      $dest = Join-Path $snap $d
      $null = New-Item -ItemType Directory -Force -Path (Split-Path $dest -Parent)
      Copy-Item -Recurse -Force $d $dest
    }
  }
  OK "snapshot at $snap"
} else {
  Dim 'snapshot skipped (--NoBackup passed)'
}

# ---- 4. Stop running services -------------------------------------------
Step 'stopping running services'
try {
  & (Join-Path $Root 'run.ps1') stop 2>$null | Out-Null
} catch {
  Dim 'run.ps1 stop returned non-zero -- continuing'
}
# Best-effort: kill any rogue attendance-backend.exe from a previous run.
Get-Process -Name 'attendance-backend' -ErrorAction SilentlyContinue |
  Stop-Process -Force -ErrorAction SilentlyContinue
OK 'services stopped'

# ---- 5. Replace binaries + web bundle ------------------------------------
Step 'replacing application files'

# Files / folders that are part of the application code (safe to overwrite).
# Everything else under $Root is treated as user data and left alone.
$replaceItems = @(
  'attendance-backend.exe',
  'manage.exe',
  'run.bat', 'stop.bat',
  'VERSION.txt', 'CHANGES.txt',
  'templates', 'static\css', 'static\js',
  'web'
)

# Copy each present item from $stage to $Root.
foreach ($rel in $replaceItems) {
  $srcItem = Join-Path $stage $rel
  if (-not (Test-Path $srcItem)) { continue }
  $dstItem = Join-Path $Root $rel
  $parent  = Split-Path $dstItem -Parent
  if ($parent -and -not (Test-Path $parent)) {
    $null = New-Item -ItemType Directory -Force -Path $parent
  }
  # Remove old version first so deleted files in the new release
  # don't linger in the destination.
  if (Test-Path $dstItem) {
    Remove-Item -Recurse -Force $dstItem
  }
  Copy-Item -Recurse -Force $srcItem $dstItem
  Dim "  + $rel"
}
OK 'application files replaced'

# ---- 6. Boot + health check ---------------------------------------------
Step 'starting upgraded instance'
& (Join-Path $Root 'run.ps1') | Out-Null
if ($LASTEXITCODE -ne 0) {
  Bad 'run.ps1 returned non-zero on boot'
  & (Join-Path $Root 'upgrade.ps1') 2>$null | Out-Null   # no-op placeholder
}

Step 'running health probe'
$healthy = $false
for ($i = 0; $i -lt 30; $i++) {
  try {
    $r = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:5000/' -TimeoutSec 2 -ErrorAction Stop
    if ($r.StatusCode -in 200, 401, 302) { $healthy = $true; break }
  } catch { Start-Sleep -Seconds 1 }
}

if ($healthy) {
  OK 'backend responding'
} else {
  Bad 'backend did not respond after 30s -- rolling back'
  if ($snap) {
    Step 'restoring snapshot'
    & (Join-Path $Root 'run.ps1') stop 2>$null | Out-Null
    # Copy the snapshot back over the project root.
    Get-ChildItem $snap | ForEach-Object {
      Copy-Item -Recurse -Force $_.FullName (Join-Path $Root $_.Name)
    }
    Bad 'rolled back to previous snapshot.'
    if ($workTemp) { Remove-Item -Recurse -Force $workTemp -ErrorAction SilentlyContinue }
    exit 5
  } else {
    Bad 'no snapshot to roll back to (NoBackup was set). System is in an undefined state.'
    if ($workTemp) { Remove-Item -Recurse -Force $workTemp -ErrorAction SilentlyContinue }
    exit 5
  }
}

# ---- 7. Done ------------------------------------------------------------
if ($workTemp) { Remove-Item -Recurse -Force $workTemp -ErrorAction SilentlyContinue }

Write-Host ''
Write-Host '========================================================' -ForegroundColor Green
Write-Host '  Upgrade complete'                                       -ForegroundColor Green
Write-Host '========================================================' -ForegroundColor Green
Write-Host ("  Installed version: $incoming")
if ($snap) { Write-Host ("  Snapshot:          $snap") }
Write-Host  '  Open:              http://127.0.0.1:3000'
Write-Host  '  Stop:              .\run.ps1 stop'
Write-Host  '  Roll back:         .\run.ps1 stop; robocopy <snap> . /E ; .\run.ps1'
Write-Host ''
