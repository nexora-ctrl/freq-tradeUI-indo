@echo off
setlocal
cd /d "%~dp0"

set "DOCKER_BIN="
set "DOCKER_DIR=%ProgramFiles%\Docker\Docker\resources\bin"
if exist "%DOCKER_DIR%\docker.exe" set "DOCKER_BIN=%DOCKER_DIR%\docker.exe"
if exist "%DOCKER_DIR%\docker.exe" set "PATH=%DOCKER_DIR%;%PATH%"
if defined DOCKER_BIN goto :run
for /f "delims=" %%i in ('where docker.exe 2^>nul') do if not defined DOCKER_BIN set "DOCKER_BIN=%%i"
if defined DOCKER_BIN goto :run
echo [GAGAL] docker.exe belum ditemukan.
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
exit /b 1

:run
echo ==================================================
echo   04. Lihat Catatan (Log) Bot Freqtrade
echo   Tekan Ctrl+C untuk keluar (bot tetap berjalan)
echo ==================================================
echo.
"%DOCKER_BIN%" compose logs -f --tail 100
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
