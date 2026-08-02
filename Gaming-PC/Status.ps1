$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Config = Get-Content -Raw "$Root\app\config.json" | ConvertFrom-Json
function Show-Health([string]$Name, [string]$Url) {
    try {
        $Result = Invoke-RestMethod -Uri $Url -TimeoutSec 3
        Write-Host "[OK] $Name" -ForegroundColor Green
        if ($Result.version) { Write-Host "     version $($Result.version)" }
    } catch {
        Write-Host "[OFFLINE] $Name - $($_.Exception.Message)" -ForegroundColor Red
    }
}
Show-Health "Dialogue" "https://127.0.0.1:8765/health"
Show-Health "Speech recognition" "http://127.0.0.1:8766/health"
Show-Health "AI PC Ollama" "$($Config.ollama_url.TrimEnd('/'))/api/tags"
Show-Health "AI PC Kokoro" "$($Config.kokoro_url.TrimEnd('/'))/health"
