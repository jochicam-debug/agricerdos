@echo off
REM =============================================================================
REM  Primera vez (o base vacía) con PostgreSQL en Docker: crea tablas y columnas.
REM  Doble clic: Preparar_Base_Docker.vbs
REM  Contraseña distinta en docker-compose.yml: set DOCKER_DB_PASSWORD=... antes, o en sesión CMD.
REM =============================================================================
chcp 65001 >nul
cd /d "%~dp0"
title Agricerdos - Preparar base Docker

echo [1/2] Docker Compose ^(servicio db^)...
docker compose up -d db 2>nul
if errorlevel 1 docker-compose up -d db 2>nul
echo       Esperando unos segundos a que PostgreSQL arranque...
timeout /t 10 /nobreak >nul

set PGHOST=127.0.0.1
set PGPORT=5433
set PGDATABASE=agricerdos
set PGUSER=postgres
if defined DOCKER_DB_PASSWORD (
  set "PGPASSWORD=%DOCKER_DB_PASSWORD%"
) else (
  set "PGPASSWORD=tu_password_seguro"
)

set "AGRICERDOS_NO_PAUSE=1"

echo [2/2] Aplicando esquema base ^(scripts\apply_baseline_schema.py^)...
where py >nul 2>&1
if not errorlevel 1 (
  py -3 "%~dp0scripts\apply_baseline_schema.py"
) else (
  python "%~dp0scripts\apply_baseline_schema.py"
)
set ERR=%ERRORLEVEL%

if not "%ERR%"=="0" (
  echo.
  echo Fallo al aplicar el esquema. Comproba Docker Desktop, puerto 5433 y clave ^(POSTGRES_PASSWORD en compose^).
  pause
  exit /b %ERR%
)

echo.
echo ---------------------------------------------------------------------------
echo  Listo. Volvé a abrir Abrir_Agricerdos_Docker.vbs
echo ---------------------------------------------------------------------------
pause
exit /b 0
