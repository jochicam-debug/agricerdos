"""
Dominio estadístico unificado de Recría.

Reglas de negocio (fuente única para estadísticas web, indicadores y evolución):

- Tras parseo numérico se excluyen filas con Cantidad nula, no finita o <= 0,
  sin Fecha válida o sin Peso Total válido (finito).
- ``Peso Promedio`` por evento se recalcula siempre como Peso Total / Cantidad;
  no se usa la columna ``peso_promedio`` de BD en la capa analítica.
- En agregaciones por semana / mes / año el peso del bucket es ponderado:
  sum(Peso Total) / sum(Cantidad), no la media de promedios por evento.
- Semana ISO con ancla en **lunes**: ``fecha_semana = Fecha - weekday`` días.
  Toda serie semanal (barras y evolución de peso) usa esa misma clave temporal.

Ver también notas en ``docs/recria_estadisticas_dominio.md``.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

LAST_WEEKS_DEFAULT = 54
LAST_MONTHS_DEFAULT = 12


class RecriaMissingColumnsError(ValueError):
    """Faltan columnas obligatorias (fecha, cantidad, peso_total/peso) en el DataFrame crudo."""


def _pick_columns(raw_df: pd.DataFrame) -> tuple[str | None, str | None, str | None, str | None]:
    col_map_lower = {c.lower().strip(): c for c in raw_df.columns}

    def pick(opciones: list[str]) -> str | None:
        for op in opciones:
            if op.lower() in col_map_lower:
                return col_map_lower[op.lower()]
        return None

    c_fecha = pick(["fecha"])
    c_sector = pick(["sector", "pista"])
    c_cant = pick(["cantidad"])
    c_peso = pick(["peso_total", "peso"])
    return c_fecha, c_sector, c_cant, c_peso


def normalize_recria_events_df(raw_df: pd.DataFrame | None) -> pd.DataFrame:
    """
    Normaliza eventos crudos desde SQL al esquema analítico canónico.

    Columnas de entrada flexibles: fecha; sector o pista; cantidad;
    peso_total o peso. La columna peso_promedio en BD, si existe, se ignora.

    Raises
    ------
    RecriaMissingColumnsError
        Si faltan fecha, cantidad o peso (peso_total/peso).
    """
    if raw_df is None or raw_df.empty:
        return pd.DataFrame()

    c_fecha, c_sector, c_cant, c_peso = _pick_columns(raw_df)
    if c_fecha is None or c_cant is None or c_peso is None:
        raise RecriaMissingColumnsError(
            "Se requieren columnas fecha, cantidad y peso_total (o peso)."
        )

    rename_map: dict[str, str] = {
        c_fecha: "Fecha",
        c_cant: "Cantidad",
        c_peso: "Peso Total",
    }
    if c_sector:
        rename_map[c_sector] = "Sector"

    df = raw_df.rename(columns=rename_map)
    if "Sector" not in df.columns:
        df = df.copy()
        df["Sector"] = ""

    df = df.copy()
    df["Fecha"] = pd.to_datetime(df["Fecha"], errors="coerce")
    df["Cantidad"] = pd.to_numeric(df["Cantidad"], errors="coerce")
    df["Peso Total"] = pd.to_numeric(df["Peso Total"], errors="coerce")

    df = df.dropna(subset=["Fecha", "Cantidad", "Peso Total"])
    ok = (
        np.isfinite(df["Cantidad"].to_numpy(dtype=float))
        & np.isfinite(df["Peso Total"].to_numpy(dtype=float))
        & (df["Cantidad"] > 0)
    )
    df = df.loc[ok].copy()

    if df.empty:
        return df

    df["Peso Promedio"] = df["Peso Total"] / df["Cantidad"]

    iso = df["Fecha"].dt.isocalendar()
    df["Semana"] = iso.week.astype(int)
    df["Año_Semana"] = iso.year.astype(str) + "-S" + df["Semana"].astype(str).str.zfill(2)
    df["fecha_semana"] = df["Fecha"] - pd.to_timedelta(df["Fecha"].dt.weekday, unit="d")
    df["Año"] = df["Fecha"].dt.year
    df["Mes"] = df["Fecha"].dt.to_period("M").astype(str)

    return df


def _ensure_normalized_for_series(df_r: pd.DataFrame) -> pd.DataFrame:
    """Si el DataFrame ya viene de ``normalize_recria_events_df``, se devuelve copia; si no, intenta normalizar columnas mínimas o añade auxiliares."""
    if df_r is None or df_r.empty:
        return pd.DataFrame()
    need = {"Fecha", "Cantidad", "Peso Total", "fecha_semana", "Año_Semana", "Mes"}
    if need.issubset(df_r.columns):
        return df_r.copy()
    if {"Fecha", "Cantidad", "Peso Total"}.issubset(df_r.columns):
        d = df_r.copy()
        if not pd.api.types.is_datetime64_any_dtype(d["Fecha"]):
            d["Fecha"] = pd.to_datetime(d["Fecha"], errors="coerce")
        d["Cantidad"] = pd.to_numeric(d["Cantidad"], errors="coerce")
        d["Peso Total"] = pd.to_numeric(d["Peso Total"], errors="coerce")
        d = d.dropna(subset=["Fecha", "Cantidad", "Peso Total"])
        ok = (
            np.isfinite(d["Cantidad"].to_numpy(dtype=float))
            & np.isfinite(d["Peso Total"].to_numpy(dtype=float))
            & (d["Cantidad"] > 0)
        )
        d = d.loc[ok].copy()
        if d.empty:
            return d
        iso = d["Fecha"].dt.isocalendar()
        d["Semana"] = iso.week.astype(int)
        d["Año_Semana"] = iso.year.astype(str) + "-S" + d["Semana"].astype(str).str.zfill(2)
        d["fecha_semana"] = d["Fecha"] - pd.to_timedelta(d["Fecha"].dt.weekday, unit="d")
        d["Año"] = d["Fecha"].dt.year
        d["Mes"] = d["Fecha"].dt.to_period("M").astype(str)
        return d
    return pd.DataFrame()


def build_recria_quantity_series(
    df_r: pd.DataFrame,
    *,
    last_weeks: int = LAST_WEEKS_DEFAULT,
    last_months: int = LAST_MONTHS_DEFAULT,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Series semanal y mensual de **cantidad** (suma por bucket).

    Semanal: ``Año_Semana`` + ``fecha_semana`` (lunes ISO), últimas ``last_weeks`` barras.
    Mensual: etiqueta ``Mes`` (periodo YYYY-MM), últimas ``last_months`` barras.
    """
    df = _ensure_normalized_for_series(df_r)
    if df.empty:
        return pd.DataFrame(), pd.DataFrame()

    resumen_semanal_df = (
        df.groupby(["Año_Semana", "fecha_semana"], as_index=False)
        .agg({"Cantidad": "sum"})
        .sort_values("fecha_semana")
        .tail(int(last_weeks))
    )
    resumen_mensual_df = (
        df.groupby("Mes", as_index=False)
        .agg({"Cantidad": "sum"})
        .sort_values("Mes")
        .tail(int(last_months))
    )
    return resumen_semanal_df, resumen_mensual_df


