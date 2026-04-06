"""Carga DRT para indicadores: queries, normalización y ausencia de duplicación en rutas."""
from __future__ import annotations

import inspect
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from repositories.indicadores_drt_historial import (
    fetch_historial_promedios_destete_recria,
    insert_historial_promedios_destete_recria,
)
from services.indicadores_drt import load_and_normalize_drt

FETCH_COLS = [
    "id",
    "guardado_at",
    "n_sem_dest",
    "n_sem_rec",
    "n_mes_dest",
    "n_mes_rec",
    "prom_dest_sem",
    "prom_rec_sem",
    "diff_sem",
    "pct_sem",
    "prom_dest_mes",
    "prom_rec_mes",
    "diff_mes",
    "pct_mes",
]

INSERT_KEYS = frozenset(
    {
        "n_sem_dest",
        "n_sem_rec",
        "n_mes_dest",
        "n_mes_rec",
        "prom_dest_sem",
        "prom_rec_sem",
        "diff_sem",
        "pct_sem",
        "prom_dest_mes",
        "prom_rec_mes",
        "diff_mes",
        "pct_mes",
    }
)


def test_load_and_normalize_drt_same_select_order_and_queries():
    queries: list[str] = []

    def fake_read_sql(q, _conn):
        queries.append(q.strip())
        return pd.DataFrame()

    with patch("services.indicadores_drt.pd.read_sql_query", side_effect=fake_read_sql):
        d, r, t = load_and_normalize_drt(MagicMock())

    assert queries == [
        "SELECT * FROM destete",
        "SELECT * FROM recria",
        "SELECT * FROM terminacion",
    ]
    assert d.empty and r.empty
    assert isinstance(t, pd.DataFrame)


def test_load_and_normalize_drt_returns_three_normalized_frames():
    """Caso normal: destete y recría con eventos válidos; terminación con cantidad."""
    raw_d = pd.DataFrame(
        {
            "fecha": ["2024-06-10"],
            "cantidad": [5],
            "peso_total": [100.0],
            "peso_promedio": [20.0],
            "sector": ["A"],
        }
    )
    raw_r = pd.DataFrame(
        {
            "fecha": ["2024-06-11"],
            "cantidad": [3],
            "peso_total": [30.0],
        }
    )
    raw_t = pd.DataFrame(
        {
            "fecha": ["2024-06-12"],
            "cantidad": [8],
        }
    )
    queue = [raw_d, raw_r, raw_t]

    def fake_read_sql(_q, _conn):
        return queue.pop(0).copy()

    with patch("services.indicadores_drt.pd.read_sql_query", side_effect=fake_read_sql):
        d, r, t = load_and_normalize_drt(MagicMock())

    assert not d.empty
    assert "Fecha" in d.columns and "Cantidad" in d.columns
    assert not r.empty
    assert "Fecha" in r.columns and "Cantidad" in r.columns and "Peso Total" in r.columns
    assert not t.empty
    assert list(t.columns) == ["Fecha", "Cantidad"]
    assert int(t["Cantidad"].iloc[0]) == 8


def test_load_and_normalize_drt_terminacion_error_other_two_intact():
    """Si falla la lectura de terminación, se usa DataFrame vacío; D y R siguen el pipeline normal."""

    def fake_read_sql(q, _conn):
        if "terminacion" in q:
            raise OSError("simulated terminacion failure")
        if "destete" in q:
            return pd.DataFrame(
                {
                    "fecha": ["2024-05-01"],
                    "cantidad": [4],
                    "peso_total": [40.0],
                    "peso_promedio": [10.0],
                }
            )
        if "recria" in q:
            return pd.DataFrame(
                {
                    "fecha": ["2024-05-02"],
                    "cantidad": [2],
                    "peso_total": [20.0],
                }
            )
        return pd.DataFrame()

    with patch("services.indicadores_drt.pd.read_sql_query", side_effect=fake_read_sql):
        d, r, t = load_and_normalize_drt(MagicMock())

    assert not d.empty
    assert not r.empty
    assert t.empty


def test_routes_drt_handlers_use_shared_loader_no_read_sql_in_body():
    """Las dos vistas llaman una sola vez a load_and_normalize_drt y no repiten read_sql."""
    import routes.indicadores as ri

    for name in ("seguimiento_destete_recria", "evolucion_promedios_drt"):
        src = inspect.getsource(getattr(ri, name))
        assert src.count("load_and_normalize_drt(conn)") == 1, name
        assert "read_sql_query" not in src, f"{name} no debe contener read_sql_query"


def test_historial_insert_same_contract_keys_and_table_name():
    conn = MagicMock()
    cur = MagicMock()
    conn.cursor.return_value = cur
    payload = {k: (1 if k.startswith("n_") else 0.0) for k in INSERT_KEYS}
    insert_historial_promedios_destete_recria(conn, payload)
    cur.execute.assert_called_once()
    sql, arg = cur.execute.call_args[0]
    assert "historial_promedios_destete_recria" in sql
    assert "INSERT INTO" in sql
    assert arg is payload
    conn.commit.assert_not_called()


def test_historial_fetch_same_contract_dict_list():
    row = tuple(range(14))
    cur = MagicMock()
    cur.description = [(c,) for c in FETCH_COLS]
    cur.fetchall.return_value = [row]
    conn = MagicMock()
    conn.cursor.return_value = cur

    out = fetch_historial_promedios_destete_recria(conn, 60)

    assert len(out) == 1
    assert set(out[0].keys()) == set(FETCH_COLS)
    assert out[0]["id"] == 0
    cur.execute.assert_called_once()
    sql, lim = cur.execute.call_args[0]
    assert "FROM historial_promedios_destete_recria" in sql
    assert "ORDER BY guardado_at DESC" in sql
    assert lim == (60,)
