"""
Paquete de aplicación Flask (factoría + instancia por defecto).

Compatibilidad:
- ``from app import app`` (Waitress, wsgi, tests, scripts)
- ``from app import create_app`` (tests con app aislada, agricerdos_v2)
- ``from app import get_connection`` (scripts / control manual; en rutas preferir ``db_conn``)
"""
from __future__ import annotations

from db.connection import get_connection

from app.factory import create_app
from app.lifecycle import DB_WRITE_LOCK
from app.paths import xl_path

app = create_app()

__all__ = [
    "app",
    "create_app",
    "get_connection",
    "DB_WRITE_LOCK",
    "xl_path",
]
