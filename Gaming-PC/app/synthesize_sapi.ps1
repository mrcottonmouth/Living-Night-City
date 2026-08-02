param(
    [Parameter(Mandatory = $true)]
    [string]$TextBase64,

    [Parameter(Mandatory = $true)]
    [string]$OutputPath,

    [Parameter(Mandatory = $true)]
    [string]$VoiceName,

    [int]$Rate = 1,
    [int]$Volume = 100
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Speech

$textBytes = [Convert]::FromBase64String($TextBase64)
$text = [Text.Encoding]::UTF8.GetString($textBytes)
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer

try {
    $synth.SelectVoice($VoiceName)
    $synth.Rate = [Math]::Max(-10, [Math]::Min(10, $Rate))
    $synth.Volume = [Math]::Max(0, [Math]::Min(100, $Volume))
    $synth.SetOutputToWaveFile($OutputPath)
    $synth.Speak($text)
}
finally {
    $synth.Dispose()
}
