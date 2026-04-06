"""Tests unitarios de `services.dashboard_service` sin Flask ni PostgreSQL."""
from __future__ import annotations

from datetime import date, timedelta
from unittest.mock import MagicMock, patch

import pandas as pd

from services.dashboard_service import (
    get_capones_listos,
    get_kpis,
    get_madres_inactivas,
    get_ventas_mes,
)


def test_get_kpis_devuelve_ceros_si_falla_conexion():
    conn = MagicMock()
    conn.cursor.side_effect = RuntimeError("sin conexión")

    out = get_kpis(conn)

    assert out == {
        "kpi_madres": 0,
        "kpi_capones_engorde": 0,
        "kpi_destetados_mes": 0,
        "kpi_inseminaciones_mes": 0,
    }
    conn.cursor.assert_called_once()


@patch("services.dashboard_service.read_sql_query_compat")
def test_get_ventas_mes_sin_datos(mock_compat):
    mock_compat.return_value = pd.DataFrame()
    conn = MagicMock()

    out = get_ventas_mes(conn)

    assert out["ventas_animales_mes"] == 0
    assert out["kg_vendidos_mes"] == 0.0
    assert out["precio_promedio_kg_mes"] == 0.0
    assert out["facturacion_mes"] == 0.0
    mock_compat.assert_called_once()


@patch("services.dashboard_service.read_sql_query_compat")
def test_get_capones_listos_sin_terminacion(mock_compat):
    mock_compat.return_value = pd.DataFrame()
    conn = MagicMock()

    out = get_capones_listos(conn, rango_dias=20)

    assert out == []
    mock_compat.assert_called_once()


@patch("services.dashboard_service.get_inseminacion_table_name", return_value=None)
@patch("services.dashboard_service.read_sql_query_compat")
@patch("services.dashboard_service.pd.read_sql_query")
def test_get_madres_inactivas_todas_activas(
    mock_read_sql, mock_compat, _mock_tabla_ia
):
    conn = MagicMock()
    hoy = date.today()
    reciente = hoy - timedelta(days=10)

    df_madres = pd.DataFrame(
        {
            "madre": ["101", "202"],
            "estado": ["activa", "activa"],
        }
    )
    mock_read_sql.return_value = df_madres

    df_nac = pd.DataFrame(
        {
            "madre": ["101", "202"],
            "fecha": [reciente, reciente],
        }
    )
    mock_compat.return_value = df_nac

    out = get_madres_inactivas(conn, limite_dias=140)

    assert out == []
