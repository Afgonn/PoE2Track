@echo off
cd /d "%~dp0"
setlocal
set "app=%~dp0dist\0.17.0\PoE2Track"
if exist "%app%\PoE2Track.exe" (
  start "" /d "%app%" "%app%\PoE2Track.exe"
  exit /b
)
if exist "%~dp0.venv\Scripts\pythonw.exe" (
  start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0desktop.py"
  exit /b
)
where pythonw.exe >nul 2>nul
if errorlevel 1 (
  python desktop.py
  if errorlevel 1 pause
) else (
  start "" pythonw.exe "%~dp0desktop.py"
)
