@echo off
setlocal

REM ============================================================
REM  OT Network Manager - Reset two-factor authentication
REM  Quita el doble factor de un usuario (p. ej. perdio el telefono).
REM  Uso: reset-2fa.bat [usuario]
REM ============================================================

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"

if not exist "%PYTHON%" (echo ERROR: Python not found at %PYTHON% & pause & exit /b 1)

echo ============================================================
echo  OT Network Manager - Reset two-factor authentication
echo ============================================================
echo.

cd /d "%BACKEND_DIR%"
"%PYTHON%" reset_2fa.py %*

echo.
pause

endlocal
