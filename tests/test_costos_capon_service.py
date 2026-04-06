"""
Tests unitarios de ``services.costos_capon`` (sin BD, sin Flask).

Documentan el comportamiento actual del núcleo económico; si fallan tras un cambio,
revisar regresión en IVA, costo $/kg, ajuste por peso o desglose.
"""

from __future__ import annotations

import math

import pandas as pd
import pytest

from services import costos_capon as cc


# --- normalizar_texto ---


def test_normalizar_texto_acentos_y_mayusculas():
    assert cc.normalizar_texto("Terminación") == "terminacion"
    assert cc.normalizar_texto("  GESTACIÓN  ") == "gestacion"


def test_normalizar_texto_no_string_devuelve_vacio():
    assert cc.normalizar_texto(None) == ""
    assert cc.normalizar_texto(123) == ""


def test_normalizar_texto_vacio():
    assert cc.normalizar_texto("") == ""
    assert cc.normalizar_texto("   ") == ""


# --- normalizar_iva_pct_guardado ---


def test_normalizar_iva_pct_guardado_none():
    assert cc.normalizar_iva_pct_guardado(None) is None


def test_normalizar_iva_pct_guardado_canonicos():
    assert cc.normalizar_iva_pct_guardado(10.5) == 10.5
    assert cc.normalizar_iva_pct_guardado(21.0) == 21.0
    assert cc.normalizar_iva_pct_guardado("21") == 21.0
    assert cc.normalizar_iva_pct_guardado(10.48) == 10.5  # tolerancia < 0.05


def test_normalizar_iva_pct_guardado_no_canonico_devuelve_none():
    assert cc.normalizar_iva_pct_guardado(15) is None
    assert cc.normalizar_iva_pct_guardado(0) is None


def test_normalizar_iva_pct_guardado_malformado():
    assert cc.normalizar_iva_pct_guardado("x") is None
    assert cc.normalizar_iva_pct_guardado("") is None


# --- precio_unitario_con_iva ---


def test_precio_unitario_con_iva_sin_iva():
    assert cc.precio_unitario_con_iva({"precio": 100}) == 100.0
    assert cc.precio_unitario_con_iva({"precio": 100, "iva_pct": None}) == 100.0


def test_precio_unitario_con_iva_con_iva():
    assert cc.precio_unitario_con_iva({"precio": 100, "iva_pct": 21}) == 121.0
    assert cc.precio_unitario_con_iva({"precio": 100, "iva_pct": 10.5}) == 110.5


def test_precio_unitario_con_iva_iva_string_valido():
    assert cc.precio_unitario_con_iva({"precio": 50, "iva_pct": "21"}) == 60.5


def test_precio_unitario_con_iva_iva_invalido_cae_al_precio_base():
    assert cc.precio_unitario_con_iva({"precio": 80, "iva_pct": "no"}) == 80.0


def test_precio_unitario_con_iva_precio_ausente():
    assert cc.precio_unitario_con_iva({}) == 0.0


# --- aplicar_fila_precio_formulas_a_map ---


def test_aplicar_fila_precio_none_no_op():
    m = {"maiz": 1.0}
    cc.aplicar_fila_precio_formulas_a_map(m, None, cc.normalizar_texto)
    assert m == {"maiz": 1.0}


def test_aplicar_fila_precio_salta_columna_etapa():
    m: dict = {}
    fila = pd.Series({"Etapa": "Precio ($/kg)", "maiz": "210,5", "nursery": "3"})
    cc.aplicar_fila_precio_formulas_a_map(m, fila, cc.normalizar_texto)
    assert m.get("maiz") == 210.5
    assert m.get("nursery") == 3.0


def test_aplicar_fila_precio_nucleo_mapea_a_clave_corta():
    m: dict = {}
    fila = pd.Series({"nucleo_0": "12.34"})
    cc.aplicar_fila_precio_formulas_a_map(m, fila, cc.normalizar_texto)
    assert m.get("0") == 12.34


