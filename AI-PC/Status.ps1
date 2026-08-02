function Show-Health([string]$Name, [string]$Url) {
    try {
        $Result = Invoke-RestMethod -Uri $Url -TimeoutSec 3
        Write-Host "[OK] $Name" -ForegroundColor Green
        if ($Result.version) { Write-Host "     version $($Result.version)" }
    } catch {
        Write-Host "[OFFLINE] $Name - $($_.Exception.Message)" -ForegroundColor Red
    }
}
Show-Health "Ollama" "http://127.0.0.1:11434/api/tags"
Show-Health "Kokoro" "http://127.0.0.1:8770/health"
