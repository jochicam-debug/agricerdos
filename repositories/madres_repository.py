"""
Lecturas PostgreSQL usadas por rutas de madres (repro / listados / ficha).

La tabla de IA se resuelve con ``utils.repro_normalization`` (misma regla que
indicadores e inseminación): ``get_inseminacion_table_name`` / ``read_inseminacion_dataframe``.
"""
from __future__ import annotations

import re
from typing import Any, Optional, Tuple

import pandas as pd

_SAFE_TABLE = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def _assert_safe_table(name: str) -> str:
    if not name or not _SAFE_TABLE.match(name):
        raise ValueError(f"Nombre de tabla no permitido: {name!r}")
    return name


def fetch_madres_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM madres", conn)


def fetch_nacimientos_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM nacimientos", conn)


def resolve_inseminacion_table_name(conn) -> Optional[str]:
    """Delega en ``get_inseminacion_table_name`` (única regla de resolución de tabla IA)."""
    from utils.repro_normalization import get_inseminacion_table_name

    return get_inseminacion_table_name(conn)


def fetch_inseminacion_dataframe_fallback(conn) -> pd.DataFrame:
    """SELECT * sobre la tabla de IA resuelta por ``read_inseminacion_dataframe``."""
    from utils.repro_normalization import read_inseminacion_dataframe

    return read_inseminacion_dataframe(conn)


def fetch_inseminacion_for_listado_dnp(conn) -> pd.DataFrame:
    """Misma lectura que ``fetch_inseminacion_dataframe_fallback`` (listado DNP)."""
    return fetch_inseminacion_dataframe_fallback(conn)


def fetch_inseminacion_for_ficha(conn) -> Tuple[pd.DataFrame, Optional[str], Any]:
    """
    Tabla de IA alineada con ``utils.repro_normalization`` + nombre de PK si existe.

    Returns
    -------
    df, table_name, pk_column_raw
        Si no hay tabla de inseminación, ``(DataFrame(), None, None)``.
    """
    from utils.repro_normalization import (
        get_inseminacion_pk_column,
        get_inseminacion_table_name,
    )

    tab = get_inseminacion_table_name(conn)
    if not tab:
        return pd.DataFrame(), None, None
    t = _assert_safe_table(tab)
    df = pd.read_sql_query(f"SELECT * FROM {t}", conn)
    pk = get_inseminacion_pk_column(conn, tab)
    return df, tab, pk


def fetch_madre_row_by_name(conn, madre: str) -> pd.DataFrame:
    return pd.read_sql_query(
        "SELECT * FROM madres WHERE madre = %s LIMIT 1",
        conn,
        params=(madre,),
    )
