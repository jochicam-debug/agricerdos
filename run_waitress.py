"""
Entrada con Waitress (sin reloader de Flask).

Uso típico local:
  python run_waitress.py

Este script no ejecuta Docker ni espera a que PostgreSQL esté listo: la base tiene que
estar ya accesible (PG*, DATABASE_URL en .env o en el entorno). Por defecto en
desarrollo se asume PostgreSQL local en 127.0.0.1:5432 y usuario postgres.
Para esperar a que la BD responda y luego arrancar:  python iniciar_local.py
(Opcional BD en Docker del repo:  set AGRICERDOS_USE_DOCKER_DB=1  y luego iniciar_local.py)

Si no definís FLASK_ENV / APP_ENV / AGRICERDOS_ENV, se usa desarrollo (arranca sin
SECRET_KEY obligatoria). Para producción real:

  set FLASK_ENV=production
  y definí SECRET_KEY y PGPASSWORD (o DATABASE_URL) en .env o en el entorno.

PowerShell producción:
  $env:FLASK_ENV = "production"
  python run_waitress.py

Para no abrir el navegador automáticamente: AGRICERDOS_OPEN_BROWSER=0 (o WAITRESS_OPEN_BROWSER=0).
"""
from __future__ import annotations

import os
import threading
import time
import webbrowser
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent


def _load_dotenv_early() -> None:
    env_file = _PROJECT_ROOT / ".env"
    if not env_file.is_file():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(env_file)
    except ImportError:
        pass


_load_dotenv_early()

# Antes se forzaba production y fallaba sin SECRET_KEY. Por defecto = development
# (igual que config.config cuando no hay variables de entorno).
if not (
    (os.getenv("FLASK_ENV") or "").strip()
    or (os.getenv("APP_ENV") or "").strip()
    or (os.getenv("AGRICERDOS_ENV") or "").strip()
):
    os.environ.setdefault("FLASK_ENV", "development")
    print(
        "[WAITRESS] FLASK_ENV=development (por defecto). "
        "Producción: exportá FLASK_ENV=production y SECRET_KEY + PGPASSWORD en .env"
    )

from waitress import serve

from app import app
from backup_utils import (
    iniciar_backup_pg_periodico_si_habilitado,
    wants_periodic_pg_backup,
)


def _browser_url_host(bind_host: str) -> str:
    """Para abrir en el navegador: 0.0.0.0 / :: no son URLs válidas en muchos SO."""
    h = (bind_host or "").strip()
    if h in ("0.0.0.0", "", "*"):
        return "127.0.0.1"
    if h == "::":
        return "[::1]"
    return h


def _open_browser_after_bind(url: str) -> None:
    def _run() -> None:
        time.sleep(1.0)
        try:
            webbrowser.open(url)
        except Exception:
            pass

    threading.Thread(target=_run, daemon=True).start()


def main() -> None:
    host = os.environ.get("HOST", "0.0.0.0")
    port = int(os.environ.get("PORT", "5000"))
    prod = (os.getenv("FLASK_ENV") or os.getenv("APP_ENV") or "").lower() in (
        "production",
        "prod",
    )
    print(f"[WAITRESS] http://{host}:{port}  env_production={prod}")
    if app.config.get("DEBUG"):
        print("[AVISO] app.config['DEBUG'] es True; revisar configuracion.")
    if wants_periodic_pg_backup(app.config):
        iniciar_backup_pg_periodico_si_habilitado()
    else:
        print(
            "[BACKUP] Hilo pg_dump periódico desactivado (modo desarrollo). "
            "En producción usá FLASK_ENV=production; para forzar aquí: BACKUP_PG_ENABLE=1"
        )
    open_url_flag = (
        os.getenv("AGRICERDOS_OPEN_BROWSER") or os.getenv("WAITRESS_OPEN_BROWSER") or "1"
    ).strip().lower()
    if open_url_flag not in ("0", "false", "no", "off"):
        browser_host = _browser_url_host(host)
        start_url = f"http://{browser_host}:{port}/"
        _open_browser_after_bind(start_url)
        print(f"[WAITRESS] Abriendo navegador en ~1s: {start_url}")
    serve(app, host=host, port=port, threads=8)


if __name__ == "__main__":
    main()
