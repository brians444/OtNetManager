@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Backend Bundle Builder
REM  Produce: build\OtNetworkManager-Backend.zip
REM  Los downloads se cachean en build\downloads\
REM ============================================================

set "PYTHON_VERSION=3.11.9"
set "PYTHON_URL=https://www.python.org/ftp/python/%PYTHON_VERSION%/python-%PYTHON_VERSION%-embed-amd64.zip"
set "GET_PIP_URL=https://bootstrap.pypa.io/get-pip.py"
set "NSSM_VERSION=2.24"
set "NSSM_URL=https://nssm.cc/release/nssm-%NSSM_VERSION%.zip"

set "ROOT=%~dp0"
set "BUILD_DIR=%ROOT%build"
set "BUNDLE_DIR=%BUILD_DIR%\OtNetworkManager-Backend"
set "RUNTIME_DIR=%BUNDLE_DIR%\runtime"
set "DOWNLOADS=%BUILD_DIR%\downloads"

echo ============================================================
echo  OT Network Manager - Backend Bundle Builder
echo ============================================================
echo.

where python >nul 2>&1 || (echo ERROR: python not found & exit /b 1)
where powershell >nul 2>&1 || (echo ERROR: powershell not found & exit /b 1)

if exist "%BUNDLE_DIR%" (
    echo Cleaning previous backend build...
    rmdir /s /q "%BUNDLE_DIR%"
)
mkdir "%BUNDLE_DIR%"
mkdir "%RUNTIME_DIR%\python"
mkdir "%RUNTIME_DIR%\python-wheels"
mkdir "%RUNTIME_DIR%\nssm"
mkdir "%BUNDLE_DIR%\app"
mkdir "%BUNDLE_DIR%\scripts"
mkdir "%BUNDLE_DIR%\docs"
if not exist "%DOWNLOADS%" mkdir "%DOWNLOADS%"

REM ============================================================
REM  1. Python Embeddable
REM ============================================================
echo [1/4] Python %PYTHON_VERSION% embeddable...
if not exist "%DOWNLOADS%\python-embed.zip" (
    powershell -Command "Invoke-WebRequest -Uri '%PYTHON_URL%' -OutFile '%DOWNLOADS%\python-embed.zip'"
    if errorlevel 1 (echo ERROR: Failed to download Python & exit /b 1)
) else (echo    Usando cache.)

powershell -Command "Expand-Archive -Path '%DOWNLOADS%\python-embed.zip' -DestinationPath '%RUNTIME_DIR%\python' -Force"

for %%f in ("%RUNTIME_DIR%\python\python*._pth") do (
    echo python311.zip> "%%f"
    echo .>> "%%f"
    echo import site>> "%%f"
    echo Lib\site-packages>> "%%f"
)

REM ============================================================
REM  2. pip
REM ============================================================
echo.
echo [2/4] Bootstrapping pip...
if not exist "%DOWNLOADS%\get-pip.py" (
    powershell -Command "Invoke-WebRequest -Uri '%GET_PIP_URL%' -OutFile '%DOWNLOADS%\get-pip.py'"
    if errorlevel 1 (echo ERROR: Failed to download get-pip.py & exit /b 1)
)
"%RUNTIME_DIR%\python\python.exe" "%DOWNLOADS%\get-pip.py" --no-warn-script-location
if errorlevel 1 (echo ERROR: Failed to install pip & exit /b 1)

REM ============================================================
REM  3. Python wheels
REM ============================================================
echo.
echo [3/4] Descargando Python wheels...
"%RUNTIME_DIR%\python\python.exe" -m pip download -r "%ROOT%backend\requirements.txt" -c "%ROOT%backend\constraints.txt" -d "%RUNTIME_DIR%\python-wheels" --only-binary=:all: --platform win_amd64 --python-version 3.11
if errorlevel 1 (
    echo WARNING: Reintentando sin restricciones binarias...
    "%RUNTIME_DIR%\python\python.exe" -m pip download -r "%ROOT%backend\requirements.txt" -c "%ROOT%backend\constraints.txt" -d "%RUNTIME_DIR%\python-wheels"
)

