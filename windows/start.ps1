# Starts Local AI and opens the page. The hidden window keeps the Linux part running.
$env:WSL_UTF8 = 1
Start-Process wsl.exe -ArgumentList '-d LocalAI -u localai -- sleep infinity' -WindowStyle Hidden
# after Shut Down on the page, Linux may still run with the services stopped
Start-Process wsl.exe -ArgumentList '-d LocalAI -u root -- sh -c "systemctl start ollama; systemctl start local-ai local-private local-ai-check local-ai-gpu"' -WindowStyle Hidden -Wait
$ok = $false
for ($i = 0; $i -lt 60 -and -not $ok; $i++) {
    try { $null = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://localhost:8080/'; $ok = $true }
    catch { Start-Sleep -Seconds 1 }
}
# a copy of the news settings on Windows, so they survive if the Linux part is deleted
try {
    $copy = Join-Path $env:LOCALAPPDATA 'LocalAI-launcher\interests.yaml'
    $text = (& wsl.exe -d LocalAI -u root -- base64 -w0 /srv/ai-workspace/digests/interests.yaml) -join ''
    if ($LASTEXITCODE -eq 0 -and $text.Length -gt 40) { [IO.File]::WriteAllBytes($copy, [Convert]::FromBase64String($text)) }
} catch { }
if ($ok) { Start-Process 'http://localhost:8080/' }
else {
    Add-Type -AssemblyName System.Windows.Forms
    $null = [System.Windows.Forms.MessageBox]::Show('Local AI did not start. Restart the computer and try again.', 'Local AI')
}
