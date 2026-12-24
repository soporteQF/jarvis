@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Jarvis aun no esta instalado. Primero haz doble clic en instalar.bat
  echo.
  pause
  exit /b 1
)
rem Sin nada mas: abre la ventana de Jarvis (sin consola) y se cierra esta.
if "%~1"=="" (
  start "" ".venv\Scripts\pythonw.exe" -m jarvis app
  exit /b 0
)
rem Con algo mas (doctor, texto, voz...): lo corre aqui en la consola.
title Jarvis
".venv\Scripts\python.exe" -m jarvis %*
if errorlevel 1 (
  echo.
  echo Jarvis se detuvo con un error. El detalle esta en registros\jarvis.log
)
echo.
pause
