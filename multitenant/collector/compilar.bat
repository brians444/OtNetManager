@echo off
REM Genera los dos ejecutables en dist\:
REM   collector.exe             Windows 10 / Server 2016 o superior
REM   collector-server2012.exe  Server 2012 / 2012 R2
setlocal
cd /d "%~dp0"

cargo build --release --locked --target x86_64-pc-windows-msvc || exit /b 1

REM Rust no distribuye la biblioteca estandar para este target: se compila aca.
REM -Z exige un compilador nightly; RUSTC_BOOTSTRAP lo habilita en la version
REM estable fijada en rust-toolchain.toml, asi los dos usan el mismo compilador.
set RUSTC_BOOTSTRAP=1
cargo build --release --locked --target x86_64-win7-windows-msvc -Z build-std=std,panic_abort --target-dir target\legado || exit /b 1

if not exist dist mkdir dist
copy /y target\x86_64-pc-windows-msvc\release\collector.exe dist\collector.exe >nul || exit /b 1
copy /y target\legado\x86_64-win7-windows-msvc\release\collector.exe dist\collector-server2012.exe >nul || exit /b 1
echo Listo: dist\collector.exe y dist\collector-server2012.exe
