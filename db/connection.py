"""
PostgreSQL para el runtime moderno (Flask + psycopg2).

Convención
----------
- ``register_db_app(app)``: la factoría (``create_app``) lo llama una vez; permite
  resolver credenciales PG fuera de un request.
- **Transacciones en web / servicios:** usar ``with db_conn() as conn:`` (commit al
  salir sin error, rollback y cierre si hay excepción). Es la vía preferida en rutas,
  repositorios y casos de uso que tocan la BD.
- **Control manual:** ``get_connection()`` abre una conexión que el llamador debe
  cerrar (y commitear si corresponde). Reservado a scripts CLI, pruebas, o rutas con
  manejo de error que atrapa excepciones y no puede delegar el rollback al context
  manager (casos raros; preferir re-lanzar o estructurar con ``db_conn``).
- ``db_cursor(commit=...)``: alternativa (conn, cur) cuando hace falta explícitamente.

El runtime web usa exclusivamente PostgreSQL (``PG*`` / ``DATABASE_URL``).
Scripts de migración SQLite viven bajo ``_deprecated/`` y no forman parte de ``create_app``.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Any, Optional

import psycopg2
from flask import current_app, has_app_context
from psycopg2.extras import DictCursor, RealDictCursor

_flask_app: Optional[Any] = None


def register_db_app(app) -> None:
    """
    Llamar una vez desde la factoría Flask (``app.factory.create_app``) tras crear la app.
    Permite resolver la configuración de BD fuera de un request activo.
    """
    global _flask_app
    _flask_app = app


def _config_app():
    if _flask_app is not None:
        return _flask_app
    if has_app_context():
        return current_app
    raise RuntimeError(
        "Flask app no registrada: importe register_db_app desde app y llámela al inicio."
    )


def get_connection(cursor_factory=DictCursor):
    """
    Abre una conexión PostgreSQL (el llamador debe ``close()``; no hace commit al salir).

    Para handlers HTTP y lógica de negocio preferir ``db_conn()`` salvo motivo documentado.

    Parámetros
    ----------
    cursor_factory
        Clase de cursor de psycopg2 (p. ej. DictCursor, RealDictCursor).
        Por defecto DictCursor.
    """
    app = _config_app()
    try:
        conn = psycopg2.connect(
            host=app.config["PGHOST"],
            port=app.config["PGPORT"],
            dbname=app.config["PGDATABASE"],
            user=app.config["PGUSER"],
            password=app.config["PGPASSWORD"],
            cursor_factory=cursor_factory,
        )
        return conn
    except Exception as e:
        print("[ERROR] Error conectando a PostgreSQL:", e)
        raise


# --- Nombres históricos (misma implementación que get_connection) ---

get_db_connection = get_connection


def get_pg_connection():
    """Alias: ``get_connection(cursor_factory=RealDictCursor)``."""
    return get_connection(cursor_factory=RealDictCursor)


def get_pg_conn():
    """Alias: ``get_connection(cursor_factory=DictCursor)``."""
    return get_connection(cursor_factory=DictCursor)


@contextmanager
def db_cursor(commit=False, cursor_factory=DictCursor):
    """
    Context manager: entrega (conn, cur). Cierra cursor y conexión al salir.
    """
    conn = None
    cur = None
    try:
        conn = get_connection(cursor_factory=cursor_factory)
        cur = conn.cursor()
        yield conn, cur
        if commit:
            conn.commit()
    except Exception:
        if conn:
            conn.rollback()
        raise
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()


@contextmanager
def db_conn(cursor_factory=DictCursor):
    """
    Context manager recomendado: una conexión por bloque, commit al éxito, rollback
    y cierre siempre.

    cursor_factory
        Igual que en get_connection (p. ej. RealDictCursor).
    """
    conn = get_connection(cursor_factory=cursor_factory)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
