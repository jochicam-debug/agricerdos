"""
Lecturas pandas sobre PostgreSQL: movimientos manuales e historial unificado.

Escrituras: ``repositories.finanzas_repository`` (insert/update/delete movimiento).
"""
from __future__ import annotations

from typing import Any

import pandas as pd

from config.tables import INGRESOS_EGRESOS_TABLE


def _normalize_ie_tipo_series(s: pd.Series) -> pd.Series:
    s = s.astype(str).str.lower().str.strip()
    return s.replace(
        {
            "gasto": "egreso",
            "salida": "egreso",
            "entrada": "ingreso",
        }
    )


def fetch_movimientos_manuales_filtrados(
    conn,
    *,
    tipo: str,
    fecha_desde: str,
    fecha_hasta: str,
) -> pd.DataFrame:
    if tipo == "gasto":
        tipo = "egreso"

    query = f"""
        SELECT
            id,
            fecha,
            LOWER(COALESCE(tipo, '')) AS tipo,
            categoria,
            descripcion,
            monto_ AS monto
        FROM {INGRESOS_EGRESOS_TABLE}
        WHERE 1=1
    """
    params: list[Any] = []

    if tipo in ("ingreso", "egreso"):
        if tipo == "egreso":
            query += " AND LOWER(COALESCE(tipo, '')) IN ('egreso', 'gasto')"
        else:
            query += " AND LOWER(COALESCE(tipo, '')) = %s"
            params.append(tipo)

    if fecha_desde:
        query += " AND fecha >= %s"
        params.append(fecha_desde)

    if fecha_hasta:
        query += " AND fecha <= %s"
        params.append(fecha_hasta)

    query += " ORDER BY fecha DESC, id DESC"

    df = pd.read_sql_query(query, conn, params=params)
    if df.empty:
        return df

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df["tipo"] = _normalize_ie_tipo_series(df["tipo"])
    df["categoria"] = df["categoria"].fillna("").astype(str).str.strip()
    df["descripcion"] = df["descripcion"].fillna("").astype(str).str.strip()
    df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0.0)

    df.loc[df["categoria"].str.lower() == "none", "categoria"] = ""
    df.loc[df["descripcion"].str.lower() == "none", "descripcion"] = ""

    df = df.sort_values(["fecha", "id"], ascending=[False, False], na_position="last")
    df["fecha"] = df["fecha"].dt.strftime("%Y-%m-%d")
    df = df.where(pd.notnull(df), None)
    return df


