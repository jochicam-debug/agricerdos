"""Arranque en segundo plano, cierre y recursos compartidos (no reglas de negocio)."""
from __future__ import annotations

import atexit
import logging
import threading

from backup_utils import (
    crear_backup_postgres_con_rotacion,
    debe_hacer_backup_pg_al_salir,
)

logger = logging.getLogger("agricerdos")

DB_WRITE_LOCK = threading.Lock()


def register_shutdown_backup() -> None:
    """Registra backup PostgreSQL al salir del proceso (idempotente por registro atexit)."""

    @atexit.register
    def backup_al_cerrar() -> None:
        if not debe_hacer_backup_pg_al_salir():
            return
        try:
            logger.info(
                "[BACKUP] Ejecutando backup PostgreSQL final antes de cerrar la aplicación..."
            )
            crear_backup_postgres_con_rotacion()
        except Exception as e:
            logger.error("Error en backup final: %s", e, exc_info=True)
