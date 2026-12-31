# Installs Harbour on Windows, or updates it: run install.cmd again after getting a newer copy.
#
#   install.cmd             asks before it installs anything outside this folder
#   install.cmd --yes       the same without asking, and start Harbour whenever you log in
#
# For macOS, Linux and Docker, see install.sh. Written for the PowerShell that comes with Windows (5.1).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue' # Drawing it makes downloads many times slower.
Set-Location $PSScriptRoot

$yes = $false
foreach ($arg in $args) {
    switch -Regex ($arg) {
        '^(-y|--yes)$' { $yes = $true }
        default { Write-Host "Unknown option $arg. The only one is --yes."; exit 1 }
    }
}

function Say($text) { Write-Host "`n$text" -ForegroundColor Cyan }
function Warn($text) { Write-Host $text -ForegroundColor Yellow }
function Has($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }
function Ask($question) {
    if ($yes) { return $true }
    if ([Console]::IsInputRedirected) { return $false }
    (Read-Host "$question [Y/n]") -match '^(y.*)?$'
}
function Run($what) {
    & $what
    if ($LASTEXITCODE) { Warn "That didn't work (see above)."; exit 1 }
}

$service = "$PSScriptRoot\backend\service.ps1"
. $service paths # Finds programs that were installed since this window was opened.

# --- What Harbour needs from the system ---

if (-not (Has uv)) {
    if (-not (Ask 'Harbour needs uv, which runs its server (https://docs.astral.sh/uv/). Install it for your user?')) {
        Warn 'Install uv, then run this again.'; exit 1
    }
    powershell -NoProfile -ExecutionPolicy Bypass -Command 'irm https://astral.sh/uv/install.ps1 | iex'
    . $service paths
    if (-not (Has uv)) { Warn "uv was installed but can't be found. Open a new window and run this again."; exit 1 }
}

$missing = @()
if (-not (Has tesseract)) { $missing += 'Tesseract' }
if (-not (Has ocrmypdf)) { $missing += 'OCRmyPDF' }
if (-not (Has ffmpeg)) { $missing += 'ffmpeg' }
if ($missing) {
    Say "Reading scans and recordings needs: $($missing -join ', ')"
    if (Ask 'Install them? Windows may ask for permission.') {
        $winget = @{ Tesseract = 'UB-Mannheim.TesseractOCR'; ffmpeg = 'Gyan.FFmpeg' }
        foreach ($name in $missing) {
            if ($name -eq 'OCRmyPDF') { uv tool install --quiet --python 3.12 ocrmypdf }
            elseif (Has winget) {
                winget install --id $winget[$name] --exact --source winget --silent --disable-interactivity `
                    --accept-package-agreements --accept-source-agreements
            } else { Warn "Install $name yourself: this Windows has no winget to do it with." }
        }
        . $service paths
        $still = @('tesseract', 'ocrmypdf', 'ffmpeg') | Where-Object { -not (Has $_) }
        if ($still) { Warn "Still missing: $($still -join ', '). Harbour runs without, but won't read scans or recordings." }
    } else {
        Warn "Carrying on without them: Harbour runs, but won't read scans or recordings until they're installed."
    }
}

# --- The web app ---

$old = & $service installed
if ($old) { & $service stop } # Windows won't replace files that are in use.

function NodeOk {
    if (-not (Has node)) { return $false }
    $v = [version]((node --version).TrimStart('v') -replace '-.*')
    ($v.Major -eq 20 -and $v.Minor -ge 19) -or ($v.Major -eq 22 -and $v.Minor -ge 12) -or $v.Major -gt 22
}
if (-not (NodeOk)) {
    # Only the build needs Node, so a private copy will do, without touching any other on this computer.
    Say 'Getting Node.js for the build (kept in .node, in this folder)'
    if (-not (Test-Path .node\Scripts\python.exe)) { Run { uv venv -q --allow-existing .node } }
    Run { uv pip install -q --python .node\Scripts\python.exe 'nodejs-wheel>=24,<25' }
    $env:PATH = "$PSScriptRoot\.node\Scripts;$PSScriptRoot\.node\Lib\site-packages\nodejs_wheel;$env:PATH"
}

Say 'Building the web app'
$pnpm = (Get-Content frontend\package.json -Raw | ConvertFrom-Json).packageManager
Push-Location frontend
Run { npx.cmd --yes $pnpm install --frozen-lockfile }
Pop-Location
# Module frontends find the app's packages through a link, which Git and zip files leave as a small text file here.
if (-not (Test-Path node_modules -PathType Container)) {
    Remove-Item node_modules -ErrorAction SilentlyContinue
    New-Item -ItemType Junction -Path node_modules -Target "$PSScriptRoot\frontend\node_modules" | Out-Null
    if ((Has git) -and (Test-Path .git)) { git update-index --skip-worktree node_modules }
}
Push-Location frontend
Run { npx.cmd --yes $pnpm build }
Pop-Location

Say 'Installing the server (the first time downloads about 1 GB)'
Push-Location backend
Run { uv sync --no-dev }
Pop-Location
if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env }

# --- Starting it ---

if ($old) { & $service start }
elseif (Ask 'Start Harbour now, and whenever you log in?') { & $service install }
else {
    Say 'Harbour is installed. Start it with:'
    Write-Host '  powershell -ExecutionPolicy Bypass -File backend\service.ps1 run'
    Write-Host 'then open http://localhost:8000'
    exit 0
}

Say 'Waiting for Harbour to start'
foreach ($i in 1..120) {
    try {
        # Not localhost, which Windows tries at another address first, for two seconds.
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 10 http://127.0.0.1:8000/api/health | Out-Null
        Say 'Harbour is running at http://localhost:8000'
        Write-Host 'Next: README.md says how to connect Google and an AI, and how to reach it from your phone.'
        exit 0
    } catch { Start-Sleep 1 }
}
Warn "It hasn't answered yet. See what it says in $env:LOCALAPPDATA\Harbour Server\server.log"
exit 1
