@echo off
REM =============================================================================
REM  Arranque Agricerdos con PostgreSQL en Docker (docker compose db).
REM  Llamado por: Abrir_Agricerdos_Docker.vbs
REM =============================================================================
set "AGRICERDOS_USE_DOCKER_DB=1"
chcp 65001 >nul
cd /d "%~dp0"
title Agricerdos
set "ROOT=%~dp0"
set "AGRICERDOS_NO_PAUSE=1"

set "USE_VENV=0"
if exist "%ROOT%venv\Scripts\python.exe" (
  "%ROOT%venv\Scripts\python.exe" --version >nul 2>&1
  if not errorlevel 1 set "USE_VENV=1"
)

if "%USE_VENV%"=="1" (
  "%ROOT%venv\Scripts\python.exe" "%ROOT%iniciar_local.py"
  goto after_py
)

echo [AVISO] La carpeta venv no sirve en este equipo ^(suele pasar si se copió de otra PC^).
echo          Se usa el Python del sistema. Si faltan modulos: pip install -r requirements.txt
echo.

where py >nul 2>&1
if not errorlevel 1 (
  py -3 "%ROOT%iniciar_local.py"
  goto after_py
)
where python >nul 2>&1
if not errorlevel 1 (
  python "%ROOT%iniciar_local.py"
  goto after_py
)

echo No se encontro Python ^(ni py ni python en PATH^).
echo.
echo Instala Python 3 desde https://www.python.org/ ^(marcar Add to PATH^) o recrea venv:
echo   rmdir /s /q venv
echo   py -3 -m venv venv
echo   venv\Scripts\pip install -r requirements.txt
echo.
pause
exit /b 1

:after_py
set ERR=%ERRORLEVEL%
if not "%ERR%"=="0" (
  echo.
  echo ---------------------------------------------------------------------------
  echo  No copies ni pegues el texto de arriba en esta ventana ^(CMD lo ejecutaria^).
  echo ---------------------------------------------------------------------------
  echo.
  echo  Esquema / tablas: Preparar_Base_Docker.vbs y luego volver a abrir aqui.
  echo  Solo conexion PG: Docker Desktop encendido, puerto 5433 en compose.
  echo.
  pause
)
exit /b %ERR%
