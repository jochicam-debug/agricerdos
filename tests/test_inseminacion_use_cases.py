"""Tests unitarios de ``services.inseminacion.use_cases`` con repositorio mockeado."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import psycopg2
import pytest

from services.inseminacion import use_cases as uc


@pytest.fixture
def conn():
    c = MagicMock(name="conn")
    c.cursor.return_value = MagicMock(name="cursor")
    return c


@patch("services.inseminacion.use_cases.repo")
def test_run_nueva_inseminacion_post_success_commits(mock_repo, conn):
    mock_repo.fetch_inseminacion_columns_metadata.return_value = [
        ("fecha", "date"),
        ("madre", "integer"),
        ("llego_a_parto", "text"),
        ("repitio", "text"),
        ("aborto", "text"),
        ("observaciones", "text"),
        ("inseminaciones", "integer"),
    ]
    with patch("services.inseminacion.use_cases.validar_fila_inseminacion_carga", return_value=[]):
        out = uc.run_nueva_inseminacion_post(
            conn,
            fechas=["2024-06-01"],
            madres=["12"],
            padrillos=[""],
            llegos=["Sí"],
            ias=[""],
            observs=[""],
        )
    assert out["kind"] == "redirect_ver"
    mock_repo.insert_inseminacion_batch.assert_called_once()
    conn.commit.assert_called_once()
    conn.rollback.assert_not_called()


@patch("services.inseminacion.use_cases.repo")
def test_run_nueva_inseminacion_post_insert_error_rollbacks(mock_repo, conn):
    mock_repo.fetch_inseminacion_columns_metadata.return_value = [
        ("fecha", "date"),
        ("madre", "integer"),
        ("llego_a_parto", "text"),
        ("repitio", "text"),
        ("aborto", "text"),
        ("observaciones", "text"),
    ]
    mock_repo.insert_inseminacion_batch.side_effect = RuntimeError("db fail")
    with patch("services.inseminacion.use_cases.validar_fila_inseminacion_carga", return_value=[]):
        out = uc.run_nueva_inseminacion_post(
            conn,
            fechas=["2024-06-01"],
            madres=["5"],
            padrillos=[""],
            llegos=[""],
            ias=[""],
            observs=[""],
        )
    assert out["kind"] == "render_nueva"
    conn.rollback.assert_called_once()


@patch("services.inseminacion.use_cases.repo")
def test_run_editar_inseminacion_post_success_commits(mock_repo, conn):
    form = {
        "fecha": "2024-01-15",
        "madre": "10",
        "fecha_parto": "2024-05-10",
        "padrillo": "P1",
        "llego_parto": "si",
        "Repitió": None,
        "Aborto": "",
        "observaciones": "",
    }
    with patch("services.inseminacion.use_cases.mensajes_validacion_inseminacion", return_value=[]):
        out = uc.run_editar_inseminacion_post(conn, 99, "inseminacion", "id", form)
    assert out["kind"] == "redirect_ver"
    mock_repo.update_inseminacion_event.assert_called_once()
    conn.commit.assert_called_once()


@patch("services.inseminacion.use_cases.repo")
def test_run_editar_inseminacion_post_update_error_rollbacks(mock_repo, conn):
    mock_repo.update_inseminacion_event.side_effect = RuntimeError("boom")
    form = {
        "fecha": "2024-01-15",
        "madre": "10",
        "fecha_parto": "",
        "padrillo": "",
        "llego_parto": "",
        "Repitió": None,
        "Aborto": "",
        "observaciones": "",
    }
    with patch("services.inseminacion.use_cases.mensajes_validacion_inseminacion", return_value=[]):
        out = uc.run_editar_inseminacion_post(conn, 1, "inseminacion", "id", form)
    assert out["kind"] == "redirect_editar"
    conn.rollback.assert_called_once()


@patch("services.inseminacion.use_cases.repo")
def test_run_eliminar_inseminacion_success(mock_repo, conn):
    mock_repo.select_pk_exists.return_value = True
    msgs = uc.run_eliminar_inseminacion(conn, 3, "inseminacion", "id")
    mock_repo.delete_by_pk.assert_called_once_with(conn, "inseminacion", "id", 3)
    conn.commit.assert_called_once()
    assert any("eliminado" in m[0].lower() for m in msgs)


@patch("services.inseminacion.use_cases.repo")
def test_run_eliminar_inseminacion_not_found(mock_repo, conn):
    mock_repo.select_pk_exists.return_value = False
    msgs = uc.run_eliminar_inseminacion(conn, 9, "inseminacion", "id")
    mock_repo.delete_by_pk.assert_not_called()
    assert "no encontrado" in msgs[0][0].lower()


@patch("services.inseminacion.use_cases.repo")
def test_run_listado_padrillos_post_success(mock_repo, conn):
    ok, flashes = uc.run_listado_padrillos_post(
        conn, "P01", "N", None, None, True
    )
    assert ok is True
    mock_repo.insert_catalogo_padrillo.assert_called_once()


@patch("services.inseminacion.use_cases.repo")
def test_run_listado_padrillos_post_integrity(mock_repo, conn):
    mock_repo.insert_catalogo_padrillo.side_effect = psycopg2.IntegrityError("dup")
    ok, flashes = uc.run_listado_padrillos_post(
        conn, "P01", "N", None, None, True
    )
    assert ok is False
    assert any("código" in f[0].lower() for f in flashes)
