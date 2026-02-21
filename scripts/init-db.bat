@echo off
setlocal

REM ============================================================
REM  OT Network Manager - Inicializar / Resetear Base de Datos
REM  Crea la DB desde cero y aplica todas las migraciones.
REM  ATENCION: Si la DB ya existe, la elimina y la recrea.
REM ============================================================

set "INSTALL_DIR=%~dp0"
if "%INSTALL_DIR:~-1%"=="\" set "INSTALL_DIR=%INSTALL_DIR:~0,-1%"

set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"

if not exist "%PYTHON%" (echo ERROR: Python not found at %PYTHON% & pause & exit /b 1)

echo ============================================================
echo  OT Network Manager - Inicializar Base de Datos
echo ============================================================
echo.

REM Detectar archivo de base de datos SQLite
set "DB_FILE=%BACKEND_DIR%\ipcontroller.db"

if exist "%DB_FILE%" (
    echo ATENCION: Ya existe una base de datos en:
    echo   %DB_FILE%
    echo.
    echo Esto ELIMINARA todos los datos existentes.
    echo.
    set /p "CONFIRM=¿Esta seguro? Escriba SI para confirmar: "
    if /i not "!CONFIRM!"=="SI" (
        echo Operacion cancelada.
        pause
        exit /b 0
    )
    echo Eliminando base de datos existente...
    del "%DB_FILE%"
    echo    Eliminada.
    echo.
)

echo Creando base de datos y aplicando migraciones...
cd /d "%BACKEND_DIR%"
"%PYTHON%" -m alembic upgrade head
if errorlevel 1 (
    echo ERROR: Fallo la inicializacion de la base de datos.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo  BASE DE DATOS INICIALIZADA CORRECTAMENTE
echo ============================================================
echo.
echo  Ubicacion: %DB_FILE%
echo.
echo  Siguiente paso: ejecuta create-admin.bat para crear
echo  el usuario administrador.
echo ============================================================
echo.
pause

endlocal
