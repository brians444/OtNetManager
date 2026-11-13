@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Instalador de Frontend
REM  Run as Administrator
REM ============================================================

net session >nul 2>&1
if errorlevel 1 (
    echo ERROR: Ejecutar como Administrador.
    pause & exit /b 1
)

echo ============================================================
echo  OT Network Manager - Instalador de Frontend
echo ============================================================
echo.

set "BUNDLE_DIR=%~dp0.."
set "INSTALL_DIR=C:\OtNetworkManager"
set /p "INSTALL_DIR=Directorio de instalacion [%INSTALL_DIR%]: "

if exist "%INSTALL_DIR%\app\frontend" (
    echo.
    echo ADVERTENCIA: Instalacion existente detectada en %INSTALL_DIR%
    set /p "OVERWRITE=Sobreescribir? (s/N): "
    if /i not "!OVERWRITE!"=="s" (echo Cancelado. & pause & exit /b 0)
)

echo.
echo Instalando frontend en: %INSTALL_DIR%
echo.

REM --- Pedir URL del backend ---
set "BACKEND_URL=http://localhost:8006"
set /p "BACKEND_URL=URL del backend API [%BACKEND_URL%]: "
echo.
echo Configurando frontend para: %BACKEND_URL%
echo.

REM ============================================================
REM  1. Copiar runtime Node.js
REM ============================================================
echo [1/4] Copiando runtime Node.js...
if not exist "%INSTALL_DIR%\runtime" mkdir "%INSTALL_DIR%\runtime"
xcopy "%BUNDLE_DIR%\runtime\nodejs\*" "%INSTALL_DIR%\runtime\nodejs\" /E /I /Q /Y >nul
if errorlevel 1 (echo ERROR: Fallo al copiar runtime & pause & exit /b 1)

REM ============================================================
REM  2. Copiar frontend
REM ============================================================
echo [2/4] Copiando aplicacion frontend...
if not exist "%INSTALL_DIR%\app" mkdir "%INSTALL_DIR%\app"
xcopy "%BUNDLE_DIR%\app\frontend\*" "%INSTALL_DIR%\app\frontend\" /E /I /Q /Y >nul
if errorlevel 1 (echo ERROR: Fallo al copiar frontend & pause & exit /b 1)

REM ============================================================
REM  3. Configurar URL del backend (reemplazar placeholder en JS)
REM ============================================================
echo [3/4] Configurando URL del backend en archivos JS...
powershell -Command "$p='http://BACKEND_URL_PLACEHOLDER'; $u='%BACKEND_URL%'; $files = Get-ChildItem -Path '%INSTALL_DIR%\app\frontend' -Recurse -Include '*.js' -ErrorAction SilentlyContinue | Where-Object { try { [IO.File]::ReadAllText($_.FullName).Contains($p) } catch { $false } }; $files | ForEach-Object { [IO.File]::WriteAllText($_.FullName, [IO.File]::ReadAllText($_.FullName).Replace($p, $u)) }; Write-Host \"  Archivos actualizados: $($files.Count)\""
if errorlevel 1 (echo ERROR: Fallo al configurar URL del backend & pause & exit /b 1)

REM ============================================================
REM  4. Copiar scripts de control
REM ============================================================
echo [4/4] Instalando scripts...
if not exist "%INSTALL_DIR%\logs" mkdir "%INSTALL_DIR%\logs"
for %%f in (start-frontend.bat stop-frontend.bat install-service-frontend.bat set-backend-url.bat) do (
    copy "%BUNDLE_DIR%\scripts\%%f" "%INSTALL_DIR%\%%f" >nul
)
echo %INSTALL_DIR%> "%INSTALL_DIR%\.installdir"

for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do (
    set "SERVER_IP=%%a"
    set "SERVER_IP=!SERVER_IP: =!"
    if not "!SERVER_IP!"=="127.0.0.1" if not defined DETECTED_IP set "DETECTED_IP=!SERVER_IP!"
)
if not defined DETECTED_IP set "DETECTED_IP=127.0.0.1"

echo.
echo ============================================================
echo  FRONTEND INSTALADO CORRECTAMENTE
echo ============================================================
echo.
echo  Directorio:  %INSTALL_DIR%
echo  IP servidor: %DETECTED_IP%
echo  Backend URL: %BACKEND_URL%
echo.
echo  Siguientes pasos:
echo    1. start-frontend.bat      - Iniciar frontend
echo       O install-service-frontend.bat para servicio Windows
echo    2. set-backend-url.bat     - Cambiar URL del backend si es necesario
echo.
echo  Acceso: http://%DETECTED_IP%:3000
echo ============================================================
echo.
pause

cd /d "%INSTALL_DIR%"
endlocal
