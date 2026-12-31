# Runs the Harbour server on Windows: it starts when you log in, without a window, and restarts if it stops.
#   service.ps1 install    set it up and start it
#   service.ps1 restart    pick up backend code changes (also start and stop)
#   service.ps1 logs       follow the log
#   service.ps1 uninstall  stop it and remove it
#   service.ps1 run        run it in this window instead
param([string]$Command)
$ErrorActionPreference = 'Stop'

$folder = "$env:LOCALAPPDATA\Harbour Server"
$log = "$folder\server.log"
$pidFile = "$folder\server.pid"
# What Windows starts when you log in. It needs no administrator, and Task Manager's Startup apps can switch it off.
$startup = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
$hidden = "conhost.exe --headless powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" keep"

# Where installers put programs without telling the windows and services already running.
foreach ($place in "$HOME\.local\bin", "$env:LOCALAPPDATA\Microsoft\WinGet\Links", "$env:ProgramFiles\WinGet\Links",
    "$env:ProgramFiles\Tesseract-OCR", "$env:LOCALAPPDATA\Programs\Tesseract-OCR") {
    if ((Test-Path $place) -and ";$env:PATH;" -notlike "*;$place;*") { $env:PATH += ";$place" }
}

function Installed { [bool](Get-ItemProperty $startup -Name Harbour -ErrorAction SilentlyContinue) }

function Start-Harbour {
    # Started by Windows itself rather than from here, so it doesn't end with this window.
    $made = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $hidden }
    if ($made.ReturnValue) { throw "Windows wouldn't start Harbour (error $($made.ReturnValue))." }
}

function Stop-Harbour {
    if (-not (Test-Path $pidFile)) { return }
    $id = [int](Get-Content $pidFile)
    # Numbers are used again after a restart, so check it's still ours before stopping it.
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $id"
    if ($process -and $process.CommandLine -like '*service.ps1*keep*') {
        cmd /c "taskkill /PID $id /T /F >nul 2>&1"
    }
    Remove-Item $pidFile -ErrorAction SilentlyContinue
}

switch ($Command) {
    'paths' {}
    'installed' { Installed }
    'install' {
        New-Item -ItemType Directory -Force $folder | Out-Null
        Stop-Harbour
        if (-not (Test-Path $startup)) { New-Item -Force $startup | Out-Null } # A new account may not have it yet.
        Set-ItemProperty $startup -Name Harbour -Value $hidden
        Start-Harbour
        Write-Host "Harbour starts whenever you log in. Log: $log"
    }
    'start' { Stop-Harbour; Start-Harbour }
    'stop' { Stop-Harbour }
    'restart' { Stop-Harbour; Start-Harbour }
    'logs' { Get-Content $log -Tail 50 -Wait -Encoding UTF8 }
    'uninstall' {
        Stop-Harbour
        Remove-ItemProperty $startup -Name Harbour -ErrorAction SilentlyContinue
        Write-Host 'Harbour no longer starts when you log in.'
    }
    'run' {
        Set-Location $PSScriptRoot
        uv run --no-dev harbour serve
    }
    'keep' {
        # What the hidden window runs.
        New-Item -ItemType Directory -Force $folder | Out-Null
        Set-Content $pidFile $PID
        Set-Location $PSScriptRoot
        $env:PYTHONUTF8 = '1'
        while ($true) {
            if ((Test-Path $log) -and (Get-Item $log).Length -gt 20MB) { Move-Item -Force $log "$log.old" }
            # cmd writes the log as the server sends it; PowerShell would change its encoding.
            cmd /c "uv run --no-dev harbour serve >>`"$log`" 2>&1"
            Start-Sleep 10
        }
    }
    default { Write-Host 'usage: service.ps1 install|start|stop|restart|logs|uninstall|run'; exit 1 }
}
