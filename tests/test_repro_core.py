"""Tests del núcleo reproductivo (parseo de fechas, sí/no, DNP)."""
from __future__ import annotations

from datetime import date

import pandas as pd

from services.repro_calculus import (
    dias_caidos_en_fila,
    dias_gestacion_abierta_en_fila,
    dnp_mostrar_en_fila,
)
from utils.repro import (
    _es_si_campo,
    calcular_dnp_y_matching,
    parse_fecha_columna_ia,
)


def test_parse_fecha_iso():
    ts = parse_fecha_columna_ia("2024-05-12")
    assert pd.notna(ts)
    assert ts.year == 2024 and ts.month == 5 and ts.day == 12


def test_parse_fecha_ddmm_locale():
    ts = parse_fecha_columna_ia("12/05/2024")
    assert pd.notna(ts)
    assert ts.day == 12 and ts.month == 5 and ts.year == 2024


def test_parse_excel_serial_to_date():
    ts = parse_fecha_columna_ia(45150.0)
    assert pd.notna(ts)
    # Serial Excel ~ 2023-08 (origen 1899-12-30)
    assert 2020 <= ts.year <= 2026


def test_parse_empty_and_nan():
    assert pd.isna(parse_fecha_columna_ia(None))
    assert pd.isna(parse_fecha_columna_ia(""))
    assert pd.isna(parse_fecha_columna_ia(float("nan")))


def test_es_si_campo_text_and_real():
    assert _es_si_campo("sí") is True
    assert _es_si_campo("Si") is True
    assert _es_si_campo(1.0) is True
    assert _es_si_campo(1) is True
    assert _es_si_campo(0.0) is False
    assert _es_si_campo("") is False
    assert _es_si_campo(None) is False


def test_calcular_dnp_y_matching_runs_with_minimal_frames():
    df_ia = pd.DataFrame(
        {
            "madre": [100.0],
            "fecha": ["2024-06-01"],
            "repitio": [None],
            "aborto": [None],
            "fecha_parto": [pd.NaT],
        }
    )
    df_nac = pd.DataFrame(
        {
            "madre": [100.0],
            "fecha": ["2024-09-23"],
            "fecha_destete": ["2024-10-14"],
        }
    )
    out = calcular_dnp_y_matching(df_ia, df_nac)
    assert "dnp_ia" in out.columns
    assert "match_parto" in out.columns
    assert len(out) == 1


def test_calcular_dnp_empty_nacimientos():
    df_ia = pd.DataFrame(
        {
            "madre": [200.0],
            "fecha": ["2024-01-15"],
            "repitio": [None],
            "aborto": [None],
        }
    )
    df_nac = pd.DataFrame({"madre": [], "fecha": []})
    out = calcular_dnp_y_matching(df_ia, df_nac)
    assert len(out) == 1
    assert "dnp_ia" in out.columns


def test_dnp_mostrar_en_fila_rep_abo_zero():
    row = pd.Series({"repitio": "Si", "aborto": "", "dnp_ia": 50, "dnp_para_lista": 50})
    assert dnp_mostrar_en_fila(row) == 0


def test_dnp_mostrar_en_fila_prefiere_para_lista():
    row = pd.Series({"repitio": "", "aborto": "", "dnp_ia": 10, "dnp_para_lista": 20})
    assert dnp_mostrar_en_fila(row) == 20


def test_dias_caidos_en_fila():
    row = pd.Series(
        {
            "fecha": pd.Timestamp("2024-01-01"),
            "match_parto": pd.Timestamp("2024-04-24"),
        }
    )
    # (24 Apr - 1 Jan) = 114 días → 114 - 114 = 0
    assert dias_caidos_en_fila(row) == 0


def test_dias_gestacion_abierta_en_fila():
    row = pd.Series(
        {
            "fecha": pd.Timestamp("2024-06-01"),
            "repitio": "",
            "aborto": "",
            "match_parto": pd.NaT,
        }
    )
    hoy = date(2024, 6, 11)
    assert dias_gestacion_abierta_en_fila(row, hoy) == 10
