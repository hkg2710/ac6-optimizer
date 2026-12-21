@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo Python was not found in PATH. Install Python 3.10+ and retry.
  pause
  exit /b 1
)
echo Starting AC6 Build Optimizer at http://127.0.0.1:8765 ...
start "" /b powershell -NoProfile -Command "for($i=0;$i -lt 20;$i++){try{(New-Object Net.Sockets.TcpClient('127.0.0.1',8765)).Close();Start-Process 'http://127.0.0.1:8765';break}catch{Start-Sleep -Milliseconds 500}}"
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8765
pause
