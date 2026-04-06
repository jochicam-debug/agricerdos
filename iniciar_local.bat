@echo off
REM Ejecutar desde CMD: iniciar_local.bat  (NO: python iniciar_local.bat)
REM Desde Python: python iniciar_local.py
REM PostgreSQL local por defecto (.env con PG*). Docker opcional: set USE_DOCKER_DB=1 antes de ejecutar.
title Agricerdos - Local
cd /d "%~dp0"

echo ========================================
echo   AGRICERDOS - Produccion local
echo ========================================
echo.

set PGHOST=127.0.0.1
set PGDATABASE=agricerdos
set PGUSER=postgres

if /i "%USE_DOCKER_DB%"=="1" (
  echo [1/2] Base de datos en Docker ^(USE_DOCKER_DB=1^)...
  docker compose up -d db 2>nul
  if errorlevel 1 docker-compose up -d db 2>nul
  timeout /t 3 /nobreak >nul
  set PGPORT=5433
  set PGPASSWORD=tu_password_seguro
) else (
  echo [1/2] PostgreSQL local ^(.env / PG* — puerto tipico 5432^)
  if not defined PGPORT set PGPORT=5432
)

echo [2/2] Servidor http://0.0.0.0:5000 (el navegador se abre desde run_waitress)

if exist "venv\Scripts\python.exe" (
  set PY=venv\Scripts\python.exe
) else (
  set PY=python
)

"%PY%" run_waitress.py
pause
