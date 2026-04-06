"""Dominio: tabla ``ventas`` (pantalla /ventas), sin SQL."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

import pandas as pd

from services.finanzas import ventas_page as ventas_pg


def parse_decimal(x: Any) -> float | None:
    if x is None:
        return None
    s = str(x).replace(",", ".").strip()
    return float(s) if s else None


@dataclass
class VentaAltaParsed:
    fecha: str
    cliente: str
    cantidad: int
    peso_criadero: float
    peso_faena: float
    precio_kg: float
    observaciones: str
    iva_pct: float


def parse_venta_alta_form(form: Mapping[str, Any]) -> VentaAltaParsed:
    fecha = (form.get("fecha") or "").strip()
    cliente = (form.get("cliente") or "").strip()
    cantidad_raw = (form.get("cantidad") or "0").strip()
    peso_criadero_raw = (form.get("peso_criadero") or "").strip()
    peso_faena_raw = (form.get("peso_faena") or "").strip()
    precio_kg_raw = (form.get("precio_kg") or "").strip()
    observaciones = (form.get("observaciones") or "").strip()
    iva_pct_raw = (form.get("iva_pct") or "").strip()

    try:
        cantidad = int(float(cantidad_raw.replace(",", ".")))
    except (TypeError, ValueError):
        cantidad = 0

    peso_criadero = parse_decimal(peso_criadero_raw) or 0.0
    peso_faena = parse_decimal(peso_faena_raw) or 0.0
    precio_kg = parse_decimal(precio_kg_raw) or 0.0

    iva_pct = parse_decimal(iva_pct_raw)
    if iva_pct is None or iva_pct < 0:
        iva_pct = ventas_pg.IVA_DEFAULT

    return VentaAltaParsed(
        fecha=fecha,
        cliente=cliente,
        cantidad=cantidad,
        peso_criadero=peso_criadero,
        peso_faena=peso_faena,
        precio_kg=precio_kg,
        observaciones=observaciones,
        iva_pct=iva_pct,
    )


def venta_alta_valida(p: VentaAltaParsed) -> bool:
    return bool(
        p.fecha
        and p.cliente
        and p.cantidad > 0
        and p.precio_kg > 0
        and p.peso_criadero > 0
        and p.peso_faena > 0
    )


def compute_venta_alta_row(p: VentaAltaParsed) -> dict[str, Any]:
    diferencia_kg = round(p.peso_criadero - p.peso_faena, 3)
    rinde_pct = round((p.peso_faena / p.peso_criadero) * 100.0, 1) if p.peso_criadero > 0 else 0.0
    peso_base = p.peso_faena
    peso_promedio = round(peso_base / p.cantidad, 3)
    precio_total = round(peso_base * p.precio_kg, 2)
    iva_monto = round(precio_total * (p.iva_pct / 100.0), 2)
    total_con_iva = round(precio_total + iva_monto, 2)
    return {
        "fecha": p.fecha,
        "cliente": p.cliente,
        "cantidad": p.cantidad,
        "peso criadero": p.peso_criadero,
        "peso faena": p.peso_faena,
        "diferencia (kg)": diferencia_kg,
        "rinde (%)": rinde_pct,
        "peso total": peso_base,
        "peso promedio": peso_promedio,
        "precio kg": p.precio_kg,
        "precio total": precio_total,
        "iva (%)": p.iva_pct,
        "iva ($)": iva_monto,
        "total con iva": total_con_iva,
        "observaciones": p.observaciones,
    }


EXTRA_EDIT_COLS = ["peso criadero", "peso faena", "merma (kg)", "merma (%)"]


def ensure_ventas_edit_columns(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for col in EXTRA_EDIT_COLS:
        if col not in df.columns:
            df[col] = pd.NA
    return df


@dataclass
class VentaEditParsed:
    fecha: str
    cliente: str
    cantidad: int
    peso_criadero: float
    peso_faena: float
    precio_kg: float
    observaciones: str
    iva_pct: float


def parse_venta_edit_form(form: Mapping[str, Any], default_iva: float) -> VentaEditParsed:
    fecha = form.get("fecha", "").strip()
    cliente = form.get("cliente", "").strip()
    cantidad_raw = form.get("cantidad", "0").strip()
    peso_criadero_raw = form.get("peso_criadero", "").strip()
    peso_faena_raw = form.get("peso_faena", "").strip()
    precio_kg_raw = form.get("precio_kg", "").strip()
    observaciones = form.get("observaciones", "").strip()
    iva_pct_raw = form.get("iva_pct", "").strip()

    try:
        cantidad = int(float(cantidad_raw.replace(",", ".")))
    except (TypeError, ValueError):
        cantidad = 0

    peso_criadero = parse_decimal(peso_criadero_raw) or 0.0
    peso_faena = parse_decimal(peso_faena_raw) or 0.0
    precio_kg = parse_decimal(precio_kg_raw) or 0.0

    iva_pct = parse_decimal(iva_pct_raw)
    if iva_pct is None or iva_pct < 0:
        iva_pct = default_iva

    return VentaEditParsed(
        fecha=fecha,
        cliente=cliente,
        cantidad=cantidad,
        peso_criadero=peso_criadero,
        peso_faena=peso_faena,
        precio_kg=precio_kg,
        observaciones=observaciones,
        iva_pct=iva_pct,
    )


def apply_venta_edit_to_row(
    df: pd.DataFrame,
    row_id: int,
    p: VentaEditParsed,
) -> None:
    merma_kg = round(p.peso_criadero - p.peso_faena, 3) if (p.peso_criadero > 0 and p.peso_faena > 0) else 0.0
    merma_pct = round((merma_kg / p.peso_criadero) * 100.0, 2) if p.peso_criadero > 0 else 0.0
    peso_base = p.peso_faena
    peso_promedio = round(peso_base / p.cantidad, 3) if p.cantidad > 0 and peso_base > 0 else 0.0
    precio_total = round(peso_base * p.precio_kg, 2) if peso_base > 0 and p.precio_kg > 0 else 0.0
    iva_monto = round(precio_total * (p.iva_pct / 100.0), 2) if precio_total > 0 else 0.0
    total_con_iva = round(precio_total + iva_monto, 2)

    df.at[row_id, "fecha"] = p.fecha
    df.at[row_id, "cliente"] = p.cliente
    df.at[row_id, "cantidad"] = p.cantidad
    df.at[row_id, "peso criadero"] = p.peso_criadero
    df.at[row_id, "peso faena"] = p.peso_faena
    df.at[row_id, "merma (kg)"] = merma_kg
    df.at[row_id, "merma (%)"] = merma_pct
    df.at[row_id, "peso total"] = peso_base
    df.at[row_id, "peso promedio"] = peso_promedio
    df.at[row_id, "precio kg"] = p.precio_kg
    df.at[row_id, "precio total"] = precio_total
    df.at[row_id, "iva (%)"] = p.iva_pct
    df.at[row_id, "iva ($)"] = iva_monto
    df.at[row_id, "total con iva"] = total_con_iva
    df.at[row_id, "observaciones"] = p.observaciones


def default_iva_from_row(df: pd.DataFrame, row_id: int) -> float:
    if "iva (%)" in df.columns:
        raw = df.at[row_id, "iva (%)"]
        try:
            return float(raw)
        except (TypeError, ValueError):
            pass
    return ventas_pg.IVA_DEFAULT
