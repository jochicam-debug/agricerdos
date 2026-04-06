"""Rutas de datos expuestas a código que antes dependía del monolito `app.py`."""
from __future__ import annotations

from flask import current_app


def xl_path() -> str:
    """Ruta del Excel legado (`EXCEL_PATH` en config)."""
    return current_app.config["EXCEL_PATH"]
