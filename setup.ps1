# 開発環境を作る。リポジトリを取ってきたら最初に1回だけ実行する。
#   powershell -ExecutionPolicy Bypass -File setup.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) {
    python -m venv .venv
}
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\python -m pip install -r requirements-dev.txt

# エディタ補完用の MicroPython 型情報（Raspberry Pi Pico 向け）
.\.venv\Scripts\python -m pip install --upgrade --no-user --target typings micropython-rp2-rpi_pico-stubs

Write-Host "準備できました。VS Code でこのフォルダを開き、推奨拡張機能を入れてください。"
