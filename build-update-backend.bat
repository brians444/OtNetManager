@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Fast Backend Update
REM  Actualiza wheels + codigo fuente. No re-descarga Python.
REM  Requiere que build-backend.bat haya corrido al menos una vez.
REM ============================================================

set "ROOT=%~dp0"
set "BUILD_DIR=%ROOT%build"
set "BUNDLE_DIR=%BUILD_DIR%\OtNetworkManager-Backend"
set "RUNTIME_DIR=%BUNDLE_DIR%\runtime"

echo ============================================================
echo  OT Network Manager - Fast Backend Update
echo ============================================================
echo.

if not exist "%RUNTIME_DIR%\python\python.exe" (
    echo ERROR: No se encontro runtime en %BUNDLE_DIR%
    echo Ejecuta build-backend.bat primero.
    pause & exit /b 1
)

set "PYTHON=%RUNTIME_DIR%\python\python.exe"

REM ============================================================
REM  1. Actualizar wheels
REM ============================================================
echo [1/3] Actualizando Python wheels...
if exist "%RUNTIME_DIR%\python-wheels" rmdir /s /q "%RUNTIME_DIR%\python-wheels"
mkdir "%RUNTIME_DIR%\python-wheels"

"%PYTHON%" -m pip download -r "%ROOT%backend\requirements.txt" -c "%ROOT%backend\constraints.txt" -d "%RUNTIME_DIR%\python-wheels" --only-binary=:all: --platform win_amd64 --python-version 3.11
if errorlevel 1 (
    echo WARNING: Reintentando sin restricciones binarias...
    "%PYTHON%" -m pip download -r "%ROOT%backend\requirements.txt" -c "%ROOT%backend\constraints.txt" -d "%RUNTIME_DIR%\python-wheels"
)

REM ============================================================
REM  2. Actualizar backend source + scripts
REM ============================================================
echo [2/3] Actualizando archivos...
xcopy "%ROOT%backend\app\*"     "%BUNDLE_DIR%\app\backend\app\"     /E /I /Q /Y >nul
xcopy "%ROOT%backend\alembic\*" "%BUNDLE_DIR%\app\backend\alembic\" /E /I /Q /Y >nul
copy "%ROOT%backend\alembic.ini"      "%BUNDLE_DIR%\app\backend\alembic.ini"      >nul
copy "%ROOT%backend\requirements.txt" "%BUNDLE_DIR%\app\backend\requirements.txt" >nul
copy "%ROOT%backend\constraints.txt" "%BUNDLE_DIR%\app\backend\constraints.txt" >nul
copy "%ROOT%backend\create_admin.py"  "%BUNDLE_DIR%\app\backend\create_admin.py"  >nul
copy "%ROOT%backend\reset_2fa.py"  "%BUNDLE_DIR%\app\backend\reset_2fa.py"  >nul
copy "%ROOT%backend\generate_cert.py" "%BUNDLE_DIR%\app\backend\generate_cert.py" >nul

copy "%ROOT%scripts\install-backend.bat"         "%BUNDLE_DIR%\scripts\install-backend.bat"         >nul
copy "%ROOT%scripts\start-backend.bat"           "%BUNDLE_DIR%\scripts\start-backend.bat"           >nul
copy "%ROOT%scripts\stop-backend.bat"            "%BUNDLE_DIR%\scripts\stop-backend.bat"            >nul
copy "%ROOT%scripts\install-service-backend.bat" "%BUNDLE_DIR%\scripts\install-service-backend.bat" >nul
copy "%ROOT%scripts\create-admin.bat"            "%BUNDLE_DIR%\scripts\create-admin.bat"            >nul
copy "%ROOT%scripts\reset-2fa.bat"            "%BUNDLE_DIR%\scripts\reset-2fa.bat"            >nul
copy "%ROOT%scripts\init-db.bat"                 "%BUNDLE_DIR%\scripts\init-db.bat"                 >nul
copy "%ROOT%scripts\migrate-db.bat"              "%BUNDLE_DIR%\scripts\migrate-db.bat"              >nul

REM ============================================================
REM  3. Reempaquetar ZIP
REM ============================================================
echo [3/3] Empaquetando ZIP...
if exist "%BUILD_DIR%\OtNetworkManager-Backend.zip" del "%BUILD_DIR%\OtNetworkManager-Backend.zip"
powershell -Command "Compress-Archive -Path '%BUNDLE_DIR%' -DestinationPath '%BUILD_DIR%\OtNetworkManager-Backend.zip' -Force"
if errorlevel 1 (echo ERROR: Fallo al crear ZIP & exit /b 1)

echo.
echo ============================================================
echo  BACKEND UPDATE COMPLETE
echo ============================================================
echo  Bundle: %BUILD_DIR%\OtNetworkManager-Backend.zip
for %%A in ("%BUILD_DIR%\OtNetworkManager-Backend.zip") do echo  Size:   %%~zA bytes
echo ============================================================

cd /d "%ROOT%"
endlocal
