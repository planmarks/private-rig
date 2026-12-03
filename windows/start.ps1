# Starts Local AI and opens the page. The hidden window keeps the Linux part running.
$env:WSL_UTF8 = 1
Start-Process wsl.exe -ArgumentList '-d LocalAI -u localai -- sleep infinity' -WindowStyle Hidden
$ok = $false
for ($i = 0; $i -lt 60 -and -not $ok; $i++) {
    try { $null = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://localhost:8080/'; $ok = $true }
    catch { Start-Sleep -Seconds 1 }
}
if ($ok) { Start-Process 'http://localhost:8080/' }
else {
    Add-Type -AssemblyName System.Windows.Forms
    $null = [System.Windows.Forms.MessageBox]::Show('Local AI did not start. Restart the computer and try again.', 'Local AI')
}
