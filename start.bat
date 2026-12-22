@echo off
title Studio
cd /d "%~dp0"
if not exist ".venv\installed.txt" (
  echo Installing the Studio in this folder, please wait...
  if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv || goto failed
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt || goto failed
  echo ok> ".venv\installed.txt"
)
".venv\Scripts\python.exe" -m studio.launch %*
exit /b
:failed
echo.
echo The installation failed. Python 3.11 or newer is needed: https://www.python.org/downloads/
pause
