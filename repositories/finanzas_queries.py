"""Compat: reexporta consultas de movimientos desde el módulo dedicado."""
from __future__ import annotations

from repositories.finanzas_movimientos_queries import (
    fetch_historial_union_dataframe,
    fetch_legacy_pdf_movimientos_raw,
    fetch_movimientos_historial,
    fetch_movimientos_manuales_filtrados,
    fetch_resumen_movimientos,
)

__all__ = [
    "fetch_historial_union_dataframe",
    "fetch_legacy_pdf_movimientos_raw",
    "fetch_movimientos_historial",
    "fetch_movimientos_manuales_filtrados",
    "fetch_resumen_movimientos",
]
