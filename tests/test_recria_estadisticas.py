"""Tests del dominio estadístico unificado de Recría (`services/recria/domain_estadisticas.py`)."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from services.recria import (
    prom_recria_mes_hasta_fecha,
    prom_recria_sem_hasta_fecha,
    recria_df_como_estadisticas,
    recria_series_cantidad_como_estadisticas,
)
from services.recria.domain_estadisticas import (
    RecriaMissingColumnsError,
    build_recria_chart_payload,
    build_recria_quantity_series,
    normalize_recria_events_df,
)


def test_normalize_flexible_columns_sector_pista_peso():
    raw = pd.DataFrame(
        {
            "Fecha": ["2024-06-10"],
            "Pista": ["A"],
            "cantidad": [5],
            "peso": [50.0],
        }
    )
    out = normalize_recria_events_df(raw)
    assert len(out) == 1
    assert out["Sector"].iloc[0] == "A"
    assert out["Cantidad"].iloc[0] == 5
    assert out["Peso Total"].iloc[0] == 50.0
    assert abs(float(out["Peso Promedio"].iloc[0]) - 10.0) < 1e-9


def test_normalize_excludes_non_positive_cantidad():
    raw = pd.DataFrame(
        {
            "fecha": ["2024-01-01", "2024-01-02", "2024-01-03"],
            "sector": ["", "", ""],
            "cantidad": [1, 0, -2],
            "peso_total": [10.0, 5.0, 5.0],
        }
    )
    out = normalize_recria_events_df(raw)
    assert len(out) == 1
    assert out["Cantidad"].iloc[0] == 1


def test_normalize_excludes_invalid_fecha_or_peso():
    raw = pd.DataFrame(
        {
            "fecha": ["2024-01-01", "not-a-date", "2024-01-03"],
            "cantidad": [1, 1, 1],
            "peso_total": [10.0, 10.0, np.nan],
        }
    )
    out = normalize_recria_events_df(raw)
    assert len(out) == 1


def test_normalize_recomputes_peso_promedio_ignores_stored_column():
    raw = pd.DataFrame(
        {
            "fecha": ["2024-01-01"],
            "cantidad": [4],
            "peso_total": [40.0],
            "peso_promedio": [99.99],
        }
    )
    out = normalize_recria_events_df(raw)
    assert abs(float(out["Peso Promedio"].iloc[0]) - 10.0) < 1e-9


def test_recria_df_como_estadisticas_empty_on_missing_columns():
    raw = pd.DataFrame({"solo_x": [1]})
    out = recria_df_como_estadisticas(raw)
    assert out.empty


def test_quantity_series_iso_week_monday_and_tail():
    # 60 distinct ISO weeks with one animal each -> tail 54
    fechas = pd.date_range("2023-01-02", periods=60, freq="7D")
    raw = pd.DataFrame(
        {
            "fecha": fechas,
            "cantidad": [1] * 60,
            "peso_total": [10.0] * 60,
        }
    )
    df_r = normalize_recria_events_df(raw)
    sem_df, mes_df = build_recria_quantity_series(df_r, last_weeks=54, last_months=12)
    assert len(sem_df) == 54
    assert sem_df["Cantidad"].sum() == 54
    # Monday anchor: first row's fecha_semana should be Monday
    assert all(sem_df["fecha_semana"].dt.weekday == 0)


def test_weighted_peso_not_mean_of_averages():
    raw = pd.DataFrame(
        {
            "fecha": ["2024-01-01", "2024-01-02"],
            "cantidad": [10, 5],
            "peso_total": [100.0, 40.0],
        }
    )
    payload = build_recria_chart_payload(raw)
    # Same calendar year -> one annual bucket
    assert payload["resumen_anual"]["Año"] == [2024]
    w = payload["resumen_anual"]["Peso Promedio"][0]
    assert abs(w - (140.0 / 15.0)) < 0.02
    wrong_mean_of_avgs = (10.0 + 8.0) / 2.0
    assert abs(w - wrong_mean_of_avgs) > 0.1


def test_week_definition_consistent_resumen_vs_evolucion():
    """Resumen semanal y evolución semanal deben usar la misma clave (lunes ISO)."""
    raw = pd.DataFrame(
        {
            "fecha": ["2024-01-01", "2024-01-03"],
            "cantidad": [10, 5],
            "peso_total": [100.0, 40.0],
        }
    )
    payload = build_recria_chart_payload(raw)
    sem_labels = payload["resumen_semanal"]["Año-Semana"]
    assert len(sem_labels) == 1
    evo_dates = payload["evolucion_peso"]["Semanal"]["Fechas"]
    assert len(evo_dates) == 1
    assert evo_dates[0] == "2024-01-01"
    assert abs(payload["resumen_semanal"]["Peso Promedio"][0] - (140.0 / 15.0)) < 0.02
    assert abs(payload["evolucion_peso"]["Semanal"]["Peso"][0] - (140.0 / 15.0)) < 0.02


def test_prom_wrappers_delegate_and_match_series():
    raw = pd.DataFrame(
        {
            "fecha": ["2024-01-01", "2024-01-08"],
            "cantidad": [10, 30],
            "peso_total": [100.0, 300.0],
        }
    )
    df_r = recria_df_como_estadisticas(raw)
    sem_df, _ = recria_series_cantidad_como_estadisticas(df_r)
    assert len(sem_df) == 2
    p = prom_recria_sem_hasta_fecha(df_r, pd.Timestamp("2025-12-31"), last_weeks=2)
    assert p is not None
    assert abs(p - float(sem_df["Cantidad"].mean())) < 1e-9

    raw_m = pd.DataFrame(
        {
            "fecha": ["2024-01-15", "2024-02-15"],
            "cantidad": [5, 15],
            "peso_total": [50.0, 150.0],
        }
    )
    df_m = recria_df_como_estadisticas(raw_m)
    _, mes_df = recria_series_cantidad_como_estadisticas(df_m)
    p_m = prom_recria_mes_hasta_fecha(df_m, pd.Timestamp("2025-12-31"), last_months=2)
    assert p_m is not None
    assert abs(p_m - float(mes_df["Cantidad"].mean())) < 1e-9


def test_normalize_raises_on_missing_required():
    with pytest.raises(RecriaMissingColumnsError):
        normalize_recria_events_df(pd.DataFrame({"fecha": ["2024-01-01"]}))
