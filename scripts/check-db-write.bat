@echo off
REM ============================================================
REM  OT Network Manager - Verifica que se pueda escribir la base SQLite
REM
REM  Uso: call check-db-write.bat "<carpeta del backend>"
REM  Devuelve errorlevel 1 si no hay permiso y el usuario elige no iniciar.
REM
REM  install.bat corre como Administrador, asi que la base queda a nombre de
REM  Administradores: una consola sin "Ejecutar como administrador" la ve de
REM  solo lectura y el backend falla al primer cambio ("attempt to write a
REM  readonly database"). El servicio (LocalSystem) no tiene este problema.
REM ============================================================
setlocal
set "BACKEND_DIR=%~1"
set "NO_WRITE="

REM SQLite necesita crear su archivo temporal (journal) junto a la base
set "WRITE_TEST=%BACKEND_DIR%\.write-test.tmp"
(echo.>"%WRITE_TEST%") 2>nul && (del "%WRITE_TEST%" >nul 2>&1) || set "NO_WRITE=%BACKEND_DIR%"

REM Abrir cada base en lectura/escritura sin modificarla
for %%d in ("%BACKEND_DIR%\*.db") do (
    powershell -NoProfile -Command "try { [IO.File]::Open('%%~fd', 'Open', 'ReadWrite', 'ReadWrite').Close() } catch { exit 1 }" >nul 2>&1 || set "NO_WRITE=%%~fd"
)

if not defined NO_WRITE (endlocal & exit /b 0)

echo.
echo ************************************************************
echo  AVISO: este usuario no puede escribir en la base de datos:
echo    %NO_WRITE%
echo.
echo  El backend iniciaria, pero fallaria al iniciar sesion o al
echo  guardar cambios ("attempt to write a readonly database").
echo.
echo  Soluciones (cualquiera):
echo    1. Usar el servicio:  net start OtNetworkManager-Backend
echo    2. Ejecutar este script con "Ejecutar como administrador"
echo    3. Dar permiso a este usuario (como Administrador):
echo       icacls "%BACKEND_DIR%" /grant "%USERDOMAIN%\%USERNAME%":(OI)(CI)M
echo       attrib -R "%BACKEND_DIR%\*.db"
echo ************************************************************
echo.
choice /C SN /M "Iniciar el backend de todas formas"
if errorlevel 2 (endlocal & exit /b 1)
endlocal & exit /b 0
