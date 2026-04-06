"""Tests mínimos: movimientos IE, historial, PDF legacy y ventas tabla."""
from __future__ import annotations

from datetime import date

import pandas as pd

from services.finanzas import movimientos_domain as mdom
from services.finanzas import ventas_tabla_domain as vtd


def test_normalize_tipo_ie_filter():
    assert mdom.normalize_tipo_ie_filter("Gasto") == "egreso"
    assert mdom.normalize_tipo_ie_filter("ingreso") == "ingreso"


def test_parse_movimiento_form_standard_ok():
    form = {
        "fecha": "2024-06-01",
        "tipo": "ingreso",
        "categoria": "c",
        "descripcion": "d",
        "monto": "100,5",
    }
    p, err = mdom.parse_movimiento_form_standard(form)
    assert err is None
    assert p is not None
    assert p.fecha == date(2024, 6, 1)
    assert p.tipo == "ingreso"
    assert p.monto == 100.5


def test_parse_movimiento_form_standard_errors():
    p, err = mdom.parse_movimiento_form_standard({"fecha": "", "tipo": "ingreso", "monto": "1"})
    assert p is None and err is not None

    p, err = mdom.parse_movimiento_form_standard(
        {"fecha": "2024-01-01", "tipo": "xyz", "monto": "1"},
    )
    assert p is None and "tipo" in err.lower()

    p, err = mdom.parse_movimiento_form_standard(
        {"fecha": "bad", "tipo": "ingreso", "monto": "1"},
    )
    assert p is None

    p, err = mdom.parse_movimiento_form_standard(
        {"fecha": "2024-01-01", "tipo": "ingreso", "monto": "x"},
    )
    assert p is None


def test_resumen_movimientos_desde_df():
    df = pd.DataFrame(
        {
            "tipo": ["ingreso", "egreso", "ingreso"],
            "monto": [100.0, 30.0, 20.0],
        }
    )
    ing, egr, saldo = mdom.resumen_movimientos_desde_df(df)
    assert ing == 120.0
    assert egr == 30.0
    assert saldo == 90.0


def test_historial_aplicar_filtro_buscar():
    df = pd.DataFrame(
        {
            "descripcion": ["Venta a Pepe", "Otro"],
            "categoria": ["x", "venta_animales"],
        }
    )
    out = mdom.historial_aplicar_filtro_buscar(df, "pepe")
    assert len(out) == 1
    assert out.iloc[0]["descripcion"] == "Venta a Pepe"

    out2 = mdom.historial_aplicar_filtro_buscar(df, "")
    assert len(out2) == 2


def test_legacy_pdf_pipeline_context():
    raw = pd.DataFrame(
        {
            "fecha": ["2024-01-15", "2024-01-20"],
            "tipo": ["ingreso", "gasto"],
            "categoria": ["a", "b"],
            "descripcion": ["d1", "d2"],
            "monto": [100.0, 40.0],
        }
    )
    df = mdom.legacy_pdf_dataframe_from_raw(raw)
    df = mdom.filter_legacy_pdf_dataframe(df, tipo="", descripcion="", desde="", hasta="")
    ti, te, saldo = mdom.legacy_pdf_totals(df)
    assert ti == 100.0
    assert te == 40.0
    assert saldo == 60.0
    df2 = df.copy()
    df2["Fecha"] = df2["Fecha"].dt.strftime("%d/%m/%Y")
    fechas = set(df2["Fecha"].tolist())
    assert "15/01/2024" in fechas and "20/01/2024" in fechas


def test_venta_alta_parse_y_row():
    form = {
        "fecha": "2024-01-01",
        "cliente": "C",
        "cantidad": "2",
        "peso_criadero": "200",
        "peso_faena": "160",
        "precio_kg": "1,5",
        "observaciones": "",
        "iva_pct": "10",
    }
    p = vtd.parse_venta_alta_form(form)
    assert vtd.venta_alta_valida(p)
    row = vtd.compute_venta_alta_row(p)
    assert row["precio total"] == round(160 * 1.5, 2)
    assert row["rinde (%)"] == 80.0


def test_venta_edit_apply():
    df = pd.DataFrame(
        [
            {
                "fecha": "2024-01-01",
                "cliente": "A",
                "cantidad": 2,
                "peso criadero": 100.0,
                "peso faena": 80.0,
                "merma (kg)": 0.0,
                "merma (%)": 0.0,
                "peso total": 80.0,
                "peso promedio": 40.0,
                "precio kg": 2.0,
                "precio total": 160.0,
                "iva (%)": 10.0,
                "iva ($)": 16.0,
                "total con iva": 176.0,
                "observaciones": "",
            }
        ]
    )
    df = vtd.ensure_ventas_edit_columns(df)
    p = vtd.parse_venta_edit_form(
        {
            "fecha": "2024-02-01",
            "cliente": "B",
            "cantidad": "1",
            "peso_criadero": "50",
            "peso_faena": "40",
            "precio_kg": "3",
            "observaciones": "x",
            "iva_pct": "",
        },
        default_iva=10.5,
    )
    vtd.apply_venta_edit_to_row(df, 0, p)
    assert df.at[0, "cliente"] == "B"
    assert df.at[0, "peso total"] == 40.0
    assert df.at[0, "precio total"] == 120.0
