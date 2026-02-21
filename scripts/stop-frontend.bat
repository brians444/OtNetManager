@echo off
REM ============================================================
REM  OT Network Manager - Detener Frontend
REM ============================================================

echo Deteniendo frontend...
taskkill /FI "WINDOWTITLE eq OtNetworkManager-Frontend*" /F >nul 2>&1
for /f "tokens=2" %%p in ('wmic process where "ExecutablePath like '%%OtNetworkManager%%node%%'" get ProcessId /value 2^>nul ^| findstr ProcessId') do (
    taskkill /PID %%p /F >nul 2>&1
)
echo Frontend detenido.
