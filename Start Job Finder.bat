@echo off
setlocal
title Job Finder
cd /d "%~dp0"

rem The Python environment lives in a short path: some libraries fail to load from very long folder paths.
set "VENV=%LOCALAPPDATA%\JobFinder\venv"

if exist "%VENV%\Scripts\python.exe" goto :deps

set "PY="
for %%V in (3.13 3.12 3.11 3.14 3.10) do if not defined PY (py -%%V -c "import sys" >nul 2>nul && set "PY=py -%%V")
if not defined PY (python -c "import sys" >nul 2>nul && set "PY=python")
if not defined PY goto :nopython

echo First run: setting up Job Finder. This takes a minute or two...
%PY% -m venv "%VENV%" || goto :failed

:deps
fc /b requirements.txt "%VENV%\requirements.installed" >nul 2>nul
if errorlevel 1 (
    echo Installing components...
    "%VENV%\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check --upgrade pip
    "%VENV%\Scripts\python.exe" -m pip install --quiet --disable-pip-version-check -r requirements.txt || goto :failed
    copy /y requirements.txt "%VENV%\requirements.installed" >nul
)

"%VENV%\Scripts\python.exe" -m app %*
rem Keep the window open only when something went wrong, so the message can be read.
rem (When a newer copy replaces this one, it closes on its own.)
if errorlevel 1 pause
exit /b

:nopython
echo.
echo Python 3.10 or newer is needed. Install it from https://www.python.org/downloads/
echo (tick "Add python.exe to PATH" during setup), then run this file again.
pause
exit /b 1

:failed
echo.
echo Setup failed. Check your internet connection and try again.
pause
exit /b 1