def test_aplicar_fila_precio_no_sobrescribe_si_ya_existe_insumo_no_nucleo():
    m = {"maiz": 99.0}
    fila = pd.Series({"maiz": "200"})
    cc.aplicar_fila_precio_formulas_a_map(m, fila, cc.normalizar_texto)
    assert m["maiz"] == 99.0


def test_aplicar_fila_precio_nucleo_si_sobrescribe():
    m = {"nursery": 1.0}
    fila = pd.Series({"nursery": "5"})
    cc.aplicar_fila_precio_formulas_a_map(m, fila, cc.normalizar_texto)
    assert m["nursery"] == 5.0


# --- calc_costo_kg_formula_row ---


def test_calc_costo_kg_formula_row_simple():
    row = pd.Series({"etapa": "terminacion", "ins_maiz": 1000.0})
    precios = {cc.normalizar_texto("ins_maiz"): 2.0}
    cols = {cc.normalizar_texto("ins_maiz"): "ins_maiz"}
    # 1000 * 2 / 1000 = 2.0
    assert cc.calc_costo_kg_formula_row(row, "etapa", precios, cols) == 2.0


def test_calc_costo_kg_formula_row_insumo_sin_columna_se_omite():
    row = pd.Series({"etapa": "x", "maiz": 500.0})
    precios = {"maiz": 10.0, "fantasma": 99.0}
    cols = {"maiz": "maiz"}  # fantasma no mapeado
    assert cc.calc_costo_kg_formula_row(row, "etapa", precios, cols) == 5.0


def test_calc_costo_kg_formula_row_etapa_precio_devuelve_none():
    row = pd.Series({"etapa": "Precio ($/kg)", "maiz": 1.0})
    assert (
        cc.calc_costo_kg_formula_row(row, "etapa", {"maiz": 1.0}, {"maiz": "maiz"})
        is None
    )


def test_calc_costo_kg_formula_row_total_cero():
    row = pd.Series({"etapa": "terminacion", "maiz": 0.0})
    assert (
        cc.calc_costo_kg_formula_row(
            row, "etapa", {"maiz": 5.0}, {cc.normalizar_texto("maiz"): "maiz"}
        )
        == 0.0
    )


# --- build_filas_por_etapa ---


def test_build_filas_por_etapa_ignora_precio_y_vacio():
    df = pd.DataFrame(
        [
            {"etapa": "Precio x", "costo_x_kg": 0},
            {"etapa": "", "costo_x_kg": 0},
            {"etapa": "terminacion", "costo_x_kg": 7.0},
        ]
    )
    out = cc.build_filas_por_etapa(df, "etapa", cc.normalizar_texto)
    assert "terminacion" in out
    assert out["terminacion"][0] == "terminacion"


# --- build_alimentacion_line_items ---


def _df_min_formulacion():
    """Solo fila terminacion con costo_x_kg fijado; resto de etapas sin fila -> precio 0."""
    return pd.DataFrame(
        [
            {
                "etapa": "terminacion",
                "costo_x_kg": 12.5,
                "maiz": 0.0,
            }
        ]
    )


def test_build_alimentacion_incluye_formulados_y_nucleos():
    df = _df_min_formulacion()
    items = cc.build_alimentacion_line_items(
        df,
        "etapa",
        precios_por_insumo={"0": 9.0, "nursery": 1.0},
        consumo_por_alimento={},
        precio_por_alimento={},
        iva_por_alimento={},
        prom_destetados=None,
        normalizar_fn=cc.normalizar_texto,
    )
    assert len(items) == len(cc.ETAPAS_FORMULADAS) + len(cc.NUCLEOS_PUROS_KEYS)
    term = next(x for x in items if x["nombre"] == "terminacion")
    assert term["tipo"] == "formulado"
    assert term["precio"] == 12.5
    nursery = next(x for x in items if x["nombre"] == "Nursery")
    assert nursery["tipo"] == "nucleo_puro"
    assert nursery["precio"] == 1.0


