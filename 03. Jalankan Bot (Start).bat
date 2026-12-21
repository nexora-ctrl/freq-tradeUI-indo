@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   03. Jalankan Bot Freqtrade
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
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
exit /b 1

:check_running
"%DOCKER_BIN%" info --format "{{.ServerVersion}}" >nul 2>nul
if not errorlevel 1 goto :start_bot
echo [INFO] Menunggu layanan Docker merespons...
timeout /t 2 /nobreak >nul
"%DOCKER_BIN%" info --format "{{.ServerVersion}}" >nul
if not errorlevel 1 goto :start_bot
echo.
echo [GAGAL] Docker Desktop belum bisa diakses.
echo Buka aplikasi "Docker Desktop" terlebih dahulu sampai statusnya "Engine running" (hijau).
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
exit /b 1

:start_bot
if not exist ".env" copy ".env.example" ".env" >nul

if not exist "user_data\config.json" (
    echo [INFO] File pengaturan belum ditemukan. Menjalankan pengaturan awal...
    call "%~dp002. Setup Awal Freqtrade.bat"
    exit /b %errorlevel%
)

"%DOCKER_BIN%" compose up -d
if errorlevel 1 (
    echo [GAGAL] Gagal menjalankan bot Freqtrade.
    echo.
    echo Tekan tombol apa saja untuk menutup jendela ini...
    pause >nul
    exit /b 1
)

echo.
echo [OK] Freqtrade sudah berjalan di latar belakang (jendela ini boleh ditutup).
echo - Dashboard Indonesia : http://localhost:8086
echo - FreqUI Asli         : http://localhost:8085
echo - Pantau catatan bot  : 04. Lihat Log Bot.bat
echo - Hentikan bot        : 05. Hentikan Bot (Stop).bat
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
