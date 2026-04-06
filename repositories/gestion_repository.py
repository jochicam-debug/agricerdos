"""
Lecturas y escrituras PostgreSQL usadas por ``routes.gestion``.

Centraliza ``SELECT *`` y el INSERT de plan de reposición / reemplazo de objetivos
para que la ruta no mezcle SQL crudo con armado de contexto.
"""
from __future__ import annotations

from typing import Any, Mapping

import pandas as pd


def fetch_bajas_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM bajas", conn)


def fetch_objetivos_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM objetivos", conn)


def fetch_destete_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM destete", conn)


def fetch_recria_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM recria", conn)


def fetch_terminacion_dataframe(conn) -> pd.DataFrame:
    return pd.read_sql_query("SELECT * FROM terminacion", conn)


def insert_plan_reposicion(conn, payload: Mapping[str, Any]) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO plan_reposicion (
                fecha_iso, anio, mes,
                plantel_actual, plantel_obj_ingresado,
                objetivo_nuevas_madres, plantel_obj_efectivo,
                tasa_anual_pct, rep_prog_mensual_sobre_obj_efectivo,
                bajas_imprevistas, descartes_programados,
                ingresos_planificados, expansion_mes_actual_28s,
                rep_total_mes, nota
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                payload.get("fecha_iso"),
                payload.get("anio"),
                payload.get("mes"),
                payload.get("plantel_actual"),
                payload.get("plantel_obj_ingresado"),
                payload.get("objetivo_nuevas_madres"),
                payload.get("plantel_obj_efectivo"),
                payload.get("tasa_anual_pct"),
                payload.get("rep_prog_mensual_sobre_obj_efectivo"),
                payload.get("bajas_imprevistas"),
                payload.get("descartes_programados"),
                payload.get("ingresos_planificados"),
                payload.get("expansion_mes_actual_28s"),
                payload.get("rep_total_mes"),
                payload.get("nota"),
            ),
        )


def replace_objetivos_from_dataframe(conn, df: pd.DataFrame) -> None:
    """DELETE FROM objetivos + INSERT por fila (columnas seccion, metrica, valor, unidad, tipo)."""
    columnas = ["seccion", "metrica", "valor", "unidad", "tipo"]
    with conn.cursor() as cur:
        cur.execute("DELETE FROM objetivos")
        for _, row in df.iterrows():
            vals = [row.get(c, None) for c in columnas]
            cur.execute(
                """
                INSERT INTO objetivos (seccion, metrica, valor, unidad, tipo)
                VALUES (%s, %s, %s, %s, %s)
                """,
                vals,
            )
