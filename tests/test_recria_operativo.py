"""Tests del dominio operativo de Recría (listado y helpers de casos de uso)."""
from __future__ import annotations

import pandas as pd
import pytest

from services.recria.domain_listado import RECRIA_LISTADO_COLUMNAS, build_recria_listado_from_dataframe
from services.recria.use_cases import parse_fecha_iso_edit, pick_sector_from_form, safe_float_recria, safe_int_recria


def test_listado_empty_dataframe():
    reg, cols = build_recria_listado_from_dataframe(pd.DataFrame())
    assert reg == []
    assert cols == RECRIA_LISTADO_COLUMNAS


def test_listado_resumen_general_and_event_row():
    df = pd.DataFrame(
        {
            "id": [1],
            "fecha": ["2024-06-01"],
            "sector": ["S1"],
            "cantidad": [5],
            "peso_total": [50.0],
            "peso_promedio": [0.0],
        }
    )
    reg, cols = build_recria_listado_from_dataframe(df)
    assert cols == RECRIA_LISTADO_COLUMNAS
    assert any(r.get("Resumenes") == "Resumen General" for r in reg)
    event_rows = [r for r in reg if r.get("id") == 1 and r.get("Resumenes") == ""]
    assert len(event_rows) == 1
    assert event_rows[0]["Cantidad"] == 5


def test_listado_does_not_mutate_input_dataframe():
    df = pd.DataFrame(
        {
            "id": [1],
            "fecha": ["2024-06-01"],
            "sector": ["S1"],
            "cantidad": [5],
            "peso_total": [50.0],
        }
    )
    cols_before = list(df.columns)
    build_recria_listado_from_dataframe(df)
    assert list(df.columns) == cols_before


def test_parse_fecha_iso_edit_accepts_yyyy_mm_dd_and_dmy():
    assert parse_fecha_iso_edit("2024-03-15") == "2024-03-15"
    assert parse_fecha_iso_edit("15/03/2024") == "2024-03-15"


def test_parse_fecha_iso_edit_rejects_empty():
    with pytest.raises(ValueError, match="obligatoria"):
        parse_fecha_iso_edit("")


def test_pick_sector_from_form():
    assert pick_sector_from_form({"sector_edit": "  Norte  "}) == "Norte"
    assert pick_sector_from_form({"otro": "x"}) is None


def test_safe_int_float_recria():
    assert safe_int_recria("10") == 10
    assert safe_int_recria("3,5") == 3
    with pytest.raises(ValueError):
        safe_int_recria("x")
    assert safe_float_recria("12,5") == 12.5
