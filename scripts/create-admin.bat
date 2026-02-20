@echo off
setlocal

REM ============================================================
REM  OT Network Manager - Create Admin User
REM ============================================================

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"

if not exist "%PYTHON%" (echo ERROR: Python not found at %PYTHON% & pause & exit /b 1)

echo ============================================================
echo  OT Network Manager - Create Admin User
echo ============================================================
echo.

cd /d "%BACKEND_DIR%"
"%PYTHON%" create_admin.py

echo.
pause

endlocal
