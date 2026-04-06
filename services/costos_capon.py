"""
Cálculo económico para costo capón (alimentación formulada, núcleos, totales, desglose).

La ruta ``routes.nutricion.costos_capon`` orquesta lecturas SQL y POST; aquí vive la
lógica repetible y sensible a reglas de negocio (IVA, costo $/kg por etapa, agregados).

**Posible reutilización futura** con ``routes.alimentacion``:
- :func:`precio_unitario_con_iva` (precio base + IVA opcional)
- :func:`calc_costo_kg_formula_row` (insumos × precios / 1000)
"""
from __future__ import annotations

import unicodedata
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

# Misma lista que históricamente en ``routes.nutricion`` (costos fijos + desglose).
CATEGORIAS_COSTOS_FIJOS = [
    "sueldos",
    "energia",
    "sanidad",
    "mantenimiento",
    "combustible",
    "reposicion_madres",
    "reposicion_padrillo",
    "otros_gastos",
]

ETAPAS_FORMULADAS = [
    "fase 3 - iniciador",
    "fase 4 - recria",
    "desarrollo",
    "desarrollo 2",
    "gestacion",
    "lactancia",
    "terminacion",
]

NUCLEOS_PUROS_KEYS = ["nursery", "transicion", "0", "00"]
NUCLEOS_PUROS_LABELS = {
    "nursery": "Nursery",
    "transicion": "Transición",
    "0": "0",
    "00": "00",
}

MAP_NUCLEOS_COL_PRECIO_FILA = {
    "nursery": "nursery",
    "transicion": "transicion",
    "nucleo_0": "0",
    "nucleo_00": "00",
}

PESO_REF_CAPON = 110.0
KG_TERMINACION_POR_KG_PESO = 2.8

LABELS_FIJOS_DESGLOSE = {
    "sueldos": "Sueldos",
    "energia": "Energía",
    "sanidad": "Sanidad",
    "mantenimiento": "Mantenimiento",
    "combustible": "Combustible",
    "reposicion_madres": "Reposición madres",
    "reposicion_padrillo": "Reposición padrillo",
    "otros_gastos": "Otros gastos",
}


def normalizar_texto(s: Any) -> str:
    """Normalización de etiquetas (minúsculas, sin acentos) — misma regla que la ruta."""
    if not isinstance(s, str):
        return ""
    s = s.strip().lower()
    s = "".join(
        c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)
    )
    return s


def precio_unitario_con_iva(item: dict) -> float:
    """Precio base $/kg × (1 + IVA/100); sin IVA si ``iva_pct`` es None."""
    p = float(item.get("precio", 0) or 0)
    iva = item.get("iva_pct")
    if iva is None:
        return p
    try:
        return p * (1.0 + float(iva) / 100.0)
    except (TypeError, ValueError):
        return p


def normalizar_iva_pct_guardado(val: Any) -> Optional[float]:
    """None, 10.5 o 21.0 según valor guardado en BD."""
    if val is None:
        return None
    try:
        x = float(val)
    except (TypeError, ValueError):
        return None
    if abs(x - 10.5) < 0.05:
        return 10.5
    if abs(x - 21.0) < 0.05:
        return 21.0
    return None


def aplicar_fila_precio_formulas_a_map(
    precios_por_insumo: Dict[str, float],
    fila_precio_form: Any,
    normalizar_fn: Callable[[Any], str],
) -> None:
    """Completa ``precios_por_insumo`` desde la fila de etapa Precio de la matriz (in situ)."""
    if fila_precio_form is None:
        return
    for k, v in fila_precio_form.items():
        if normalizar_fn(k) == "etapa":
            continue
        clave = normalizar_fn(k)
        clave_precio = MAP_NUCLEOS_COL_PRECIO_FILA.get(clave, clave)
        val = str(v).strip().replace(",", ".")
        try:
            num_val = float(val) if val not in ("", "nan", "none") else 0.0
        except Exception:
            num_val = 0.0
        if clave in MAP_NUCLEOS_COL_PRECIO_FILA:
            precios_por_insumo[clave_precio] = round(num_val, 2)
        elif clave_precio not in precios_por_insumo:
            precios_por_insumo[clave_precio] = round(num_val, 2)


def columnas_mapeadas_formula(
    df_datos: pd.DataFrame,
    col_etapa: str,
    normalizar_fn: Callable[[Any], str],
) -> Dict[str, str]:
    return {
        normalizar_fn(col): col
        for col in df_datos.columns
        if normalizar_fn(col) not in ("etapa", "costo_x_tonelada", "costo_x_kg")
    }


