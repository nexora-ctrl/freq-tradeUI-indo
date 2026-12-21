@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   02. Pengaturan Awal Freqtrade (Docker)
echo ==================================================
echo.

:: Cari docker.exe secara langsung (aman meskipun PATH belum diperbarui)
set "DOCKER_BIN="
set "DOCKER_DIR=%ProgramFiles%\Docker\Docker\resources\bin"
if exist "%DOCKER_DIR%\docker.exe" set "DOCKER_BIN=%DOCKER_DIR%\docker.exe"
if exist "%DOCKER_DIR%\docker.exe" set "PATH=%DOCKER_DIR%;%PATH%"
if defined DOCKER_BIN goto :check_running
for /f "delims=" %%i in ('where docker.exe 2^>nul') do if not defined DOCKER_BIN set "DOCKER_BIN=%%i"
if defined DOCKER_BIN goto :check_running

echo [GAGAL] docker.exe belum ditemukan.
echo Jalankan dulu: 01. Install WSL2 dan Docker (Run as Admin).bat
echo lalu restart PC Anda.
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
exit /b 1

:check_running
"%DOCKER_BIN%" info --format "{{.ServerVersion}}" >nul 2>nul
if not errorlevel 1 goto :start_setup
echo [INFO] Menunggu layanan Docker merespons...
timeout /t 2 /nobreak >nul
"%DOCKER_BIN%" info --format "{{.ServerVersion}}" >nul
if not errorlevel 1 goto :start_setup
echo.
echo [GAGAL] Docker Desktop belum bisa diakses.
echo Pastikan aplikasi "Docker Desktop" sudah terbuka dan berstatus "Engine running" (hijau).
echo Jika sudah berjalan tapi tetap gagal, coba restart PC sekali.
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
exit /b 1

:start_setup
if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [OK] File .env dibuat dari contoh .env.example
)

echo [1/3] Mengunduh komponen (image) Freqtrade...
"%DOCKER_BIN%" compose pull
if errorlevel 1 (
    echo [GAGAL] Gagal mengunduh komponen Docker. Pastikan internet aktif.
    echo.
    echo Tekan tombol apa saja untuk menutup jendela ini...
    pause >nul
    exit /b 1
)

echo [2/3] Membuat folder data pengguna (user_data)...
if not exist "user_data\strategies" (
    "%DOCKER_BIN%" compose run --rm freqtrade create-userdir --userdir user_data
) else (
    echo [INFO] Folder user_data sudah ada, dilewati.
)

echo [3/3] Mengecek file pengaturan user_data\config.json...
if not exist "user_data\config.json" (
    echo Membuat config.json baru...
    echo [SARAN] Pilih mode simulasi (dry_run = Yes) terlebih dahulu agar aman.
    "%DOCKER_BIN%" compose run --rm freqtrade new-config --config user_data/config.json
) else (
    echo [INFO] user_data\config.json sudah ada, dilewati.
)

echo.
echo [SELESAI] Pengaturan awal berhasil!
echo Lanjut jalankan file: 03. Jalankan Bot (Start).bat
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
