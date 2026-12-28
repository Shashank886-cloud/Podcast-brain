# Podcast Brain Operator Console for Windows: sets itself up on the first run, then starts.
# Double-click "Start Podcast Brain.cmd" to run this. The Mac version is ./start.
$ErrorActionPreference = 'Stop'
$Root = $PSScriptRoot
$Port = if ($env:PB_PORT) { $env:PB_PORT } else { '8765' }
Set-Location $Root

# Pick up tools installed since this window's parent started (winget adds them to PATH).
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'Machine') + ';' + [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + $env:Path
# Windows may block small launcher .exe files (Smart App Control), so tools run as python -m <tool>.
# Production scripts run with bash: use Git for Windows' bash, not WSL's.
foreach ($g in "$env:ProgramFiles\Git\bin", "$env:LOCALAPPDATA\Programs\Git\bin") {
  if (Test-Path "$g\bash.exe") { $env:Path = "$g;$env:Path"; break }
}

function Find-Python {
  $cands = @()
  if (Get-Command py -ErrorAction SilentlyContinue) { $cands += , @('py', '-3.13'); $cands += , @('py', '-3.12'); $cands += , @('py', '-3.11') }
  foreach ($v in '313', '312', '311') {
    foreach ($base in "$env:LOCALAPPDATA\Programs\Python", "$env:ProgramFiles") {
      $exe = "$base\Python$v\python.exe"
      if (Test-Path $exe) { $cands += , @($exe) }
    }
  }
  $cands += , @('python')
  foreach ($c in $cands) {
    try {
      $exe = $c[0]; $rest = @($c | Select-Object -Skip 1)
      & $exe @rest -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>$null
      if ($LASTEXITCODE -eq 0) { return , $c }
    } catch {}
  }
  return $null
}

$venvPy = Join-Path $Root '.venv\Scripts\python.exe'
if (-not (Test-Path $venvPy)) {
  $py = Find-Python
  if (-not $py) { Write-Host 'Python 3.11 or newer is needed. Ask Claude to install it for you.'; exit 1 }
  Write-Host 'First run: setting up Python...'
  $exe = $py[0]; $rest = @($py | Select-Object -Skip 1)
  & $exe @rest -m venv .venv
  if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment.' }
}

function Test-Newer($a, $b) { (-not (Test-Path $b)) -or ((Get-Item $a).LastWriteTime -gt (Get-Item $b).LastWriteTime) }

if (Test-Newer 'backend\requirements.txt' '.venv\.installed') {
  Write-Host 'Installing Python packages...'
  & $venvPy -m pip install -q --disable-pip-version-check -r backend\requirements.txt
  if ($LASTEXITCODE -ne 0) { throw 'Installing Python packages failed.' }
  New-Item -ItemType File -Force '.venv\.installed' | Out-Null
}
if ($env:PB_SKIP_TRANSCRIBE_SETUP -ne '1' -and (Test-Newer 'backend\requirements-transcribe.txt' '.venv\.transcribe-installed')) {
  Write-Host 'Setting up automatic transcription (once; a few minutes)...'
  & $venvPy -m pip install -q --disable-pip-version-check -r backend\requirements-transcribe.txt
  if ($LASTEXITCODE -eq 0) { New-Item -ItemType File -Force '.venv\.transcribe-installed' | Out-Null }
  else { Write-Host "Note: automatic transcription couldn't be set up. The console still works; add transcripts as files." }
}
# An NVIDIA graphics card makes transcription many times faster; it needs these libraries (about 2 GB, once).
if ($env:PB_SKIP_TRANSCRIBE_SETUP -ne '1' -and (Get-Command nvidia-smi -ErrorAction SilentlyContinue) -and (Test-Newer 'backend\requirements-gpu.txt' '.venv\.gpu-installed')) {
  Write-Host 'Setting up the graphics card for transcription (once; several minutes)...'
  & $venvPy -m pip install -q --disable-pip-version-check -r backend\requirements-gpu.txt
  if ($LASTEXITCODE -eq 0) { New-Item -ItemType File -Force '.venv\.gpu-installed' | Out-Null }
  else { Write-Host "Note: the graphics card couldn't be set up, so transcription uses the processor (slower)." }
}
if (-not (Get-Command ffprobe -ErrorAction SilentlyContinue)) {
  Write-Host "Note: FFmpeg isn't installed, so imported video and audio can't be checked or transcribed yet."
}
if (-not (Get-Command npm -ErrorAction SilentlyContinue)) { Write-Host 'Node.js 22 or newer is needed. Ask Claude to install it for you.'; exit 1 }
if (-not (Test-Path 'frontend\node_modules')) {
  Write-Host 'First run: installing the interface...'
  Push-Location frontend; & npm ci --silent; $ok = $LASTEXITCODE; Pop-Location
  if ($ok -ne 0) { throw 'Installing the interface failed.' }
}
$dist = 'frontend\dist\index.html'
$stale = -not (Test-Path $dist)
if (-not $stale) {
  $t = (Get-Item $dist).LastWriteTime
  $stale = [bool](Get-ChildItem frontend\src -Recurse -File | Where-Object { $_.LastWriteTime -gt $t } | Select-Object -First 1)
}
if ($stale) {
  Write-Host 'Building the interface...'
  Push-Location frontend; & npx vite build | Out-Null; $ok = $LASTEXITCODE; Pop-Location
  if ($ok -ne 0) { throw 'Building the interface failed.' }
}

$Url = "http://127.0.0.1:$Port"
Write-Host "Podcast Brain console: $Url"
Write-Host 'Leave this window open while you use the console. Closing it closes the console.'
Start-Job -ScriptBlock { param($u) Start-Sleep 2; Start-Process $u } -ArgumentList $Url | Out-Null
$env:OTEL_SDK_DISABLED = 'true'  # no telemetry, ever
$env:PYTHONUTF8 = '1'
Set-Location backend
& $venvPy -m uvicorn app.main:app --host 127.0.0.1 --port $Port
