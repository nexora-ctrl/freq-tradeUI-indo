@echo off
setlocal
cd /d "%~dp0"

echo ==================================================
echo   06. Backup Data Freqtrade
echo ==================================================
echo.

if not exist "user_data" (
    echo [ERROR] Folder user_data belum ditemukan.
    pause
    exit /b 1
)

for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value 2^>nul') do set "DT=%%I"
if not defined DT (
    set "STAMP=backup_manual"
) else (
    set "STAMP=backup_%DT:~0,8%_%DT:~8,4%"
)

set "DEST=backups\%STAMP%"
mkdir "%DEST%" >nul 2>&1

if exist "user_data\config.json" copy /Y "user_data\config.json" "%DEST%\" >nul
if exist "user_data\tradesv3.sqlite" copy /Y "user_data\tradesv3.sqlite" "%DEST%\" >nul
if exist "user_data\strategies" xcopy /E /I /Y "user_data\strategies" "%DEST%\strategies" >nul
if exist ".env" copy /Y ".env" "%DEST%\" >nul

echo [SELESAI] Data berhasil dibackup ke:
echo   %CD%\%DEST%
echo.
pause
