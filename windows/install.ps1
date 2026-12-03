# Installs or updates Local AI on Windows 10 and 11. Safe to run again.
# It makes its own closed-off Linux, called LocalAI, and runs the normal installer inside it.
#   -Check    only looks at this computer and changes nothing
param([switch]$Check)
$ErrorActionPreference = 'Stop'
$env:WSL_UTF8 = 1
$Distro = 'LocalAI'
$Source = Split-Path -Parent $PSScriptRoot

function Stop-Setup($text) { Write-Host ''; Write-Host $text -ForegroundColor Yellow; exit 1 }
function Confirm-Step($text) { (Read-Host "$text [Y/n]") -notmatch '^[Nn]' }
# wsl.exe writes messages to the error stream, which must not stop this script
function Invoke-Wsl {
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { & wsl.exe @args } finally { $ErrorActionPreference = $old }
}
function Get-WslVersion {
    $old = $ErrorActionPreference; $ErrorActionPreference = 'Continue'
    try { $out = (& wsl.exe --version 2>$null) -join "`n" } finally { $ErrorActionPreference = $old }
    if ($LASTEXITCODE -ne 0) { return $null }
    if ($out -match '\d+\.\d+\.\d+') { return [version]$Matches[0] }
    return $null
}

Write-Host '1. Checking this computer'
$os = [Environment]::OSVersion.Version
$pc = Get-CimInstance Win32_ComputerSystem
$ram = [math]::Round($pc.TotalPhysicalMemory / 1GB)
$drive = (Get-Item $env:LOCALAPPDATA).PSDrive
$free = [math]::Round($drive.Free / 1GB)
$cards = @(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name })
$virtual = $pc.HypervisorPresent -or @(Get-CimInstance Win32_Processor | Where-Object { $_.VirtualizationFirmwareEnabled }).Count -gt 0
Write-Host "   Windows build: $($os.Build)"
Write-Host "   Memory:        $ram GB (Linux normally gets half)"
Write-Host "   Graphics:      $($cards -join ', ')"
Write-Host "   Free disk:     $free GB on $($drive.Name):"
Write-Host "   Virtual machines allowed: $(if ($virtual) { 'yes' } else { 'no' })"
$wsl = $null
if (Get-Command wsl.exe -ErrorAction SilentlyContinue) { $wsl = Get-WslVersion }
Write-Host "   WSL (Linux for Windows):  $(if ($wsl) { $wsl } else { 'not installed' })"
if (-not [Environment]::Is64BitOperatingSystem -or $os.Build -lt 19041) { Stop-Setup 'This needs 64-bit Windows 10 (version 2004 or newer) or Windows 11.' }
if (-not $virtual) { Stop-Setup 'Virtualization is off. Turn it on in the BIOS/UEFI settings, then run this again.' }
if ($ram -lt 8) { Write-Host '   Less than 8 GB of memory: this will be very slow.' -ForegroundColor Yellow }
if ($free -lt 20) { Stop-Setup 'At least 20 GB of free disk space is needed.' }
if ($Check) { Write-Host ''; Write-Host 'This computer can run Local AI. Nothing was changed.' -ForegroundColor Green; exit 0 }

Write-Host '2. Preparing Linux for Windows (WSL)'
if (-not $wsl) {
    Write-Host '   WSL is a Windows feature from Microsoft. Installing it needs an administrator and a restart.'
    if (-not (Confirm-Step '   Install WSL now?')) { Stop-Setup 'Nothing was changed.' }
    try { $p = Start-Process wsl.exe -ArgumentList '--install --no-distribution' -Verb RunAs -Wait -PassThru }
    catch { Stop-Setup 'The administrator question was cancelled. Nothing was changed.' }
    if ($p.ExitCode -notin 0, 3010) { Stop-Setup "WSL did not install (code $($p.ExitCode)). See https://aka.ms/wslinstall" }
    Stop-Setup 'WSL is installed. Restart the computer, then run this installer again to continue.'
}
if ($wsl -lt [version]'2.4.4') {
    Write-Host '   Updating WSL'
    Invoke-Wsl --update
    $wsl = Get-WslVersion
    if (-not $wsl -or $wsl -lt [version]'2.4.4') { Stop-Setup 'WSL is too old. Run "wsl --update" in a terminal, then run this again.' }
}
$names = @(Invoke-Wsl -l -q 2>$null | ForEach-Object { "$_".Trim() })
if ($names -notcontains $Distro) {
    if (-not (Confirm-Step '   Download Ubuntu 24.04 (several hundred MB) as a separate Linux called LocalAI?')) { Stop-Setup 'Nothing was changed.' }
    Invoke-Wsl --install Ubuntu-24.04 --name $Distro --no-launch
    # wsl reports success even when Windows must restart first, so look for the result itself
    $names = @(Invoke-Wsl -l -q 2>$null | ForEach-Object { "$_".Trim() })
    if ($names -notcontains $Distro) { Stop-Setup 'Windows must restart before Ubuntu can be added. Restart the computer, then run this installer again.' }
    Invoke-Wsl -d $Distro -u root -- touch /etc/local-ai-marker
}
# never change a Linux that someone else made
Invoke-Wsl -d $Distro -u root -- test -f /etc/local-ai-marker
if ($LASTEXITCODE -ne 0) { Stop-Setup "There is already a Linux called $Distro that this installer did not make." }

