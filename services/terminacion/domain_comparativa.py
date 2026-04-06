"""
Comparativas y ventanas de terminación (KPI indicadores / evolución).

Lógica movida desde ``helpers/terminacion``; mantener paridad de resultados.
"""
from __future__ import annotations

import pandas as pd

from services.destete import prom_destete_sem_hasta_fecha


def cantidad_ventana_iso_mes_generico(df, last_weeks, last_months):
    """Como estadísticas destete pero solo suma Cantidad (útil para terminación sin peso)."""
    if df is None or df.empty:
        return pd.DataFrame(), pd.DataFrame()
    hoy = pd.Timestamp.today().normalize()
    iso = df["Fecha"].dt.isocalendar()
    tmp = df.copy()
    tmp["iso_year"] = iso.year.astype(int)
    tmp["iso_week"] = iso.week.astype(int)
    semanal = tmp.groupby(["iso_year", "iso_week"], as_index=False).agg(
        Cantidad=("Cantidad", "sum")
    )
    semanal = semanal.sort_values(["iso_year", "iso_week"]).tail(int(last_weeks))
    tmp["Mes"] = tmp["Fecha"].dt.to_period("M")
    mensual = tmp.groupby("Mes", as_index=False).agg(Cantidad=("Cantidad", "sum"))
    fin = hoy.to_period("M")
    idx = pd.period_range(end=fin, periods=int(last_months), freq="M")
    mensual = (
        mensual.set_index("Mes")
        .reindex(idx, fill_value=0)
        .reset_index()
        .rename(columns={"index": "Mes"})
    )
    return semanal, mensual


def terminacion_df_cantidad(raw_df):
    """Cantidad por evento para series temporales (misma idea que estadísticas terminación)."""
    if raw_df is None or raw_df.empty:
        return pd.DataFrame()
    df = raw_df.copy()
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    if "fecha" not in df.columns or "cantidad" not in df.columns:
        return pd.DataFrame()
    df["Fecha"] = pd.to_datetime(df["fecha"], errors="coerce", dayfirst=True)
    df["Cantidad"] = pd.to_numeric(df["cantidad"], errors="coerce")
    if "observaciones" in df.columns:
        obs = df["observaciones"].astype(str).str.lower()
        df = df[~obs.str.contains("resumen|total", na=False)]
    df = df.dropna(subset=["Fecha", "Cantidad"])
    df = df[df["Cantidad"] > 0]
    hoy = pd.Timestamp.today().normalize()
    df = df[df["Fecha"] <= hoy]
    return df[["Fecha", "Cantidad"]]


def prom_term_sem_hasta_fecha(df_t, as_of, last_weeks):
    """Misma ventana ISO que destete/terminación (``cantidad_ventana_iso_mes_generico``)."""
    return prom_destete_sem_hasta_fecha(df_t, as_of, last_weeks)


def prom_term_mes_hasta_fecha(df_t, as_of, last_months):
    """Últimos ``last_months`` meses calendario con ceros (como destete y terminación en KPI)."""
    if df_t is None or df_t.empty:
        return None
    df = df_t[df_t["Fecha"] <= as_of]
    if df.empty:
        return None
    fin = as_of.to_period("M")
    idx = pd.period_range(end=fin, periods=int(last_months), freq="M")
    tmp = df.copy()
    tmp["Mes"] = tmp["Fecha"].dt.to_period("M")
    mensual = tmp.groupby("Mes", as_index=False).agg(Cantidad=("Cantidad", "sum"))
    mensual = (
        mensual.set_index("Mes")
        .reindex(idx, fill_value=0)
        .reset_index()
        .rename(columns={"index": "Mes"})
    )
    if mensual.empty:
        return None
    return float(mensual["Cantidad"].mean())
