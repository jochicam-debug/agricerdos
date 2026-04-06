"""
Acceso SQL para la tabla `destete` (PostgreSQL / psycopg2).

Solo I/O de base de datos; sin reglas de negocio de aplicación.
Sin ``commit``/``rollback``: los define la capa de casos de uso o el contexto HTTP.
Las lecturas tabulares vía pandas se mantienen donde ya existían por compatibilidad.
"""
from __future__ import annotations

from typing import Any, Optional

import pandas as pd
import psycopg2.extras


def fetch_destete_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM destete", conn)


def fetch_destete_list_rows(conn) -> pd.DataFrame:
    return pd.read_sql_query(
        'SELECT id AS "__rid__", * FROM destete ORDER BY fecha DESC NULLS LAST',
        conn,
    )


def execute_destete_fix_null_ids(conn) -> None:
    """Asigna id a filas con id NULL (ctid + ROW_NUMBER + UPDATE)."""
    cur = conn.cursor()
    try:
        cur.execute("SELECT COUNT(*) FROM destete WHERE id IS NULL")
        if cur.fetchone()[0] == 0:
            return
        cur.execute("DROP TABLE IF EXISTS destete_fix_ids")
        cur.execute(
            """
            CREATE TEMP TABLE destete_fix_ids AS
            SELECT ctid AS row_ctid, ROW_NUMBER() OVER (ORDER BY fecha DESC NULLS LAST, cantidad) AS rn
            FROM destete WHERE id IS NULL
            """
        )
        cur.execute("SELECT COALESCE(MAX(id), 0)::bigint FROM destete WHERE id IS NOT NULL")
        max_id = int(cur.fetchone()[0])
        cur.execute(
            """
            UPDATE destete d SET id = %s + f.rn
            FROM destete_fix_ids f WHERE d.ctid = f.row_ctid
            """,
            (max_id,),
        )
    finally:
        cur.close()


def delete_destete_duplicate_rows_excess(conn) -> int:
    """
    Elimina filas redundantes (misma fecha día, sector, cantidad, peso a 2 dec.).
    Conserva id más bajo (NULLS LAST en orden de id).
    """
    cur = conn.cursor()
    try:
        cur.execute(
            """
            DELETE FROM destete
            WHERE ctid IN (
              SELECT ctid
              FROM (
                SELECT ctid,
                       ROW_NUMBER() OVER (
                         PARTITION BY (fecha::date),
                                      COALESCE(TRIM(sector), ''),
                                      cantidad,
                                      ROUND(COALESCE(peso_total, 0)::numeric, 2)
                         ORDER BY id ASC NULLS LAST, ctid ASC
                       ) AS rn
                FROM destete
              ) t
              WHERE t.rn > 1
            )
            """
        )
        return int(cur.rowcount)
    finally:
        cur.close()


def count_destete_redundant_duplicate_rows(conn) -> int:
    """Filas que sobran si se agrupa por (fecha calendario, sector, cantidad, peso redondeado)."""
    cur = conn.cursor()
    try:
        cur.execute(
            """
            WITH grp AS (
              SELECT COUNT(*)::bigint AS n
              FROM destete
              GROUP BY (fecha::date),
                       COALESCE(TRIM(sector), ''),
                       cantidad,
                       ROUND(COALESCE(peso_total, 0)::numeric, 2)
            )
            SELECT COALESCE(SUM(n - 1), 0)::bigint FROM grp WHERE n > 1
            """
        )
        row = cur.fetchone()
        return int(row[0]) if row and row[0] is not None else 0
    finally:
        cur.close()


def delete_destete_by_id(conn, event_id: int) -> int:
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM destete WHERE id = %s", (event_id,))
        return int(cur.rowcount)
    finally:
        cur.close()


def fetch_destete_max_id(conn) -> int:
    cur = conn.cursor()
    try:
        cur.execute("SELECT COALESCE(MAX(id), 0)::bigint FROM destete")
        return int(cur.fetchone()[0])
    finally:
        cur.close()


def insert_destete_event(
    conn,
    row_id: int,
    fecha_sql: str,
    sector: str,
    cantidad: int,
    peso_total: float,
    peso_promedio: float,
) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO destete (id, fecha, sector, cantidad, peso_total, peso_promedio)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (row_id, fecha_sql, sector, cantidad, peso_total, peso_promedio),
        )
    finally:
        cur.close()


def fetch_destete_row_by_id(conn, event_id: int) -> Optional[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT id, fecha, sector, cantidad, peso_total, peso_promedio
            FROM destete WHERE id = %s LIMIT 1
            """,
            (event_id,),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        cur.close()


def update_destete_event(
    conn,
    fecha: str,
    sector: str,
    cantidad: int,
    peso_total: float,
    peso_promedio: float,
    event_id: int,
) -> int:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE destete
            SET fecha = %s, sector = %s, cantidad = %s, peso_total = %s, peso_promedio = %s
            WHERE id = %s
            """,
            (fecha, sector, cantidad, peso_total, peso_promedio, event_id),
        )
        return int(cur.rowcount)
    finally:
        cur.close()
