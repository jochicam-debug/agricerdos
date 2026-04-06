"""
Paquete dominio **destete** (repositorio + casos de uso + dominio + gráficos).

Import estable para indicadores y helpers::

    from services.destete import destete_df_eventos_comparativa, destete_filas_redundantes
"""
from __future__ import annotations

from .domain import (
    cargar_datos_destete,
    destete_df_eventos_comparativa,
    destete_filas_redundantes,
    destete_series_cantidad_como_estadisticas,
    prom_destete_mes_hasta_fecha,
    prom_destete_sem_hasta_fecha,
)
from . import use_cases

__all__ = [
    "cargar_datos_destete",
    "destete_df_eventos_comparativa",
    "destete_filas_redundantes",
    "destete_series_cantidad_como_estadisticas",
    "prom_destete_mes_hasta_fecha",
    "prom_destete_sem_hasta_fecha",
    "use_cases",
]
