# Eenmalige installatie van de Boodschappen-hulp op deze computer:
#  1. koppelt appie:// (na AH-inloggen) aan appie_handler.py, alleen voor jouw Windows-account
#  2. zet een snelkoppeling "Boodschappen" op je bureaublad
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$pyw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source
if (-not $pyw) { throw 'pythonw niet gevonden. Is Python geinstalleerd?' }

$key = 'HKCU:\Software\Classes\appie'
New-Item -Path $key -Force | Out-Null
Set-ItemProperty -Path $key -Name '(default)' -Value 'URL:appie (Boodschappen-hulp)'
Set-ItemProperty -Path $key -Name 'URL Protocol' -Value ''
New-Item -Path "$key\shell\open\command" -Force | Out-Null
$cmd = '"' + $pyw + '" "' + (Join-Path $here 'appie_handler.py') + '" "%1"'
Set-ItemProperty -Path "$key\shell\open\command" -Name '(default)' -Value $cmd
Write-Host "appie:// gekoppeld aan: $cmd"

$desktop = [Environment]::GetFolderPath('Desktop')
$lnk = Join-Path $desktop 'Boodschappen.lnk'
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath = Join-Path $here 'Boodschappen.cmd'
$s.WorkingDirectory = $here
$s.IconLocation = "$env:SystemRoot\System32\shell32.dll,43"
$s.Description = 'Vergelijk AH en Picnic en zet boodschappen klaar'
$s.Save()
Write-Host "Snelkoppeling gemaakt: $lnk"
