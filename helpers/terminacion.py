"""
Fachada estable hacia ``services.terminacion.domain_comparativa``.

Indicadores y ``helpers.evolucion`` importan estos nombres; no cambiar firmas.
"""
from __future__ import annotations

from services.terminacion.domain_comparativa import (
    cantidad_ventana_iso_mes_generico as _cantidad_ventana_iso_mes_generico,
    prom_term_mes_hasta_fecha as _prom_term_mes_hasta_fecha,
    prom_term_sem_hasta_fecha as _prom_term_sem_hasta_fecha,
    terminacion_df_cantidad as _terminacion_df_cantidad,
)

__all__ = [
    "_cantidad_ventana_iso_mes_generico",
    "_terminacion_df_cantidad",
    "_prom_term_sem_hasta_fecha",
    "_prom_term_mes_hasta_fecha",
]
