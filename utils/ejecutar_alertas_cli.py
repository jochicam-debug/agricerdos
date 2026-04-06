#!/usr/bin/env python3
"""
Ejecuta las alertas WhatsApp configuradas en PostgreSQL (tabla `alertas`).

Uso (desde la carpeta del proyecto, con .env cargado como la app):
  python utils/ejecutar_alertas_cli.py

Programador de tareas (cada 15–30 min):
  cd "d:\\...\\Agicerdos Normal produccion"
  .\\venv\\Scripts\\python.exe utils\\ejecutar_alertas_cli.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import app  # noqa: E402
from db.connection import db_conn, register_db_app  # noqa: E402
from utils.alertas_pg import ejecutar_alertas_desde_db  # noqa: E402
from utils.whatsapp_selenium_envio import enviar_whatsapp_selenium  # noqa: E402

register_db_app(app)


def main() -> int:
    with app.app_context():
        with db_conn() as conn:
            stats = ejecutar_alertas_desde_db(conn, enviar_whatsapp_selenium, "")
    print(
        "[alertas_pg] enviados=%s omitidos=%s errores=%s"
        % (stats["enviados"], stats["omitidos"], stats["errores"])
    )
    return 0 if stats["errores"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
