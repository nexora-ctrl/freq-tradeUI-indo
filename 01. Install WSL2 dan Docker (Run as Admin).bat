@echo off
setlocal

echo ==================================================
echo   01. Install WSL 2 dan Docker Desktop (Windows)
echo ==================================================
echo.

set "NEED_WSL=1"
set "NEED_DOCKER=1"

:: Cek WSL 2
wsl --status >nul 2>&1
if not errorlevel 1 (
    set "NEED_WSL=0"
    echo [OK] WSL 2 sudah terinstal, melewati.
) else (
    echo [PERLU] WSL 2 belum terinstal.
)

:: Cek Docker Desktop (PATH atau lokasi instalasi umum)
where docker >nul 2>&1
if not errorlevel 1 set "NEED_DOCKER=0"
if exist "%ProgramFiles%\Docker\Docker\Docker Desktop.exe" set "NEED_DOCKER=0"
if exist "%LocalAppData%\Programs\Docker\Docker\Docker Desktop.exe" set "NEED_DOCKER=0"

if "%NEED_DOCKER%"=="0" (
    echo [OK] Docker Desktop sudah terinstal, melewati.
) else (
    echo [PERLU] Docker Desktop belum terinstal.
)
echo.

:: Jika keduanya sudah terinstal, langsung selesai
if "%NEED_WSL%"=="0" if "%NEED_DOCKER%"=="0" (
    echo [SELESAI] WSL 2 dan Docker Desktop sudah lengkap di PC ini!
    echo Silakan buka "Docker Desktop" sampai statusnya "Engine running",
    echo lalu jalankan: 02. Setup Awal Freqtrade.bat
    pause
    exit /b 0
)

:: Cek hak Administrator hanya jika memang ada yang perlu diinstal
net session >nul 2>&1
if errorlevel 1 (
    echo [PERLU AKSES ADMIN]
    echo Karena ada komponen yang belum terinstal, silakan:
    echo KLIK KANAN file ini ^> pilih "Run as administrator".
    echo.
    pause
    exit /b 1
)

if "%NEED_WSL%"=="1" (
    echo [1/2] Menginstal WSL 2...
    wsl --install
    echo.
) else (
    echo [1/2] WSL 2 sudah terinstal, dilewati.
    echo.
)

if "%NEED_DOCKER%"=="0" (
    echo [2/2] Docker Desktop sudah terinstal, dilewati.
    goto :done
)

echo [2/2] Menginstal Docker Desktop...

:: Cari winget (termasuk path lengkap saat Run as Admin)
set "WINGET_CMD="
if exist "%LocalAppData%\Microsoft\WindowsApps\winget.exe" (
    set "WINGET_CMD=%LocalAppData%\Microsoft\WindowsApps\winget.exe"
)
if not defined WINGET_CMD (
    for /f "delims=" %%i in ('where winget 2^>nul') do (
        if not defined WINGET_CMD set "WINGET_CMD=%%i"
    )
)

if defined WINGET_CMD (
    echo Menggunakan winget: %WINGET_CMD%
    "%WINGET_CMD%" install --id Docker.DockerDesktop --accept-source-agreements --accept-package-agreements
    if not errorlevel 1 goto :done
    echo [INFO] winget gagal, mencoba download installer resmi Docker Desktop...
) else (
    echo [INFO] winget tidak ditemukan, mengunduh installer resmi Docker Desktop...
)

set "DOCKER_INSTALLER=%TEMP%\DockerDesktopInstaller.exe"
echo Mengunduh Docker Desktop Installer (sekitar 500MB, mohon tunggu)...
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri 'https://desktop.docker.com/win/main/amd64/Docker%%20Desktop%%20Installer.exe' -OutFile '%DOCKER_INSTALLER%'"
if errorlevel 1 (
    echo [ERROR] Gagal mengunduh Docker Desktop Installer.
    echo Pastikan koneksi internet aktif atau unduh manual di:
    echo https://www.docker.com/products/docker-desktop/
    pause
    exit /b 1
)

echo Menjalankan installer Docker Desktop...
start /wait "" "%DOCKER_INSTALLER%" install
del /f /q "%DOCKER_INSTALLER%" >nul 2>&1

:done
echo.
echo ==================================================
echo   SELESAI!
echo   1. Jika diminta restart, RESTART PC Anda dulu.
echo   2. Buka aplikasi "Docker Desktop" dari Start Menu
echo      dan tunggu sampai statusnya "Engine running".
echo   3. Lanjut jalankan file: 02. Setup Awal Freqtrade.bat
echo ==================================================
pause
