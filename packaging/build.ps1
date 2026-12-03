# Gera o instalador no Windows. Requisitos: Python 3.12+, Node 20+, Inno Setup 6 (iscc no PATH).
# Uso: powershell -ExecutionPolicy Bypass -File packaging\build.ps1
$ErrorActionPreference = "Stop"
$raiz = Split-Path $PSScriptRoot -Parent
$versao = (Select-String -Path "$raiz\backend\app\__init__.py" -Pattern '"(.+)"').Matches[0].Groups[1].Value
Write-Host "Gerando Contábil SN $versao"

Push-Location "$raiz\frontend"; npm ci; npm run build; Pop-Location

Push-Location "$raiz\backend"
python -m venv .build-venv
.\.build-venv\Scripts\pip install -q -r requirements.txt pyinstaller
.\.build-venv\Scripts\pyinstaller ..\packaging\contabil.spec --noconfirm
Pop-Location

iscc /DVersao=$versao "$raiz\packaging\instalador.iss"
Write-Host "Pronto: dist\ContabilSN-Setup-$versao.exe"
