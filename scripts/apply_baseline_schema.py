#!/usr/bin/env python3
"""
Aplica el baseline DDL idempotente definido en ``db/migrations.py``.

Ejecutar tras crear la base o antes del primer despliegue, con el mismo entorno
que la aplicación (variables de conexión PostgreSQL).

    python scripts/apply_baseline_schema.py

No forma parte del arranque del servidor web.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flask import Flask  # noqa: E402

from config.settings import init_app_config  # noqa: E402
from db.connection import get_connection, register_db_app  # noqa: E402
from db.migrations import apply_baseline_migrations  # noqa: E402


def main() -> int:
    app = Flask(__name__)
    app.config["TESTING"] = True
    init_app_config(app)
    register_db_app(app)

    conn = get_connection()
    try:
        apply_baseline_migrations(conn)
    finally:
        try:
            conn.close()
        except Exception:
            pass
    print("apply_baseline_schema: completado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
