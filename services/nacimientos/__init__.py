"""
Paquete dominio **nacimientos** (misma idea que ``services.inseminacion``).

- ``repositories.nacimientos_repository``: SQL puro (fuera de este paquete).
- ``domain``: composición del contexto de página, umbrales/colores y estilos.
- ``domain_*``: piezas de dominio cuando crece (p. ej. ``domain_resumenes_kpis``, gráficos, PDF).
- ``use_cases``: orquestación, transacciones y casos de uso consumidos por ``routes/nacimientos``.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from .domain import (
    METRIC_MAP,
    NacimientosPageResult,
    PALETA_BASE,
    build_nacimientos_page_context as build_nacimientos_page_from_frames,
    build_events_and_summaries,
    deep_merge,
    load_parametros_nacimientos_json,
    merge_padrillo_from_inseminacion,
    normalize_nacimientos_dataframe,
    records_to_nacimientos_df,
    recalc_muertos_maternidad_row,
    resolve_param_ruta,
    safe_int,
)
from . import use_cases

__all__ = [
    "METRIC_MAP",
    "NacimientosPageResult",
    "PALETA_BASE",
    "build_nacimientos_page_context",
    "build_nacimientos_page_from_frames",
    "build_events_and_summaries",
    "deep_merge",
    "load_parametros_nacimientos_json",
    "merge_padrillo_from_inseminacion",
    "normalize_nacimientos_dataframe",
    "records_to_nacimientos_df",
    "recalc_muertos_maternidad_row",
    "resolve_param_ruta",
    "safe_int",
    "use_cases",
]


def build_nacimientos_page_context(
    *,
    get_connection: Callable[..., Any],
    request_args: Mapping[str, Any],
    db_path_display: str,
    perfil_granja: Any,
    parametros_json_path: str,
) -> NacimientosPageResult:
    """API histórica: abre conexión y delega en ``use_cases.run_build_nacimientos_page``."""
    conn = get_connection()
    try:
        return use_cases.run_build_nacimientos_page(
            conn,
            request_args,
            db_path_display,
            perfil_granja,
            parametros_json_path,
        )
    finally:
        try:
            conn.close()
        except Exception:
            pass
