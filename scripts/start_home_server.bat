@echo off
setlocal
cd /d "%~dp0\.."

if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo [INFO] Created .env from .env.example - add your GEMINI_API_KEY inside .env!
)

if not exist "backend\.venv" (
  echo [SETUP] Creating Python virtual environment...
  python -m venv backend\.venv
  backend\.venv\Scripts\pip install --upgrade pip -r backend\requirements.txt
)

if not exist "frontend\dist" (
  echo [SETUP] Building frontend (/table and /play)...
  pushd frontend
  call npm install
  call npm run build
  popd
)

set PYTHONPATH=%CD%\backend
backend\.venv\Scripts\python backend\run_server.py
