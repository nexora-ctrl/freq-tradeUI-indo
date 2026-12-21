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
echo   08. Unduh Data Historis ^& Uji Strategi (Backtest)
echo ==================================================
echo.
set /p "DAYS=Berapa hari data historis yang ingin diunduh? [bawaan 30]: "
if not defined DAYS set "DAYS=30"
set /p "TF=Rentang waktu candle (contoh 5m, 15m, 1h)? [bawaan 5m]: "
if not defined TF set "TF=5m"
set /p "STRAT=Nama strategi [bawaan AquilaStrategy]: "
if not defined STRAT set "STRAT=AquilaStrategy"

echo.
echo [1/2] Mengunduh data historis %DAYS% hari (%TF%)...
"%DOCKER_BIN%" compose run --rm freqtrade download-data --config user_data/config.json --days %DAYS% --timeframe %TF%
if errorlevel 1 (
    echo [GAGAL] Tidak bisa mengunduh data historis.
    echo.
    echo Tekan tombol apa saja untuk menutup jendela ini...
    pause >nul
    exit /b 1
)

echo.
echo [2/2] Menjalankan uji strategi (backtest) untuk %STRAT%...
"%DOCKER_BIN%" compose run --rm freqtrade backtesting --config user_data/config.json --strategy %STRAT% --timeframe %TF%
echo.
echo [SELESAI] Hasil uji strategi juga tersimpan di folder user_data\backtest_results\
echo.
echo Tekan tombol apa saja untuk menutup jendela ini...
pause >nul
