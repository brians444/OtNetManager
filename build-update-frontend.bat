@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Fast Frontend Update
REM  Recompila el frontend y repaqueta. No re-descarga Node.js.
REM  Requiere que build-frontend.bat haya corrido al menos una vez.
REM ============================================================

set "ROOT=%~dp0"
set "BUILD_DIR=%ROOT%build"
set "BUNDLE_DIR=%BUILD_DIR%\OtNetworkManager-Frontend"
set "RUNTIME_DIR=%BUNDLE_DIR%\runtime"

echo ============================================================
echo  OT Network Manager - Fast Frontend Update
echo ============================================================
echo.

if not exist "%RUNTIME_DIR%\nodejs\node.exe" (
    echo ERROR: No se encontro runtime en %BUNDLE_DIR%
    echo Ejecuta build-frontend.bat primero.
    pause & exit /b 1
)

where npm >nul 2>&1 || (echo ERROR: npm no encontrado en esta maquina & exit /b 1)

REM Leer URL anterior del BUILD_INFO.txt si existe
set "BACKEND_URL=http://localhost:8006"
if exist "%BUNDLE_DIR%\BUILD_INFO.txt" (
    for /f "tokens=2 delims==" %%i in ('findstr "NEXT_PUBLIC_API_URL" "%BUNDLE_DIR%\BUILD_INFO.txt"') do set "BACKEND_URL=%%i"
)

set /p "BACKEND_URL=URL del backend API [%BACKEND_URL%]: "
echo.
echo Compilando frontend con: %BACKEND_URL%
echo.

REM ============================================================
REM  1. Recompilar frontend
REM ============================================================
echo [1/2] Compilando frontend (Next.js standalone)...
cd /d "%ROOT%frontend"

echo NEXT_PUBLIC_API_URL=%BACKEND_URL%> .env.production.local

call npm run build
if errorlevel 1 (echo ERROR: npm run build fallo & del .env.production.local & exit /b 1)

del .env.production.local >nul 2>&1

REM ============================================================
REM  2. Actualizar bundle + scripts
REM ============================================================
echo [2/2] Actualizando bundle...

REM Limpiar app frontend anterior
if exist "%BUNDLE_DIR%\app\frontend" rmdir /s /q "%BUNDLE_DIR%\app\frontend"
mkdir "%BUNDLE_DIR%\app\frontend"

xcopy "%ROOT%frontend\.next\standalone\*" "%BUNDLE_DIR%\app\frontend\" /E /I /Q /Y >nul
if exist "%ROOT%frontend\.next\static" (
    xcopy "%ROOT%frontend\.next\static\*" "%BUNDLE_DIR%\app\frontend\.next\static\" /E /I /Q /Y >nul
)
if exist "%ROOT%frontend\public" (
    xcopy "%ROOT%frontend\public\*" "%BUNDLE_DIR%\app\frontend\public\" /E /I /Q /Y >nul
)

copy "%ROOT%scripts\install-frontend.bat"         "%BUNDLE_DIR%\scripts\install-frontend.bat"         >nul
copy "%ROOT%scripts\start-frontend.bat"           "%BUNDLE_DIR%\scripts\start-frontend.bat"           >nul
copy "%ROOT%scripts\stop-frontend.bat"            "%BUNDLE_DIR%\scripts\stop-frontend.bat"            >nul
copy "%ROOT%scripts\install-service-frontend.bat" "%BUNDLE_DIR%\scripts\install-service-frontend.bat" >nul

echo NEXT_PUBLIC_API_URL=%BACKEND_URL%> "%BUNDLE_DIR%\BUILD_INFO.txt"

REM Reempaquetar ZIP
if exist "%BUILD_DIR%\OtNetworkManager-Frontend.zip" del "%BUILD_DIR%\OtNetworkManager-Frontend.zip"
powershell -Command "Compress-Archive -Path '%BUNDLE_DIR%' -DestinationPath '%BUILD_DIR%\OtNetworkManager-Frontend.zip' -Force"
if errorlevel 1 (echo ERROR: Fallo al crear ZIP & exit /b 1)

echo.
echo ============================================================
echo  FRONTEND UPDATE COMPLETE
echo ============================================================
echo  Bundle:      %BUILD_DIR%\OtNetworkManager-Frontend.zip
for %%A in ("%BUILD_DIR%\OtNetworkManager-Frontend.zip") do echo  Size:        %%~zA bytes
echo  Backend URL: %BACKEND_URL%
echo ============================================================

cd /d "%ROOT%"
endlocal
