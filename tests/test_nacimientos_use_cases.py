"""Tests de ``services.nacimientos.use_cases`` y piezas de dominio críticas."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from services.nacimientos import use_cases as nac_uc
from services.nacimientos.domain_informe_pdf import build_informe_pdf_template_context_from_df


@pytest.fixture
def conn():
    c = MagicMock(name="conn")
    c.cursor.return_value = MagicMock(name="cursor")
    return c


@patch("services.nacimientos.use_cases.repo.delete_nacimiento_by_id", return_value=1)
def test_run_nacimientos_eliminar_success_commits(mock_del, conn):
    flashes = nac_uc.run_nacimientos_eliminar(conn, "evt-1")
    mock_del.assert_called_once_with(conn, "evt-1")
    conn.commit.assert_called_once()
    assert any("eliminado" in m.lower() for m, _ in flashes)


@patch("services.nacimientos.use_cases.repo.delete_nacimiento_by_id", return_value=0)
def test_run_nacimientos_eliminar_not_found(mock_del, conn):
    flashes = nac_uc.run_nacimientos_eliminar(conn, "missing")
    conn.commit.assert_called_once()
    assert any("no se encontró" in m.lower() for m, _ in flashes)


@patch("services.nacimientos.use_cases.repo.delete_nacimiento_by_id", side_effect=RuntimeError("db"))
def test_run_nacimientos_eliminar_error_rollbacks(mock_del, conn):
    flashes = nac_uc.run_nacimientos_eliminar(conn, "x")
    conn.rollback.assert_called_once()
    assert flashes and flashes[0][1] == "danger"


def test_informe_pdf_context_rejects_missing_columns():
    df = pd.DataFrame([{"solo": 1}])
    err, ctx = build_informe_pdf_template_context_from_df(df, semana=5, anio=2024)
    assert err is not None
    assert err[1] == 400
    assert ctx == {}


def test_informe_pdf_context_ok_minimal():
    df = pd.DataFrame(
        [
            {
                "fecha": "2024-06-01",
                "madre": "101",
                "nacidos_vivos": 10,
                "destetados": 0,
            }
        ]
    )
    err, ctx = build_informe_pdf_template_context_from_df(df, semana=None, anio=2024)
    assert err is None
    assert ctx["datos"] == []
    assert ctx["totales"]["vivos"] == 0


@patch("services.nacimientos.use_cases.get_inseminacion_table_name", return_value=None)
@patch(
    "services.nacimientos.use_cases.repo.fetch_all_nacimientos_as_dicts",
    return_value=[],
)
def test_run_build_nacimientos_page_empty_db(mock_fetch, mock_tabla, conn):
    """Sin filas, el DataFrame no tiene columna fecha → error controlado (no excepción)."""
    from pathlib import Path

    res = nac_uc.run_build_nacimientos_page(
        conn,
        request_args={},
        db_path_display="PostgreSQL",
        perfil_granja="default",
        parametros_json_path=str(Path("/tmp/parametros_nacimientos_test.json")),
    )
    assert res.error_text is not None
    assert "fecha" in res.error_text.lower()
