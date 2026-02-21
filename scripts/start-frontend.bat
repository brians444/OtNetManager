@echo off
setlocal

REM ============================================================
REM  OT Network Manager - Iniciar Frontend
REM ============================================================

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "NODE=%INSTALL_DIR%\runtime\nodejs\node.exe"
set "FRONTEND_DIR=%INSTALL_DIR%\app\frontend"

if not exist "%NODE%" (echo ERROR: Node.js no encontrado en %NODE% & pause & exit /b 1)

echo ============================================================
echo  OT Network Manager - Iniciando Frontend
echo ============================================================
echo.

echo Iniciando frontend (puerto 3000)...
start "OtNetworkManager-Frontend" cmd /k "cd /d "%FRONTEND_DIR%" && set NODE_ENV=production && set PORT=3000 && "%NODE%" server.js"

echo  URL: http://localhost:3000
echo.

endlocal
