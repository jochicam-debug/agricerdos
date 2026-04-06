"""Registro de blueprints y funciones `register_*_routes` (capa HTTP)."""
from __future__ import annotations

from routes import (
    alimentacion_bp,
    auth_bp,
    cereales_bp,
    dash_bp,
    finanzas_bp,
    gestion_bp,
    health_bp,
    health_public_bp,
    misc_bp,
    nacimientos_bp,
    nutricion_bp,
    poblacion_bp,
    register_destete_routes,
    register_indicadores_routes,
    register_inseminacion_routes,
    register_lotes_routes,
    register_madres_routes,
    register_recordatorios_routes,
    register_recria_routes,
    register_sanidad_routes,
    register_terminacion_routes,
    reportes_bp,
)
from routes.api_resumen import api_resumen_bp
from routes.ia import register_ia_routes
from routes.public_routes import public_bp


def register_blueprints(app) -> None:
    app.register_blueprint(health_public_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(dash_bp)
    app.register_blueprint(nacimientos_bp)
    app.register_blueprint(poblacion_bp)
    app.register_blueprint(cereales_bp)
    app.register_blueprint(health_bp)
    app.register_blueprint(api_resumen_bp)
    app.register_blueprint(reportes_bp)
    app.register_blueprint(public_bp)
    app.register_blueprint(misc_bp)
    app.register_blueprint(gestion_bp)
    register_recria_routes(app)
    register_destete_routes(app)
    register_inseminacion_routes(app)
    app.register_blueprint(finanzas_bp)
    app.register_blueprint(nutricion_bp)
    app.register_blueprint(alimentacion_bp)
    register_sanidad_routes(app)
    register_terminacion_routes(app)
    register_indicadores_routes(app)
    register_madres_routes(app)
    register_lotes_routes(app)
    register_recordatorios_routes(app)
    register_ia_routes(app)
