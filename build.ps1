$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) { py -3.12 -m venv .venv; if ($LASTEXITCODE -ne 0) { throw "Python 3.12 requis" } }
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt "pyinstaller>=6,<7"
if ($LASTEXITCODE -ne 0) { throw "Installation impossible" }
& $python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { throw "Tests en échec" }
& $python -m PyInstaller --noconfirm --clean Messager_LAN.spec
if ($LASTEXITCODE -ne 0) { throw "Build impossible" }
Write-Host "EXE : dist\Messager_LAN.exe"
