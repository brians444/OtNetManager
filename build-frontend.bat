@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Frontend Bundle Builder
REM  Produce: build\OtNetworkManager-Frontend.zip
REM  Embebe URL placeholder; la URL real se configura en
REM  install-frontend.bat sin necesidad de recompilar.
REM  Los downloads se cachean en build\downloads\
REM ============================================================

set "NODE_VERSION=20.11.1"
set "NODE_URL=https://nodejs.org/dist/v%NODE_VERSION%/node-v%NODE_VERSION%-win-x64.zip"
set "NSSM_VERSION=2.24"
set "NSSM_URL=https://nssm.cc/release/nssm-%NSSM_VERSION%.zip"

set "ROOT=%~dp0"
set "BUILD_DIR=%ROOT%build"
set "BUNDLE_DIR=%BUILD_DIR%\OtNetworkManager-Frontend"
set "RUNTIME_DIR=%BUNDLE_DIR%\runtime"
set "DOWNLOADS=%BUILD_DIR%\downloads"

echo ============================================================
echo  OT Network Manager - Frontend Bundle Builder
echo ============================================================
echo.

where npm >nul 2>&1 || (echo ERROR: npm no encontrado. Instala Node.js en esta maquina. & exit /b 1)
where powershell >nul 2>&1 || (echo ERROR: powershell no encontrado & exit /b 1)

REM --- URL placeholder (la URL real se configura en install-frontend.bat) ---
set "BACKEND_URL=http://BACKEND_URL_PLACEHOLDER"
echo Compilando con placeholder. La URL del backend se configura al instalar.
echo.

if exist "%BUNDLE_DIR%" (
    echo Cleaning previous frontend build...
    rmdir /s /q "%BUNDLE_DIR%"
)
mkdir "%BUNDLE_DIR%"
mkdir "%RUNTIME_DIR%\nodejs"
mkdir "%RUNTIME_DIR%\nssm"
mkdir "%BUNDLE_DIR%\app"
mkdir "%BUNDLE_DIR%\scripts"
mkdir "%BUNDLE_DIR%\docs"
if not exist "%DOWNLOADS%" mkdir "%DOWNLOADS%"

REM ============================================================
REM  1. Node.js portable
REM ============================================================
echo [1/3] Node.js %NODE_VERSION% portable...
if not exist "%DOWNLOADS%\nodejs.zip" (
    powershell -Command "Invoke-WebRequest -Uri '%NODE_URL%' -OutFile '%DOWNLOADS%\nodejs.zip'"
    if errorlevel 1 (echo ERROR: Failed to download Node.js & exit /b 1)
) else (echo    Usando cache.)

powershell -Command "Expand-Archive -Path '%DOWNLOADS%\nodejs.zip' -DestinationPath '%DOWNLOADS%\nodejs-temp' -Force"
for /d %%d in ("%DOWNLOADS%\nodejs-temp\node-*") do (
    xcopy "%%d\*" "%RUNTIME_DIR%\nodejs\" /E /I /Q /Y >nul
)

REM ============================================================
REM  1b. NSSM
REM ============================================================
if not exist "%DOWNLOADS%\nssm.zip" (
    powershell -Command "Invoke-WebRequest -Uri '%NSSM_URL%' -OutFile '%DOWNLOADS%\nssm.zip'"
    if errorlevel 1 (echo ERROR: Failed to download NSSM & exit /b 1)
) else (echo    NSSM - Usando cache.)
powershell -Command "Expand-Archive -Path '%DOWNLOADS%\nssm.zip' -DestinationPath '%DOWNLOADS%\nssm-temp' -Force"
copy "%DOWNLOADS%\nssm-temp\nssm-%NSSM_VERSION%\win64\nssm.exe" "%RUNTIME_DIR%\nssm\nssm.exe" >nul

REM ============================================================
REM  2. Build Next.js con la URL del backend
REM ============================================================
echo.
echo [2/3] Compilando frontend (Next.js standalone)...
cd /d "%ROOT%frontend"

echo NEXT_PUBLIC_API_URL=%BACKEND_URL%> .env.production.local

call npm install
if errorlevel 1 (echo ERROR: npm install fallo & del .env.production.local & exit /b 1)

call npm run build
if errorlevel 1 (echo ERROR: npm run build fallo & del .env.production.local & exit /b 1)

del .env.production.local >nul 2>&1

REM ============================================================
REM  3. Copiar build + scripts
REM ============================================================
echo.
echo [3/3] Copiando frontend standalone...
xcopy "%ROOT%frontend\.next\standalone\*" "%BUNDLE_DIR%\app\frontend\" /E /I /Q /Y >nul
if exist "%ROOT%frontend\.next\static" (
    xcopy "%ROOT%frontend\.next\static\*" "%BUNDLE_DIR%\app\frontend\.next\static\" /E /I /Q /Y >nul
)
if exist "%ROOT%frontend\public" (
    xcopy "%ROOT%frontend\public\*" "%BUNDLE_DIR%\app\frontend\public\" /E /I /Q /Y >nul
)

copy "%ROOT%scripts\install-frontend.bat"         "%BUNDLE_DIR%\scripts\install-frontend.bat"         >nul
copy "%ROOT%scripts\set-backend-url.bat"          "%BUNDLE_DIR%\scripts\set-backend-url.bat"          >nul
copy "%ROOT%scripts\start-frontend.bat"           "%BUNDLE_DIR%\scripts\start-frontend.bat"           >nul
copy "%ROOT%scripts\stop-frontend.bat"            "%BUNDLE_DIR%\scripts\stop-frontend.bat"            >nul
copy "%ROOT%scripts\install-service-frontend.bat" "%BUNDLE_DIR%\scripts\install-service-frontend.bat" >nul

copy "%ROOT%docs\INSTALLATION_GUIDE.txt" "%BUNDLE_DIR%\docs\INSTALLATION_GUIDE.txt" >nul 2>&1

REM --- Nota para el instalador ---
echo URL configurada en install-frontend.bat (no requiere recompilacion)> "%BUNDLE_DIR%\BUILD_INFO.txt"

REM ============================================================
REM  ZIP
REM ============================================================
echo.
echo Empaquetando ZIP...
if exist "%BUILD_DIR%\OtNetworkManager-Frontend.zip" del "%BUILD_DIR%\OtNetworkManager-Frontend.zip"
powershell -Command "Compress-Archive -Path '%BUNDLE_DIR%' -DestinationPath '%BUILD_DIR%\OtNetworkManager-Frontend.zip' -Force"
if errorlevel 1 (echo ERROR: Fallo al crear ZIP & exit /b 1)

echo.
echo ============================================================
echo  FRONTEND BUILD COMPLETE
echo ============================================================
echo  Bundle:      %BUILD_DIR%\OtNetworkManager-Frontend.zip
for %%A in ("%BUILD_DIR%\OtNetworkManager-Frontend.zip") do echo  Size:        %%~zA bytes
echo  Backend URL: configurar en install-frontend.bat al instalar
echo ============================================================

cd /d "%ROOT%"
endlocal
