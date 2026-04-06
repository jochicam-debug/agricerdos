# -*- coding: utf-8 -*-
"""
Cálculos derivados para el listado de inseminación (DNP visible, días caídos, gestación abierta).

Extraído de ``ver_inseminacion_preparar_contexto`` en ``services.inseminacion.domain`` para poder
probar reglas sin conexión a BD, plantillas ni filtros HTTP. El cruce IA↔nacimientos y el DNP de
ciclo siguen en ``utils.repro.calcular_dnp_y_matching``.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from utils.repro import DIAS_GESTACION, _es_si_campo

# Mismo umbral que en la vista de inseminación y en ``calcular_dnp_y_matching`` (coherencia de lista).
_DNP_MOSTRAR_MAX_DIAS = 1200


def dnp_mostrar_en_fila(row: pd.Series) -> int | str:
    """
    Valor de DNP para columnas de lista: entero, 0 si repitió/abortó, o '–' si no aplica.
    Prioriza ``dnp_para_lista`` sobre ``dnp_ia`` (misma regla que la vista histórica).
    """
    rep = _es_si_campo(row.get("repitio"))
    abo = _es_si_campo(row.get("aborto"))
    if rep or abo:
        return 0
    for k in ("dnp_para_lista", "dnp_ia"):
        if k not in row.index:
            continue
        val = row.get(k)
        if pd.isna(val) or val is None:
            continue
        try:
            n = int(val)
            if n < 0 or n > _DNP_MOSTRAR_MAX_DIAS:
                return "–"
            return n
        except (ValueError, TypeError):
            return "–"
    return "–"


def dias_caidos_en_fila(row: pd.Series) -> int | str:
    """
    Días entre parto emparejado e IA, menos gestación estándar (114 d), acotado a >= 0.
    """
    if pd.notnull(row.get("match_parto")) and pd.notnull(row.get("fecha")):
        try:
            return max(
                0,
                (row["match_parto"].date() - row["fecha"].date()).days - DIAS_GESTACION,
            )
        except Exception:
            return "–"
    return "–"


def dias_gestacion_abierta_en_fila(row: pd.Series, hoy: date) -> int | str:
    """
    Días desde la IA hasta hoy cuando no hay parto emparejado ni repitió/abortó (gestación en curso).
    """
    if (
        pd.notnull(row["fecha"])
        and not _es_si_campo(row.get("aborto"))
        and not _es_si_campo(row.get("repitio"))
        and pd.isna(row.get("match_parto"))
    ):
        try:
            return (hoy - row["fecha"].date()).days
        except Exception:
            return "–"
    return "–"
