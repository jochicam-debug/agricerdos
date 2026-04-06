"""Arranque del servidor de desarrollo (equivalente al antiguo bloque `if __name__` de app.py)."""
from __future__ import annotations

import logging
import os
import threading

from backup_utils import (
    iniciar_backup_pg_periodico_si_habilitado,
    wants_periodic_pg_backup,
)
from utils.whatsapp import lanzar_whatsapp


def run_dev() -> None:
    from app import app

    logger = logging.getLogger("agricerdos")
    try:
        logger.info("[DB] PostgreSQL %s", app.config.get("PG_DISPLAY"))

        is_main_process = (not app.debug) or (os.environ.get("WERKZEUG_RUN_MAIN") == "true")

        if is_main_process:
            threading.Thread(target=lanzar_whatsapp, daemon=True).start()
            if wants_periodic_pg_backup(app.config):
                iniciar_backup_pg_periodico_si_habilitado()
            else:
                logger.info(
                    "[BACKUP] Hilo pg_dump periódico omitido (desarrollo). "
                    "Producción o BACKUP_PG_ENABLE=1 para activar."
                )

        host = os.getenv("HOST", "0.0.0.0")
        port = int(os.getenv("PORT", "5000"))

        debug = os.getenv("FLASK_DEBUG", "0").lower() in ("1", "true", "yes", "on")
        env_low = (
            os.getenv("FLASK_ENV") or os.getenv("APP_ENV") or os.getenv("AGRICERDOS_ENV") or ""
        ).lower()
        if env_low in ("production", "prod") and debug:
            logger.warning(
                "[ADVERTENCIA] FLASK_DEBUG activo con entorno production; "
                "no usar en despliegue real. Usar run_waitress.py o wsgi + Waitress."
            )

        logger.info("[ARRANQUE] Servidor iniciando...")
        app.run(host=host, port=port, debug=debug, use_reloader=debug)
    except Exception:
        logger.exception("Fallo al iniciar Flask")
        input("Fallo al iniciar Flask. Presione una tecla para salir...")