def calc_costo_kg_formula_row(
    row: Any,
    col_etapa: str,
    precios_por_insumo: Dict[str, float],
    columnas_mapeadas: Dict[str, str],
) -> Optional[float]:
    etapa_raw = str(row.get(col_etapa, "")).strip().lower()
    if etapa_raw.startswith("precio") or etapa_raw == "":
        return None
    total = 0.0
    for insumo_norm, precio in precios_por_insumo.items():
        col_real = columnas_mapeadas.get(insumo_norm)
        if not col_real:
            continue
        try:
            cantidad = float(row.get(col_real, 0))
            total += cantidad * float(precio)
        except Exception:
            continue
    return round(total / 1000, 2) if total != 0 else 0.0


def build_filas_por_etapa(
    df_datos: pd.DataFrame,
    col_etapa: str,
    normalizar_fn: Callable[[Any], str],
) -> Dict[str, Tuple[str, Any]]:
    out: Dict[str, Tuple[str, Any]] = {}
    for _, row in df_datos.iterrows():
        etapa_raw = str(row.get(col_etapa, "")).strip()
        etapa_norm = normalizar_fn(etapa_raw)
        if etapa_norm.startswith("precio") or not etapa_raw:
            continue
        out[etapa_norm] = (etapa_raw, row)
    return out


def build_alimentacion_line_items(
    df_datos: pd.DataFrame,
    col_etapa: str,
    precios_por_insumo: Dict[str, float],
    consumo_por_alimento: Dict[str, float],
    precio_por_alimento: Dict[str, float],
    iva_por_alimento: Dict[str, float],
    prom_destetados: Optional[float],
    normalizar_fn: Callable[[Any], str],
) -> List[dict]:
    """
    Lista ``alimentación`` (formulados + núcleos) con precio, consumo e IVA por ítem.
    Misma semántica que el bloque histórico en ``costos_capon``.
    """
    columnas_mapeadas = columnas_mapeadas_formula(df_datos, col_etapa, normalizar_fn)
    filas_por_etapa = build_filas_por_etapa(df_datos, col_etapa, normalizar_fn)
    col_costo = next(
        (c for c in df_datos.columns if normalizar_fn(c) == "costo_x_kg"), None
    )

    alimentacion: List[dict] = []
    for etapa in ETAPAS_FORMULADAS:
        etapa_norm = normalizar_fn(etapa)
        etapa_raw = etapa
        precio_efectivo = 0.0
        if etapa_norm in filas_por_etapa:
            etapa_raw, row = filas_por_etapa[etapa_norm]
            costo_form = None
            if col_costo:
                try:
                    v = row.get(col_costo)
                    costo_form = (
                        float(v)
                        if v is not None and str(v).strip() not in ("", "nan")
                        else None
                    )
                except (ValueError, TypeError):
                    pass
            if costo_form is None or costo_form == 0:
                calc = calc_costo_kg_formula_row(
                    row, col_etapa, precios_por_insumo, columnas_mapeadas
                )
                costo_form = float(calc) if calc is not None else 0.0
            precio_efectivo = float(costo_form) if costo_form is not None else 0.0
        consumo_kg = consumo_por_alimento.get(etapa_raw, 0.0)
        if prom_destetados and float(prom_destetados) > 0:
            if etapa_norm == "lactancia":
                consumo_kg = round(158.0 / float(prom_destetados), 2)
            elif etapa_norm == "gestacion":
                consumo_kg = round(285.0 / float(prom_destetados), 2)
            elif etapa_norm == "terminacion":
                consumo_kg = round(285.0 / float(prom_destetados), 2)
        alimentacion.append(
            {
                "nombre": etapa_raw,
                "precio": round(float(precio_efectivo), 2),
                "tipo": "formulado",
                "unidad": "$/kg",
                "consumo": consumo_kg,
                "iva_pct": iva_por_alimento.get(etapa_raw),
            }
        )

    for k in NUCLEOS_PUROS_KEYS:
        nucleo_precio = float(precios_por_insumo.get(k, 0.0))
        nombre = NUCLEOS_PUROS_LABELS[k]
        precio_efectivo = precio_por_alimento.get(nombre)
        if precio_efectivo is None:
            precio_efectivo = nucleo_precio
        alimentacion.append(
            {
                "nombre": nombre,
                "precio": round(float(precio_efectivo), 2),
                "tipo": "nucleo_puro",
                "unidad": "$/kg",
                "consumo": consumo_por_alimento.get(nombre, 0.0),
                "iva_pct": iva_por_alimento.get(nombre),
            }
        )
    return alimentacion


