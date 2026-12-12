@echo off
setlocal EnableExtensions
cd /d "%~dp0"

title NSE Screener launcher
echo.
echo === NSE Screener local restart ===
echo Working directory: %CD%
echo.

REM --- Stop anything already listening on the app ports ---
call :kill_port 8000
call :kill_port 5173
timeout /t 1 /nobreak >nul

REM --- Env file: mock by default until Angel One credentials are filled in ---
if not exist ".env" (
  if exist ".env.example" (
    copy /Y ".env.example" ".env" >nul
    echo Created .env from .env.example ^(DATA_SOURCE=mock^).
  ) else (
    echo DATA_SOURCE=mock> ".env"
    echo Created minimal .env with DATA_SOURCE=mock.
  )
)

REM --- Python venv + deps ---
where py >nul 2>&1
if errorlevel 1 (
  where python >nul 2>&1
  if errorlevel 1 (
    echo ERROR: Python was not found. Install Python 3.11+ and retry.
    pause
    exit /b 1
  )
  set "PY=python"
) else (
  set "PY=py -3"
)

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtualenv .venv ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo ERROR: Could not create .venv
    pause
    exit /b 1
  )
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip >nul
echo Installing backend requirements ...
python -m pip install -r backend\requirements.txt
if errorlevel 1 (
  echo ERROR: pip install failed
  pause
  exit /b 1
)

REM --- Frontend deps ---
where npm >nul 2>&1
if errorlevel 1 (
  echo ERROR: npm was not found. Install Node.js 18+ and retry.
  pause
  exit /b 1
)
if not exist "frontend\node_modules\" (
  echo Installing frontend packages ...
  pushd frontend
  call npm install
  if errorlevel 1 (
    popd
    echo ERROR: npm install failed
    pause
    exit /b 1
  )
  popd
)

REM --- Start API and UI in their own windows ---
echo Starting backend on http://127.0.0.1:8000 ...
start "NSE Screener API" /D "%CD%" cmd /k "call .venv\Scripts\activate.bat && set PYTHONPATH=backend && python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload"

echo Starting frontend on http://127.0.0.1:5173 ...
start "NSE Screener UI" /D "%CD%\frontend" cmd /k "npm run dev -- --host 127.0.0.1 --port 5173"

echo Waiting for the UI to come up ...
timeout /t 5 /nobreak >nul
start "" "http://127.0.0.1:5173/"

echo.
echo Backend and frontend are running in separate windows.
echo Run this bat again anytime to stop the old processes and restart.
echo.
echo Data source:
echo   - Free now: DATA_SOURCE=mock in .env ^(no broker keys^)
echo   - Backtest: Local 1-min history under data\historical when seeded
echo   - Later: set DATA_SOURCE=angelone and fill ANGEL_* in .env
echo.
endlocal
exit /b 0

:kill_port
set "PORT=%~1"
powershell -NoProfile -Command ^
  "$conns = Get-NetTCPConnection -LocalPort %PORT% -State Listen -ErrorAction SilentlyContinue;" ^
  "foreach ($c in $conns) { Write-Host ('Stopping PID {0} on port %PORT%' -f $c.OwningProcess); Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue }"
exit /b 0
