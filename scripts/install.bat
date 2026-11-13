@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Offline Installer
REM  Run as Administrator on the target server (NO internet needed)
REM ============================================================

REM --- Check admin privileges ---
net session >nul 2>&1
if errorlevel 1 (
    echo ERROR: This script must be run as Administrator.
    echo Right-click and select "Run as administrator".
    pause
    exit /b 1
)

echo ============================================================
echo  OT Network Manager - Offline Installer
echo ============================================================
echo.

REM --- Get bundle root (where this script lives) ---
set "BUNDLE_DIR=%~dp0.."

REM --- Ask for install directory ---
set "INSTALL_DIR=C:\OtNetworkManager"
set /p "INSTALL_DIR=Install directory [%INSTALL_DIR%]: "

if exist "%INSTALL_DIR%\app\backend" (
    echo.
    echo WARNING: Existing installation detected at %INSTALL_DIR%
    set /p "OVERWRITE=Overwrite? (y/N): "
    if /i not "!OVERWRITE!"=="y" (
        echo Installation cancelled.
        pause
        exit /b 0
    )
)

echo.
echo Installing to: %INSTALL_DIR%
echo.

REM ============================================================
REM  1. Copy runtime
REM ============================================================
echo [1/8] Copying runtime files...
if not exist "%INSTALL_DIR%\runtime" mkdir "%INSTALL_DIR%\runtime"
xcopy "%BUNDLE_DIR%\runtime\*" "%INSTALL_DIR%\runtime\" /E /I /Q /Y >nul
if errorlevel 1 (echo ERROR: Failed to copy runtime files & pause & exit /b 1)

REM ============================================================
REM  2. Copy application
REM ============================================================
echo [2/8] Copying application files...
if not exist "%INSTALL_DIR%\app" mkdir "%INSTALL_DIR%\app"
xcopy "%BUNDLE_DIR%\app\*" "%INSTALL_DIR%\app\" /E /I /Q /Y >nul
if errorlevel 1 (echo ERROR: Failed to copy application files & pause & exit /b 1)

REM ============================================================
REM  3. Install Python dependencies from wheels
REM ============================================================
echo [3/8] Installing Python dependencies (offline)...
set "PYTHON=%INSTALL_DIR%\runtime\python\python.exe"
set "WHEELS=%INSTALL_DIR%\runtime\python-wheels"

"%PYTHON%" -m pip install --no-index --find-links="%WHEELS%" -r "%INSTALL_DIR%\app\backend\requirements.txt" --no-warn-script-location
if errorlevel 1 (
    echo ERROR: Failed to install Python dependencies.
    echo Check that all wheels are present in runtime\python-wheels\
    pause
    exit /b 1
)

REM ============================================================
REM  4. Generate config.yaml with random secrets
REM ============================================================
echo [4/8] Generating configuration...

REM Generate random keys using PowerShell
for /f "delims=" %%i in ('powershell -Command "[guid]::NewGuid().ToString('N')+[guid]::NewGuid().ToString('N')"') do set "JWT_SECRET=%%i"
for /f "delims=" %%i in ('powershell -Command "$b=[byte[]]::new(32);[Security.Cryptography.RandomNumberGenerator]::Fill($b);[Convert]::ToBase64String($b)"') do set "ENCRYPTION_KEY=%%i"

REM Detect server IP
for /f "tokens=2 delims=:" %%a in ('ipconfig ^| findstr /c:"IPv4"') do (
    set "SERVER_IP=%%a"
    set "SERVER_IP=!SERVER_IP: =!"
    REM Take the first non-loopback IP found
    if not "!SERVER_IP!"=="127.0.0.1" if not defined DETECTED_IP set "DETECTED_IP=!SERVER_IP!"
)
if not defined DETECTED_IP set "DETECTED_IP=127.0.0.1"

set "CONFIG_FILE=%INSTALL_DIR%\app\backend\config.yaml"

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
echo     - "http://localhost:3000"
echo     - "http://127.0.0.1:3000"
echo     - "http://%DETECTED_IP%:3000"
echo.
echo rate_limit:
echo   requests_per_minute: 100
) > "%CONFIG_FILE%"

echo    Server IP detected: %DETECTED_IP%

REM ============================================================
REM  5. Run database migrations
REM ============================================================
echo [5/8] Running database migrations...
cd /d "%INSTALL_DIR%\app\backend"
"%PYTHON%" -m alembic upgrade head
if errorlevel 1 (
    echo ERROR: Database migration failed.
    pause
    exit /b 1
)

