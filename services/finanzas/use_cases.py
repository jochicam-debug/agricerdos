"""Helpers de orquestación para finanzas (sin SQL directo; ver ``repositories.finanzas_repository``)."""
from __future__ import annotations

from typing import Any

import pandas as pd


def resolve_venta_pk_from_display_index(df: pd.DataFrame, row_id: int) -> int | None:
    """
    Las URLs de ventas usan ``row_id = loop.index0`` sobre el DataFrame ya ordenado
    (mismo orden que ``_read_df`` en la ruta). Devuelve la PK ``id`` de PostgreSQL.
    """
    if df.empty or not (0 <= row_id < len(df)):
        return None
    if "id" not in df.columns:
        return None
    raw = df.iloc[row_id]["id"]
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def venta_row_to_update_dict(series: pd.Series) -> dict[str, Any]:
    """Convierte una fila (sin incluir ``id`` en valores a actualizar) para ``update_venta_row``."""
    d = series.to_dict()
    out: dict[str, Any] = {}
    for k, v in d.items():
        if k == "id":
            continue
        if v is None:
            out[k] = None
        elif isinstance(v, float) and pd.isna(v):
            out[k] = None
        else:
            out[k] = v
    return out
