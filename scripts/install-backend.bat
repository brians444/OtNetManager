@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Instalador de Backend
REM  Run as Administrator
REM ============================================================

net session >nul 2>&1
if errorlevel 1 (
    echo ERROR: Ejecutar como Administrador.
    pause & exit /b 1
)

echo ============================================================
echo  OT Network Manager - Instalador de Backend
echo ============================================================
echo.

set "BUNDLE_DIR=%~dp0.."
set "INSTALL_DIR=C:\OtNetworkManager"
set /p "INSTALL_DIR=Directorio de instalacion [%INSTALL_DIR%]: "

if exist "%INSTALL_DIR%\app\backend" (
    echo.
    echo ADVERTENCIA: Instalacion existente detectada en %INSTALL_DIR%
    set /p "OVERWRITE=Sobreescribir? (s/N): "
    if /i not "!OVERWRITE!"=="s" (echo Cancelado. & pause & exit /b 0)
)

echo.
echo Instalando backend en: %INSTALL_DIR%
echo.

REM ============================================================
REM  1. Copiar runtime Python
REM ============================================================
echo [1/5] Copiando runtime Python...
if not exist "%INSTALL_DIR%\runtime" mkdir "%INSTALL_DIR%\runtime"
xcopy "%BUNDLE_DIR%\runtime\python\*"        "%INSTALL_DIR%\runtime\python\"        /E /I /Q /Y >nul
xcopy "%BUNDLE_DIR%\runtime\python-wheels\*" "%INSTALL_DIR%\runtime\python-wheels\" /E /I /Q /Y >nul
if errorlevel 1 (echo ERROR: Fallo al copiar runtime & pause & exit /b 1)

REM ============================================================
REM  2. Copiar backend
REM ============================================================
echo [2/5] Copiando aplicacion backend...
if not exist "%INSTALL_DIR%\app" mkdir "%INSTALL_DIR%\app"
xcopy "%BUNDLE_DIR%\app\backend\*" "%INSTALL_DIR%\app\backend\" /E /I /Q /Y >nul
if errorlevel 1 (echo ERROR: Fallo al copiar aplicacion & pause & exit /b 1)

REM ============================================================
REM  3. Instalar dependencias Python
REM ============================================================
echo [3/5] Instalando dependencias Python (offline)...
set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "WHEELS=%INSTALL_DIR%\runtime\python-wheels"

"%PYTHON%" -m pip install --no-index --find-links="%WHEELS%" -r "%INSTALL_DIR%\app\backend\requirements.txt" -c "%INSTALL_DIR%\app\backend\constraints.txt" --no-warn-script-location
if errorlevel 1 (echo ERROR: Fallo instalar dependencias & pause & exit /b 1)

REM ============================================================
REM  4. Generar config.yaml con secretos aleatorios
REM ============================================================
echo [4/5] Generando configuracion...

set "CONFIG_FILE=%INSTALL_DIR%\app\backend\config.yaml"
REM En una actualizacion se conserva: trae la clave con la que estan cifradas
REM las credenciales de los equipos. Generar una nueva las haria ilegibles.
if exist "%CONFIG_FILE%" (
    echo    config.yaml existente conservado ^(secretos y clave de cifrado^).
    goto :config_done
)

for /f "delims=" %%i in ('powershell -Command "[guid]::NewGuid().ToString(\"N\")+[guid]::NewGuid().ToString(\"N\")"') do set "JWT_SECRET=%%i"
REM RandomNumberGenerator::Create().GetBytes funciona en Windows PowerShell 5.1
REM (::Fill no existe ahi y dejaba una clave fija de 32 bytes en cero).
for /f "delims=" %%i in ('powershell -NoProfile -Command "$ErrorActionPreference='Stop'; $b=[byte[]]::new(32); [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); [Convert]::ToBase64String($b)"') do set "ENCRYPTION_KEY=%%i"
if not defined ENCRYPTION_KEY (echo ERROR: Could not generate the encryption key. & pause & exit /b 1)
if "%ENCRYPTION_KEY%"=="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=" (echo ERROR: Generated encryption key is not random. & pause & exit /b 1)

for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do (
    set "SERVER_IP=%%a"
    set "SERVER_IP=!SERVER_IP: =!"
    if not "!SERVER_IP!"=="127.0.0.1" if not defined DETECTED_IP set "DETECTED_IP=!SERVER_IP!"
)
if not defined DETECTED_IP set "DETECTED_IP=127.0.0.1"

REM Pedir la URL del frontend para CORS
set "FRONTEND_URL=http://%DETECTED_IP%:3000"
set /p "FRONTEND_URL=URL del servidor frontend para CORS [%FRONTEND_URL%]: "

(
echo database:
echo   type: sqlite
echo   host: localhost
echo   port: 5432
echo   user: postgres
echo   password: ""
echo   name: ipcontroller
echo.
echo security:
echo   jwt:
echo     secret_key: "%JWT_SECRET%"
echo     algorithm: "HS256"
echo     access_token_expire_minutes: 15
echo     refresh_token_expire_days: 7
echo   encryption:
echo     key: "%ENCRYPTION_KEY%"
echo.
echo server:
echo   host: 0.0.0.0
echo   port: 8006
echo   ssl_keyfile: ""
echo   ssl_certfile: ""
echo   cors_origins:
echo     - "%FRONTEND_URL%"
echo     - "http://localhost:3000"
echo.
echo rate_limit:
echo   requests_per_minute: 100
) > "%CONFIG_FILE%"

:config_done

echo    IP detectada: %DETECTED_IP%
echo    CORS origin:  %FRONTEND_URL%

REM ============================================================
REM  5. Copiar scripts de control
REM ============================================================
echo [5/5] Instalando scripts...
if not exist "%INSTALL_DIR%\logs" mkdir "%INSTALL_DIR%\logs"
for %%f in (start-backend.bat stop-backend.bat install-service-backend.bat create-admin.bat reset-2fa.bat init-db.bat migrate-db.bat) do (
    copy "%BUNDLE_DIR%\scripts\%%f" "%INSTALL_DIR%\%%f" >nul
)
if exist "%BUNDLE_DIR%\docs" (
    if not exist "%INSTALL_DIR%\docs" mkdir "%INSTALL_DIR%\docs"
    xcopy "%BUNDLE_DIR%\docs\*" "%INSTALL_DIR%\docs\" /E /I /Q /Y >nul
)
echo %INSTALL_DIR%> "%INSTALL_DIR%\.installdir"

echo.
echo ============================================================
echo  BACKEND INSTALADO CORRECTAMENTE
echo ============================================================
echo.
echo  Directorio:  %INSTALL_DIR%
echo  IP servidor: %DETECTED_IP%
echo.
echo  Siguientes pasos:
echo    1. init-db.bat         - Crear base de datos
echo    2. create-admin.bat    - Crear usuario admin
echo    3. start-backend.bat   - Iniciar backend
echo       O install-service-backend.bat para servicio Windows
echo.
echo  API: http://%DETECTED_IP%:8006
echo  Docs: http://%DETECTED_IP%:8006/api/docs
echo ============================================================
echo.
pause

cd /d "%INSTALL_DIR%"
endlocal