REM ============================================================
REM  6. Generate SSL certificate
REM ============================================================
echo [6/8] Generating self-signed SSL certificate...
set "BACKEND_DIR=%INSTALL_DIR%\app\backend"
set "SCHEME=http"
"%PYTHON%" "%BACKEND_DIR%\generate_cert.py"
if errorlevel 1 (
    echo WARNING: SSL certificate generation failed. HTTPS will not be available.
) else (
    REM Patch config.yaml with absolute SSL paths
    set "SSL_KEY=%BACKEND_DIR%\ssl\server.key"
    set "SSL_CERT=%BACKEND_DIR%\ssl\server.crt"
    powershell -Command ^
      "$f='%CONFIG_FILE%'; $c=Get-Content $f -Raw; " ^
      "$c=$c -replace 'ssl_keyfile: \"\"','ssl_keyfile: \"%SSL_KEY:\=\\%\"'; " ^
      "$c=$c -replace 'ssl_certfile: \"\"','ssl_certfile: \"%SSL_CERT:\=\\%\"'; " ^
      "Set-Content $f $c"
    REM Add HTTPS origins if not present
    powershell -Command ^
      "$f='%CONFIG_FILE%'; $c=Get-Content $f -Raw; " ^
      "if ($c -notmatch 'https://localhost:3000') { " ^
      "$c=$c -replace '(cors_origins:.*?)(- \"http://localhost:3000\")',\"`$1`$2`n    - \"\"https://localhost:3000\"\"\"; " ^
      "Set-Content $f $c }"
    set "SCHEME=https"
    echo    SSL certificate ready. Backend will start with HTTPS.
)

REM ============================================================
REM  7. Configure backend URL in the frontend build
REM ============================================================
echo [7/8] Configuring backend URL in frontend...
set "BACKEND_URL=%SCHEME%://%DETECTED_IP%:8006"
powershell -Command ^
  "$p='http://BACKEND_URL_PLACEHOLDER'; $u='%BACKEND_URL%'; " ^
  "$files = Get-ChildItem -Path '%INSTALL_DIR%\app\frontend' -Recurse -Include '*.js' -ErrorAction SilentlyContinue | Where-Object { try { [IO.File]::ReadAllText($_.FullName).Contains($p) } catch { $false } }; " ^
  "$files | ForEach-Object { [IO.File]::WriteAllText($_.FullName, [IO.File]::ReadAllText($_.FullName).Replace($p, $u)) }; " ^
  "Write-Host \"   Backend URL: $u ($($files.Count) archivo(s) actualizados)\""
if errorlevel 1 (
    echo WARNING: No se pudo configurar la URL del backend en el frontend.
    echo    Usa scripts\set-backend-url.bat para corregirlo manualmente.
)

REM ============================================================
REM  8. Copy control scripts
REM ============================================================
echo [8/8] Installing control scripts...
if not exist "%INSTALL_DIR%\logs" mkdir "%INSTALL_DIR%\logs"

REM Copy scripts to install root, replacing INSTALL_DIR placeholder
for %%f in (start.bat stop.bat install-service.bat uninstall-service.bat create-admin.bat set-backend-url.bat) do (
    copy "%BUNDLE_DIR%\scripts\%%f" "%INSTALL_DIR%\%%f" >nul
)

REM Copy documentation
if not exist "%INSTALL_DIR%\docs" mkdir "%INSTALL_DIR%\docs"
xcopy "%BUNDLE_DIR%\docs\*" "%INSTALL_DIR%\docs\" /E /I /Q /Y >nul

REM Write INSTALL_DIR to a config file so scripts know where they are
echo %INSTALL_DIR%> "%INSTALL_DIR%\.installdir"

REM ============================================================
REM  Done
REM ============================================================
echo.
echo ============================================================
echo  INSTALLATION COMPLETE
echo ============================================================
echo.
echo  Installed to: %INSTALL_DIR%
echo  Server IP:    %DETECTED_IP%
echo  Backend URL:  %BACKEND_URL%  (configurado en el frontend)
echo.
echo  Next steps:
echo    1. Run create-admin.bat to create an admin user
echo    2. Run start.bat to start the application
echo       OR install-service.bat to run as Windows services
echo.
echo  Access the application at:
echo    http://%DETECTED_IP%:3000
echo    http://localhost:3000
echo.
echo  API:
echo    %BACKEND_URL%/api/docs
echo.
echo  Si despues cambias de servidor/IP, usa set-backend-url.bat
echo  para apuntar el frontend al backend correcto sin reinstalar.
echo.
echo  See docs\INSTALLATION_GUIDE.txt for more information.
echo ============================================================
echo.
pause

cd /d "%INSTALL_DIR%"
endlocal
