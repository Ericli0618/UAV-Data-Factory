param([string]$Python = "python")

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
Set-Location -LiteralPath $root

& $Python -m pip install --upgrade pyinstaller
& $Python -m PyInstaller `
  --noconfirm `
  --clean `
  --name "UAV-Data-Factory" `
  --add-data "static;static" `
  --collect-submodules app `
  main.py

$appFolder = Join-Path $root "dist\UAV-Data-Factory"
Copy-Item -Force (Join-Path $root "便携版使用说明.txt") (Join-Path $appFolder "使用说明.txt")
$dataFolder = Join-Path $appFolder "data\jobs"
New-Item -ItemType Directory -Force -Path $dataFolder | Out-Null

$target = Join-Path $root "dist\UAV-Data-Factory-Windows-x64.zip"
Compress-Archive -Path (Join-Path $appFolder "*") -DestinationPath $target -Force
Write-Host "Built: $target"