Write-Host '3. Copying the program'
# a new name each time: files from an earlier run can belong to another Linux user and block the copy
$name = 'local-ai-' + [guid]::NewGuid().ToString('N')
$tar = Join-Path $env:TEMP "$name.tar"
$setup = Join-Path $PSScriptRoot 'wsl-setup.sh'
try {
    & tar.exe -C $Source --exclude .git --exclude venv --exclude .venv --exclude __pycache__ -cf $tar .
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'The program files could not be packed.' }
    # the Linux has to be running for its folders to be reachable
    $awake = Start-Process wsl.exe -ArgumentList "-d $Distro -u root -- sleep 600" -WindowStyle Hidden -PassThru
    $share = "\\wsl.localhost\$Distro\var\tmp"
    for ($i = 0; $i -lt 20 -and -not (Test-Path $share); $i++) { Start-Sleep -Seconds 1 }
    if (-not (Test-Path $share)) { Stop-Setup 'The Linux part did not start. Restart the computer and run this again.' }
    Copy-Item $tar "$share\$name.tar" -Force
    Copy-Item $setup "$share\$name.sh" -Force
    Invoke-Wsl -d $Distro -u root -- bash "/var/tmp/$name.sh" "/var/tmp/$name.tar"
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'Preparing the Linux part failed. Send the messages above.' }
}
finally {
    Remove-Item $tar -Force -ErrorAction SilentlyContinue
    Invoke-Wsl -d $Distro -u root -- rm -f /var/tmp/wsl-setup.sh /var/tmp/local-ai.tar "/var/tmp/$name.sh" "/var/tmp/$name.tar"
    if ($awake -and -not $awake.HasExited) { Stop-Process -Id $awake.Id -Force -ErrorAction SilentlyContinue }
}
# a restart of this Linux turns on the closed-off settings
Invoke-Wsl --terminate $Distro
$null = Invoke-Wsl -d $Distro -u root -- systemctl is-system-running --wait
Invoke-Wsl -d $Distro -u root -- test -d /run/systemd/system
if ($LASTEXITCODE -ne 0) { Stop-Setup 'The Linux part did not start correctly. Restart the computer and run this again.' }

Write-Host '4. Installing inside Linux'
# bring back the news settings if this is a fresh Linux, or keep a copy of them if it is not
$saved = Join-Path $env:LOCALAPPDATA 'LocalAI-launcher\interests.yaml'
$yaml = '/srv/ai-workspace/digests/interests.yaml'
Invoke-Wsl -d $Distro -u root -- test -s $yaml
if ($LASTEXITCODE -eq 0) {
    $text = (Invoke-Wsl -d $Distro -u root -- base64 -w0 $yaml) -join ''
    $null = New-Item -ItemType Directory -Force (Split-Path $saved)
    if ($text.Length -gt 40) { [IO.File]::WriteAllBytes($saved, [Convert]::FromBase64String($text)) }
}
elseif (Test-Path $saved) {
    Write-Host '   Bringing back your news settings'
    Copy-Item $saved "\\wsl.localhost\$Distro\var\tmp\interests.yaml" -Force -ErrorAction SilentlyContinue
    Invoke-Wsl -d $Distro -u root -- install -D -o root -g root -m 0600 /var/tmp/interests.yaml /root/local-ai/interests-saved.yaml
    Invoke-Wsl -d $Distro -u root -- rm -f /var/tmp/interests.yaml
}
Invoke-Wsl -d $Distro -u root --cd /root/local-ai -- env SUDO_USER=localai bash install.sh
if ($LASTEXITCODE -ne 0) { Stop-Setup 'The installation did not finish. Send the messages above.' }

Write-Host '5. Making shortcuts'
$home2 = Join-Path $env:LOCALAPPDATA 'LocalAI-launcher'
$null = New-Item -ItemType Directory -Force $home2
Copy-Item (Join-Path $PSScriptRoot 'start.ps1') $home2 -Force
$shell = New-Object -ComObject WScript.Shell
$ps = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
foreach ($place in [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')) {
    $s = $shell.CreateShortcut((Join-Path $place 'Local AI.lnk'))
    $s.TargetPath = $ps
    $s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$home2\start.ps1`""
    $s.Description = 'Start Local AI and open it'
    $s.WindowStyle = 7
    $s.Save()
    $s = $shell.CreateShortcut((Join-Path $place 'Stop Local AI.lnk'))
    $s.TargetPath = Join-Path $env:SystemRoot 'System32\wsl.exe'
    $s.Arguments = "--terminate $Distro"
    $s.Description = 'Stop Local AI and free its memory'
    $s.WindowStyle = 7
    $s.Save()
}
Write-Host ''
Write-Host 'Done. Start it with the "Local AI" shortcut on the desktop.' -ForegroundColor Green
Write-Host 'Do not delete the Linux called LocalAI: your files are inside it.'
& $ps -NoProfile -ExecutionPolicy Bypass -File "$home2\start.ps1"
