$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$App = Join-Path $Root "app"
$Venv = Join-Path $Root ".venv"

Write-Host "Living Night City - AI PC setup" -ForegroundColor Cyan
if (-not (Test-Path "$Venv\Scripts\python.exe")) {
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.11 -m venv $Venv
        if ($LASTEXITCODE -ne 0) { & py -3 -m venv $Venv }
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        & python -m venv $Venv
    } else {
        throw "Python 3.10 or newer was not found. Install Python or Miniconda first."
    }
}
if (-not (Test-Path "$Venv\Scripts\python.exe")) { throw "Could not create the AI-PC Python environment." }

& "$Venv\Scripts\python.exe" -m pip install --disable-pip-version-check -r "$Root\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw "Kokoro dependency installation failed." }

# kokoro-onnx currently declares the CPU onnxruntime package. When pip installs
# it beside onnxruntime-gpu, whichever package writes the shared Python module
# last wins. Remove the CPU build and deliberately reinstall the GPU build last.
& "$Venv\Scripts\python.exe" -m pip uninstall -y onnxruntime
& "$Venv\Scripts\python.exe" -m pip install --disable-pip-version-check --force-reinstall --no-deps onnxruntime-gpu
if ($LASTEXITCODE -ne 0) { throw "ONNX Runtime GPU installation failed." }
& "$Venv\Scripts\python.exe" -m pip install --disable-pip-version-check "numpy<2.0"
if ($LASTEXITCODE -ne 0) { throw "Compatible NumPy installation failed." }

New-Item -ItemType Directory -Force "$App\models", "$App\logs" | Out-Null
$Model = "$App\models\kokoro-v1.0.onnx"
$Voices = "$App\models\voices-v1.0.bin"
if (-not (Test-Path $Model)) {
    Invoke-WebRequest -Uri "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx" -OutFile $Model
}
if (-not (Test-Path $Voices)) {
    Invoke-WebRequest -Uri "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin" -OutFile $Voices
}

if (-not (Get-Command ollama -ErrorAction SilentlyContinue)) {
    throw "Ollama is not installed. Install Ollama, then run this setup again."
}
& ollama pull qwen3.5:4b
if ($LASTEXITCODE -ne 0) { throw "Ollama model download failed." }
[Environment]::SetEnvironmentVariable("OLLAMA_HOST", "0.0.0.0:11434", "User")

$Admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if ($Admin) {
    New-NetFirewallRule -DisplayName "Living Night City Ollama" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 11434 -Profile Private -ErrorAction SilentlyContinue | Out-Null
    New-NetFirewallRule -DisplayName "Living Night City Kokoro" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8770 -Profile Private -ErrorAction SilentlyContinue | Out-Null
} else {
    Write-Warning "Firewall rules were not added because setup is not elevated. Allow Ollama and Python on Private networks if Windows asks."
}
Write-Host "Setup complete. Restart Ollama once so its network setting takes effect, then run Start AI Services.cmd." -ForegroundColor Green
Read-Host "Press Enter to close"
