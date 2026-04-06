"""Manejadores HTTP globales."""
from __future__ import annotations

import logging

from flask import flash, redirect, session, url_for
from flask_wtf.csrf import CSRFError

logger = logging.getLogger("agricerdos")


def register_error_handlers(app) -> None:
    @app.errorhandler(500)
    def handle_500(err):
        """
        En producción (EXPOSE_INTERNAL_ERRORS=False) no se expone el mensaje/trace al cliente;
        el detalle queda solo en logs del servidor.
        """
        logger.error("Error 500: %s", err, exc_info=True)
        expose = app.config.get("EXPOSE_INTERNAL_ERRORS", False)
        if expose:
            err_safe = str(err).replace("<", "&lt;").replace(">", "&gt;")[:500]
            detail = f"<p><strong>{err_safe}</strong></p>"
        else:
            detail = (
                "<p>Ocurrió un error interno. Si sos administrador, "
                "revisá los logs del servidor.</p>"
            )
        html = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'><title>Error</title></head><body "
            "style='font-family:sans-serif;padding:2rem;max-width:700px;margin:2rem auto'>"
            "<h1>Error interno</h1>"
            f"{detail}"
            "<p>Probá <a href='/db_check'>/db_check</a> para verificar la conexión a la base.</p>"
            "<p>Usá <strong>Iniciar Agricerdos.bat</strong> para iniciar todo correctamente.</p>"
            "<p><a href='/'>Volver al inicio</a></p></body></html>"
        )
        return html, 500

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        """Token CSRF faltante o expirado (sesión caducada, doble envío, etc.)."""
        del err
        flash("La sesión del formulario expiró o es inválida. Volvé a intentar.", "warning")
        if session.get("user_id"):
            return redirect(url_for("dash.dashboard"))
        return redirect(url_for("auth.login"))
