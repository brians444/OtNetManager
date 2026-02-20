@echo off
REM ============================================================
REM  OT Network Manager - Stop Services
REM ============================================================

echo ============================================================
echo  OT Network Manager - Stopping Services
echo ============================================================
echo.

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

REM Kill backend (uvicorn running under our bundled python)
echo Stopping backend...
taskkill /FI "WINDOWTITLE eq OtNetworkManager-Backend*" /F >nul 2>&1
REM Also kill any python.exe running from our install dir
for /f "tokens=2" %%p in ('wmic process where "ExecutablePath like '%%OtNetworkManager%%python%%'" get ProcessId /value 2^>nul ^| findstr ProcessId') do (
    taskkill /PID %%p /F >nul 2>&1
)

REM Kill frontend (node running from our install dir)
echo Stopping frontend...
taskkill /FI "WINDOWTITLE eq OtNetworkManager-Frontend*" /F >nul 2>&1
for /f "tokens=2" %%p in ('wmic process where "ExecutablePath like '%%OtNetworkManager%%node%%'" get ProcessId /value 2^>nul ^| findstr ProcessId') do (
    taskkill /PID %%p /F >nul 2>&1
)

echo.
echo Services stopped.
echo.
