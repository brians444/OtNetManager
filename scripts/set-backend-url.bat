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

echo.
set "OLD_URL="
set /p "OLD_URL=URL actual incorrecta (ej: https://192.168.1.10:8006): "
if "!OLD_URL!"=="" (
    echo ERROR: Debes ingresar la URL actual.
    pause & exit /b 1
)

set "NEW_URL=http://192.168.1.10:8006"
set /p "NEW_URL=Nueva URL correcta [%NEW_URL%]: "
if "!NEW_URL!"=="" (
    echo ERROR: Debes ingresar la nueva URL.
    pause & exit /b 1
)

echo.
echo  Reemplazando en archivos JS instalados:
echo    DE: %OLD_URL%
echo    A:  %NEW_URL%
echo.

powershell -Command ^
  "$old='%OLD_URL%'; $new='%NEW_URL%';" ^
  "$files = Get-ChildItem -Path '%INSTALL_DIR%\app\frontend' -Recurse -Include '*.js' -ErrorAction SilentlyContinue" ^
  "  | Where-Object { try { [IO.File]::ReadAllText($_.FullName).Contains($old) } catch { $false } };" ^
  "$files | ForEach-Object { [IO.File]::WriteAllText($_.FullName, [IO.File]::ReadAllText($_.FullName).Replace($old, $new)) };" ^
  "if ($files.Count -gt 0) {" ^
  "  Write-Host \"  OK - $($files.Count) archivo(s) actualizados.\"" ^
  "} else {" ^
  "  Write-Host '  ADVERTENCIA: No se encontro la URL en ningun archivo JS.';" ^
  "  Write-Host '  Verifica que la URL actual sea exactamente la que aparece en el login.';" ^
  "}"

if errorlevel 1 (
    echo ERROR: Fallo al reemplazar la URL.
    pause & exit /b 1
)

echo.
echo ============================================================
echo  HECHO - Reinicia el frontend para aplicar los cambios
echo ============================================================
echo.
echo  Si inicia manualmente:
echo    stop-frontend.bat
echo    start-frontend.bat
echo.
echo  Si usa servicio Windows:
echo    net stop OtNetworkManagerFrontend
echo    net start OtNetworkManagerFrontend
echo.
pause

endlocal
