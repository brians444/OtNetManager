@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Install Windows Services (NSSM)
REM  Run as Administrator
REM ============================================================

net session >nul 2>&1
if errorlevel 1 (
    echo ERROR: This script must be run as Administrator.
    pause
    exit /b 1
)

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "NSSM=%INSTALL_DIR%\runtime\nssm\nssm.exe"
set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "NODE=%INSTALL_DIR%\runtime\nodejs\node.exe"
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"
set "FRONTEND_DIR=%INSTALL_DIR%\app\frontend"
set "LOG_DIR=%INSTALL_DIR%\logs"

if not exist "%NSSM%" (echo ERROR: nssm.exe not found at %NSSM% & pause & exit /b 1)
if not exist "%PYTHON%" (echo ERROR: Python not found at %PYTHON% & pause & exit /b 1)
if not exist "%NODE%" (echo ERROR: Node.js not found at %NODE% & pause & exit /b 1)
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo ============================================================
echo  OT Network Manager - Installing Windows Services
echo ============================================================
echo.

REM --- Read SSL config from config.yaml ---
set "CONFIG_FILE=%BACKEND_DIR%\config.yaml"
for /f "delims=" %%i in ('powershell -Command "(Get-Content '%CONFIG_FILE%' | Select-String 'ssl_keyfile').ToString().Split(':',2)[1].Trim().Trim('\"')"') do set "SSL_KEY=%%i"
for /f "delims=" %%i in ('powershell -Command "(Get-Content '%CONFIG_FILE%' | Select-String 'ssl_certfile').ToString().Split(':',2)[1].Trim().Trim('\"')"') do set "SSL_CERT=%%i"

set "UVICORN_ARGS=-m uvicorn app.main:app --host 0.0.0.0 --port 8006"
if not "%SSL_KEY%"=="" if not "%SSL_CERT%"=="" (
  set "UVICORN_ARGS=%UVICORN_ARGS% --ssl-keyfile "%SSL_KEY%" --ssl-certfile "%SSL_CERT%""
  echo   SSL enabled: %SSL_CERT%
)

REM ============================================================
REM  Backend Service
REM ============================================================
echo Installing OtNetworkManager-Backend service...

"%NSSM%" install OtNetworkManager-Backend "%PYTHON%" %UVICORN_ARGS%
"%NSSM%" set OtNetworkManager-Backend AppDirectory "%BACKEND_DIR%"
"%NSSM%" set OtNetworkManager-Backend DisplayName "OT Network Manager - Backend"
"%NSSM%" set OtNetworkManager-Backend Description "OT Network Manager backend API server (FastAPI/Uvicorn)"
"%NSSM%" set OtNetworkManager-Backend Start SERVICE_AUTO_START
"%NSSM%" set OtNetworkManager-Backend AppStdout "%LOG_DIR%\backend-stdout.log"
"%NSSM%" set OtNetworkManager-Backend AppStderr "%LOG_DIR%\backend-stderr.log"
"%NSSM%" set OtNetworkManager-Backend AppRotateFiles 1
"%NSSM%" set OtNetworkManager-Backend AppRotateBytes 10485760
"%NSSM%" set OtNetworkManager-Backend AppRestartDelay 5000

echo    Done.

REM ============================================================
REM  Frontend Service
REM ============================================================
echo Installing OtNetworkManager-Frontend service...

"%NSSM%" install OtNetworkManager-Frontend "%NODE%" server.js
"%NSSM%" set OtNetworkManager-Frontend AppDirectory "%FRONTEND_DIR%"
"%NSSM%" set OtNetworkManager-Frontend DisplayName "OT Network Manager - Frontend"
"%NSSM%" set OtNetworkManager-Frontend Description "OT Network Manager frontend web server (Next.js)"
"%NSSM%" set OtNetworkManager-Frontend Start SERVICE_AUTO_START
"%NSSM%" set OtNetworkManager-Frontend AppEnvironmentExtra NODE_ENV=production PORT=3000 HOSTNAME=0.0.0.0
"%NSSM%" set OtNetworkManager-Frontend AppStdout "%LOG_DIR%\frontend-stdout.log"
"%NSSM%" set OtNetworkManager-Frontend AppStderr "%LOG_DIR%\frontend-stderr.log"
"%NSSM%" set OtNetworkManager-Frontend AppRotateFiles 1
"%NSSM%" set OtNetworkManager-Frontend AppRotateBytes 10485760
"%NSSM%" set OtNetworkManager-Frontend AppRestartDelay 5000

echo    Done.

REM ============================================================
REM  Start services
REM ============================================================
echo.
echo Starting services...
"%NSSM%" start OtNetworkManager-Backend
timeout /t 3 /nobreak >nul
"%NSSM%" start OtNetworkManager-Frontend

echo.
echo ============================================================
echo  Services installed and started.
echo.
echo  Service names:
echo    - OtNetworkManager-Backend
echo    - OtNetworkManager-Frontend
echo.
echo  Manage with:
echo    net start/stop OtNetworkManager-Backend
echo    net start/stop OtNetworkManager-Frontend
echo.
echo  Logs: %LOG_DIR%\
echo.
echo  Both services are set to start automatically on boot.
echo ============================================================
echo.
pause

endlocal
