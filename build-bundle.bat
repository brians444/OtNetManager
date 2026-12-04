@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Offline Bundle Builder
REM  Run this on a DEV machine WITH internet access.
REM  Produces a ZIP that can be installed offline.
REM ============================================================

set "PYTHON_VERSION=3.11.9"
set "PYTHON_URL=https://www.python.org/ftp/python/%PYTHON_VERSION%/python-%PYTHON_VERSION%-embed-amd64.zip"
set "NODE_VERSION=20.11.1"
set "NODE_URL=https://nodejs.org/dist/v%NODE_VERSION%/node-v%NODE_VERSION%-win-x64.zip"
set "NSSM_VERSION=2.24"
set "NSSM_URL=https://nssm.cc/release/nssm-%NSSM_VERSION%.zip"
set "GET_PIP_URL=https://bootstrap.pypa.io/get-pip.py"

set "ROOT=%~dp0"
set "BUILD_DIR=%ROOT%build"
set "BUNDLE_DIR=%BUILD_DIR%\OtNetworkManager"
set "RUNTIME_DIR=%BUNDLE_DIR%\runtime"
set "DOWNLOADS=%BUILD_DIR%\downloads"

echo ============================================================
echo  OT Network Manager - Bundle Builder
echo ============================================================
echo.

REM --- Check prerequisites ---
where npm >nul 2>&1 || (echo ERROR: npm not found. Install Node.js on this machine first. & exit /b 1)
where python >nul 2>&1 || (echo ERROR: python not found. Install Python on this machine first. & exit /b 1)
where powershell >nul 2>&1 || (echo ERROR: powershell not found. & exit /b 1)

REM --- Clean previous build ---
if exist "%BUILD_DIR%" (
    echo Cleaning previous build...
    rmdir /s /q "%BUILD_DIR%"
)

mkdir "%BUNDLE_DIR%"
mkdir "%RUNTIME_DIR%\python"
mkdir "%RUNTIME_DIR%\python-wheels"
mkdir "%RUNTIME_DIR%\nodejs"
mkdir "%RUNTIME_DIR%\nssm"
mkdir "%BUNDLE_DIR%\app"
mkdir "%BUNDLE_DIR%\docs"
mkdir "%BUNDLE_DIR%\scripts"
mkdir "%DOWNLOADS%"

REM ============================================================
REM  1. Download Python Embeddable
REM ============================================================
echo.
echo [1/7] Downloading Python %PYTHON_VERSION% embeddable...
powershell -Command "Invoke-WebRequest -Uri '%PYTHON_URL%' -OutFile '%DOWNLOADS%\python-embed.zip'"
if errorlevel 1 (echo ERROR: Failed to download Python & exit /b 1)

echo Extracting Python...
powershell -Command "Expand-Archive -Path '%DOWNLOADS%\python-embed.zip' -DestinationPath '%RUNTIME_DIR%\python' -Force"

REM Enable site-packages in python311._pth
echo Configuring Python for pip/site-packages...
for %%f in ("%RUNTIME_DIR%\python\python*._pth") do (
    echo python311.zip> "%%f"
    echo .>> "%%f"
    echo import site>> "%%f"
    echo Lib\site-packages>> "%%f"
)

REM ============================================================
REM  2. Bootstrap pip in embeddable Python
REM ============================================================
echo.
echo [2/7] Bootstrapping pip...
powershell -Command "Invoke-WebRequest -Uri '%GET_PIP_URL%' -OutFile '%DOWNLOADS%\get-pip.py'"
if errorlevel 1 (echo ERROR: Failed to download get-pip.py & exit /b 1)

"%RUNTIME_DIR%\python\python.exe" "%DOWNLOADS%\get-pip.py" --no-warn-script-location
if errorlevel 1 (echo ERROR: Failed to install pip & exit /b 1)

