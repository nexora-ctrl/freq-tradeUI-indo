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
echo   07. Perbarui (Update) Freqtrade ^& Dashboard
echo ==================================================
echo.
echo [1/2] Mengunduh versi terbaru...
"%DOCKER_BIN%" compose pull
if errorlevel 1 (
    echo [GAGAL] Tidak bisa mengunduh versi terbaru. Pastikan internet aktif.
    echo.
    echo Tekan tombol apa saja untuk menutup jendela ini...
    pause >nul
    exit /b 1
)

echo [2/2] Memulai ulang layanan dengan versi terbaru...
"%DOCKER_BIN%" compose up -d
if errorlevel 1 (
    echo [GAGAL] Gagal memulai ulang layanan.
    echo.
    echo Tekan tombol apa saja untuk menutup jendela ini...
    pause >nul
    exit /b 1
)

echo.
echo [SELESAI] Freqtrade ^& Dashboard sudah diperbarui tanpa menghapus data user_data.
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
