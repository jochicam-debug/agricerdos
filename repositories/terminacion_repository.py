"""
Acceso SQL para la tabla `terminacion` y lectura de `objetivos` (estadísticas).

Solo I/O de base de datos; sin reglas de negocio.
Las lecturas tabulares usan ``pandas.read_sql_query`` como en las rutas históricas.
Sin ``commit``/``rollback``: los define el contexto ``db_conn()``.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Sequence

import pandas as pd


def fetch_all_terminacion_df(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM terminacion", conn)


def fetch_terminacion_by_id(conn, terminacion_id: int) -> pd.DataFrame:
    return pd.read_sql_query(
        "SELECT * FROM terminacion WHERE id = %s",
        conn,
        params=(terminacion_id,),
    )


def fetch_objetivos_df(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM objetivos", conn)


def insert_terminacion_row(
    conn,
    fecha: date,
    cantidad: int,
    peso_tropa: float,
    pistas: str,
    observaciones: str | None,
) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO terminacion (fecha, cantidad, peso_tropa, pistas, observaciones)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (fecha, cantidad, peso_tropa, pistas, observaciones),
        )
    finally:
        cur.close()


def update_terminacion_columns(
    conn,
    set_fragments: list[str],
    params: Sequence[Any],
    terminacion_id: int,
) -> None:
    """``set_fragments`` como en la ruta: ``\"fecha = %s\"``, ``\"cantidad = %s\"``, …"""
    sql = "UPDATE terminacion SET {sets} WHERE id = %s".format(
        sets=", ".join(set_fragments)
    )
    cur = conn.cursor()
    try:
        cur.execute(sql, tuple(params) + (terminacion_id,))
    finally:
        cur.close()


def terminacion_exists_by_id(conn, terminacion_id: int) -> bool:
    """Misma comprobación que la ruta de eliminar: ``SELECT 1``."""
    cur = conn.cursor()
    try:
        cur.execute("SELECT 1 FROM terminacion WHERE id = %s", (terminacion_id,))
        return cur.fetchone() is not None
    finally:
        cur.close()


def delete_terminacion_by_id(conn, terminacion_id: int) -> None:
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM terminacion WHERE id = %s", (terminacion_id,))
    finally:
        cur.close()