def fetch_movimientos_historial(
    conn,
    *,
    fecha_desde: str,
    fecha_hasta: str,
    tipo: str,
) -> pd.DataFrame:
    """Unión movimientos manuales + filas sintéticas de ``ventas`` (listado historial)."""
    if tipo == "gasto":
        tipo = "egreso"

    query_ie = f"""
        SELECT
            id,
            fecha,
            LOWER(COALESCE(tipo, '')) AS tipo,
            categoria,
            descripcion,
            monto_ AS monto,
            'movimiento_manual' AS origen
        FROM {INGRESOS_EGRESOS_TABLE}
        WHERE 1=1
    """
    params_ie: list[Any] = []

    if fecha_desde:
        query_ie += " AND fecha >= %s"
        params_ie.append(fecha_desde)

    if fecha_hasta:
        query_ie += " AND fecha <= %s"
        params_ie.append(fecha_hasta)

    if tipo in ("ingreso", "egreso"):
        if tipo == "egreso":
            query_ie += " AND LOWER(COALESCE(tipo, '')) IN ('egreso', 'gasto')"
        else:
            query_ie += " AND LOWER(COALESCE(tipo, '')) = %s"
            params_ie.append(tipo)

    df_ie = pd.read_sql_query(query_ie, conn, params=params_ie)

    if not df_ie.empty:
        df_ie["tipo"] = _normalize_ie_tipo_series(df_ie["tipo"])
        df_ie["categoria"] = df_ie["categoria"].fillna("").astype(str).str.strip()
        df_ie["descripcion"] = df_ie["descripcion"].fillna("").astype(str).str.strip()
        df_ie["monto"] = pd.to_numeric(df_ie["monto"], errors="coerce").fillna(0.0)
        df_ie["origen"] = "movimiento_manual"
        df_ie.loc[df_ie["categoria"].str.lower() == "none", "categoria"] = ""
        df_ie.loc[df_ie["descripcion"].str.lower() == "none", "descripcion"] = ""

    query_v = """
        SELECT
            NULL::BIGINT AS id,
            fecha,
            'ingreso' AS tipo,
            'venta_animales' AS categoria,
            ('Venta a ' || COALESCE(cliente, '') ||
             CASE
               WHEN observaciones IS NOT NULL AND TRIM(observaciones) <> ''
               THEN ' - ' || observaciones
               ELSE ''
             END) AS descripcion,
            COALESCE(precio_total, 0) AS monto,
            'ventas' AS origen
        FROM ventas
        WHERE 1=1
    """
    params_v: list[Any] = []

    if fecha_desde:
        query_v += " AND fecha >= %s"
        params_v.append(fecha_desde)

    if fecha_hasta:
        query_v += " AND fecha <= %s"
        params_v.append(fecha_hasta)

    df_v = pd.read_sql_query(query_v, conn, params=params_v)

    if not df_v.empty:
        df_v["tipo"] = "ingreso"
        df_v["categoria"] = df_v["categoria"].fillna("venta_animales").astype(str).str.strip()
        df_v["descripcion"] = df_v["descripcion"].fillna("").astype(str).str.strip()
        df_v["monto"] = pd.to_numeric(df_v["monto"], errors="coerce").fillna(0.0)
        df_v["origen"] = "ventas"
        df_v.loc[df_v["categoria"].str.lower() == "none", "categoria"] = "venta_animales"
        df_v.loc[df_v["descripcion"].str.lower() == "none", "descripcion"] = ""

    frames = []
    if not df_ie.empty:
        frames.append(df_ie)
    if not df_v.empty:
        frames.append(df_v)

    if frames:
        df = pd.concat(frames, ignore_index=True)
    else:
        df = pd.DataFrame(columns=["id", "fecha", "tipo", "categoria", "descripcion", "monto", "origen"])

    if not df.empty:
        df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
        df["tipo"] = _normalize_ie_tipo_series(df["tipo"])
        df["categoria"] = df["categoria"].fillna("").astype(str).str.strip()
        df["descripcion"] = df["descripcion"].fillna("").astype(str).str.strip()
        df["monto"] = pd.to_numeric(df["monto"], errors="coerce").fillna(0.0)
        df.loc[df["categoria"].str.lower() == "none", "categoria"] = ""
        df.loc[df["descripcion"].str.lower() == "none", "descripcion"] = ""
        df = df.sort_values(["fecha", "id"], ascending=[False, False], na_position="last")
        df["fecha"] = df["fecha"].dt.strftime("%Y-%m-%d")
        df = df.where(pd.notnull(df), None)

    return df


def fetch_historial_union_dataframe(
    conn,
    *,
    fecha_desde: str,
    fecha_hasta: str,
    tipo: str,
    buscar: str = "",
) -> pd.DataFrame:
    """Alias retrocompatible; ``buscar`` se ignora aquí (aplicar en dominio/use case)."""
    return fetch_movimientos_historial(
        conn,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        tipo=tipo,
    )


def fetch_legacy_pdf_movimientos_raw(conn) -> pd.DataFrame:
    """
    Columnas explícitas para el PDF legacy (sin ``SELECT *``).
    Se normaliza a columnas de plantilla en dominio.
    """
    q = f"""
        SELECT
            fecha,
            LOWER(TRIM(COALESCE(tipo, ''))) AS tipo,
            COALESCE(categoria, '') AS categoria,
            COALESCE(descripcion, '') AS descripcion,
            COALESCE(monto_, 0) AS monto
        FROM {INGRESOS_EGRESOS_TABLE}
        ORDER BY fecha DESC, id DESC
    """
    return pd.read_sql_query(q, conn)


def fetch_resumen_movimientos(
    conn,
    *,
    tipo: str,
    fecha_desde: str,
    fecha_hasta: str,
) -> pd.DataFrame:
    """Misma base filtrada que el listado de ingresos/egresos (totales vía dominio)."""
    return fetch_movimientos_manuales_filtrados(
        conn, tipo=tipo, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
    )
