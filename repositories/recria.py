"""Acceso SQL para la tabla `recria` (PostgreSQL, placeholders ``%s``)."""
from __future__ import annotations

from typing import Any, Optional

import pandas as pd
import psycopg2.extras


def fetch_recria_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM recria", conn)


def fetch_recria_by_id(conn, event_id: int) -> Optional[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT
                id,
                fecha,
                sector,
                cantidad,
                peso_total,
                peso_promedio
            FROM recria
            WHERE id = %s
            LIMIT 1
            """,
            (event_id,),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        cur.close()


def recria_column_exists_observaciones(conn) -> bool:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = ANY (current_schemas(true))
              AND table_name = 'recria'
              AND column_name = 'observaciones'
            LIMIT 1
            """,
        )
        return cur.fetchone() is not None
    finally:
        cur.close()


def insert_recria_rows(
    conn,
    rows: list[tuple[Any, ...]],
    *,
    include_observaciones: bool,
) -> None:
    """Inserta filas con ``executemany``. Sin commit."""
    cur = conn.cursor()
    try:
        if include_observaciones:
            cur.executemany(
                """
                INSERT INTO recria (fecha, sector, cantidad, peso_total, peso_promedio, observaciones)
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                rows,
            )
        else:
            cur.executemany(
                """
                INSERT INTO recria (fecha, sector, cantidad, peso_total, peso_promedio)
                VALUES (%s, %s, %s, %s, %s)
                """,
                rows,
            )
    finally:
        cur.close()


def update_recria_row(
    conn,
    event_id: int,
    *,
    fecha_iso: str,
    sector: str,
    cantidad: int,
    peso_total: float,
    peso_promedio: float,
) -> int:
    """UPDATE por id. Devuelve ``rowcount``. Sin commit."""
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE recria
            SET
                fecha = %s,
                sector = %s,
                cantidad = %s,
                peso_total = %s,
                peso_promedio = %s
            WHERE id = %s
            """,
            (
                fecha_iso,
                sector,
                cantidad,
                peso_total,
                peso_promedio,
                event_id,
            ),
        )
        return cur.rowcount
    finally:
        cur.close()


def delete_recria_by_id(conn, event_id: int) -> int:
    """DELETE por id. Devuelve ``rowcount``. Sin commit."""
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM recria WHERE id = %s", (event_id,))
        return cur.rowcount
    finally:
        cur.close()
