@echo off
title Instalar Jarvis
cd /d "%~dp0"
echo Preparando el instalador de Jarvis...
echo.
rem Quita la marca "descargado de internet" del ZIP para que Windows no bloquee los archivos.
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-ChildItem -LiteralPath '%~dp0.' -Recurse -File | Unblock-File" >nul 2>&1
set JARVIS_DESDE_BAT=1
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalar.ps1"
if errorlevel 1 (
  echo.
  echo La instalacion no termino. Copia el mensaje de arriba y mandamelo.
)
echo.
pause
