@echo off
setlocal
cd /d "%~dp0.."
if not exist .venv-win\Scripts\python.exe (
  rem Prefer the Python launcher, which python.org installs even when python is not on PATH.
  where py >nul 2>&1 && (py -3 -m venv .venv-win) || (python -m venv .venv-win)
  if not exist .venv-win\Scripts\python.exe (
    echo Install 64-bit Python 3.12 from python.org, then run this file again.
    pause
    exit /b 1
  )
)
fc /b app\requirements.txt .venv-win\installed.txt >nul 2>&1
if errorlevel 1 (
  .venv-win\Scripts\python.exe -m pip install -r app\requirements.txt
  if errorlevel 1 (
    echo Dependency installation failed. Check the internet connection and run this file again.
    pause
    exit /b 1
  )
  copy /y app\requirements.txt .venv-win\installed.txt >nul
)
.venv-win\Scripts\python.exe app\server.py %*
