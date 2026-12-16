@echo off
rem Opens the labelling page for the second evaluation (see eval\README.md).
setlocal
title Label jobs
cd /d "%~dp0"
set "VENV=%LOCALAPPDATA%\JobFinder\venv"
if not exist "%VENV%\Scripts\python.exe" (
    echo.
    echo Run "Start Job Finder.bat" once first. It sets up what this needs.
    pause
    exit /b 1
)
"%VENV%\Scripts\python.exe" -m eval.label %*
if errorlevel 1 pause
