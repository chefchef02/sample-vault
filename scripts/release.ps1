# Yayın: derler ve GitHub Release oluşturur. Kullanıcıların uygulaması yeni sürümü kendi indirir.
# Önce samplevault/version.py içindeki VERSION'ı artır.   Kullanım: powershell -File scripts/release.ps1 -Notes "Ne değişti"
param([string]$Notes = "Güncelleme")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$ver = (Select-String -Path "samplevault\version.py" -Pattern 'VERSION = "(.+)"').Matches.Groups[1].Value
$gh = (Get-Command gh -ErrorAction SilentlyContinue).Source
if (-not $gh) { $gh = "C:\Program Files\GitHub CLI\gh.exe" }
& powershell -File "$PSScriptRoot\build.ps1" -Setup
if ($LASTEXITCODE) { throw "build başarısız" }
git add -A; git commit -m "v$ver" 2>$null; git push
& $gh release create "v$ver" dist\code.zip dist\SampleVault-Setup.exe --title "v$ver" --notes $Notes
