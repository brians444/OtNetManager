@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Fast Update Builder
REM  Reutiliza runtime ya descargado, solo actualiza:
REM    - Wheels de Python (requirements.txt)
REM    - Codigo fuente del backend
REM    - Scripts de instalacion
REM  NO re-descarga Python, Node.js ni NSSM.
REM  NO rebuilds el frontend.
REM  Requiere que build-bundle.bat haya corrido al menos una vez.
REM ============================================================

set "ROOT=%~dp0"
set "BUILD_DIR=%ROOT%build"
set "BUNDLE_DIR=%BUILD_DIR%\OtNetworkManager"
set "RUNTIME_DIR=%BUNDLE_DIR%\runtime"

echo ============================================================
echo  OT Network Manager - Fast Update Builder
echo ============================================================
echo.

REM --- Verificar que exista el bundle previo ---
if not exist "%BUNDLE_DIR%\runtime\python\python.exe" (
    echo ERROR: No se encontro runtime en %BUNDLE_DIR%
    echo Ejecuta build-bundle.bat primero para descargar los runtimes.
    pause
    exit /b 1
)

set "PYTHON=%RUNTIME_DIR%\python\python.exe"

REM ============================================================
REM  1. Actualizar wheels de Python
REM ============================================================
echo [1/3] Actualizando Python wheels...
if exist "%RUNTIME_DIR%\python-wheels" (
    rmdir /s /q "%RUNTIME_DIR%\python-wheels"
)
mkdir "%RUNTIME_DIR%\python-wheels"

"%PYTHON%" -m pip download -r "%ROOT%backend\requirements.txt" -c "%ROOT%backend\constraints.txt" -d "%RUNTIME_DIR%\python-wheels" --only-binary=:all: --platform win_amd64 --python-version 3.11
if errorlevel 1 (
    echo WARNING: Algunos wheels no tienen build binario. Reintentando sin restricciones...
    "%PYTHON%" -m pip download -r "%ROOT%backend\requirements.txt" -c "%ROOT%backend\constraints.txt" -d "%RUNTIME_DIR%\python-wheels"
)
echo    Wheels actualizados.

REM ============================================================
REM  2. Actualizar codigo fuente del backend y scripts
REM ============================================================
echo [2/3] Actualizando archivos de la aplicacion...

REM Backend
xcopy "%ROOT%backend\app\*" "%BUNDLE_DIR%\app\backend\app\" /E /I /Q /Y >nul
REM Las migraciones nuevas tienen que viajar en la actualizacion
xcopy "%ROOT%backend\alembic\*" "%BUNDLE_DIR%\app\backend\alembic\" /E /I /Q /Y >nul
copy "%ROOT%backend\alembic.ini" "%BUNDLE_DIR%\app\backend\alembic.ini" >nul
copy "%ROOT%backend\requirements.txt" "%BUNDLE_DIR%\app\backend\requirements.txt" >nul
copy "%ROOT%backend\constraints.txt" "%BUNDLE_DIR%\app\backend\constraints.txt" >nul
copy "%ROOT%backend\create_admin.py" "%BUNDLE_DIR%\app\backend\create_admin.py" >nul
copy "%ROOT%backend\reset_2fa.py" "%BUNDLE_DIR%\app\backend\reset_2fa.py" >nul
copy "%ROOT%backend\generate_cert.py" "%BUNDLE_DIR%\app\backend\generate_cert.py" >nul
copy "%ROOT%backend\rotate_encryption_key.py" "%BUNDLE_DIR%\app\backend\rotate_encryption_key.py" >nul

REM Scripts
copy "%ROOT%scripts\install.bat" "%BUNDLE_DIR%\scripts\install.bat" >nul
copy "%ROOT%scripts\start.bat" "%BUNDLE_DIR%\scripts\start.bat" >nul
copy "%ROOT%scripts\stop.bat" "%BUNDLE_DIR%\scripts\stop.bat" >nul
copy "%ROOT%scripts\install-service.bat" "%BUNDLE_DIR%\scripts\install-service.bat" >nul
copy "%ROOT%scripts\uninstall-service.bat" "%BUNDLE_DIR%\scripts\uninstall-service.bat" >nul
copy "%ROOT%scripts\create-admin.bat" "%BUNDLE_DIR%\scripts\create-admin.bat" >nul
copy "%ROOT%scripts\reset-2fa.bat" "%BUNDLE_DIR%\scripts\reset-2fa.bat" >nul
copy "%ROOT%scripts\init-db.bat" "%BUNDLE_DIR%\scripts\init-db.bat" >nul
copy "%ROOT%scripts\migrate-db.bat" "%BUNDLE_DIR%\scripts\migrate-db.bat" >nul
copy "%ROOT%scripts\set-backend-url.bat" "%BUNDLE_DIR%\scripts\set-backend-url.bat" >nul

REM Docs
copy "%ROOT%docs\INSTALLATION_GUIDE.md" "%BUNDLE_DIR%\docs\INSTALLATION_GUIDE.md" >nul 2>&1
copy "%ROOT%docs\TROUBLESHOOTING.md" "%BUNDLE_DIR%\docs\TROUBLESHOOTING.md" >nul 2>&1
copy "%ROOT%docs\CONFIGURATION.md" "%BUNDLE_DIR%\docs\CONFIGURATION.md" >nul 2>&1

echo    Archivos actualizados.

REM ============================================================
REM  3. Reempaquetar ZIP
REM ============================================================
echo [3/3] Empaquetando ZIP...
if exist "%BUILD_DIR%\OtNetworkManager.zip" del "%BUILD_DIR%\OtNetworkManager.zip"
powershell -Command "Compress-Archive -Path '%BUNDLE_DIR%' -DestinationPath '%BUILD_DIR%\OtNetworkManager.zip' -Force"
if errorlevel 1 (echo ERROR: Fallo al crear ZIP & pause & exit /b 1)

echo.
echo ============================================================
echo  UPDATE COMPLETE
echo ============================================================
echo  Bundle: %BUILD_DIR%\OtNetworkManager.zip
echo.
for %%A in ("%BUILD_DIR%\OtNetworkManager.zip") do echo  Tamanio: %%~zA bytes
echo.
echo  NOTA: El frontend NO fue rebuildeado.
echo  Si hay cambios en el frontend, ejecuta build-bundle.bat completo.
echo ============================================================

pause
cd /d "%ROOT%"
endlocal
