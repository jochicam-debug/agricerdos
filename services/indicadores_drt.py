"""
Carga y normalización compartida Destete / Recría / Terminación para indicadores DRT.

**ETAPA 1 (cerrada):** el subbloque D/R/T de indicadores usa solo ``load_and_normalize_drt``
(``routes/indicadores.py``: ``seguimiento_destete_recria``, ``evolucion_promedios_drt``).
No duplicar aquí lecturas ``read_sql`` en las rutas.

``/indicadores`` (``obtener_contexto_indicadores``) es independiente y sigue en deuda de refactor.

Ver nota en ``docs/indicadores_drt.md``.
"""
from __future__ import annotations

import pandas as pd

from helpers.terminacion import _terminacion_df_cantidad
from services.destete import destete_df_eventos_comparativa
from services.recria import recria_df_como_estadisticas


def load_and_normalize_drt(conn) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """
    Lee ``destete``, ``recria`` y ``terminacion`` con el mismo SQL y reglas que antes
    en las rutas; devuelve los tres DataFrames ya normalizados para KPIs y evolución.
    """
    raw_d = pd.read_sql_query("SELECT * FROM destete", conn)
    raw_r = pd.read_sql_query("SELECT * FROM recria", conn)
    try:
        raw_t = pd.read_sql_query("SELECT * FROM terminacion", conn)
    except Exception:
        raw_t = pd.DataFrame()
    df_destete = destete_df_eventos_comparativa(raw_d)
    df_recria = recria_df_como_estadisticas(raw_r)
    df_terminacion = _terminacion_df_cantidad(raw_t)
    return df_destete, df_recria, df_terminacion
