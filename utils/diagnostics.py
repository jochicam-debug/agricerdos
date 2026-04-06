"""
Rutas de diagnóstico / pruebas: en producción suelen deshabilitarse (404).
Control: app.config["ENABLE_DIAGNOSTIC_ROUTES"] (ver config/settings.py).
"""
from flask import abort, current_app


def abort_diagnostics_if_disabled() -> None:
    """Llama abort(404) si las rutas de diagnóstico están deshabilitadas."""
    if not current_app.config.get("ENABLE_DIAGNOSTIC_ROUTES", False):
        abort(404)
