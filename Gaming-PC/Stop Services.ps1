$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Runtime = Join-Path $Root "runtime"

function Stop-LncProcessTree([int]$RootPid) {
    $Children = Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.ParentProcessId -eq $RootPid }
    foreach ($Child in $Children) {
        Stop-LncProcessTree ([int]$Child.ProcessId)
    }
    Stop-Process -Id $RootPid -Force -ErrorAction SilentlyContinue
}

foreach ($Name in @("dialogue", "speech")) {
    $PidFile = Join-Path $Runtime "$Name.pid"
    if (-not (Test-Path $PidFile)) { continue }
    $OwnedPid = [int](Get-Content $PidFile)
    $Process = Get-CimInstance Win32_Process -Filter "ProcessId=$OwnedPid" -ErrorAction SilentlyContinue
    $ExpectedScript = if ($Name -eq "dialogue") { "server.py" } else { "stt_service.py" }
    if ($Process -and $Process.CommandLine -like "*$ExpectedScript*") {
        Stop-LncProcessTree $OwnedPid
        Write-Host "Stopped $Name (PID $OwnedPid)."
    }
    Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
}
