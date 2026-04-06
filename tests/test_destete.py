"""Tests básicos del dominio Destete (use cases, dominio listado, estadísticas)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest
from werkzeug.datastructures import ImmutableMultiDict

from services.destete import domain as destete_domain
from services.destete import use_cases as destete_uc


def _db_conn_context(mock_db_conn: MagicMock, conn: MagicMock) -> None:
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=conn)
    cm.__exit__ = MagicMock(return_value=False)
    mock_db_conn.return_value = cm


@patch("services.destete.use_cases.flash")
@patch("services.destete.use_cases.repo.delete_destete_by_id", return_value=1)
@patch("services.destete.use_cases.db_conn")
def test_run_delete_destete_success(mock_db_conn, mock_delete, mock_flash):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    destete_uc.run_delete_destete(42)
    mock_delete.assert_called_once_with(conn, 42)
    conn.commit.assert_called_once()
    assert any("eliminado" in str(c.args[0]).lower() for c in mock_flash.call_args_list)


@patch("services.destete.use_cases.flash")
@patch("services.destete.use_cases.repo.delete_destete_by_id", return_value=0)
@patch("services.destete.use_cases.db_conn")
def test_run_delete_destete_not_found(mock_db_conn, mock_delete, mock_flash):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    destete_uc.run_delete_destete(999)
    assert any("no existe" in str(c.args[0]).lower() for c in mock_flash.call_args_list)


@patch("services.destete.use_cases.flash")
@patch("services.destete.use_cases.repo.delete_destete_by_id", side_effect=RuntimeError("db"))
@patch("services.destete.use_cases.db_conn")
def test_run_delete_destete_error(mock_db_conn, mock_delete, mock_flash):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    destete_uc.run_delete_destete(1)
    assert mock_flash.called


@patch("services.destete.use_cases.url_for", return_value="/destete")
@patch("services.destete.use_cases.flash")
@patch("services.destete.use_cases.redirect")
@patch("services.destete.use_cases.validar_fecha_operativa", return_value=(True, None))
@patch("services.destete.use_cases.repo.insert_destete_event")
@patch("services.destete.use_cases.repo.fetch_destete_max_id", return_value=10)
@patch("services.destete.use_cases.db_conn")
def test_run_add_destete_post_one_row(
    mock_db_conn, mock_max_id, mock_insert, mock_val, mock_redirect, mock_flash, mock_url_for
):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    mock_redirect.return_value = "REDIRECT"
    out = destete_uc.run_add_destete_post(
        {
            "fecha[]": ["2024-06-15"],
            "sector[]": ["Norte"],
            "cantidad[]": ["12"],
            "peso_total[]": ["120.5"],
        }
    )
    mock_insert.assert_called_once()
    args = mock_insert.call_args[0]
    assert args[1] == 11
    assert args[3] == "Norte"
    assert args[4] == 12
    conn.commit.assert_called_once()
    assert out == "REDIRECT"


@patch("services.destete.use_cases.db_conn")
@patch(
    "services.destete.use_cases.repo.fetch_destete_row_by_id",
    return_value={
        "fecha": "2024-01-15",
        "sector": "S1",
        "cantidad": 8,
        "peso_total": 80.0,
        "peso_promedio": 10.0,
    },
)
def test_run_edit_destete_get_maps_template_keys(mock_fetch, mock_db_conn):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    ev = destete_uc.run_edit_destete_get(3)
    assert ev["Fecha"] == "2024-01-15"
    assert ev["Sector"] == "S1"
    assert ev["Cantidad"] == 8
    assert ev["Peso Total"] == 80.0
    assert ev["Peso Promedio"] == 10.0


@patch("services.destete.use_cases.flash")
@patch("services.destete.use_cases.repo.update_destete_event", return_value=1)
@patch("services.destete.use_cases.validar_fecha_operativa", return_value=(True, None))
@patch("services.destete.use_cases.db_conn")
def test_run_edit_destete_post_success(mock_db_conn, mock_val, mock_upd, mock_flash):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    ok, _ = destete_uc.run_edit_destete_post(
        5,
        {"fecha": "2024-06-01", "sector": "Este", "cantidad": "10", "peso_total": "100"},
    )
    assert ok is True
    mock_upd.assert_called_once()
    conn.commit.assert_called_once()


@patch("services.destete.domain.url_for", side_effect=lambda ep, **kw: f"/{ep}/{kw.get('event_id', '')}")
def test_build_destete_ver_list_context_minimal_event_and_week_summary(mock_url_for):
    df = pd.DataFrame(
        [
            {
                "__rid__": 1,
                "id": 1,
                "fecha": pd.Timestamp("2024-06-10"),
                "sector": "A",
                "cantidad": 10,
                "peso_total": 100.0,
                "peso_promedio": 10.0,
            },
            {
                "__rid__": 2,
                "id": 2,
                "fecha": pd.Timestamp("2024-06-12"),
                "sector": "B",
                "cantidad": 5,
                "peso_total": 40.0,
                "peso_promedio": 8.0,
            },
        ]
    )
    ctx = destete_domain.build_destete_ver_list_context(
        df, ImmutableMultiDict(), destete_duplicados_extra=0
    )
    assert "data" in ctx
    assert ctx["destete_duplicados_extra"] == 0
    assert ctx["columns"][-1] == "id"
    ids_events = [
        int(r["id"])
        for r in ctx["data"]
        if r.get("Resumenes") == "" and r.get("id") is not None and pd.notna(r.get("id"))
    ]
    assert set(ids_events) == {1, 2}
    summaries = [r for r in ctx["data"] if "semana" in str(r.get("Resumenes", "")).lower()]
    assert summaries, "debe haber al menos un resumen semanal"
    sem = summaries[0]
    assert sem.get("Fecha Venta") != "" or sem.get("Resumenes", "").startswith("Resumen")


@patch("services.destete.domain.url_for", side_effect=lambda ep, **kw: "/x")
def test_build_destete_ver_list_context_fecha_venta_semanal(mock_url_for):
    """Resumen semanal incluye Fecha Venta (+150 días desde última fecha del grupo)."""
    df = pd.DataFrame(
        [
            {
                "__rid__": 1,
                "id": 1,
                "fecha": pd.Timestamp("2024-06-03"),
                "sector": "A",
                "cantidad": 10,
                "peso_total": 100.0,
                "peso_promedio": 10.0,
            },
        ]
    )
    ctx = destete_domain.build_destete_ver_list_context(df, ImmutableMultiDict(), 0)
    week_rows = [r for r in ctx["data"] if str(r.get("Resumenes", "")).startswith("Resumen semana")]
    assert len(week_rows) == 1
    fv = week_rows[0]["Fecha Venta"]
    assert fv == "2024-10-31"


@patch("services.destete.use_cases.repo.fetch_destete_dataframe")
@patch("services.destete.use_cases.db_conn")
def test_run_estadisticas_destete_context_minimal_dataset(mock_db_conn, mock_fetch):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    mock_fetch.return_value = pd.DataFrame(
        [
            {
                "fecha": "2024-06-01",
                "sector": "S",
                "cantidad": 4,
                "peso_total": 40.0,
                "peso_promedio": 10.0,
                "id": 1,
            },
            {
                "fecha": "2024-06-02",
                "sector": "S",
                "cantidad": 6,
                "peso_total": 60.0,
                "peso_promedio": 10.0,
                "id": 2,
            },
        ]
    )
    ctx = destete_uc.run_estadisticas_destete_context()
    assert set(ctx.keys()) == {
        "grafico_semanal",
        "grafico_peso_semanal",
        "grafico_mensual",
        "grafico_peso_mensual",
        "grafico_box_peso_semanal",
        "grafico_box_peso_mensual",
    }
    assert ctx["grafico_semanal"] is not None
    assert isinstance(ctx["grafico_semanal"], str)
    assert len(ctx["grafico_semanal"]) > 50


@patch("services.destete.use_cases.repo.fetch_destete_dataframe", side_effect=RuntimeError("db"))
@patch("services.destete.use_cases.db_conn")
def test_run_estadisticas_destete_context_db_error_empty_charts(mock_db_conn, mock_fetch):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    ctx = destete_uc.run_estadisticas_destete_context()
    assert ctx["grafico_semanal"] is None
