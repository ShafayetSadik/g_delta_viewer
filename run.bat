@echo off
rem Double-click to set up and start VARI Viewer. The first run needs internet access.
setlocal
title VARI Viewer
cd /d "%~dp0"
set "VENV=.venv-win\Scripts\python.exe"
set "HOME_PY=%LocalAppData%\Programs\Python\Python312\python.exe"
rem The pinned packages have 64-bit Windows builds for Python 3.12 to 3.14. Browse needs tkinter.
set "CHECK=import sys,sysconfig,tkinter; sys.exit(not(sysconfig.get_platform()=='win-amd64' and (3,12)<=sys.version_info[:2]<=(3,14)))"

rem A .venv-win copied from another PC fails this check and is rebuilt.
if exist "%VENV%" "%VENV%" -c "%CHECK%" >nul 2>&1 && goto packages

call :find_python
if not defined PY call :install_python
if not defined PY goto no_python
echo Creating the Python environment...
%PY% -m venv --clear .venv-win
if errorlevel 1 goto no_venv

:packages
fc /b requirements.txt .venv-win\installed.txt >nul 2>&1
if not errorlevel 1 goto start
echo Installing packages. This can take a few minutes...
"%VENV%" -m pip install --disable-pip-version-check -r requirements.txt
if errorlevel 1 goto no_packages
copy /y requirements.txt .venv-win\installed.txt >nul

:start
echo Keep this window open while using the viewer. Press Ctrl+C to stop.
"%VENV%" app\server.py %*
if errorlevel 1 goto stopped
exit /b 0

:find_python
set "PY="
for %%V in (3.12 3.13 3.14) do if not defined PY py -%%V -c "%CHECK%" >nul 2>&1 && set "PY=py -%%V"
if not defined PY python -c "%CHECK%" >nul 2>&1 && set "PY=python"
if not defined PY if exist "%HOME_PY%" "%HOME_PY%" -c "%CHECK%" >nul 2>&1 && set PY="%HOME_PY%"
exit /b 0

:install_python
echo Python 3.12 was not found. Downloading it from python.org...
set "SETUP=%TEMP%\vari-viewer-python-3.12.10.exe"
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; Invoke-WebRequest -UseBasicParsing 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe' -OutFile $env:SETUP; $s=Get-AuthenticodeSignature $env:SETUP; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Python Software Foundation') { throw 'The Python installer signature is not valid.' }"
if errorlevel 1 exit /b 1
if not exist "%SETUP%" exit /b 1
echo Installing Python 3.12 for this Windows user...
"%SETUP%" /quiet InstallAllUsers=0 InstallLauncherAllUsers=0 Include_launcher=0 Include_test=0 PrependPath=0
del "%SETUP%" >nul 2>&1
call :find_python
exit /b 0

:no_python
echo.
echo Python could not be installed automatically.
echo Install 64-bit Python 3.12 from https://www.python.org/downloads/windows/ and run this file again.
pause
exit /b 1

:no_venv
echo.
echo The Python environment could not be created. Move the project to a folder you can write to and try again.
pause
exit /b 1

:no_packages
echo.
echo Package installation failed. Check the internet connection and run this file again.
pause
exit /b 1

:stopped
echo.
echo The viewer stopped. If it says the address is already in use, the viewer is already open in another window.
pause
exit /b 1
