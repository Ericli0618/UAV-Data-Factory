@echo off
chcp 65001 >nul
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1"
if errorlevel 1 (
  echo.
  echo 启动失败。可以在 PowerShell 中使用以下命令指定 ComfyUI 目录：
  echo .\run.ps1 -ComfyPath "D:\ComfyUI_windows_portable"
  pause
)
