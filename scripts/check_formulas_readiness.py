#!/usr/bin/env python3
"""
Comprueba el estado de la matriz de formulación (formula_rows vs legacy) y los flags.

No levanta el servidor completo: solo carga .env, config mínima y PostgreSQL.
Útil antes/después de migrar o para decidir si apagar flags.

    python scripts/check_formulas_readiness.py

Salida: conteos, advertencias y respuestas explícitas a preguntas operativas.
Ver también: docs/operacion_formulas_matrix.md
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from flask import Flask  # noqa: E402

from config.config import get_agricerdos_deployment_tier  # noqa: E402
from config.settings import init_app_config  # noqa: E402
from db.connection import get_connection, register_db_app  # noqa: E402
from db.formulas_readiness import (  # noqa: E402
    collect_formulas_storage_snapshot,
    format_readiness_report,
)


def main() -> int:
    app = Flask(__name__)
    app.config["TESTING"] = True
    init_app_config(app)
    register_db_app(app)

    tier = get_agricerdos_deployment_tier()
    conn = get_connection()
    try:
        snap = collect_formulas_storage_snapshot(conn)
        print(format_readiness_report(snap, tier=tier))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
