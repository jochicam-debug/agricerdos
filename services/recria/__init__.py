"""
Paquete Recría: dominio estadístico unificado y fachada estable.

Los imports ``from services.recria import ...`` se resuelven aquí (antes: módulo
``services/recria.py``).
"""
from __future__ import annotations

from .domain_estadisticas import (
    LAST_MONTHS_DEFAULT,
    LAST_WEEKS_DEFAULT,
    RecriaMissingColumnsError,
    build_recria_chart_payload,
    build_recria_quantity_series,
    normalize_recria_events_df,
    prom_recria_mes_hasta_fecha,
    prom_recria_sem_hasta_fecha,
    recria_df_como_estadisticas,
    recria_series_cantidad_como_estadisticas,
)

__all__ = [
    "LAST_MONTHS_DEFAULT",
    "LAST_WEEKS_DEFAULT",
    "RecriaMissingColumnsError",
    "build_recria_chart_payload",
    "build_recria_quantity_series",
    "normalize_recria_events_df",
    "prom_recria_mes_hasta_fecha",
    "prom_recria_sem_hasta_fecha",
    "recria_df_como_estadisticas",
    "recria_series_cantidad_como_estadisticas",
]
