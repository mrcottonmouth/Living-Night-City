param(
    [string]$AiHost,
    [string]$GameRoot,
    [switch]$NoPause
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Root "app"

function New-LncVenv([string]$Path) {
    if (Test-Path (Join-Path $Path "Scripts\python.exe")) { return }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.11 -m venv $Path
        if ($LASTEXITCODE -ne 0) { & py -3 -m venv $Path }
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m venv $Path
    } else {
        throw "Python 3.10 or newer was not found. Install Python or Miniconda first."
    }
    if (-not (Test-Path (Join-Path $Path "Scripts\python.exe"))) {
        throw "Could not create Python environment: $Path"
    }
}

Write-Host "Living Night City - Gaming PC setup" -ForegroundColor Cyan
$ServerVenv = Join-Path $Root ".venv-server"
$SttVenv = Join-Path $Root ".venv-stt"
New-LncVenv $ServerVenv
New-LncVenv $SttVenv

& "$ServerVenv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "$Root\requirements-server.txt"
if ($LASTEXITCODE -ne 0) { throw "Server dependency installation failed." }
& "$SttVenv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "$Root\requirements-stt.txt"
if ($LASTEXITCODE -ne 0) { throw "Speech dependency installation failed." }
New-Item -ItemType Directory -Force "$App\models\whisper" | Out-Null
& "$SttVenv\Scripts\python.exe" -c "from faster_whisper import WhisperModel; WhisperModel('base.en', device='cpu', compute_type='int8', download_root=r'$App\models\whisper')"
if ($LASTEXITCODE -ne 0) { throw "Speech model download failed." }

if ([string]::IsNullOrWhiteSpace($AiHost)) {
    $AiHost = Read-Host "AI PC hostname or IP"
}
if ([string]::IsNullOrWhiteSpace($AiHost)) { throw "An AI PC hostname or IP is required." }
$AiAddress = $AiHost
try {
    $ResolvedIPv4 = [System.Net.Dns]::GetHostAddresses($AiHost) |
        Where-Object { $_.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork } |
        Select-Object -First 1
    if ($ResolvedIPv4) { $AiAddress = $ResolvedIPv4.IPAddressToString }
} catch {
    Write-Warning "Could not resolve an IPv4 address for $AiHost; using the supplied value."
}

$Candidates = @(
    "C:\Program Files (x86)\Steam\steamapps\common\Cyberpunk 2077",
    "C:\Program Files\Steam\steamapps\common\Cyberpunk 2077",
    "C:\GOG Games\Cyberpunk 2077"
)
if ([string]::IsNullOrWhiteSpace($GameRoot)) {
    $GameRoot = $Candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if (-not $GameRoot) { $GameRoot = Read-Host "Full Cyberpunk 2077 installation folder" }
$AudioSlot = Join-Path $GameRoot "r6\audioware\LivingNightCityProbe\living_night_city_probe_greeting_v001.wav"
if (-not (Test-Path (Split-Path -Parent $AudioSlot))) {
    Write-Warning "The Audioware slot folder is missing. Install LivingNightCityProbe-0.0.21 with Vortex before playing."
}

$Config = Get-Content -Raw "$App\config.template.json" | ConvertFrom-Json
$Config.ollama_url = "http://${AiHost}:11434"
$Config.kokoro_url = "http://${AiAddress}:8770"
$Config.audio_slot_path = $AudioSlot
$Config | ConvertTo-Json -Depth 8 | Set-Content -Encoding UTF8 "$App\config.json"

& "$ServerVenv\Scripts\python.exe" "$App\generate_certificate.py"
if ($LASTEXITCODE -ne 0) { throw "Certificate generation failed." }
& certutil -user -addstore Root "$App\certificates\living-night-city-local.crt"
if ($LASTEXITCODE -ne 0) { throw "Certificate installation failed." }

New-Item -ItemType Directory -Force "$App\logs", "$App\state" | Out-Null
Write-Host "Setup complete. Run Start Living Night City.cmd." -ForegroundColor Green
if (-not $NoPause) { Read-Host "Press Enter to close" }
