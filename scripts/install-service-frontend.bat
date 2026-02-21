@echo off
setlocal

REM ============================================================
REM  OT Network Manager - Instalar Servicio Windows (Frontend)
REM  Run as Administrator
REM ============================================================

net session >nul 2>&1
if errorlevel 1 (echo ERROR: Ejecutar como Administrador. & pause & exit /b 1)

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "NSSM=%INSTALL_DIR%\runtime\nssm\nssm.exe"
set "NODE=%INSTALL_DIR%\runtime\nodejs\node.exe"
set "FRONTEND_DIR=%INSTALL_DIR%\app\frontend"
set "LOG_DIR=%INSTALL_DIR%\logs"

if not exist "%NSSM%" (echo ERROR: nssm.exe no encontrado en %NSSM% & pause & exit /b 1)
if not exist "%NODE%" (echo ERROR: Node.js no encontrado en %NODE% & pause & exit /b 1)
if not exist "%LOG_DIR%" mkdir "%LOG_DIR%"

echo ============================================================
echo  OT Network Manager - Instalar Servicio Frontend
echo ============================================================
echo.

echo Instalando OtNetworkManager-Frontend...
"%NSSM%" install OtNetworkManager-Frontend "%NODE%" server.js
"%NSSM%" set OtNetworkManager-Frontend AppDirectory         "%FRONTEND_DIR%"
"%NSSM%" set OtNetworkManager-Frontend DisplayName          "OT Network Manager - Frontend"
"%NSSM%" set OtNetworkManager-Frontend Description          "OT Network Manager frontend web server (Next.js)"
"%NSSM%" set OtNetworkManager-Frontend Start                SERVICE_AUTO_START
"%NSSM%" set OtNetworkManager-Frontend AppEnvironmentExtra  NODE_ENV=production PORT=3000
"%NSSM%" set OtNetworkManager-Frontend AppStdout            "%LOG_DIR%\frontend-stdout.log"
"%NSSM%" set OtNetworkManager-Frontend AppStderr            "%LOG_DIR%\frontend-stderr.log"
"%NSSM%" set OtNetworkManager-Frontend AppRotateFiles       1
"%NSSM%" set OtNetworkManager-Frontend AppRotateBytes       10485760
"%NSSM%" set OtNetworkManager-Frontend AppRestartDelay      5000

echo Iniciando servicio...
"%NSSM%" start OtNetworkManager-Frontend

echo.
echo ============================================================
echo  Servicio instalado e iniciado.
echo  Nombre: OtNetworkManager-Frontend
echo  Gestionar con:
echo    net start/stop OtNetworkManager-Frontend
echo  Logs: %LOG_DIR%\
echo ============================================================
echo.
pause

endlocal
