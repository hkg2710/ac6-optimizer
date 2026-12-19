@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Dang khoi dong AC6 Build Optimizer tai http://127.0.0.1:8765 ...
start "" http://127.0.0.1:8765
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
pause
