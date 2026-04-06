"""
HTTP smoke tests for AgriCerdos (Flask).

These checks only verify status codes, redirects, and response body snippets.
They do not validate business rules or database contents. Run against a dedicated
test database: set ``TEST_DATABASE_URL`` (preferred) or ``DATABASE_URL`` to a
PostgreSQL URL; if neither is set, all tests in this module are skipped.
"""

from __future__ import annotations

import os
from datetime import date
from urllib.parse import unquote, urlparse

import pytest

from app import app as flask_app

pytestmark = pytest.mark.skipif(
    not (os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")),
    reason="Set TEST_DATABASE_URL or DATABASE_URL to run DB smoke tests.",
)


def _apply_pg_url_to_app(application, raw_url: str) -> None:
    """Apply a postgresql:// URL to Flask PG* config (same idea as config.settings)."""
    u = urlparse(raw_url.strip())
    if u.scheme not in ("postgres", "postgresql"):
        pytest.skip("Database URL must use postgresql:// scheme")
    if u.hostname:
        application.config["PGHOST"] = u.hostname
    if u.port:
        application.config["PGPORT"] = str(u.port)
    else:
        application.config.setdefault("PGPORT", "5432")
    if u.username:
        application.config["PGUSER"] = unquote(u.username)
    if u.password is not None:
        application.config["PGPASSWORD"] = unquote(u.password)
    path = (u.path or "").lstrip("/")
    if path:
        application.config["PGDATABASE"] = path.split("?")[0].split("/")[0]


@pytest.fixture(autouse=True)
def _configure_flask_app():
    test_url = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
    assert test_url, "skipif should prevent running without URL"
    prev = {
        "PGHOST": flask_app.config.get("PGHOST"),
        "PGPORT": flask_app.config.get("PGPORT"),
        "PGDATABASE": flask_app.config.get("PGDATABASE"),
        "PGUSER": flask_app.config.get("PGUSER"),
        "PGPASSWORD": flask_app.config.get("PGPASSWORD"),
        "TESTING": flask_app.config.get("TESTING"),
        "WTF_CSRF_ENABLED": flask_app.config.get("WTF_CSRF_ENABLED"),
    }
    _apply_pg_url_to_app(flask_app, test_url)
    flask_app.config["TESTING"] = True
    flask_app.config["WTF_CSRF_ENABLED"] = False
    yield
    for key, val in prev.items():
        if val is None:
            flask_app.config.pop(key, None)
        else:
            flask_app.config[key] = val


@pytest.fixture
def client():
    """Fresh test client (no session)."""
    return flask_app.test_client()


@pytest.fixture
def logged_in_client():
    """
    Client with a minimal authenticated session (user_id / farm_id).
    Use when a route checks session; most app routes do not use @login_required.
    """
    c = flask_app.test_client()
    with c.session_transaction() as sess:
        sess["user_id"] = 1
        sess["farm_id"] = 1
        sess["email"] = "smoke@test.local"
        sess["role"] = "admin"
    return c


def _assert_redirect(rv, expected_path_fragment: str):
    assert rv.status_code in (301, 302, 303, 307, 308), f"expected redirect, got {rv.status_code}"
    loc = rv.headers.get("Location", "")
    assert expected_path_fragment in loc, f"Location {loc!r} should contain {expected_path_fragment!r}"


# --- Group 1: read-only GETs ---


def test_formulas_get_ok(logged_in_client):
    """Uses ``logged_in_client`` so session is exercised (same as anonymous here)."""
    rv = logged_in_client.get("/formulas")
    assert rv.status_code == 200
    assert b"formula" in rv.data.lower()


def test_estadisticas_ventas_animales_get_ok(client):
    rv = client.get("/estadisticas_ventas_animales")
    assert rv.status_code == 200


def test_evolucion_promedios_drt_get_ok(client):
    rv = client.get("/evolucion-promedios-drt")
    assert rv.status_code == 200


# --- Group 2: writes relying on db_conn __exit__ (no conn.commit in route block) ---


def test_agregar_terminacion_post_redirects(client):
    """Valid operational date (not in the future per validar_fecha_operativa)."""
    fecha = date.today().isoformat()
    rv = client.post(
        "/agregar_terminacion",
        data={
            "fecha_ingreso[]": fecha,
            "cantidad[]": "5",
            "peso[]": "100",
            "pistas[]": "1",
            "observaciones[]": "test",
        },
        follow_redirects=False,
    )
    _assert_redirect(rv, "ver_terminacion")


def test_reposicion_post_guardar_ok(client):
    """
    Saving the plan renders the same page with 200 (no redirect in the view).
    """
    rv = client.post(
        "/reposicion",
        data={
            "accion": "guardar",
            "plantel_obj": "100",
            "objetivo_nuevas_madres": "20",
            "tasa_anual": "30",
            "bajas_imprevistas": "5",
            "descartes_programados": "5",
            "ingresos_planificados": "10",
        },
        follow_redirects=False,
    )
    assert rv.status_code == 200
    data_lower = rv.data.lower()
    assert b"reposicion" in data_lower or b"plantel" in data_lower or b"reposici" in data_lower


def test_ventas_post_redirects(client):
    rv = client.post(
        "/ventas",
        data={
            "fecha": "2024-01-01",
            "cliente": "Test",
            "cantidad": "3",
            "peso_criadero": "90",
            "peso_faena": "85",
            "precio_kg": "1000",
            "observaciones": "",
            "iva_pct": "10.5",
        },
        follow_redirects=False,
    )
    _assert_redirect(rv, "/ventas")


def test_recordatorios_post_redirects(client):
    rv = client.post(
        "/recordatorios",
        data={
            "dato": "test reminder",
            "fecha": "2099-12-31",
            "hora": "",
        },
        follow_redirects=False,
    )
    _assert_redirect(rv, "recordatorios")


def test_recordatorio_eliminar_post_redirects(client):
    rv = client.post("/recordatorios/1/eliminar", data={}, follow_redirects=False)
    _assert_redirect(rv, "recordatorios")


def test_alertas_post_no_server_error(client):
    rv = client.post(
        "/alertas",
        data={"numero_whatsapp": ""},
        follow_redirects=False,
    )
    assert rv.status_code != 500
    assert rv.status_code in (200, 301, 302, 303, 307, 308)


# --- Group 3: explicit commit / rollback routes ---


def test_costos_capon_fijos_nuevo_valid(client):
    rv = client.post(
        "/costos_capon/fijos/nuevo",
        data={
            "periodo": "2024-01",
            "poblacion_promedio_engorde": "0",
            "meses_promedio_engorde": "0",
            "sueldos": "0",
            "energia": "0",
            "sanidad": "0",
            "mantenimiento": "0",
            "combustible": "0",
            "reposicion_madres": "0",
            "reposicion_padrillo": "0",
            "otros_gastos": "0",
        },
        follow_redirects=False,
    )
    _assert_redirect(rv, "costos_capon")


def test_costos_capon_fijos_nuevo_invalid_no_500(client):
    rv = client.post(
        "/costos_capon/fijos/nuevo",
        data={"periodo": ""},
        follow_redirects=False,
    )
    assert rv.status_code != 500
    assert rv.status_code in (301, 302, 303, 307, 308)


def test_costos_capon_fijos_editar_valid(client):
    rv = client.post(
        "/costos_capon/fijos/editar/1",
        data={
            "poblacion_promedio_engorde": "0",
            "meses_promedio_engorde": "0",
            "sueldos": "0",
            "energia": "0",
            "sanidad": "0",
            "mantenimiento": "0",
            "combustible": "0",
            "reposicion_madres": "0",
            "reposicion_padrillo": "0",
            "otros_gastos": "0",
        },
        follow_redirects=False,
    )
    _assert_redirect(rv, "costos_capon")


def test_costos_capon_fijos_editar_invalid_no_500(client):
    """Unknown id: first DB block redirects before update."""
    rv = client.post(
        "/costos_capon/fijos/editar/999999",
        data={},
        follow_redirects=False,
    )
    assert rv.status_code != 500
    assert rv.status_code in (301, 302, 303, 307, 308)
    _assert_redirect(rv, "costos_capon")


def test_costos_capon_fijos_eliminar_post(client):
    rv = client.post("/costos_capon/fijos/eliminar/1", follow_redirects=False)
    _assert_redirect(rv, "costos_capon")


def test_guardar_formulacion_valid_json(client):
    # Empty tabla returns 400 in the app; send one minimal row so the handler runs.
    rv = client.post(
        "/guardar_formulacion",
        json={"tabla": [{"etapa": "smoke_test_row", "maiz": 0}]},
        headers={"Content-Type": "application/json"},
    )
    assert rv.status_code == 200
    payload = rv.get_json(silent=True)
    assert isinstance(payload, dict) and "mensaje" in payload
    msg = str(payload["mensaje"]).lower()
    assert "guardado" in msg or "exitoso" in msg


def test_guardar_formulacion_invalid_tabla_not_500(client):
    rv = client.post(
        "/guardar_formulacion",
        json={"tabla": "not-a-list"},
        headers={"Content-Type": "application/json"},
    )
    assert rv.status_code != 500


def test_guardar_nutricion_valid(client):
    rv = client.post("/guardar_nutricion", data={}, follow_redirects=False)
    _assert_redirect(rv, "nutricion")


def test_guardar_nutricion_invalid_no_500(client):
    rv = client.post(
        "/guardar_nutricion",
        data={"kcal_insumo_smoke_dummy": "not-a-number"},
        follow_redirects=False,
    )
    assert rv.status_code != 500
    assert rv.status_code in (301, 302, 303, 307, 308)


def test_elaboraciones_post_valid(client):
    rv = client.post(
        "/elaboraciones",
        data={"etapa": "fase 4 - recria", "kilos": "10"},
        follow_redirects=False,
    )
    _assert_redirect(rv, "elaboraciones")


def test_elaboraciones_post_invalid_no_500(client):
    rv = client.post(
        "/elaboraciones",
        data={"etapa": "fase 4 - recria", "kilos": "-1"},
        follow_redirects=False,
    )
    assert rv.status_code != 500
    assert rv.status_code in (301, 302, 303, 307, 308)
    _assert_redirect(rv, "elaboraciones")
