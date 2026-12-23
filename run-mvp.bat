@echo off
chcp 65001 >nul
echo ===================================================
echo   Zagros Oak Monitoring Decision Support System
echo   Starting Local MVP (Backend + Frontend)...
echo ===================================================

start "Zagros Backend (Port 8000)" cmd /k "cd /d "%~dp0backend" && .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000"
start "Zagros Frontend (Port 5173)" cmd /k "cd /d "%~dp0frontend" && npm run dev"

echo Waiting for services to initialize...
timeout /t 4 /nobreak >nul
start "" "http://localhost:5173"
echo Done! Browser opened at http://localhost:5173