def compute_alimentacion_totales_y_ajuste_peso(
    alimentacion: List[dict],
    peso_prom_venta: Optional[float],
    normalizar_fn: Callable[[Any], str],
) -> Dict[str, float]:
    """
    Totales de alimentación, ajuste por peso de venta vs 110 kg, precio terminación con IVA.
    """
    alimentacion_total_inicial = 0.0
    for item in alimentacion:
        c = float(item.get("consumo", 0) or 0)
        p = precio_unitario_con_iva(item)
        alimentacion_total_inicial += c * p

    ajuste_peso_kg = 0.0
    ajuste_peso_valor = 0.0
    precio_terminacion = 0.0
    item_terminacion = next(
        (
            x
            for x in alimentacion
            if "terminacion" in normalizar_fn(x.get("nombre", ""))
        ),
        None,
    )
    if item_terminacion:
        precio_terminacion = precio_unitario_con_iva(item_terminacion)
    if peso_prom_venta is not None and precio_terminacion > 0:
        diff = peso_prom_venta - PESO_REF_CAPON
        ajuste_peso_kg = round(diff * KG_TERMINACION_POR_KG_PESO, 2)
        ajuste_peso_valor = round(ajuste_peso_kg * precio_terminacion, 2)
    alimentacion_total = alimentacion_total_inicial + ajuste_peso_valor

    return {
        "alimentacion_total_inicial": alimentacion_total_inicial,
        "alimentacion_total": alimentacion_total,
        "ajuste_peso_kg": ajuste_peso_kg,
        "ajuste_peso_valor": ajuste_peso_valor,
        "precio_terminacion": precio_terminacion,
    }


def compute_desglose_incidencia(
    alimentacion: List[dict],
    alimentacion_total: float,
    costo_fijo_ultimo: float,
    costos_fijos: List[dict],
    ajuste_peso_valor: float,
    ajuste_peso_kg: float,
    peso_prom_venta: Optional[float],
) -> Dict[str, Any]:
    """Desglose por concepto y % sobre costo total (alimentos + fijos)."""
    desglose_alimentos: List[dict] = []
    desglose_fijos: List[dict] = []
    suma_porcentaje_alimentos = 0.0
    suma_valor_alimentos = 0.0
    total_costo = float(alimentacion_total or 0) + float(costo_fijo_ultimo or 0)
    if total_costo > 0:
        for item in alimentacion:
            c = float(item.get("consumo", 0) or 0)
            p = precio_unitario_con_iva(item)
            valor = c * p
            if valor > 0:
                porc = round(100 * valor / total_costo, 1)
                desglose_alimentos.append(
                    {
                        "concepto": item.get("nombre", ""),
                        "valor": round(valor, 2),
                        "porcentaje": porc,
                    }
                )
                suma_porcentaje_alimentos += porc
                suma_valor_alimentos += valor
        if ajuste_peso_valor != 0:
            porc_ajuste = round(100 * ajuste_peso_valor / total_costo, 1)
            desglose_alimentos.append(
                {
                    "concepto": "Ajuste por peso prom. venta"
                    + (
                        f" ({peso_prom_venta} kg vs 110 kg, {ajuste_peso_kg:+.1f} kg term.)"
                        if peso_prom_venta is not None
                        else ""
                    ),
                    "valor": ajuste_peso_valor,
                    "porcentaje": porc_ajuste,
                }
            )
            suma_porcentaje_alimentos += porc_ajuste
            suma_valor_alimentos += ajuste_peso_valor
        if costos_fijos:
            ultimo_fijo = costos_fijos[0]
            for cat in CATEGORIAS_COSTOS_FIJOS:
                valor = float(ultimo_fijo.get(f"costo_{cat}_por_capon", 0) or 0)
                if valor > 0:
                    desglose_fijos.append(
                        {
                            "concepto": LABELS_FIJOS_DESGLOSE.get(
                                cat, cat.replace("_", " ").title()
                            ),
                            "valor": round(valor, 2),
                            "porcentaje": round(100 * valor / total_costo, 1),
                        }
                    )
    return {
        "desglose_alimentos": desglose_alimentos,
        "desglose_fijos": desglose_fijos,
        "suma_porcentaje_alimentos": suma_porcentaje_alimentos,
        "suma_valor_alimentos": suma_valor_alimentos,
    }
