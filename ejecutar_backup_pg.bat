@echo off
setlocal
cd /d "%~dp0"

if not exist "data\logs" mkdir "data\logs"
if not exist "data\backups" mkdir "data\backups"

for /f %%I in ('powershell -NoProfile -Command "Get-Date -Format yyyy-MM-dd"') do set FECHA=%%I
set LOGFILE=data\logs\backup_pg_%FECHA%.log

echo ====================================== >> "%LOGFILE%"
echo INICIO: %date% %time% >> "%LOGFILE%"

if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" run_backup_pg.py >> "%LOGFILE%" 2>&1
) else (
  python run_backup_pg.py >> "%LOGFILE%" 2>&1
)
set ERR=%ERRORLEVEL%

echo FIN: %date% %time% ERRORLEVEL=%ERR% >> "%LOGFILE%"
echo ====================================== >> "%LOGFILE%"

exit /b %ERR%
