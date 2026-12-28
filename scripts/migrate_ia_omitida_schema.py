#!/usr/bin/env python3
"""
Migración: columnas IA omitida en tabla de inseminación + tabla auditoria_ia_omitida.

Uso (raíz del proyecto, misma BD que la app):

    python scripts/migrate_ia_omitida_schema.py

Lab típico (Postgres puerto 5433): export DATABASE_URL o .env antes de ejecutar.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from db.connection import get_connection  # noqa: E402
from services.nacimientos import ia_omitida as ia_om  # noqa: E402


def main() -> int:
    conn = get_connection()
    try:
        ia_om.ensure_ia_omitida_schema(conn, commit=True)
    finally:
        try:
            conn.close()
        except Exception:
            pass
    print("migrate_ia_omitida_schema: OK (columnas IA + auditoria_ia_omitida).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())