def test_build_alimentacion_usa_calc_cuando_costo_x_kg_cero():
    df = pd.DataFrame(
        [
            {
                "etapa": "terminacion",
                "costo_x_kg": 0.0,
                "expeller": 2000.0,
            }
        ]
    )
    precios = {
        cc.normalizar_texto("expeller"): 3.0,
    }
    items = cc.build_alimentacion_line_items(
        df,
        "etapa",
        precios_por_insumo=precios,
        consumo_por_alimento={},
        precio_por_alimento={},
        iva_por_alimento={},
        prom_destetados=None,
        normalizar_fn=cc.normalizar_texto,
    )
    term = next(x for x in items if x["nombre"] == "terminacion")
    # 2000 * 3 / 1000 = 6
    assert term["precio"] == 6.0


def test_build_alimentacion_prom_destetados_ajusta_consumo_lactancia():
    df = pd.DataFrame([{"etapa": "lactancia", "costo_x_kg": 5.0, "x": 0.0}])
    items = cc.build_alimentacion_line_items(
        df,
        "etapa",
        precios_por_insumo={},
        consumo_por_alimento={},
        precio_por_alimento={},
        iva_por_alimento={},
        prom_destetados=10.0,
        normalizar_fn=cc.normalizar_texto,
    )
    lact = next(x for x in items if x["nombre"] == "lactancia")
    assert lact["consumo"] == round(158.0 / 10.0, 2)


def test_build_alimentacion_override_precio_nucleo_desde_precio_por_alimento():
    df = _df_min_formulacion()
    items = cc.build_alimentacion_line_items(
        df,
        "etapa",
        precios_por_insumo={"nursery": 1.0},
        consumo_por_alimento={},
        precio_por_alimento={"Nursery": 99.0},
        iva_por_alimento={},
        prom_destetados=None,
        normalizar_fn=cc.normalizar_texto,
    )
    nursery = next(x for x in items if x["nombre"] == "Nursery")
    assert nursery["precio"] == 99.0


# --- compute_alimentacion_totales_y_ajuste_peso ---


def test_compute_totales_ajuste_peso_vs_110():
    alimentacion = [
        {
            "nombre": "terminacion",
            "precio": 10.0,
            "consumo": 1.0,
            "tipo": "formulado",
            "iva_pct": None,
        }
    ]
    # peso 120 -> diff 10 -> 10 * 2.8 = 28 kg term, valor 28 * 10 = 280
    out = cc.compute_alimentacion_totales_y_ajuste_peso(
        alimentacion, 120.0, cc.normalizar_texto
    )
    assert out["alimentacion_total_inicial"] == pytest.approx(10.0)
    assert out["ajuste_peso_kg"] == 28.0
    assert out["ajuste_peso_valor"] == 280.0
    assert out["alimentacion_total"] == pytest.approx(290.0)
    assert out["precio_terminacion"] == 10.0


def test_compute_totales_sin_peso_venta_sin_ajuste():
    out = cc.compute_alimentacion_totales_y_ajuste_peso(
        [
            {
                "nombre": "terminacion",
                "precio": 5.0,
                "consumo": 2.0,
                "iva_pct": 21.0,
            }
        ],
        None,
        cc.normalizar_texto,
    )
    assert out["alimentacion_total_inicial"] == pytest.approx(2 * 5 * 1.21)
    assert out["ajuste_peso_valor"] == 0.0


def test_compute_totales_precio_terminacion_cero_no_ajuste_aunque_haya_peso():
    out = cc.compute_alimentacion_totales_y_ajuste_peso(
        [{"nombre": "otro", "precio": 0.0, "consumo": 0.0, "iva_pct": None}],
        130.0,
        cc.normalizar_texto,
    )
    assert out["precio_terminacion"] == 0.0
    assert out["ajuste_peso_valor"] == 0.0


