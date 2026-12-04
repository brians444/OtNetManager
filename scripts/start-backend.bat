@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Iniciar Backend
REM ============================================================

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"

if not exist "%PYTHON%" (echo ERROR: Python no encontrado en %PYTHON% & pause & exit /b 1)

echo ============================================================
echo  OT Network Manager - Iniciando Backend
echo ============================================================
echo.

REM Detectar SSL
set "SSL_KEY=%BACKEND_DIR%\ssl\server.key"
set "SSL_CERT=%BACKEND_DIR%\ssl\server.crt"
set "SSL_FLAGS="
if exist "%SSL_KEY%" if exist "%SSL_CERT%" (
    set "SSL_FLAGS=--ssl-keyfile "%SSL_KEY%" --ssl-certfile "%SSL_CERT%""
)

REM Verificar que este usuario pueda escribir la base SQLite
if exist "%INSTALL_DIR%\check-db-write.bat" (
    call "%INSTALL_DIR%\check-db-write.bat" "%BACKEND_DIR%" || exit /b 1
)

set "UVICORN_CMD=%PYTHON% -m uvicorn app.main:app --host 0.0.0.0 --port 8006"

echo Iniciando backend (puerto 8006)...
if "%SSL_FLAGS%"=="" (
    start "OtNetworkManager-Backend" cmd /k "cd /d "%BACKEND_DIR%" && %UVICORN_CMD%"
    echo  URL: http://localhost:8006
) else (
    echo  SSL habilitado.
    start "OtNetworkManager-Backend" cmd /k "cd /d "%BACKEND_DIR%" && %UVICORN_CMD% %SSL_FLAGS%"
    echo  URL: https://localhost:8006
)
echo  Docs: http://localhost:8006/api/docs
echo.

endlocal