def _series_peso_ponderado(df: pd.DataFrame, by: str) -> pd.Series:
    """``sum(Peso Total) / sum(Cantidad)`` por bucket ``by``."""
    g = df.groupby(by, as_index=True).agg(
        _c=("Cantidad", "sum"),
        _p=("Peso Total", "sum"),
    )
    out = g["_p"] / g["_c"]
    return out.replace([np.inf, -np.inf], np.nan).dropna().sort_index()


def build_recria_chart_payload(raw_df: pd.DataFrame | None) -> dict[str, Any]:
    """
    Payload para ``estadisticas_recria.html`` (Chart.js).

    Incluye ``resumen_semanal``, ``resumen_mensual``, ``resumen_anual``,
    ``evolucion_peso`` con la misma forma de claves que esperaba la ruta histórica.

    Raises
    ------
    RecriaMissingColumnsError
        Si el DataFrame crudo no tiene columnas mínimas.
    """
    norm = normalize_recria_events_df(raw_df)

    empty_payload: dict[str, Any] = {
        "resumen_semanal": {
            "Año-Semana": [],
            "Cantidad": [],
            "PromedioCantidad": 0.0,
            "Peso Promedio": [],
        },
        "resumen_mensual": {
            "Mes": [],
            "Cantidad": [],
            "PromedioCantidad": 0.0,
            "Peso Promedio": [],
        },
        "resumen_anual": {
            "Año": [],
            "Cantidad": [],
            "PromedioCantidad": 0.0,
            "Peso Promedio": [],
        },
        "evolucion_peso": {
            "Semanal": {"Fechas": [], "Peso": []},
            "Mensual": {"Fechas": [], "Peso": []},
            "Anual": {"Fechas": [], "Peso": []},
        },
    }

    if norm.empty:
        return empty_payload

    df = norm

    # --- Agregados con peso ponderado por bucket ---
    sem_g = (
        df.groupby(["Año_Semana", "fecha_semana"], as_index=False)
        .agg(Cantidad=("Cantidad", "sum"), _pt=("Peso Total", "sum"))
        .sort_values("fecha_semana")
    )
    sem_g["Peso Promedio"] = sem_g["_pt"] / sem_g["Cantidad"]
    sem_g = sem_g.drop(columns=["_pt"]).tail(LAST_WEEKS_DEFAULT)

    mes_g = (
        df.groupby("Mes", as_index=False)
        .agg(Cantidad=("Cantidad", "sum"), _pt=("Peso Total", "sum"))
        .sort_values("Mes")
        .tail(LAST_MONTHS_DEFAULT)
    )
    mes_g["Peso Promedio"] = mes_g["_pt"] / mes_g["Cantidad"]
    mes_g = mes_g.drop(columns=["_pt"])

    an_g = (
        df.groupby("Año", as_index=False)
        .agg(Cantidad=("Cantidad", "sum"), _pt=("Peso Total", "sum"))
        .sort_values("Año")
    )
    an_g["Peso Promedio"] = an_g["_pt"] / an_g["Cantidad"]
    an_g = an_g.drop(columns=["_pt"])

    promedio_cantidad_semanal = float(sem_g["Cantidad"].mean()) if not sem_g.empty else 0.0
    promedio_cantidad_mensual = float(mes_g["Cantidad"].mean()) if not mes_g.empty else 0.0
    promedio_cantidad_anual = float(an_g["Cantidad"].mean()) if not an_g.empty else 0.0

    # Evolución peso: misma ancla lunes ISO que resúmenes (no pd.Grouper 'W' genérico)
    evo_sem = _series_peso_ponderado(df, "fecha_semana")
    mes_ev = _series_peso_ponderado(df, "Mes")
    an_ev = _series_peso_ponderado(df, "Año")

    return {
        "resumen_semanal": {
            "Año-Semana": sem_g["Año_Semana"].tolist(),
            "Cantidad": sem_g["Cantidad"].tolist(),
            "PromedioCantidad": round(promedio_cantidad_semanal, 2),
            "Peso Promedio": sem_g["Peso Promedio"].round(2).tolist(),
        },
        "resumen_mensual": {
            "Mes": mes_g["Mes"].tolist(),
            "Cantidad": mes_g["Cantidad"].tolist(),
            "PromedioCantidad": round(promedio_cantidad_mensual, 2),
            "Peso Promedio": mes_g["Peso Promedio"].round(2).tolist(),
        },
        "resumen_anual": {
            "Año": an_g["Año"].tolist(),
            "Cantidad": an_g["Cantidad"].tolist(),
            "PromedioCantidad": round(promedio_cantidad_anual, 2),
            "Peso Promedio": an_g["Peso Promedio"].round(2).tolist(),
        },
        "evolucion_peso": {
            "Semanal": {
                "Fechas": [ts.strftime("%Y-%m-%d") for ts in evo_sem.index],
                "Peso": [round(float(v), 2) for v in evo_sem.values],
            },
            "Mensual": {
                "Fechas": [str(m) for m in mes_ev.index],
                "Peso": [round(float(v), 2) for v in mes_ev.values],
            },
            "Anual": {
                "Fechas": [str(y) for y in an_ev.index],
                "Peso": [round(float(v), 2) for v in an_ev.values],
            },
        },
    }


