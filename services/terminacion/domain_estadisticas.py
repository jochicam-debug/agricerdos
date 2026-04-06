"""
Estadísticas terminación: limpieza, objetivos y series previas a graficar.

Sin I/O ni matplotlib; paridad con la lógica histórica en ``estadisticas_terminacion``.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


def to_float_estadisticas(x):
    if pd.isna(x):
        return np.nan
    try:
        return float(str(x).strip().replace(",", "."))
    except Exception:
        return np.nan


def get_objetivo(df_obj: pd.DataFrame, seccion: str, metrica: str, tipo: str):
    """
    Busca en tabla 'objetivos' (dataframe) una fila que coincida con
    seccion/metrica/tipo. Soporta columna 'objetivo' o 'valor'.
    """
    try:
        f = (
            df_obj["seccion"].astype(str).str.lower().eq(seccion)
            & df_obj["metrica"].astype(str).str.lower().eq(metrica)
            & df_obj["tipo"].astype(str).str.lower().eq(tipo)
        )
        if not f.any():
            return None
        col_val = None
        for c in ["objetivo", "valor"]:
            if c in df_obj.columns:
                col_val = c
                break
        if not col_val:
            return None
        val = df_obj.loc[f, col_val].iloc[0]
        return to_float_estadisticas(val)
    except Exception:
        return None


def _a_lunes(serie_fechas):
    p = pd.PeriodIndex(pd.to_datetime(serie_fechas), freq="W-MON")
    return p.to_timestamp()


def _weighted_avg(g):
    w = g["cantidad"].values.astype(float)
    v = g["peso_promedio"].values.astype(float)
    sw = w.sum()
    return np.nan if sw == 0 else float((v * w).sum() / sw)


@dataclass
class EstadisticasTerminacionPrepFail:
    message: str
    status: int


@dataclass
class EstadisticasTerminacionChartInputs:
    cantidad_semana: pd.Series
    cantidad_mes: pd.Series
    peso_semana: pd.Series
    peso_mes: pd.Series
    obj_cant_sem: float | None
    obj_cant_mes: float | None
    obj_peso_sem: float | None
    obj_peso_mes: float | None


def prepare_estadisticas_terminacion_inputs(
    df: pd.DataFrame, objetivos: pd.DataFrame
) -> EstadisticasTerminacionPrepFail | EstadisticasTerminacionChartInputs:
    """
    Normaliza ``terminacion`` y ``objetivos``, aplica reglas de limpieza y agregaciones.
    Devuelve inputs para gráficos o fallo con mensaje y código HTTP observables.
    """
    if df.empty:
        return EstadisticasTerminacionPrepFail("No hay datos válidos.", 200)

    df = df.copy()
    objetivos = objetivos.copy()

    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    objetivos.columns = objetivos.columns.str.strip().str.lower().str.replace(" ", "_")

    if not {"fecha", "cantidad", "peso_promedio"}.issubset(df.columns):
        return EstadisticasTerminacionPrepFail(
            "Faltan columnas necesarias en la tabla 'terminacion'.",
            400,
        )

    if "observaciones" in df.columns:
        obs = df["observaciones"].astype(str).str.lower()
        df = df[~obs.str.contains("resumen|total", na=False)]

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce", dayfirst=True)
    df["cantidad"] = pd.to_numeric(df["cantidad"], errors="coerce")
    df["peso_promedio"] = df["peso_promedio"].apply(to_float_estadisticas)

    mask_tot = (
        (df["peso_promedio"].notna())
        & (df["peso_promedio"] > 200)
        & (df["cantidad"] > 0)
    )
    df.loc[mask_tot, "peso_promedio"] = (
        df.loc[mask_tot, "peso_promedio"] / df.loc[mask_tot, "cantidad"]
    )

    df_cnt = df[
        df["fecha"].notna() & df["cantidad"].notna() & (df["cantidad"] > 0)
    ].copy()
    df_peso = df_cnt[
        df_cnt["peso_promedio"].notna() & (df_cnt["peso_promedio"] > 0)
    ].copy()
    if df_cnt.empty:
        return EstadisticasTerminacionPrepFail("No hay datos válidos.", 200)

    df_cnt["semana"] = _a_lunes(df_cnt["fecha"])
    df_cnt["mes"] = df_cnt["fecha"].dt.to_period("M").dt.to_timestamp()

    df_peso["semana"] = _a_lunes(df_peso["fecha"])
    df_peso["mes"] = df_peso["fecha"].dt.to_period("M").dt.to_timestamp()

    obj_cant_sem = get_objetivo(objetivos, "terminacion", "cantidad", "semanal")
    obj_cant_mes = get_objetivo(objetivos, "terminacion", "cantidad", "mensual")
    obj_peso_sem = get_objetivo(objetivos, "terminacion", "peso_promedio", "semanal")
    obj_peso_mes = get_objetivo(objetivos, "terminacion", "peso_promedio", "mensual")

    cantidad_semana = df_cnt.groupby("semana", as_index=True)["cantidad"].sum().sort_index()
    cantidad_mes = df_cnt.groupby("mes", as_index=True)["cantidad"].sum().sort_index()

    if not cantidad_semana.empty:
        start_p = cantidad_semana.index.min().to_period("W-MON")
        end_p = cantidad_semana.index.max().to_period("W-MON")
        full_weeks = pd.period_range(start=start_p, end=end_p, freq="W-MON").to_timestamp()
        cantidad_semana = cantidad_semana.reindex(full_weeks, fill_value=0)

    peso_semana = df_peso.groupby("semana").apply(_weighted_avg).sort_index()
    peso_semana.name = "peso_promedio"
    peso_mes = df_peso.groupby("mes").apply(_weighted_avg).sort_index()
    peso_mes.name = "peso_promedio"

    return EstadisticasTerminacionChartInputs(
        cantidad_semana=cantidad_semana,
        cantidad_mes=cantidad_mes,
        peso_semana=peso_semana,
        peso_mes=peso_mes,
        obj_cant_sem=obj_cant_sem,
        obj_cant_mes=obj_cant_mes,
        obj_peso_sem=obj_peso_sem,
        obj_peso_mes=obj_peso_mes,
    )
