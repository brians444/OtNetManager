@echo off
REM ============================================================
REM  OT Network Manager - Detener Backend
REM ============================================================

echo Deteniendo backend...
taskkill /FI "WINDOWTITLE eq OtNetworkManager-Backend*" /F >nul 2>&1
for /f "tokens=2" %%p in ('wmic process where "ExecutablePath like '%%OtNetworkManager%%python%%'" get ProcessId /value 2^>nul ^| findstr ProcessId') do (
    taskkill /PID %%p /F >nul 2>&1
)
echo Backend detenido.
