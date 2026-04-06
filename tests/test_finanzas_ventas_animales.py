"""Unit tests: finanzas / ventas de animales (domain, estadísticas, edición)."""
from __future__ import annotations

from datetime import date

from services.finanzas import ventas_animales_domain as vad
from services.finanzas.ventas_estadisticas import build_estadisticas_ventas_animales_context


def kpi_precio_promedio_kg_mes(resumen_mes: dict) -> float:
    """Misma fórmula que ``handle_ventas_animales_page`` (KPI mes)."""
    kg = float(resumen_mes.get("kg_vendidos") or 0)
    facturacion = float(resumen_mes.get("facturacion") or 0)
    return round(facturacion / kg, 2) if kg > 0 else 0.0


def test_kpi_precio_promedio_kg_mes():
    assert kpi_precio_promedio_kg_mes({"kg_vendidos": 100, "facturacion": 250}) == 2.5
    assert kpi_precio_promedio_kg_mes({"kg_vendidos": 0, "facturacion": 100}) == 0.0


def test_normalize_resumen_clientes_rows():
    raw = [
        {
            "cliente": "Cliente A",
            "cantidad": 10,
            "peso_total_criadero": 1000,
            "peso_total_matadero": 800,
            "precio": 500,
            "precio_total": 605,
        }
    ]
    out = vad.normalize_resumen_clientes_rows(raw)
    assert len(out) == 1
    r = out[0]
    assert r["diferencia_kg"] == 200.0
    assert r["diferencia_pct"] == 20.0
    assert r["peso_prom_criadero"] == 100.0
    assert r["precio_prom_venta"] == 60.5


def test_compute_sumatoria_mensual_y_total():
    """Solo filas ``resumen_mensual`` entran en la sumatoria (las ventas sueltas no)."""
    filas = [
        {"tipo_fila": "venta", "periodo_mes": "2024-01", "precio_total": 100.0},
        {"tipo_fila": "resumen_mensual", "periodo_mes": "2024-01", "precio_total": 150.0},
        {"tipo_fila": "resumen_mensual", "periodo_mes": "2024-02", "precio_total": 40.0},
    ]
    sm, total = vad.compute_sumatoria_mensual(filas)
    assert total == 190.0
    assert sm == [
        {"periodo_mes": "2024-02", "facturacion": 40.0},
        {"periodo_mes": "2024-01", "facturacion": 150.0},
    ]


def test_construir_resumen_semanal():
    d = date(2024, 3, 15)
    rows = [
        {
            "fecha_date": d,
            "cantidad": 2,
            "peso_total": 200.0,
            "peso_total_criadero_v": 200.0,
            "precio_total": 400.0,
            "peso_criadero": 100.0,
            "peso_frigorifico": 80.0,
            "peso_res": 60.0,
            "peso_en_pie": None,
            "precio_kg": 2.0,
            "diferencia_peso": 20.0,
            "rinde": 75.0,
        }
    ]
    r = vad.construir_resumen(rows, "resumen_semanal", d, tipo_venta="capones")
    assert r is not None
    assert r["tipo_fila"] == "resumen_semanal"
    assert r["cantidad"] == 2
    assert "semana_iso" in r


def test_build_estadisticas_ventas_animales_context_payload():
    rows = [
        {
            "id": 1,
            "fecha": "2024-01-15",
            "tipo_venta": "capones",
            "cliente": "X",
            "cantidad": 5,
            "peso_total": 500,
            "peso_promedio": 100,
            "precio_kg": 2.5,
            "precio_total": 1250,
            "peso_res": 0,
            "rinde": 0,
        },
        {
            "id": 2,
            "fecha": "2024-02-10",
            "tipo_venta": "capones",
            "cliente": "Y",
            "cantidad": 3,
            "peso_total": 300,
            "peso_promedio": 100,
            "precio_kg": 2.0,
            "precio_total": 600,
            "peso_res": 0,
            "rinde": 0,
        },
    ]
    ctx = build_estadisticas_ventas_animales_context(rows, {})
    assert isinstance(ctx, dict)
    assert "grafico_html" in ctx
    assert ctx.get("mensaje") is None


def test_validate_and_compute_venta_animal_update_ok():
    form = {
        "fecha": "2024-06-01",
        "tipo_venta": "capones",
        "cliente": "ACME",
        "cantidad": "2",
        "peso_total": "200",
        "precio_kg": "2.5",
        "precio": "0",
        "iva": "10",
        "peso_criadero": "100",
        "peso_frigorifico": "90",
        "peso_res": "70",
        "rinde": "0",
    }
    errs, vals = vad.validate_and_compute_venta_animal_update(form, 42, lambda pr, r, **kw: 80.0)
    assert errs == []
    assert vals is not None
    assert vals["venta_id"] == 42
    assert vals["cliente"] == "ACME"
    assert vals["precio_total"] is not None


def test_validate_and_compute_venta_animal_update_peso_res_invalido():
    form = {
        "fecha": "2024-06-01",
        "cliente": "ACME",
        "cantidad": "1",
        "peso_total": "100",
        "precio_kg": "1",
        "precio": "0",
        "iva": "0",
        "peso_criadero": "0",
        "peso_frigorifico": "80",
        "peso_res": "90",
        "rinde": "0",
    }
    errs, vals = vad.validate_and_compute_venta_animal_update(form, 1, lambda *a, **k: None)
    assert vals is None
    assert any("frigorífico" in e[0] for e in errs)


def test_canon_metrica_estadisticas_acentos():
    assert vad.canon_metrica_estadisticas("Precio por kg") == "precio_kg"
    assert vad.canon_metrica_estadisticas("Animales vendidos") == "cantidad"
