"""
Snapshot del contexto de ``obtener_contexto_indicadores`` (sin BD real).

Congela comportamiento con:
- ``pandas.read_sql_query`` devolviendo fixtures fijos (orden: nacimientos, inseminacion, objetivos)
- ``pd.Timestamp.today().normalize()`` fijado a 2025-06-15 (ventanas de tasa de preñez, etc.)

Regenerar snapshot tras cambio intencional de lógica::

    set UPDATE_INDICADORES_SNAPSHOT=1
    py -3 -m pytest tests/test_indicadores_context_snapshot.py -v

(Linux/mac: ``export UPDATE_INDICADORES_SNAPSHOT=1``)
"""
from __future__ import annotations

import os
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from services.indicadores_context import obtener_contexto_indicadores
from tests.fixtures.indicadores_snapshot_data import (
    SNAPSHOT_FROZEN_TODAY,
    raw_inseminacion_fixture,
    raw_nacimientos_fixture,
    raw_objetivos_fixture,
)
from tests.indicadores_snapshot_utils import (
    diff_snapshot_json,
    load_snapshot_json,
    normalize_for_snapshot,
    snapshot_to_json,
)

SNAPSHOT_PATH = Path(__file__).resolve().parent / "snapshots" / "indicadores_context.json"


@contextmanager
def _fake_db_conn():
    yield MagicMock()


def _read_sql_side_effect(query: str, _conn, **_kw):
    q = query.lower()
    if "nacimientos" in q:
        return raw_nacimientos_fixture().copy()
    if "inseminacion" in q:
        return raw_inseminacion_fixture().copy()
    if "objetivos" in q:
        return raw_objetivos_fixture().copy()
    raise AssertionError(f"Unexpected SQL in snapshot test: {query!r}")


def _run_contexto_indicadores_snapshot():
    """Ejecuta el builder con tiempo y SQL acotados."""
    with patch("services.indicadores_context.db_conn", _fake_db_conn):
        with patch("pandas.read_sql_query", side_effect=_read_sql_side_effect):
            with patch.object(pd.Timestamp, "today", return_value=SNAPSHOT_FROZEN_TODAY):
                with patch("builtins.print", lambda *a, **k: None):
                    return obtener_contexto_indicadores()


@pytest.fixture
def indicadores_ctx_snapshot():
    return _run_contexto_indicadores_snapshot()


def test_indicadores_context_snapshot_structure(indicadores_ctx_snapshot):
    """Cobertura mínima de bloques: KPIs, lechones, preñez, anclajes, objetivos, tablas."""
    ctx = indicadores_ctx_snapshot

    # KPIs principales
    for k in (
        "prom_nacidos_madre",
        "nacidos_mes",
        "nacidos_semana",
        "destetados_mes",
        "tasa_destete",
        "peso_promedio",
        "prom_ins_sem_mes",
    ):
        assert k in ctx, f"falta clave {k}"

    # Lechones viables
    for k in (
        "lechones_viables_30d",
        "lechones_total_30d",
        "lechones_viables_pct_30d",
    ):
        assert k in ctx

    # Preñez
    for k in ("tasa_preniez_sem_mes", "tasa_preniez_sem_total", "tabla_preniez", "debug_preniez"):
        assert k in ctx
    assert isinstance(ctx["tabla_preniez"], list)
    assert isinstance(ctx["debug_preniez"], list)

    # Anclajes
    for k in (
        "ancla_fecha",
        "ancla_mes",
        "eventos_mes_anclado_1",
        "prom_eventos_mes_anclado_3",
    ):
        assert k in ctx

    # Objetivos
    for k in (
        "objetivo_nacidos_madre",
        "objetivo_nacidos_mes",
        "objetivo_inseminaciones_sem",
        "objetivo_preniez_sem",
    ):
        assert k in ctx


def test_indicadores_context_matches_stored_snapshot(indicadores_ctx_snapshot):
    """
    Compara el contexto normalizado contra ``tests/snapshots/indicadores_context.json``.

    Para actualizar el archivo de referencia (cambio de lógica aceptado)::

        UPDATE_INDICADORES_SNAPSHOT=1 py -3 -m pytest tests/test_indicadores_context_snapshot.py::test_indicadores_context_matches_stored_snapshot -v
    """
    ctx = indicadores_ctx_snapshot
    actual_json = snapshot_to_json(ctx, float_decimals=4)

    update = os.environ.get("UPDATE_INDICADORES_SNAPSHOT", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )

    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)

    if update:
        SNAPSHOT_PATH.write_text(actual_json, encoding="utf-8")
        pytest.skip(f"Snapshot actualizado en {SNAPSHOT_PATH}")

    if not SNAPSHOT_PATH.is_file():
        pytest.fail(
            f"No existe {SNAPSHOT_PATH}. Generá el snapshot con:\n"
            f"  UPDATE_INDICADORES_SNAPSHOT=1 py -3 -m pytest "
            f"tests/test_indicadores_context_snapshot.py::test_indicadores_context_matches_stored_snapshot -v"
        )

    expected_normalized = load_snapshot_json(str(SNAPSHOT_PATH))
    actual_normalized = normalize_for_snapshot(ctx, float_decimals=4)
    if actual_normalized != expected_normalized:
        expected_json = snapshot_to_json(
            {k: expected_normalized[k] for k in sorted(expected_normalized)},
            float_decimals=4,
        )
        diff = diff_snapshot_json(actual_json, expected_json)
        pytest.fail(
            "El contexto de indicadores difiere del snapshot.\n\n"
            "Diff (snapshot → actual):\n"
            f"{diff}\n\n"
            "Si el cambio es intencional, regenerá el snapshot con UPDATE_INDICADORES_SNAPSHOT=1."
        )


def test_indicadores_context_float_tolerance_documented():
    """
    Los floats se redondean a 4 decimales en la serialización; no hay tolerancia adicional
    campo a campo (si hace falta, subir decimales o estabilizar la fuente).
    """
    assert snapshot_to_json({"x": 1.23456789}, float_decimals=4) == '{\n  "x": 1.2346\n}'
