@echo off
setlocal enabledelayedexpansion

REM ============================================================
REM  OT Network Manager - Cambiar URL del Backend
REM  Reemplaza la URL del backend en los archivos JS instalados.
REM  No requiere el bundle original ni recompilar.
REM ============================================================

echo ============================================================
echo  OT Network Manager - Cambiar URL del Backend
echo ============================================================
echo.
echo  Usar cuando el frontend apunta a una URL incorrecta.
echo  La URL actual se ve en la pagina de login del frontend.
echo  IMPORTANTE: La URL debe empezar con http:// o https://
echo.

set "INSTALL_DIR=C:\OtNetworkManager"
set /p "INSTALL_DIR=Directorio de instalacion [%INSTALL_DIR%]: "

if not exist "%INSTALL_DIR%\app\frontend" (
    echo.
    echo ERROR: No se encontro frontend en %INSTALL_DIR%\app\frontend
    pause & exit /b 1
)

set "RUNTIME_CFG=%INSTALL_DIR%\app\frontend\public\runtime-config.js"

echo.
set "NEW_URL=https://192.168.1.10:8006"
set /p "NEW_URL=Nueva URL del backend [%NEW_URL%]: "
if "!NEW_URL!"=="" (
    echo ERROR: Debes ingresar la nueva URL.
    pause & exit /b 1
)

echo.
echo  Escribiendo %RUNTIME_CFG%
echo    apiUrl: %NEW_URL%
echo.

REM runtime-config.js se sirve sin cache: el cambio aplica al recargar la
REM pagina, sin reiniciar el frontend ni limpiar la cache del navegador.
powershell -Command ^
  "$js = \"window.__RUNTIME_CONFIG__ = {`n  apiUrl: \"\"%NEW_URL%\"\",`n};`n\";" ^
  "[IO.File]::WriteAllText('%RUNTIME_CFG%', $js)"

if errorlevel 1 (
    echo ERROR: No se pudo escribir runtime-config.js.
    pause & exit /b 1
)

echo.
echo ============================================================
echo  HECHO - Recarga la pagina en el navegador (F5)
echo ============================================================
echo.
pause

endlocal
