@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   02. Setup Awal Freqtrade (Docker)
echo ==================================================
echo.

:: Cari docker.exe secara eksplisit (aman meskipun PATH belum refresh)
set "DOCKER_BIN="
set "DOCKER_DIR=%ProgramFiles%\Docker\Docker\resources\bin"
if exist "%DOCKER_DIR%\docker.exe" set "DOCKER_BIN=%DOCKER_DIR%\docker.exe"
if exist "%DOCKER_DIR%\docker.exe" set "PATH=%DOCKER_DIR%;%PATH%"
if defined DOCKER_BIN goto :check_running
for /f "delims=" %%i in ('where docker.exe 2^>nul') do if not defined DOCKER_BIN set "DOCKER_BIN=%%i"
if defined DOCKER_BIN goto :check_running

echo [ERROR] docker.exe belum ditemukan.
echo Jalankan dulu: 01. Install WSL2 dan Docker (Run as Admin).bat
echo lalu restart PC Anda.
pause
exit /b 1

:check_running
"%DOCKER_BIN%" info --format "{{.ServerVersion}}" >nul 2>nul
if not errorlevel 1 goto :start_setup
echo [INFO] Menunggu Docker Engine merespons...
timeout /t 2 /nobreak >nul
"%DOCKER_BIN%" info --format "{{.ServerVersion}}" >nul
if not errorlevel 1 goto :start_setup
echo.
echo [ERROR] Docker Desktop belum bisa diakses.
echo Pastikan aplikasi "Docker Desktop" sudah terbuka dan berstatus "Engine running".
pause
exit /b 1

:start_setup
if not exist ".env" (
    copy ".env.example" ".env" >nul
    echo [OK] File .env dibuat dari .env.example
)

echo [1/3] Mengunduh image Freqtrade...
"%DOCKER_BIN%" compose pull
if errorlevel 1 (
    echo [ERROR] Gagal mengunduh image Docker.
    pause
    exit /b 1
)

echo [2/3] Membuat struktur folder user_data...
if not exist "user_data\strategies" (
    "%DOCKER_BIN%" compose run --rm freqtrade create-userdir --userdir user_data
) else (
    echo [INFO] Folder user_data sudah ada, melewati create-userdir.
)

echo [3/3] Mengecek konfigurasi user_data\config.json...
if not exist "user_data\config.json" (
    echo Membuat config.json baru...
    echo [TIPS] Disarankan pilih dry_run = yes untuk simulasi terlebih dahulu.
    "%DOCKER_BIN%" compose run --rm freqtrade new-config --config user_data/config.json
) else (
    echo [INFO] user_data\config.json sudah ada, melewati pembuatan config baru.
)

echo.
echo [SELESAI] Setup berhasil!
echo Lanjut jalankan file: 03. Jalankan Bot (Start).bat
pause
