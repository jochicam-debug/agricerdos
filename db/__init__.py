"""Capa de acceso a PostgreSQL (conexión y context managers)."""

from db.connection import (
    register_db_app,
    get_connection,
    get_db_connection,
    get_pg_connection,
    get_pg_conn,
    db_cursor,
    db_conn,
)

__all__ = [
    "register_db_app",
    "get_connection",
    "get_db_connection",
    "get_pg_connection",
    "get_pg_conn",
    "db_cursor",
    "db_conn",
]