def recria_df_como_estadisticas(raw_df: pd.DataFrame | None) -> pd.DataFrame:
    """
    Wrapper público: normaliza el DataFrame crudo para indicadores y estadísticas.

    Si faltan columnas obligatorias, devuelve DataFrame vacío (comportamiento
    histórico frente a ``ValueError`` para no romper llamadas que esperan ``.empty``).
    """
    try:
        return normalize_recria_events_df(raw_df)
    except RecriaMissingColumnsError:
        return pd.DataFrame()


def recria_series_cantidad_como_estadisticas(
    df_r: pd.DataFrame | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Wrapper público: delega en ``build_recria_quantity_series``."""
    if df_r is None or df_r.empty:
        return pd.DataFrame(), pd.DataFrame()
    return build_recria_quantity_series(df_r)


def prom_recria_sem_hasta_fecha(df_r: pd.DataFrame | None, as_of, last_weeks) -> float | None:
    """Promedio de cantidad en las últimas ``last_weeks`` barras semanales hasta ``as_of``."""
    if df_r is None or df_r.empty:
        return None
    df = _ensure_normalized_for_series(df_r)
    if df.empty:
        return None
    as_of_ts = pd.Timestamp(as_of).normalize()
    df = df.loc[df["Fecha"] <= as_of_ts].copy()
    if df.empty:
        return None
    sem_df, _ = build_recria_quantity_series(df, last_weeks=int(last_weeks), last_months=LAST_MONTHS_DEFAULT)
    if sem_df.empty:
        return None
    return float(sem_df["Cantidad"].mean())


def prom_recria_mes_hasta_fecha(df_r: pd.DataFrame | None, as_of, last_months) -> float | None:
    """Promedio de cantidad en los últimos ``last_months`` meses hasta ``as_of``."""
    if df_r is None or df_r.empty:
        return None
    df = _ensure_normalized_for_series(df_r)
    if df.empty:
        return None
    as_of_ts = pd.Timestamp(as_of).normalize()
    df = df.loc[df["Fecha"] <= as_of_ts].copy()
    if df.empty:
        return None
    _, mes_df = build_recria_quantity_series(df, last_weeks=LAST_WEEKS_DEFAULT, last_months=int(last_months))
    if mes_df.empty:
        return None
    return float(mes_df["Cantidad"].mean())
