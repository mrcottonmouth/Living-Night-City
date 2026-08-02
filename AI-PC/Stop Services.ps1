$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Runtime = Join-Path $Root "runtime"
foreach ($Name in @("kokoro", "ollama")) {
    $PidFile = Join-Path $Runtime "$Name.pid"
    if (-not (Test-Path $PidFile)) { continue }
    $OwnedPid = [int](Get-Content $PidFile)
    $Process = Get-Process -Id $OwnedPid -ErrorAction SilentlyContinue
    if ($Process) {
        Stop-Process -Id $OwnedPid -ErrorAction SilentlyContinue
        Write-Host "Stopped $Name (PID $OwnedPid)."
    }
    Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
}
