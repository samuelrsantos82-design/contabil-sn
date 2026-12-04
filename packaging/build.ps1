# Gera o instalador no Windows. Requisitos: Python 3.12+, Node 20+, Inno Setup 6 (iscc no PATH).
# Uso: powershell -ExecutionPolicy Bypass -File packaging\build.ps1
$ErrorActionPreference = "Stop"
function Passo($descricao, [scriptblock]$comando) {
    & $comando
    if ($LASTEXITCODE -ne 0) { throw "Falhou: $descricao (código $LASTEXITCODE)" }
}
$raiz = Split-Path $PSScriptRoot -Parent
$versao = (Select-String -Path "$raiz\backend\app\__init__.py" -Pattern '"(.+)"').Matches[0].Groups[1].Value
Write-Host "Gerando Contábil SN $versao"

Push-Location "$raiz\frontend"
Passo "npm ci" { npm ci }
Passo "build da interface" { npm run build }
Pop-Location

Push-Location "$raiz\backend"
Passo "criar venv" { python -m venv .build-venv }
Passo "instalar dependências" { .\.build-venv\Scripts\pip install -q -r requirements.txt pyinstaller }
Passo "pyinstaller" { .\.build-venv\Scripts\pyinstaller ..\packaging\contabil.spec --noconfirm }
Pop-Location

Passo "inno setup" { iscc /DVersao=$versao "$raiz\packaging\instalador.iss" }
Write-Host "Pronto: dist\ContabilSN-Setup-$versao.exe"
