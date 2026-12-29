# Sets up Podcast Brain on a Windows PC, or updates it. build.py puts this inside "Install Podcast Brain.cmd", which unpacks it and runs it.
# It needs no admin rights: Python, Node.js and FFmpeg go into Podcast Brain's own folder and nothing else on the PC changes.
# Safe to run again: finished steps are skipped, and episodes, clips, thumbnails, settings and sign-ins are never touched.
#
# For tests: PB_INSTALL_DIR (another folder), PB_INSTALL_UNATTENDED=1 (no questions, no sign-in, no shortcuts), PB_INSTALL_SKIP_MODEL=1.
param([Parameter(Mandatory = $true)][string]$Payload)
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$Quiet = $env:PB_INSTALL_UNATTENDED -eq '1'
$Root = if ($env:PB_INSTALL_DIR) { $env:PB_INSTALL_DIR } else { Join-Path $env:USERPROFILE 'Podcast Brain' }
$Tools = Join-Path $Root 'tools'
$Mark = Join-Path $Root 'installed.json'
$FlowHome = if ($env:PB_FLOW_MCP) { $env:PB_FLOW_MCP } else { Join-Path $env:USERPROFILE 'flow-mcp' }
$Downloads = Join-Path $env:TEMP 'podcast-brain-downloads'
$Tar = Join-Path $env:SystemRoot 'System32\tar.exe'
$Curl = Join-Path $env:SystemRoot 'System32\curl.exe'
$Robocopy = Join-Path $env:SystemRoot 'System32\robocopy.exe'
$New = Get-Content (Join-Path $Payload 'installed.json') -Raw | ConvertFrom-Json
$StepsAll = 8
$script:StepNow = 0

# Every download is pinned to one version and checked, so both PCs get exactly what was tested.
$Get = @{
  python = @{ url = 'https://api.nuget.org/v3-flatcontainer/python/3.12.10/python.3.12.10.nupkg'; sha = '0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8' }
  node   = @{ url = 'https://nodejs.org/dist/v24.24.0/node-v24.24.0-win-x64.zip'; sha = '97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc' }
  ffmpeg = @{ url = 'https://github.com/GyanD/codexffmpeg/releases/download/8.0.1/ffmpeg-8.0.1-essentials_build.zip'; sha = 'e2aaeaa0fdbc397d4794828086424d4aaa2102cef1fb6874f6ffd29c0b88b673' }
  git    = @{ url = 'https://github.com/git-for-windows/git/releases/download/v2.56.1.windows.1/Git-2.56.1-64-bit.exe'; sha = 'c330c72e10b408cc39994bfefdb63542b0d93d21699325c3e0bd874af8a5a559' }
}

function Step($text) { $script:StepNow++; Write-Host ''; Write-Host "[$script:StepNow of $StepsAll] $text" -ForegroundColor Cyan }
function Say($text) { Write-Host "      $text" }
function Stop-Here($text) { throw "PB:$text" }
function Ask($text) { if ($Quiet) { return '' } else { return (Read-Host "      $text") } }

function Fetch($name) {
  $g = $Get[$name]
  New-Item -ItemType Directory -Force $Downloads | Out-Null
  $file = Join-Path $Downloads ([IO.Path]::GetFileName($g.url))
  for ($try = 1; $try -le 4; $try++) {
    if ((Test-Path $file) -and (Get-FileHash $file -Algorithm SHA256).Hash -eq $g.sha) { return $file }
    if ($try -gt 1) { Say 'Trying that download again...'; Remove-Item $file -Force -ErrorAction SilentlyContinue; Start-Sleep 3 }
    & $Curl --location --fail --silent --show-error --connect-timeout 30 --output $file $g.url
  }
  Stop-Here "A download didn't finish ($name). Check the internet connection, then double-click the setup file again. It carries on from here."
}

# Unpacks into a new folder first, so a half-unpacked tool is never taken for a finished one.
function Unpack($zip, $inside, $dest) {
  $tmp = "$dest.new"
  if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
  New-Item -ItemType Directory -Force $tmp | Out-Null
  & $Tar -xf $zip -C $tmp
  if ($LASTEXITCODE -ne 0) { Stop-Here "Couldn't unpack $(Split-Path $zip -Leaf). Is the disk full?" }
  if (Test-Path $dest) { Remove-Item $dest -Recurse -Force }
  Move-Item (Join-Path $tmp $inside) $dest
  if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
}

