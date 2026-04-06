"""Tests básicos del dominio Terminación (use cases)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd

from services.terminacion import use_cases as terminacion_uc


def _db_conn_context(mock_db_conn: MagicMock, conn: MagicMock) -> None:
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=conn)
    cm.__exit__ = MagicMock(return_value=False)
    mock_db_conn.return_value = cm


@patch("services.terminacion.use_cases.validar_fecha_operativa", return_value=(True, None))
@patch("services.terminacion.use_cases.terminacion_repo.insert_terminacion_row")
@patch("services.terminacion.use_cases.db_conn")
def test_run_agregar_terminacion_post_one_row(
    mock_db_conn, mock_insert, mock_val,
):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    out = terminacion_uc.run_agregar_terminacion_post(
        {
            "fecha_ingreso[]": ["2024-06-15"],
            "cantidad[]": ["12"],
            "peso[]": ["120.5"],
            "pistas[]": ["Norte"],
            "observaciones[]": [""],
        }
    )
    mock_insert.assert_called_once()
    args = mock_insert.call_args[0]
    assert args[1].year == 2024
    assert args[2] == 12
    assert args[3] == 120.5
    assert args[4] == "Norte"
    assert out["next"] == "ver"
    assert any("guardado" in m.lower() for m, _ in out["flashes"])


@patch("services.terminacion.use_cases.terminacion_repo.update_terminacion_columns")
@patch("services.terminacion.use_cases.db_conn")
def test_run_update_terminacion_post_calls_repo(mock_db_conn, mock_upd):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    terminacion_uc.run_update_terminacion_post(
        7,
        ["fecha = %s", "cantidad = %s"],
        ("2024-01-01", 5),
    )
    mock_upd.assert_called_once()
    assert mock_upd.call_args[0][3] == 7


@patch("services.terminacion.use_cases.terminacion_repo.delete_terminacion_by_id")
@patch(
    "services.terminacion.use_cases.terminacion_repo.terminacion_exists_by_id",
    return_value=True,
)
@patch("services.terminacion.use_cases.db_conn")
def test_run_eliminar_terminacion_deleted(mock_db_conn, mock_ex, mock_del):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    out = terminacion_uc.run_eliminar_terminacion(42)
    assert out["result"] == "deleted"
    mock_del.assert_called_once_with(conn, 42)


@patch(
    "services.terminacion.use_cases.terminacion_repo.terminacion_exists_by_id",
    return_value=False,
)
@patch("services.terminacion.use_cases.db_conn")
def test_run_eliminar_terminacion_not_found(mock_db_conn, mock_ex):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    out = terminacion_uc.run_eliminar_terminacion(999)
    assert out["result"] == "not_found"


@patch("services.terminacion.use_cases.terminacion_repo.fetch_all_terminacion_df")
@patch("services.terminacion.use_cases.db_conn")
def test_run_ver_terminacion_context_empty(mock_db_conn, mock_fetch):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    mock_fetch.return_value = pd.DataFrame()
    ctx = terminacion_uc.run_ver_terminacion_context("PostgreSQL")
    assert ctx["mode"] == "empty"


@patch("services.terminacion.use_cases.terminacion_repo.fetch_all_terminacion_df")
@patch("services.terminacion.use_cases.db_conn")
def test_run_ver_terminacion_context_ok_minimal(mock_db_conn, mock_fetch):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    mock_fetch.return_value = pd.DataFrame(
        [
            {
                "id": 1,
                "fecha": "2024-06-10",
                "cantidad": 10,
                "peso_tropa": 100.0,
                "peso_promedio": None,
                "observaciones": "",
                "pistas": "A",
            },
        ]
    )
    ctx = terminacion_uc.run_ver_terminacion_context("PostgreSQL")
    assert ctx["mode"] == "ok"
    assert isinstance(ctx["datos"], list)
    assert len(ctx["datos"]) >= 1
    assert isinstance(ctx["grafico_cantidad"], str)
    assert isinstance(ctx["grafico_peso"], str)


@patch("services.terminacion.use_cases.terminacion_repo.fetch_objetivos_df")
@patch("services.terminacion.use_cases.terminacion_repo.fetch_all_terminacion_df")
@patch("services.terminacion.use_cases.db_conn")
def test_run_estadisticas_terminacion_context_ok(mock_db_conn, mock_t, mock_o):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    mock_t.return_value = pd.DataFrame(
        [
            {
                "fecha": "2024-06-01",
                "cantidad": 4,
                "peso_promedio": 10.0,
                "observaciones": "",
            },
            {
                "fecha": "2024-06-08",
                "cantidad": 6,
                "peso_promedio": 10.0,
                "observaciones": "",
            },
        ]
    )
    mock_o.return_value = pd.DataFrame(
        columns=["seccion", "metrica", "tipo", "objetivo"]
    )
    ctx = terminacion_uc.run_estadisticas_terminacion_context()
    assert ctx["mode"] == "ok"
    for k in ("img_cant_sem", "img_cant_mes", "img_peso_sem", "img_peso_mes"):
        assert isinstance(ctx[k], str)
        assert len(ctx[k]) > 50


@patch(
    "services.terminacion.use_cases.terminacion_repo.fetch_all_terminacion_df",
    side_effect=RuntimeError("db"),
)
@patch("services.terminacion.use_cases.db_conn")
def test_run_estadisticas_terminacion_context_db_error(mock_db_conn, mock_t):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    ctx = terminacion_uc.run_estadisticas_terminacion_context()
    assert ctx["mode"] == "error"
    assert ctx["status"] == 500


@patch("services.terminacion.use_cases.terminacion_repo.fetch_terminacion_by_id")
@patch("services.terminacion.use_cases.db_conn")
def test_run_editar_terminacion_load_ok(mock_db_conn, mock_fetch):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    mock_fetch.return_value = pd.DataFrame(
        [
            {
                "id": 3,
                "fecha": "2024-01-15",
                "cantidad": 8,
                "peso_tropa": 80.0,
                "pistas": "S1",
                "observaciones": "",
            }
        ]
    )
    out = terminacion_uc.run_editar_terminacion_load(3, "PostgreSQL")
    assert out["mode"] == "ok"
    assert out["evento"]["Fecha ingreso"] == "2024-01-15"
    assert out["evento"]["Cantidad"] == 8
    assert out["evento"]["Peso tropa"] == 80.0


@patch("services.terminacion.use_cases.terminacion_repo.fetch_terminacion_by_id")
@patch("services.terminacion.use_cases.db_conn")
def test_run_editar_terminacion_load_not_found(mock_db_conn, mock_fetch):
    conn = MagicMock()
    _db_conn_context(mock_db_conn, conn)
    mock_fetch.return_value = pd.DataFrame()
    out = terminacion_uc.run_editar_terminacion_load(99, "PostgreSQL")
    assert out["mode"] == "not_found"
    assert out["status"] == 404


def test_helpers_terminacion_facade_importable():
    from helpers.terminacion import (
        _cantidad_ventana_iso_mes_generico,
        _prom_term_mes_hasta_fecha,
        _prom_term_sem_hasta_fecha,
        _terminacion_df_cantidad,
    )

    assert callable(_terminacion_df_cantidad)
    assert callable(_cantidad_ventana_iso_mes_generico)
    assert callable(_prom_term_sem_hasta_fecha)
    assert callable(_prom_term_mes_hasta_fecha)