REM ============================================================
REM  3. Download Python wheels
REM ============================================================
echo.
echo [3/7] Downloading Python dependency wheels...
"%RUNTIME_DIR%\python\python.exe" -m pip download -r "%ROOT%backend\requirements.txt" -c "%ROOT%backend\constraints.txt" -d "%RUNTIME_DIR%\python-wheels" --only-binary=:all: --platform win_amd64 --python-version 3.11
if errorlevel 1 (
    echo WARNING: Some wheels may not have binary builds. Retrying with source fallback...
    "%RUNTIME_DIR%\python\python.exe" -m pip download -r "%ROOT%backend\requirements.txt" -c "%ROOT%backend\constraints.txt" -d "%RUNTIME_DIR%\python-wheels"
)

REM ============================================================
REM  4. Download Node.js Portable
REM ============================================================
echo.
echo [4/7] Downloading Node.js %NODE_VERSION% portable...
powershell -Command "Invoke-WebRequest -Uri '%NODE_URL%' -OutFile '%DOWNLOADS%\nodejs.zip'"
if errorlevel 1 (echo ERROR: Failed to download Node.js & exit /b 1)

echo Extracting Node.js...
powershell -Command "Expand-Archive -Path '%DOWNLOADS%\nodejs.zip' -DestinationPath '%DOWNLOADS%\nodejs-temp' -Force"
REM Move contents from nested folder to target
for /d %%d in ("%DOWNLOADS%\nodejs-temp\node-*") do (
    xcopy "%%d\*" "%RUNTIME_DIR%\nodejs\" /E /I /Q /Y >nul
)

REM ============================================================
REM  5. Download NSSM
REM ============================================================
echo.
echo [5/7] Downloading NSSM %NSSM_VERSION%...
powershell -Command "Invoke-WebRequest -Uri '%NSSM_URL%' -OutFile '%DOWNLOADS%\nssm.zip'"
if errorlevel 1 (echo ERROR: Failed to download NSSM & exit /b 1)

echo Extracting NSSM...
powershell -Command "Expand-Archive -Path '%DOWNLOADS%\nssm.zip' -DestinationPath '%DOWNLOADS%\nssm-temp' -Force"
copy "%DOWNLOADS%\nssm-temp\nssm-%NSSM_VERSION%\win64\nssm.exe" "%RUNTIME_DIR%\nssm\nssm.exe" >nul

REM ============================================================
REM  6. Build Frontend (standalone)
REM ============================================================
echo.
echo [6/7] Building frontend (Next.js standalone)...
cd /d "%ROOT%frontend"

REM URL placeholder: la URL real del backend se configura en install.bat
REM sin necesidad de recompilar (ver scripts\install.bat paso 7).
echo NEXT_PUBLIC_API_URL=http://BACKEND_URL_PLACEHOLDER> .env.production.local

call npm install
if errorlevel 1 (echo ERROR: npm install failed & del .env.production.local & exit /b 1)

call npm run build
if errorlevel 1 (echo ERROR: npm run build failed & del .env.production.local & exit /b 1)

del .env.production.local >nul 2>&1

REM Copy standalone build
echo Copying frontend standalone build...
xcopy "%ROOT%frontend\.next\standalone\*" "%BUNDLE_DIR%\app\frontend\" /E /I /Q /Y >nul
REM Copy static assets and public into standalone
if exist "%ROOT%frontend\.next\static" (
    xcopy "%ROOT%frontend\.next\static\*" "%BUNDLE_DIR%\app\frontend\.next\static\" /E /I /Q /Y >nul
)
if exist "%ROOT%frontend\public" (
    xcopy "%ROOT%frontend\public\*" "%BUNDLE_DIR%\app\frontend\public\" /E /I /Q /Y >nul
)

