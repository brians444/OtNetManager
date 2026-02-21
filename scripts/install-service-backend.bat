@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Instalar Servicio Windows (Backend)
REM  Run as Administrator
REM ============================================================

net session >nul 2>&1
if errorlevel 1 (echo ERROR: Ejecutar como Administrador. & pause & exit /b 1)

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "NSSM=%INSTALL_DIR%\runtime\nssm\nssm.exe"
set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"
set "LOG_DIR=%INSTALL_DIR%\logs"

if not exist "%NSSM%"   (echo ERROR: nssm.exe no encontrado en %NSSM% & pause & exit /b 1)
if not exist "%PYTHON%" (echo ERROR: Python no encontrado en %PYTHON% & pause & exit /b 1)
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo ============================================================
echo  OT Network Manager - Instalar Servicio Backend
echo ============================================================
echo.

REM Detectar SSL
set "SSL_KEY=%BACKEND_DIR%\ssl\server.key"
set "SSL_CERT=%BACKEND_DIR%\ssl\server.crt"
set "UVICORN_ARGS=-m uvicorn app.main:app --host 0.0.0.0 --port 8006"
if exist "%SSL_KEY%" if exist "%SSL_CERT%" (
    set "UVICORN_ARGS=%UVICORN_ARGS% --ssl-keyfile "%SSL_KEY%" --ssl-certfile "%SSL_CERT%""
    echo   SSL habilitado.
)

echo Instalando OtNetworkManager-Backend...
"%NSSM%" install OtNetworkManager-Backend "%PYTHON%" %UVICORN_ARGS%
"%NSSM%" set OtNetworkManager-Backend AppDirectory    "%BACKEND_DIR%"
"%NSSM%" set OtNetworkManager-Backend DisplayName     "OT Network Manager - Backend"
"%NSSM%" set OtNetworkManager-Backend Description     "OT Network Manager backend API server (FastAPI/Uvicorn)"
"%NSSM%" set OtNetworkManager-Backend Start           SERVICE_AUTO_START
"%NSSM%" set OtNetworkManager-Backend AppStdout       "%LOG_DIR%\backend-stdout.log"
"%NSSM%" set OtNetworkManager-Backend AppStderr       "%LOG_DIR%\backend-stderr.log"
"%NSSM%" set OtNetworkManager-Backend AppRotateFiles  1
"%NSSM%" set OtNetworkManager-Backend AppRotateBytes  10485760
"%NSSM%" set OtNetworkManager-Backend AppRestartDelay 5000

echo Iniciando servicio...
"%NSSM%" start OtNetworkManager-Backend

echo.
echo ============================================================
echo  Servicio instalado e iniciado.
echo  Nombre: OtNetworkManager-Backend
echo  Gestionar con:
echo    net start/stop OtNetworkManager-Backend
echo  Logs: %LOG_DIR%\
echo ============================================================
echo.
pause

endlocal
