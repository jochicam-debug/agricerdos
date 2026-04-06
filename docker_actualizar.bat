@echo off
echo ========================================
echo  AGRICERDOS - Actualizar Docker
echo ========================================
cd /d "%~dp0"

echo.
echo 1. Deteniendo contenedores...
docker compose down 2>nul
if errorlevel 1 docker-compose down

echo.
echo 2. Reconstruyendo imagen web (sin cache)...
docker compose build --no-cache web 2>nul
if errorlevel 1 docker-compose build --no-cache web

echo.
echo 3. Iniciando contenedores...
docker compose up -d 2>nul
if errorlevel 1 docker-compose up -d

echo.
echo 4. Esperando servicio...
timeout /t 15 /nobreak >nul

echo.
echo 5. Probar: http://localhost:5000/dashboard
echo ========================================
pause
