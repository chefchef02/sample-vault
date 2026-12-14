# Derleme: code.zip (güncelleme paketi) + isteğe bağlı SampleVault-Setup.exe
# Kullanım:  powershell -File scripts/build.ps1 [-Setup]
# Gereken:   pip install -r requirements-dev.txt ; (Setup için) winget install JRSoftware.InnoSetup
#            Proje kökünde credentials.json (Google OAuth masaüstü istemcisi) — paket içine client.json olarak gömülür.
param([switch]$Setup)
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$ver = (Select-String -Path "samplevault\version.py" -Pattern 'VERSION = "(.+)"').Matches.Groups[1].Value
Write-Host "Surum: $ver"
python scripts\package.py
if ($LASTEXITCODE) { throw "package.py basarisiz" }
if (-not $Setup) { exit 0 }

if (-not (Test-Path "credentials.json")) { throw "credentials.json yok (Google OAuth istemcisi). README'ye bak." }
Copy-Item credentials.json client.json -Force
$pyi = @(
  "--noconfirm", "--clean", "--onedir", "--windowed", "--name", "SampleVault",
  "--icon", "$root\assets\icon.ico",
  "--add-data", "$root\build\app_code;app_code",
  "--add-data", "$root\client.json;.",
  "--collect-all", "googleapiclient", "--collect-all", "google_auth_oauthlib", "--collect-all", "yt_dlp", "--collect-all", "miniaudio",
  "--distpath", "$root\build\pyi", "--workpath", "$root\build\work", "--specpath", "$root\build",
  "$root\launcher.py"
)
python -m PyInstaller @pyi
if ($LASTEXITCODE) { throw "PyInstaller basarisiz" }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
          "C:\Program Files\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup bulunamadi: winget install JRSoftware.InnoSetup" }
& $iscc "/DAppVersion=$ver" installer.iss
if ($LASTEXITCODE) { throw "Inno Setup basarisiz" }
Write-Host "Hazir: dist\SampleVault-Setup.exe ve dist\code.zip"
