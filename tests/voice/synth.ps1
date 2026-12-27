# Speaks each line of a list into a 16 kHz mono WAV with the Windows voices (synthetic, not real speakers).
# usage: synth.ps1 -List commands.tsv -Out folder      (tsv: id <TAB> text)
param([string]$List, [string]$Out)
Add-Type -AssemblyName System.Speech
New-Item -ItemType Directory -Force $Out | Out-Null
$fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
foreach ($voice in "Microsoft Zira Desktop", "Microsoft Hazel Desktop") {
  $tag = $voice.Split(" ")[1].ToLower()
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $s.SelectVoice($voice)
  foreach ($line in Get-Content $List -Encoding UTF8) {
    $id, $text = $line -split "`t", 2
    $file = Join-Path $Out "$id-$tag.wav"
    if (Test-Path $file) { continue }
    $s.SetOutputToWaveFile($file, $fmt)
    $s.Speak($text)
    $s.SetOutputToNull()
  }
  $s.Dispose()
}
