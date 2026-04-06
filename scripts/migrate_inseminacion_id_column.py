#!/usr/bin/env python3
"""
Migración operativa (fuera del servidor web): asegura columna ``id`` en la tabla de IA.

Uso (desde la raíz del proyecto AgriCerdos, con el mismo entorno que la app):

    python scripts/migrate_inseminacion_id_column.py

Requiere variables de entorno / configuración de BD igual que ``get_connection``.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db.connection import get_connection  # noqa: E402
from utils.repro_normalization import migrate_inseminacion_add_id_column_if_missing  # noqa: E402


def main() -> int:
    conn = get_connection()
    try:
        migrate_inseminacion_add_id_column_if_missing(conn)
    finally:
        try:
            conn.close()
        except Exception:
            pass
    print("migrate_inseminacion_id_column: terminado (sin error).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
