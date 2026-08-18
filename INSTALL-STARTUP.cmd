@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-shortcuts.ps1"
if errorlevel 1 (
  echo Falha ao instalar os atalhos do Content OS.
  exit /b 1
)
echo Content OS configurado para abrir em um clique e permanecer ativo.
