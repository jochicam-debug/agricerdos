"""Tests de `routes/api_resumen` con `db_conn` mockeado (sin PostgreSQL)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from flask import Flask

from routes.api_resumen import api_resumen_bp


@pytest.fixture
def app():
    application = Flask(__name__)
    application.register_blueprint(api_resumen_bp)
    application.config["TESTING"] = True
    return application


@pytest.fixture
def client(app):
    return app.test_client()


def _mock_db_context(mock_conn: MagicMock):
    mock_cm = MagicMock()
    mock_cm.__enter__.return_value = mock_conn
    mock_cm.__exit__.return_value = None
    return mock_cm


@patch("routes.api_resumen.db_conn")
def test_get_nacimientos_resumen_json_structure(mock_db_conn, client):
    mock_cur = MagicMock()
    mock_cur.fetchone.return_value = {
        "nacidos_vivos": 12,
        "destetados": 8,
        "partos": 5,
    }
    mock_conn = MagicMock()
    mock_conn.cursor.return_value = mock_cur
    mock_db_conn.return_value = _mock_db_context(mock_conn)

    r = client.get(
        "/api/nacimientos/resumen?start_date=2025-01-01&end_date=2025-01-31"
    )
    assert r.status_code == 200
    data = r.get_json()
    assert set(data.keys()) == {"nacidos_vivos", "destetados", "partos", "periodo"}
    assert data["nacidos_vivos"] == 12
    assert data["destetados"] == 8
    assert data["partos"] == 5
    assert set(data["periodo"].keys()) == {"desde", "hasta"}
    assert data["periodo"]["desde"] == "2025-01-01"
    assert data["periodo"]["hasta"] == "2025-01-31"


@patch("routes.api_resumen._resolve_finanzas_table", return_value="ingresosegresos")
@patch("routes.api_resumen.db_conn")
def test_get_finanzas_resumen_json_structure(mock_db_conn, _mock_table, client):
    mock_cur = MagicMock()
    mock_cur.fetchone.return_value = {"ingresos": 1000.5, "egresos": 400.25}
    mock_conn = MagicMock()
    mock_conn.cursor.return_value = mock_cur
    mock_db_conn.return_value = _mock_db_context(mock_conn)

    r = client.get("/api/finanzas/resumen")
    assert r.status_code == 200
    data = r.get_json()
    assert set(data.keys()) == {"ingresos", "egresos", "neto", "periodo"}
    assert data["ingresos"] == 1000.5
    assert data["egresos"] == 400.25
    assert data["neto"] == pytest.approx(600.25)
    assert set(data["periodo"].keys()) == {"desde", "hasta"}


@patch("routes.api_resumen.db_conn")
def test_get_terminacion_resumen_json_structure(mock_db_conn, client):
    mock_cur = MagicMock()
    mock_cur.fetchone.return_value = {"cantidad": 42}
    mock_conn = MagicMock()
    mock_conn.cursor.return_value = mock_cur
    mock_db_conn.return_value = _mock_db_context(mock_conn)

    r = client.get("/api/terminacion/resumen?end_date=2025-06-01")
    assert r.status_code == 200
    data = r.get_json()
    assert set(data.keys()) == {"cantidad", "periodo"}
    assert data["cantidad"] == 42
    assert set(data["periodo"].keys()) == {"desde", "hasta"}


@patch("routes.api_resumen.db_conn")
def test_get_destete_resumen_json_structure(mock_db_conn, client):
    mock_cur = MagicMock()
    mock_cur.fetchone.return_value = {"destetados": 120}
    mock_conn = MagicMock()
    mock_conn.cursor.return_value = mock_cur
    mock_db_conn.return_value = _mock_db_context(mock_conn)

    r = client.get("/api/destete/resumen")
    assert r.status_code == 200
    data = r.get_json()
    assert set(data.keys()) == {"destetados", "periodo"}
    assert data["destetados"] == 120
    assert set(data["periodo"].keys()) == {"desde", "hasta"}


@patch("routes.api_resumen.db_conn")
def test_nacimientos_resumen_error_returns_500(mock_db_conn, client):
    mock_db_conn.side_effect = RuntimeError("sin BD")

    r = client.get("/api/nacimientos/resumen")
    assert r.status_code == 500
    data = r.get_json()
    assert "error" in data
    assert "sin BD" in data["error"]