function Copy-Folder($from, $to, [switch]$Exact) {
  $how = if ($Exact) { '/MIR' } else { '/E' }
  & $Robocopy $from $to $how /NFL /NDL /NJH /NJS /NP /R:3 /W:2 | Out-Null
  if ($LASTEXITCODE -ge 8) { Stop-Here "Couldn't copy files to $to. Close Podcast Brain if it is open, then double-click the setup file again." }
}

function Find-Chrome {
  foreach ($p in "$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe") {
    if (Test-Path $p) { return $p }
  }
}

function Find-Claude {
  $own = Join-Path $env:USERPROFILE '.local\bin\claude.exe'
  if (Test-Path $own) { return $own }
  $c = Get-Command claude -ErrorAction SilentlyContinue
  if ($c) { return $c.Source }
}

function Test-Open {
  try { return (Invoke-WebRequest 'http://127.0.0.1:8765/api/health' -UseBasicParsing -TimeoutSec 3).StatusCode -eq 200 } catch { return $false }
}

function Install-All {
  $update = Test-Path $Mark
  Write-Host ''
  Write-Host $(if ($update) { "Updating Podcast Brain to the version of $($New.version)." } else { 'Setting up Podcast Brain.' }) -ForegroundColor Green
  if (-not $update) { Write-Host 'It downloads about 3 GB, so it can take 20 to 40 minutes. You can use the PC meanwhile, but leave this window open.' }

  # ---- is this PC all right?
  if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq 'ARM64') { Stop-Here 'Podcast Brain needs a normal 64-bit (Intel or AMD) Windows PC.' }
  if (-not (Test-Path $Curl)) { Stop-Here 'This Windows is too old. Run Windows Update, then double-click the setup file again.' }
  if (-not $update -and (Test-Path $Root) -and (Get-ChildItem $Root -Force | Select-Object -First 1) -and -not (Test-Path (Join-Path $Root 'setup-started.txt'))) {
    Stop-Here "There is already a folder $Root that this setup didn't make, so nothing was changed. Rename that folder, then double-click the setup file again."
  }
  New-Item -ItemType Directory -Force $Root | Out-Null
  $free = [math]::Floor((New-Object IO.DriveInfo ([IO.Path]::GetPathRoot([IO.Path]::GetFullPath($Root)))).AvailableFreeSpace / 1GB)
  if (-not $update -and $free -lt 10) { Stop-Here "This PC has $free GB free, and Podcast Brain needs 10 GB. Make some room, then double-click the setup file again." }
  while ((-not $env:PB_INSTALL_DIR) -and (Test-Open)) {
    if ($Quiet) { Stop-Here 'Podcast Brain is open. Close it first.' }
    Ask 'Podcast Brain is open. Close its black window, then press Enter here' | Out-Null
  }
  Set-Content (Join-Path $Root 'setup-started.txt') 'The Podcast Brain setup made this folder.' -Encoding ASCII

  # ---- 1. the app. Only the app's own folders are replaced.
  Step 'Copying Podcast Brain'
  $req = 'requirements.txt', 'requirements-transcribe.txt', 'requirements-gpu.txt'
  $stamp = @{ 'requirements.txt' = '.installed'; 'requirements-transcribe.txt' = '.transcribe-installed'; 'requirements-gpu.txt' = '.gpu-installed' }
  foreach ($r in $req) {
    $old = Join-Path $Root "backend\$r"
    if ((Test-Path $old) -and (Get-FileHash $old).Hash -ne (Get-FileHash (Join-Path $Payload "app\backend\$r")).Hash) {
      Remove-Item (Join-Path $Root ".venv\$($stamp[$r])") -Force -ErrorAction SilentlyContinue
    }
  }
  Copy-Folder (Join-Path $Payload 'app\backend') (Join-Path $Root 'backend') -Exact
  Copy-Folder (Join-Path $Payload 'app\frontend') (Join-Path $Root 'frontend') -Exact
  Get-ChildItem (Join-Path $Payload 'app') -File | ForEach-Object { Copy-Item $_.FullName $Root -Force }

  $ws = Join-Path $Root 'workspace\Podcast_Brain_Workspace'
  $firstTime = -not (Test-Path (Join-Path $Root 'workspace'))
  if ($firstTime -and (Test-Path (Join-Path $Payload 'workspace'))) {
    $tmp = Join-Path $Root 'workspace.new'                    # renamed when it is complete
    if (Test-Path $tmp) { Remove-Item $tmp -Recurse -Force }
    Copy-Folder (Join-Path $Payload 'workspace') $tmp
    $data = Join-Path $Root 'data'
    New-Item -ItemType Directory -Force $data | Out-Null
    if ((Test-Path (Join-Path $Payload 'data')) -and -not (Test-Path (Join-Path $data 'tools.json'))) { Copy-Folder (Join-Path $Payload 'data') $data }
    Move-Item $tmp (Join-Path $Root 'workspace')
  }
  $nameFile = Join-Path $Root 'data\editor_name.txt'
  if (-not (Test-Path $nameFile)) {
    $name = ''
    while (-not $name) { $name = if ($Quiet) { 'Setup Test' } else { (Ask 'Your full name (Podcast Brain writes it next to what you approve)').Trim() } }
    New-Item -ItemType Directory -Force (Split-Path $nameFile) | Out-Null
    [IO.File]::WriteAllText($nameFile, $name)
  }

  # ---- 2. Python, 3. Node.js, 4. FFmpeg and Git
  New-Item -ItemType Directory -Force $Tools | Out-Null
  Step 'Getting Python'
  if (-not (Test-Path "$Tools\python\python.exe")) { Unpack (Fetch 'python') 'tools' "$Tools\python" } else { Say 'Already here.' }
  Step 'Getting Node.js'
  if (-not (Test-Path "$Tools\node\node.exe")) { Unpack (Fetch 'node') 'node-v24.24.0-win-x64' "$Tools\node" } else { Say 'Already here.' }
  Step 'Getting the video tools'
  if (-not (Test-Path "$Tools\ffmpeg\bin\ffmpeg.exe")) { Unpack (Fetch 'ffmpeg') 'ffmpeg-8.0.1-essentials_build' "$Tools\ffmpeg" } else { Say 'Already here.' }
  if (-not ((Test-Path "$env:ProgramFiles\Git\bin\bash.exe") -or (Test-Path "$env:LOCALAPPDATA\Programs\Git\bin\bash.exe"))) {
    $git = Fetch 'git'
    $p = Start-Process $git -ArgumentList '/VERYSILENT', '/NORESTART', '/SUPPRESSMSGBOXES', '/CURRENTUSER', '/NOICONS' -Wait -PassThru
    if ($p.ExitCode -ne 0) { Say "Note: Git couldn't be installed ($($p.ExitCode)). Thumbnails work without it; making reels needs it." }
  }

  # ---- 5. the Python packages, by the same script that starts the app
  Step 'Setting up Podcast Brain (the longest step: 5 to 15 minutes)'
  & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Root 'start.ps1') -SetupOnly
  if ($LASTEXITCODE -ne 0) { Stop-Here "Setting up didn't finish. Check the internet connection, then double-click the setup file again." }
  $venv = Join-Path $Root '.venv\Scripts\python.exe'
  if (-not (Test-Path "$Tools\python\msvcp140.dll")) {
    # Microsoft's C++ libraries, which the speech and cut-out tools need and a new PC may lack. Kept beside Podcast Brain's own Python.
    $rt = Join-Path $Downloads 'msvc'
    & $venv -m pip install -q --disable-pip-version-check --no-deps --only-binary=:all: --target $rt --upgrade 'msvc-runtime==14.51.36231'
    if ($LASTEXITCODE -ne 0) { Stop-Here "A download didn't finish. Double-click the setup file again. It carries on from here." }
    Get-ChildItem $rt -Recurse -Filter '*140*.dll' | Where-Object { -not (Test-Path "$Tools\python\$($_.Name)") } | ForEach-Object { Copy-Item $_.FullName "$Tools\python" }
  }
  & $venv -c 'import cv2, onnxruntime, faster_whisper, PIL, fastapi'
  if ($LASTEXITCODE -ne 0) { Stop-Here "Podcast Brain's tools don't open on this PC. Send Shashank a photo of this window." }

  # ---- 6. the speech model
  Step 'Getting the speech model, which writes down what is said in a clip (1.6 GB)'
  if ($env:PB_INSTALL_SKIP_MODEL -eq '1') { Say 'Skipped.' } else {
    $env:HF_HUB_DISABLE_SYMLINKS_WARNING = '1'; $env:HF_HUB_DISABLE_TELEMETRY = '1'
    & $venv -c 'from faster_whisper import download_model; download_model("large-v3-turbo")'
    if ($LASTEXITCODE -ne 0) { Say "Note: this didn't finish. Podcast Brain gets it by itself with the first clip, which then takes longer." }
  }

  # ---- 7. Google Flow and Claude
  Step 'Setting up Google Flow and Claude'
  if (Test-Path (Join-Path $Payload 'flow-mcp')) {
    Copy-Folder (Join-Path $Payload 'flow-mcp') $FlowHome
    $env:Path = "$Tools\node;$env:Path"
    Push-Location $FlowHome
    & "$Tools\node\npm.cmd" ci --omit=dev --silent --no-audit --no-fund
    $ok = $LASTEXITCODE
    Pop-Location
    if ($ok -ne 0) { Stop-Here "Setting up Google Flow didn't finish. Double-click the setup file again. It carries on from here." }
  }
  if (-not (Find-Chrome) -and -not $Quiet) {
    Say 'Google Flow works in Google Chrome, which this PC does not have. If Windows asks whether Google may make changes, press Yes.'
    $chrome = Join-Path $Downloads 'chrome_installer.exe'
    New-Item -ItemType Directory -Force $Downloads | Out-Null
    & $Curl --location --fail --silent --show-error --output $chrome 'https://dl.google.com/chrome/install/latest/chrome_installer.exe'
    if ($LASTEXITCODE -eq 0 -and (Get-AuthenticodeSignature $chrome).Status -eq 'Valid') { Start-Process $chrome -ArgumentList '/silent', '/install' -Wait }
    for ($i = 0; $i -lt 30 -and -not (Find-Chrome); $i++) { Start-Sleep 2 }
    if (-not (Find-Chrome)) { Say 'Note: Chrome was not installed. Get it from google.com/chrome, then double-click Flow Login on the Desktop.' }
  }
  if (-not (Find-Claude)) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -Command '[Net.ServicePointManager]::SecurityProtocol = "Tls12"; irm https://claude.ai/install.ps1 | iex'
    if (-not (Find-Claude)) { Stop-Here "Claude couldn't be installed. Double-click the setup file again. It carries on from here." }
  }

  # ---- 8. shortcuts, and signing in
  Step 'Last things'
  Copy-Item (Join-Path $Payload 'installed.json') $Mark -Force
  Remove-Item (Join-Path $Root 'setup-started.txt') -Force -ErrorAction SilentlyContinue
  if ($Quiet) { return }
  try {
    $sh = New-Object -ComObject WScript.Shell
    foreach ($place in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
      foreach ($s in @('Podcast Brain', 'Start Podcast Brain.cmd'), @('Flow Login', 'Flow Login.cmd')) {
        $l = $sh.CreateShortcut((Join-Path $place "$($s[0]).lnk"))
        $l.TargetPath = Join-Path $Root $s[1]; $l.WorkingDirectory = $Root; $l.IconLocation = Join-Path $Root 'podcast-brain.ico'; $l.Save()
      }
    }
  } catch { Say "Note: the Desktop shortcuts couldn't be made. Open $Root and double-click Start Podcast Brain." }

  $claude = Find-Claude
  & $claude auth status | Out-Null
  if ($LASTEXITCODE -ne 0) {
    Say 'Sign in to Claude with your own account. It needs a paid plan (Pro or higher). Your browser opens now.'
    & $claude auth login
    if ($LASTEXITCODE -ne 0) { Say 'Note: you are not signed in to Claude yet. Double-click the setup file again to sign in.' }
  }
  if (-not (Test-Path (Join-Path $env:USERPROFILE '.flow-mcp\chrome-profile')) -and (Find-Chrome)) {
    Ask 'Next, Google Flow: a Chrome window opens. Sign in to Google there and open or create a project. Press Enter to open it' | Out-Null
    & "$Tools\node\node.exe" (Join-Path $FlowHome 'dist\login.js') | Out-Null
    Ask 'When you are signed in and a Flow project is open, press Enter here' | Out-Null
  }
}

try {
  Install-All
  Remove-Item $Downloads -Recurse -Force -ErrorAction SilentlyContinue
  Write-Host ''
  Write-Host 'Podcast Brain is ready.' -ForegroundColor Green
  if (-not $Quiet) {
    Write-Host 'From now on, double-click "Podcast Brain" on the Desktop to open it.'
    Read-Host 'Press Enter to open it now' | Out-Null
    Start-Process (Join-Path $Root 'Start Podcast Brain.cmd') -WorkingDirectory $Root
  }
  exit 0
} catch {
  $m = $_.Exception.Message
  Write-Host ''
  if ($m.StartsWith('PB:')) { Write-Host $m.Substring(3) -ForegroundColor Yellow }
  else {
    Write-Host 'The setup stopped. Double-click the setup file again; it carries on from where it was. If it stops again, send Shashank a photo of this window.' -ForegroundColor Yellow
    Write-Host "($m, line $($_.InvocationInfo.ScriptLineNumber))"
  }
  exit 1
}
