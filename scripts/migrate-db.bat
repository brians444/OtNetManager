@echo off
setlocal

REM ============================================================
REM  OT Network Manager - Aplicar Migraciones Pendientes
REM  Actualiza la DB existente sin perder datos.
REM  Usar despues de actualizar la aplicacion.
REM ============================================================

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"

if not exist "%PYTHON%" (echo ERROR: Python not found at %PYTHON% & pause & exit /b 1)

echo ============================================================
echo  OT Network Manager - Migraciones de Base de Datos
echo ============================================================
echo.

cd /d "%BACKEND_DIR%"

REM Mostrar estado actual
echo Estado actual de migraciones:
"%PYTHON%" -m alembic current
echo.

REM Aplicar migraciones pendientes
echo Aplicando migraciones pendientes...
"%PYTHON%" -m alembic upgrade head
if errorlevel 1 (
    echo ERROR: Fallo la migracion.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  MIGRACIONES APLICADAS CORRECTAMENTE
echo ============================================================
echo.
pause

endlocal
