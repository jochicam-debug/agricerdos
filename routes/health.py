"""Rutas de diagnóstico PostgreSQL (mismas URLs que en el monolito)."""
from flask import Blueprint, current_app

from psycopg2.extras import RealDictCursor

from db.connection import db_conn, db_cursor
from utils.diagnostics import abort_diagnostics_if_disabled

health_bp = Blueprint("health", __name__)


@health_bp.before_request
def _require_diagnostics_enabled():
    """En producción (ENABLE_DIAGNOSTIC_ROUTES=false) estas URLs responden 404."""
    abort_diagnostics_if_disabled()


@health_bp.route("/test_pg")
def test_pg():
    try:
        with db_cursor(cursor_factory=RealDictCursor) as (conn, cur):
            cur.execute("SELECT COUNT(*) AS count FROM nacimientos")
            total = cur.fetchone()
            return f"Total nacimientos en PostgreSQL: {total['count']}"
    except Exception as e:
        return f"[ERROR] Error probando PostgreSQL: {e}"


@health_bp.route("/db_check")
def db_check():
    """Diagnostico rapido: verifica si PostgreSQL esta accesible."""
    try:
        with db_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        cfg = f"{current_app.config.get('PGHOST')}:{current_app.config.get('PGPORT')}"
        return f"OK - PostgreSQL en {cfg}"
    except Exception as e:
        return f"Error: {e}", 500
