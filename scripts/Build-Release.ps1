param(
    [string]$Version = "0.8.0",
    [string]$ModVersion = "0.0.21"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$BuildRoot = Join-Path $RepoRoot "build"
$DistRoot = Join-Path $RepoRoot "dist"

foreach ($Path in @($BuildRoot, $DistRoot)) {
    $ResolvedParent = (Resolve-Path -LiteralPath (Split-Path -Parent $Path)).Path
    if ($ResolvedParent -ne (Resolve-Path -LiteralPath $RepoRoot).Path) {
        throw "Refusing to clean a path outside the repository: $Path"
    }
    if (Test-Path $Path) { Remove-Item -LiteralPath $Path -Recurse -Force }
    New-Item -ItemType Directory -Force -Path $Path | Out-Null
}

$ModStage = Join-Path $BuildRoot "mod"
Copy-Item -LiteralPath (Join-Path $RepoRoot "Mod-Source") -Destination $ModStage -Recurse

# Audioware registers a stable event and WAV pathname when the game starts. The
# dialogue service replaces this silent PCM file with each generated voice line.
$WavePath = Join-Path $ModStage "r6\audioware\LivingNightCityProbe\living_night_city_probe_greeting_v001.wav"
$SampleRate = 24000
$Samples = 2400
$DataLength = $Samples * 2
$Stream = [System.IO.File]::Open($WavePath, [System.IO.FileMode]::Create)
$Writer = [System.IO.BinaryWriter]::new($Stream)
try {
    $Writer.Write([Text.Encoding]::ASCII.GetBytes("RIFF"))
    $Writer.Write([uint32](36 + $DataLength))
    $Writer.Write([Text.Encoding]::ASCII.GetBytes("WAVEfmt "))
    $Writer.Write([uint32]16)
    $Writer.Write([uint16]1)
    $Writer.Write([uint16]1)
    $Writer.Write([uint32]$SampleRate)
    $Writer.Write([uint32]($SampleRate * 2))
    $Writer.Write([uint16]2)
    $Writer.Write([uint16]16)
    $Writer.Write([Text.Encoding]::ASCII.GetBytes("data"))
    $Writer.Write([uint32]$DataLength)
    $Writer.Write([byte[]]::new($DataLength))
} finally {
    $Writer.Dispose()
    $Stream.Dispose()
}

$ModZip = Join-Path $DistRoot "LivingNightCityProbe-$ModVersion.zip"
Compress-Archive -Path (Join-Path $ModStage "*") -DestinationPath $ModZip -CompressionLevel Optimal

$FullStage = Join-Path $BuildRoot "LivingNightCity-$Version"
New-Item -ItemType Directory -Force -Path (Join-Path $FullStage "Mod") | Out-Null
Copy-Item -LiteralPath (Join-Path $RepoRoot "AI-PC") -Destination (Join-Path $FullStage "AI-PC") -Recurse
Copy-Item -LiteralPath (Join-Path $RepoRoot "Gaming-PC") -Destination (Join-Path $FullStage "Gaming-PC") -Recurse
Copy-Item -LiteralPath $ModZip -Destination (Join-Path $FullStage "Mod")
foreach ($Name in @("README.md", "USER-GUIDE.md", "ARCHITECTURE.md", "SUPPORT.md", "THIRD_PARTY_NOTICES.md", "LICENSE", "VERSION.txt")) {
    Copy-Item -LiteralPath (Join-Path $RepoRoot $Name) -Destination $FullStage
}

$FullZip = Join-Path $DistRoot "LivingNightCity-$Version-Full.zip"
Compress-Archive -Path (Join-Path $FullStage "*") -DestinationPath $FullZip -CompressionLevel Optimal
Write-Host "Built:" -ForegroundColor Green
Write-Host "  $ModZip"
Write-Host "  $FullZip"
