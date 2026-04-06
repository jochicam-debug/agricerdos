"""
Acceso SQL para el dominio nacimientos.

Solo I/O de base de datos; sin reglas de negocio ni pandas.
Sin ``commit``/``rollback``: la unidad transaccional la define
``services.nacimientos.use_cases`` (o el context manager HTTP), igual que
``repositories.inseminacion_repository`` con ``services.inseminacion.use_cases``.

Lecturas tabulares usan ``RealDictCursor`` donde conviene dicts homogéneos;
escrituras usan cursor estándar y placeholders ``%s`` (PostgreSQL / psycopg2).
"""
from __future__ import annotations

from typing import Any, Optional

import psycopg2.extras


def fetch_all_nacimientos_as_dicts(conn) -> list[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("SELECT * FROM nacimientos")
        return [dict(r) for r in cur.fetchall()]
    finally:
        cur.close()


def fetch_all_objetivos_as_dicts(conn) -> list[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("SELECT * FROM objetivos")
        return [dict(r) for r in cur.fetchall()]
    finally:
        cur.close()


def list_table_column_names(conn, table_name: str) -> set[str]:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT column_name
            FROM information_schema.columns
            WHERE table_schema = ANY (current_schemas(true))
              AND table_name = %s
            ORDER BY ordinal_position
            """,
            (table_name,),
        )
        return {row[0] for row in cur.fetchall()}
    finally:
        cur.close()


def delete_nacimiento_by_id(conn, event_id: str) -> int:
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM nacimientos WHERE id = %s", (str(event_id),))
        return cur.rowcount
    finally:
        cur.close()


def fetch_nacimiento_by_id(conn, event_id: str) -> Optional[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute("SELECT * FROM nacimientos WHERE id = %s", (str(event_id),))
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        cur.close()


def insert_nacimiento_dynamic(conn, columns: list[str], values: list[Any]) -> None:
    """``columns`` deben ser nombres ya validados contra ``information_schema``."""
    if not columns or len(columns) != len(values):
        raise ValueError("columns and values length mismatch")
    col_list = ",".join(columns)
    placeholders = ",".join(["%s"] * len(columns))
    sql = f"INSERT INTO nacimientos ({col_list}) VALUES ({placeholders})"
    cur = conn.cursor()
    try:
        cur.execute(sql, values)
    finally:
        cur.close()


def update_nacimiento_dynamic(
    conn, set_columns: list[str], set_values: list[Any], event_id: str
) -> int:
    if not set_columns or len(set_columns) != len(set_values):
        raise ValueError("set_columns and set_values length mismatch")
    set_clause = ", ".join([f"{c} = %s" for c in set_columns])
    sql = f"UPDATE nacimientos SET {set_clause} WHERE id = %s"
    cur = conn.cursor()
    try:
        cur.execute(sql, list(set_values) + [str(event_id)])
        return cur.rowcount
    finally:
        cur.close()


def fetch_inseminacion_padrillo_rows(conn, table_name: str) -> list[dict[str, Any]]:
    """``table_name`` debe venir ya resuelto (p. ej. ``get_inseminacion_table_name``)."""
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(f'SELECT fecha, madre, padrillo FROM "{table_name}"')
        return [dict(r) for r in cur.fetchall()]
    finally:
        cur.close()
