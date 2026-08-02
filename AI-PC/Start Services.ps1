$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Root "app"
$Runtime = Join-Path $Root "runtime"
$Logs = Join-Path $App "logs"
New-Item -ItemType Directory -Force $Runtime, $Logs | Out-Null
$env:OLLAMA_HOST = "0.0.0.0:11434"

function Test-Port([int]$Port) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}
if (-not (Test-Port 11434)) {
    $Ollama = (Get-Command ollama -ErrorAction Stop).Source
    $Process = Start-Process -FilePath $Ollama -ArgumentList "serve" -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$Logs\ollama.out.log" -RedirectStandardError "$Logs\ollama.err.log"
    Set-Content -Encoding ASCII "$Runtime\ollama.pid" $Process.Id
    Write-Host "Started Ollama (PID $($Process.Id))."
} else {
    Write-Host "Ollama is already running." -ForegroundColor Yellow
}
if (-not (Test-Port 8770)) {
    $Python = "$Root\.venv\Scripts\python.exe"
    if (-not (Test-Path $Python)) { throw "Kokoro environment is missing. Run Setup AI PC.cmd first." }
    $Process = Start-Process -FilePath $Python -ArgumentList "`"$App\server.py`"" -WorkingDirectory $App -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$Logs\kokoro.out.log" -RedirectStandardError "$Logs\kokoro.err.log"
    Set-Content -Encoding ASCII "$Runtime\kokoro.pid" $Process.Id
    Write-Host "Started Kokoro (PID $($Process.Id))."
} else {
    Write-Host "Kokoro is already running." -ForegroundColor Yellow
}
Start-Sleep -Seconds 2
& "$Root\Status.ps1"
