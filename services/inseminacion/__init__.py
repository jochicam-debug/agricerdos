"""
Paquete del dominio **inseminación** (referencia de arquitectura del proyecto).

- ``repositories.inseminacion_repository``: SQL puro (fuera de este paquete).
- ``domain``: composición de contexto, tablas y reglas de presentación para plantillas.
- ``use_cases``: validación, transacciones y orquestación consumida por ``routes/inseminacion``.
- Si el dominio crece, extraer piezas a ``domain_<tema>.py`` dentro de ``services/inseminacion/``
  (mismo criterio que ``nacimientos``).

Import estable para código existente::

    from services.inseminacion import ver_inseminacion_preparar_contexto
    from services.inseminacion import use_cases
"""
from __future__ import annotations

from services.inseminacion.domain import (
    crear_tabla_catalogo_padrillos,
    crear_tabla_extracciones_semen,
    estadisticas_inseminacion_preparar_respuesta,
    informe_madres_inseminadas_preparar,
    normalizar_madre_valor,
    preparar_filas_extracciones_semen_intercaladas,
    ver_inseminacion_preparar_contexto,
)

from . import use_cases

__all__ = [
    "crear_tabla_catalogo_padrillos",
    "crear_tabla_extracciones_semen",
    "estadisticas_inseminacion_preparar_respuesta",
    "informe_madres_inseminadas_preparar",
    "normalizar_madre_valor",
    "preparar_filas_extracciones_semen_intercaladas",
    "use_cases",
    "ver_inseminacion_preparar_contexto",
]