REM ============================================================
REM  3b. NSSM
REM ============================================================
echo.
echo [3b] NSSM %NSSM_VERSION%...
if not exist "%DOWNLOADS%\nssm.zip" (
    powershell -Command "Invoke-WebRequest -Uri '%NSSM_URL%' -OutFile '%DOWNLOADS%\nssm.zip'"
    if errorlevel 1 (echo ERROR: Failed to download NSSM & exit /b 1)
) else (echo    Usando cache.)
powershell -Command "Expand-Archive -Path '%DOWNLOADS%\nssm.zip' -DestinationPath '%DOWNLOADS%\nssm-temp' -Force"
copy "%DOWNLOADS%\nssm-temp\nssm-%NSSM_VERSION%\win64\nssm.exe" "%RUNTIME_DIR%\nssm\nssm.exe" >nul

REM ============================================================
REM  4. Backend source + scripts
REM ============================================================
echo.
echo [4/4] Copiando backend...
xcopy "%ROOT%backend\app\*"     "%BUNDLE_DIR%\app\backend\app\"     /E /I /Q /Y >nul
xcopy "%ROOT%backend\alembic\*" "%BUNDLE_DIR%\app\backend\alembic\" /E /I /Q /Y >nul
copy "%ROOT%backend\alembic.ini"      "%BUNDLE_DIR%\app\backend\alembic.ini"      >nul
copy "%ROOT%backend\requirements.txt" "%BUNDLE_DIR%\app\backend\requirements.txt" >nul
copy "%ROOT%backend\constraints.txt" "%BUNDLE_DIR%\app\backend\constraints.txt" >nul
copy "%ROOT%backend\create_admin.py"  "%BUNDLE_DIR%\app\backend\create_admin.py"  >nul
copy "%ROOT%backend\reset_2fa.py"  "%BUNDLE_DIR%\app\backend\reset_2fa.py"  >nul
copy "%ROOT%backend\generate_cert.py" "%BUNDLE_DIR%\app\backend\generate_cert.py" >nul
copy "%ROOT%backend\rotate_encryption_key.py" "%BUNDLE_DIR%\app\backend\rotate_encryption_key.py" >nul

copy "%ROOT%scripts\install-backend.bat"         "%BUNDLE_DIR%\scripts\install-backend.bat"         >nul
copy "%ROOT%scripts\start-backend.bat"           "%BUNDLE_DIR%\scripts\start-backend.bat"           >nul
copy "%ROOT%scripts\stop-backend.bat"            "%BUNDLE_DIR%\scripts\stop-backend.bat"            >nul
copy "%ROOT%scripts\install-service-backend.bat" "%BUNDLE_DIR%\scripts\install-service-backend.bat" >nul
copy "%ROOT%scripts\create-admin.bat"            "%BUNDLE_DIR%\scripts\create-admin.bat"            >nul
copy "%ROOT%scripts\reset-2fa.bat"            "%BUNDLE_DIR%\scripts\reset-2fa.bat"            >nul
copy "%ROOT%scripts\init-db.bat"                 "%BUNDLE_DIR%\scripts\init-db.bat"                 >nul
copy "%ROOT%scripts\migrate-db.bat"              "%BUNDLE_DIR%\scripts\migrate-db.bat"              >nul

copy "%ROOT%docs\INSTALLATION_GUIDE.md" "%BUNDLE_DIR%\docs\INSTALLATION_GUIDE.md" >nul 2>&1
copy "%ROOT%docs\CONFIGURATION.md"      "%BUNDLE_DIR%\docs\CONFIGURATION.md"      >nul 2>&1

REM ============================================================
REM  ZIP
REM ============================================================
echo.
echo Empaquetando ZIP...
if exist "%BUILD_DIR%\OtNetworkManager-Backend.zip" del "%BUILD_DIR%\OtNetworkManager-Backend.zip"
powershell -Command "Compress-Archive -Path '%BUNDLE_DIR%' -DestinationPath '%BUILD_DIR%\OtNetworkManager-Backend.zip' -Force"
if errorlevel 1 (echo ERROR: Fallo al crear ZIP & exit /b 1)

echo.
echo ============================================================
echo  BACKEND BUILD COMPLETE
echo ============================================================
echo  Bundle: %BUILD_DIR%\OtNetworkManager-Backend.zip
for %%A in ("%BUILD_DIR%\OtNetworkManager-Backend.zip") do echo  Size:   %%~zA bytes
echo ============================================================

cd /d "%ROOT%"
endlocal
