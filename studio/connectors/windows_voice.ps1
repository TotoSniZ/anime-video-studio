param([string]$Text, [string]$Target, [string]$Language)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
$known = $voice.GetInstalledVoices() | Where-Object { $_.Enabled } | ForEach-Object { $_.VoiceInfo }
$chosen = $known | Where-Object { $_.Culture.Name -eq $Language } | Select-Object -First 1
if (-not $chosen) { $chosen = $known | Where-Object { $_.Culture.Name.StartsWith($Language.Substring(0, 2)) } | Select-Object -First 1 }
if ($chosen) { $voice.SelectVoice($chosen.Name) }
$voice.SetOutputToWaveFile($Target)
$voice.SpeakSsml([IO.File]::ReadAllText($Text, [Text.Encoding]::UTF8))
$voice.Dispose()