def test_compute_totales_lista_vacia():
    out = cc.compute_alimentacion_totales_y_ajuste_peso([], 115.0, cc.normalizar_texto)
    assert out["alimentacion_total_inicial"] == 0.0
    assert out["alimentacion_total"] == 0.0


# --- compute_desglose_incidencia ---


def test_compute_desglose_total_costo_cero_listas_vacias():
    d = cc.compute_desglose_incidencia([], 0.0, 0.0, [], 0.0, 0.0, None)
    assert d["desglose_alimentos"] == []
    assert d["desglose_fijos"] == []
    assert d["suma_valor_alimentos"] == 0.0


def test_compute_desglose_alimentos_y_porcentajes():
    alimentacion = [
        {"nombre": "a", "precio": 10.0, "consumo": 2.0, "iva_pct": None},
        {"nombre": "b", "precio": 5.0, "consumo": 1.0, "iva_pct": None},
    ]
    # total alimentacion 25, costo fijo 25 -> total 50
    tot = cc.compute_alimentacion_totales_y_ajuste_peso(
        alimentacion, None, cc.normalizar_texto
    )
    d = cc.compute_desglose_incidencia(
        alimentacion,
        tot["alimentacion_total"],
        25.0,
        [],
        0.0,
        0.0,
        None,
    )
    assert len(d["desglose_alimentos"]) == 2
    assert d["suma_valor_alimentos"] == pytest.approx(25.0)
    # 20/50=40%, 5/50=10%
    porc = {x["concepto"]: x["porcentaje"] for x in d["desglose_alimentos"]}
    assert porc["a"] == 40.0
    assert porc["b"] == 10.0


def test_compute_desglose_con_ajuste_peso_y_fijos():
    alimentacion = [
        {
            "nombre": "terminacion",
            "precio": 10.0,
            "consumo": 1.0,
            "iva_pct": None,
        }
    ]
    tot = cc.compute_alimentacion_totales_y_ajuste_peso(
        alimentacion, 120.0, cc.normalizar_texto
    )
    costos_fijos = [{"costo_sueldos_por_capon": 50.0}]
    d = cc.compute_desglose_incidencia(
        alimentacion,
        tot["alimentacion_total"],
        100.0,
        costos_fijos,
        tot["ajuste_peso_valor"],
        tot["ajuste_peso_kg"],
        120.0,
    )
    ajuste = next(
        x for x in d["desglose_alimentos"] if x["concepto"].startswith("Ajuste")
    )
    assert ajuste["valor"] == tot["ajuste_peso_valor"]
    assert len(d["desglose_fijos"]) == 1
    assert d["desglose_fijos"][0]["concepto"] == "Sueldos"


def test_compute_desglose_suma_porcentajes_puede_no_cerrar_100_por_redondeo():
    """
    Comportamiento actual: porcentajes redondeados a 1 decimal por ítem;
    la suma puede diferir ligeramente de 100 (aceptado en producción).
    """
    alimentacion = [
        {"nombre": "x", "precio": 1.0, "consumo": 1.0, "iva_pct": None},
        {"nombre": "y", "precio": 1.0, "consumo": 1.0, "iva_pct": None},
    ]
    tot = cc.compute_alimentacion_totales_y_ajuste_peso(
        alimentacion, None, cc.normalizar_texto
    )
    d = cc.compute_desglose_incidencia(
        alimentacion, tot["alimentacion_total"], 1.0, [], 0.0, 0.0, None
    )
    assert d["suma_porcentaje_alimentos"] > 0
    # no exigimos == 100; solo que sea finita
    assert not math.isnan(d["suma_porcentaje_alimentos"])


# --- columnas_mapeadas_formula (helper expuesto) ---


def test_columnas_mapeadas_excluye_etapa_y_costos():
    df = pd.DataFrame(columns=["etapa", "costo_x_kg", "costo_x_tonelada", "maiz"])
    m = cc.columnas_mapeadas_formula(df, "etapa", cc.normalizar_texto)
    assert "maiz" in m.values()
    assert cc.normalizar_texto("etapa") not in m
