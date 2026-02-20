@echo off
setlocal

REM ============================================================
REM  OT Network Manager - Uninstall Windows Services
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

if not exist "%NSSM%" (echo ERROR: nssm.exe not found at %NSSM% & pause & exit /b 1)

echo ============================================================
echo  OT Network Manager - Uninstalling Windows Services
echo ============================================================
echo.

echo Stopping OtNetworkManager-Backend...
"%NSSM%" stop OtNetworkManager-Backend >nul 2>&1

echo Stopping OtNetworkManager-Frontend...
"%NSSM%" stop OtNetworkManager-Frontend >nul 2>&1

timeout /t 2 /nobreak >nul

echo Removing OtNetworkManager-Backend...
"%NSSM%" remove OtNetworkManager-Backend confirm

echo Removing OtNetworkManager-Frontend...
"%NSSM%" remove OtNetworkManager-Frontend confirm

echo.
echo ============================================================
echo  Services removed successfully.
echo ============================================================
echo.
pause

endlocal
