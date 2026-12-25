@echo off
title Banana Bio-Fertilizer AI Assistant Launcher
cd /d "%~dp0"

echo ==================================================
echo   Banana Bio-Fertilizer AI Assistant — Launcher
echo ==================================================
echo.

if not exist ".venv\Scripts\python.exe" (
    echo [1/4] Creating Python virtual environment...
    py -3.11 -m venv .venv 2>nul
    if errorlevel 1 (
        python -m venv .venv
    )
    echo [2/4] Installing dependencies (first time only)...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\pip.exe" install -r requirements.txt
) else (
    echo [1/4] Virtual environment found.
)

if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [3/4] Created .env from .env.example
)

echo [4/4] Your PC IP address for hardware\config.h (use the Wi-Fi IPv4 line):
ipconfig | findstr /i "IPv4"
echo       Put it into hardware\config.h as:
echo       #define API_ENDPOINT "http://YOUR_IP:8000/api/sensor-data"
echo.
echo Starting FastAPI backend (port 8000) and Streamlit dashboard (port 8501)...
start "Banana API (FastAPI)" cmd /k "cd /d ""%~dp0"" && "".venv\Scripts\uvicorn.exe"" backend.api:app --host 0.0.0.0 --port 8000"
timeout /t 2 /nobreak >nul
start "" "http://localhost:8501"
".venv\Scripts\streamlit.exe" run app.py --server.port 8501
pause
