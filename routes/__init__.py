# Blueprints HTTP
from routes.alimentacion import alimentacion_bp
from routes.auth import auth_bp
from routes.cereales import cereales_bp
from routes.dashboard import dash_bp
from routes.health import health_bp
from routes.health_public import health_public_bp
from routes.misc import misc_bp
from routes.nacimientos import nacimientos_bp
from routes.poblacion import poblacion_bp
from routes.reportes import reportes_bp
from routes.recria import register_recria_routes
from routes.destete import register_destete_routes
from routes.inseminacion import register_inseminacion_routes
from routes.finanzas import finanzas_bp
from routes.gestion_blueprint import gestion_bp
from routes.gestion_registration import register_gestion_blueprint_routes

register_gestion_blueprint_routes()

from routes.nutricion import nutricion_bp
from routes.sanidad import register_sanidad_routes
from routes.terminacion import register_terminacion_routes
from routes.ia import register_ia_routes
from routes.indicadores import register_indicadores_routes
from routes.madres import register_madres_routes
from routes.lotes import register_lotes_routes
from routes.recordatorios import register_recordatorios_routes
from routes.api_resumen import api_resumen_bp
__all__ = [
    "alimentacion_bp",
    "auth_bp",
    "cereales_bp",
    "dash_bp",
    "health_bp",
    "health_public_bp",
    "misc_bp",
    "nacimientos_bp",
    "poblacion_bp",
    "reportes_bp",
    "register_recria_routes",
    "register_destete_routes",
    "register_inseminacion_routes",
    "finanzas_bp",
    "gestion_bp",
    "nutricion_bp",
    "register_sanidad_routes",
    "register_terminacion_routes",
    "register_ia_routes",
    "register_indicadores_routes",
    "register_madres_routes",
    "register_lotes_routes",
    "register_recordatorios_routes",
    "api_resumen_bp",
]
