@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Start Services
REM ============================================================

set "INSTALL_DIR=%~dp0"
REM Remove trailing backslash
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "NODE=%INSTALL_DIR%\runtime\nodejs\node.exe"
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"
set "FRONTEND_DIR=%INSTALL_DIR%\app\frontend"

REM Verify files exist
if not exist "%PYTHON%" (echo ERROR: Python not found at %PYTHON% & pause & exit /b 1)
if not exist "%NODE%" (echo ERROR: Node.js not found at %NODE% & pause & exit /b 1)

echo ============================================================
echo  OT Network Manager - Starting Services
echo ============================================================
echo.

REM --- Detect SSL (check if cert files exist in default location) ---
set "SSL_KEY=%BACKEND_DIR%\ssl\server.key"
set "SSL_CERT=%BACKEND_DIR%\ssl\server.crt"
set "SSL_FLAGS="
if exist "%SSL_KEY%" if exist "%SSL_CERT%" (
  set "SSL_FLAGS=--ssl-keyfile "%SSL_KEY%" --ssl-certfile "%SSL_CERT%""
) else (
  set "SSL_KEY="
  set "SSL_CERT="
)

REM --- Build uvicorn command ---
set "UVICORN_BASE=%PYTHON% -m uvicorn app.main:app --host 0.0.0.0 --port 8006"

REM --- Check the SQLite database is writable by this user ---
if exist "%INSTALL_DIR%\check-db-write.bat" (
  call "%INSTALL_DIR%\check-db-write.bat" "%BACKEND_DIR%" || exit /b 1
)

REM --- Start Backend ---
echo Starting backend (uvicorn on port 8006)...
if "%SSL_FLAGS%"=="" (
  start "OtNetworkManager-Backend" cmd /k "cd /d "%BACKEND_DIR%" && %UVICORN_BASE%"
) else (
  echo   SSL enabled: %SSL_CERT%
  start "OtNetworkManager-Backend" cmd /k "cd /d "%BACKEND_DIR%" && %UVICORN_BASE% %SSL_FLAGS%"
)

REM Wait a moment for backend to start
timeout /t 3 /nobreak >nul

REM --- Start Frontend ---
echo Starting frontend (Node.js on port 3000)...
start "OtNetworkManager-Frontend" cmd /k "cd /d "%FRONTEND_DIR%" && set NODE_ENV=production && set PORT=3000 && "%NODE%" server.js"

echo.
echo ============================================================
echo  Services started in separate windows.
echo.
if "%SSL_FLAGS%"=="" (
  echo  Backend:  http://localhost:8006
  echo  API Docs: http://localhost:8006/api/docs
) else (
  echo  Backend:  https://localhost:8006
  echo  API Docs: https://localhost:8006/api/docs
)
echo  Frontend: http://localhost:3000
echo.
echo  Close the command windows to stop services,
echo  or run stop.bat to stop all services.
echo ============================================================
echo.

endlocal
