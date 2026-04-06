"""
Dominio **terminación** (escrituras y orquestación incremental).

- ``repositories.terminacion_repository``: SQL.
- ``domain_listado`` / ``domain_charts_listado``: listado y gráficos de ``ver_terminacion``.
- ``domain_estadisticas`` / ``domain_charts_estadisticas``: estadísticas y gráficos asociados.
- ``domain_editar``: formulario de edición; ``domain_comparativa``: KPI / ventanas (vía ``helpers.terminacion``).
- ``use_cases``: orquestación consumida por rutas.
"""
from __future__ import annotations

from . import use_cases

__all__ = ["use_cases"]
