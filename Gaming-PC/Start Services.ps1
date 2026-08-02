$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Root "app"
$Runtime = Join-Path $Root "runtime"
$Logs = Join-Path $App "logs"
New-Item -ItemType Directory -Force $Runtime, $Logs | Out-Null

function Test-Port([int]$Port) {
    return [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}
function Start-LncProcess([string]$Name, [string]$Python, [string]$Script, [int]$Port) {
    if (Test-Port $Port) {
        Write-Host "$Name already listening on port $Port." -ForegroundColor Yellow
        return
    }
    if (-not (Test-Path $Python)) { throw "$Name environment is missing. Run Setup Gaming PC.cmd first." }
    $Process = Start-Process -FilePath $Python -ArgumentList "`"$Script`"" -WorkingDirectory $App -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput "$Logs\$Name.out.log" -RedirectStandardError "$Logs\$Name.err.log"
    Set-Content -Encoding ASCII (Join-Path $Runtime "$Name.pid") $Process.Id
    Write-Host "Started $Name (PID $($Process.Id))."
}

Start-LncProcess "speech" "$Root\.venv-stt\Scripts\python.exe" "$App\stt_service.py" 8766
Start-LncProcess "dialogue" "$Root\.venv-server\Scripts\python.exe" "$App\server.py" 8765
Start-Sleep -Seconds 2
& "$Root\Status.ps1"
