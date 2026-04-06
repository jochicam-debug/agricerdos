"""Factoría Flask: ensambla configuración, extensiones, DB y blueprints."""
from __future__ import annotations

from pathlib import Path

from flask import Flask

from app.blueprints import register_blueprints
from app.context_processors import register_context_processors
from app.errors import register_error_handlers
from app.extensions import csrf
from app.lifecycle import register_shutdown_backup
from app.logging_config import init_logging
from app.template_filters import register_template_filters
from config.settings import init_app_config
from db.connection import register_db_app
from db.formulas_readiness import verify_formulas_operational_on_startup
from db.schema_verify import verify_schema_on_startup
from utils.cereales import configure_pizarra_cache

_PROJECT_ROOT = str(Path(__file__).resolve().parent.parent)


def create_app() -> Flask:
    init_logging()
    # root_path = raíz del repo (antes el módulo monolito vivía ahí; `__name__` aquí sería app.factory)
    app = Flask(
        __name__,
        root_path=_PROJECT_ROOT,
        static_folder="static",
        template_folder="templates",
    )
    _base_dir, data_dir = init_app_config(app)
    del _base_dir
    csrf.init_app(app)
    register_db_app(app)
    verify_schema_on_startup(app)
    verify_formulas_operational_on_startup(app)
    configure_pizarra_cache(data_dir)
    register_blueprints(app)
    register_template_filters(app)
    register_error_handlers(app)
    register_context_processors(app)
    register_shutdown_backup()
    return app
