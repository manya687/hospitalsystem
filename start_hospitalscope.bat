@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 goto :failed
)
set "PYTHON=%CD%\.venv\Scripts\python.exe"

"%PYTHON%" -c "import flask, pymongo, dotenv" >nul 2>&1
if errorlevel 1 (
  echo Installing HospitalScope Python dependencies...
  "%PYTHON%" -m pip install -r requirements.txt
  if errorlevel 1 goto :failed
)

if not exist ".env" (
  "%PYTHON%" -c "from pathlib import Path; import secrets; Path('.env').write_text('MONGO_URI=mongodb://127.0.0.1:27017\nMONGO_DB=hospitalscope\nPORT=5000\nSECRET_KEY='+secrets.token_hex(32)+'\nCOOKIE_SECURE=0\nDEMO_ADMIN_EMAIL_ONLY=1\n', encoding='utf-8')"
  if errorlevel 1 goto :failed
)

set "DEMO_ADMIN_EMAIL_ONLY=1"
echo Checking MongoDB connection...
"%PYTHON%" -c "from dotenv import load_dotenv; from pymongo import MongoClient; import os; load_dotenv(); MongoClient(os.getenv('MONGO_URI', 'mongodb://127.0.0.1:27017'), serverSelectionTimeoutMS=2500).admin.command('ping')" >nul 2>&1
if errorlevel 1 (
  echo MongoDB is not reachable. Start your local MongoDB server or update MONGO_URI in .env.
  echo See README.md for setup instructions.
  pause
  exit /b 1
)

echo Starting HospitalScope...
for /f %%P in ('"%PYTHON%" -c "import socket; s=socket.socket(); s.bind(('127.0.0.1',0)); print(s.getsockname()[1]); s.close()"') do set "PORT=%%P"
if not defined PORT (
  echo Could not find an available local port.
  goto :failed
)
start "" /b "%PYTHON%" app.py
powershell -NoProfile -Command "$port=$env:PORT; $url='http://127.0.0.1:'+$port+'/'; $end=(Get-Date).AddSeconds(12); do { try { Invoke-WebRequest -UseBasicParsing $url -TimeoutSec 1 | Out-Null; exit 0 } catch { Start-Sleep -Milliseconds 400 } } while ((Get-Date) -lt $end); exit 1"
if errorlevel 1 (
  echo HospitalScope did not start. Check whether MongoDB is available and retry.
  pause
  exit /b 1
)

if exist "%ProgramFiles%\Google\Chrome\Application\chrome.exe" (
  start "" "%ProgramFiles%\Google\Chrome\Application\chrome.exe" "http://127.0.0.1:%PORT%"
) else (
  start "" "http://127.0.0.1:%PORT%"
)
echo HospitalScope is running at http://127.0.0.1:%PORT%
echo Keep this window open while using the website.
pause
exit /b 0

:failed
echo Setup failed. Check the error above, then try again.
pause
exit /b 1
py create_admin.py
