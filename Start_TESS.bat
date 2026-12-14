@echo off
setlocal
title TESS Terminal
color 0b

:: Change to project directory
cd /d "%~dp0"

:: Set UTF-8 so emojis / special chars don't crash
chcp 65001 >nul 2>&1

:: Ensure .venv exists
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Virtual environment not found or broken.
    echo Running setup to fix...
    call "%~dp0Install_TESS.bat"
    exit /b
)

:: Activate venv and run
call .venv\Scripts\activate.bat
set PYTHONUTF8=1
python supervisor.py %*

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo [ERROR] TESS exited with error code %ERRORLEVEL%
    pause
)
