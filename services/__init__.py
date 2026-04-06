"""
Reglas de negocio y orquestación (sin rutas HTTP).

- ``services.nacimientos`` — contexto de la vista GET /nacimientos (lista, filtros, resúmenes).
- ``services.charts`` — fragmentos HTML Plotly para plantillas (p. ej. producción por genética).
"""

from services.nacimientos import build_nacimientos_page_context, NacimientosPageResult

__all__ = ["build_nacimientos_page_context", "NacimientosPageResult"]