REM ============================================================
REM  7. Copy Backend Source
REM ============================================================
echo.
echo [7/7] Copying backend source...
xcopy "%ROOT%backend\app\*" "%BUNDLE_DIR%\app\backend\app\" /E /I /Q /Y >nul
xcopy "%ROOT%backend\alembic\*" "%BUNDLE_DIR%\app\backend\alembic\" /E /I /Q /Y >nul
copy "%ROOT%backend\alembic.ini" "%BUNDLE_DIR%\app\backend\alembic.ini" >nul
copy "%ROOT%backend\requirements.txt" "%BUNDLE_DIR%\app\backend\requirements.txt" >nul
copy "%ROOT%backend\constraints.txt" "%BUNDLE_DIR%\app\backend\constraints.txt" >nul
copy "%ROOT%backend\create_admin.py" "%BUNDLE_DIR%\app\backend\create_admin.py" >nul
copy "%ROOT%backend\reset_2fa.py" "%BUNDLE_DIR%\app\backend\reset_2fa.py" >nul
copy "%ROOT%backend\generate_cert.py" "%BUNDLE_DIR%\app\backend\generate_cert.py" >nul
copy "%ROOT%backend\rotate_encryption_key.py" "%BUNDLE_DIR%\app\backend\rotate_encryption_key.py" >nul

REM ============================================================
REM  Copy scripts and docs
REM ============================================================
echo Copying scripts and documentation...
copy "%ROOT%scripts\install.bat" "%BUNDLE_DIR%\scripts\install.bat" >nul
copy "%ROOT%scripts\start.bat" "%BUNDLE_DIR%\scripts\start.bat" >nul
copy "%ROOT%scripts\check-db-write.bat" "%BUNDLE_DIR%\scripts\check-db-write.bat" >nul
copy "%ROOT%scripts\stop.bat" "%BUNDLE_DIR%\scripts\stop.bat" >nul
copy "%ROOT%scripts\install-service.bat" "%BUNDLE_DIR%\scripts\install-service.bat" >nul
copy "%ROOT%scripts\uninstall-service.bat" "%BUNDLE_DIR%\scripts\uninstall-service.bat" >nul
copy "%ROOT%scripts\create-admin.bat" "%BUNDLE_DIR%\scripts\create-admin.bat" >nul
copy "%ROOT%scripts\reset-2fa.bat" "%BUNDLE_DIR%\scripts\reset-2fa.bat" >nul
copy "%ROOT%scripts\init-db.bat" "%BUNDLE_DIR%\scripts\init-db.bat" >nul
copy "%ROOT%scripts\migrate-db.bat" "%BUNDLE_DIR%\scripts\migrate-db.bat" >nul
copy "%ROOT%scripts\set-backend-url.bat" "%BUNDLE_DIR%\scripts\set-backend-url.bat" >nul
copy "%ROOT%docs\INSTALLATION_GUIDE.md" "%BUNDLE_DIR%\docs\INSTALLATION_GUIDE.md" >nul
copy "%ROOT%docs\TROUBLESHOOTING.md" "%BUNDLE_DIR%\docs\TROUBLESHOOTING.md" >nul
copy "%ROOT%docs\CONFIGURATION.md" "%BUNDLE_DIR%\docs\CONFIGURATION.md" >nul

REM ============================================================
REM  Create ZIP
REM ============================================================
echo.
echo Creating ZIP archive...
cd /d "%BUILD_DIR%"
powershell -Command "Compress-Archive -Path '%BUNDLE_DIR%' -DestinationPath '%BUILD_DIR%\OtNetworkManager.zip' -Force"
if errorlevel 1 (echo ERROR: Failed to create ZIP & exit /b 1)

REM ============================================================
REM  Done
REM ============================================================
echo.
echo ============================================================
echo  BUILD COMPLETE
echo ============================================================
echo  Bundle: %BUILD_DIR%\OtNetworkManager.zip
echo.
for %%A in ("%BUILD_DIR%\OtNetworkManager.zip") do echo  Size: %%~zA bytes
echo.
echo  Next steps:
echo    1. Copy the ZIP to the target server
echo    2. Extract and run scripts\install.bat as Administrator
echo ============================================================

pause
cd /d "%ROOT%"
endlocal
