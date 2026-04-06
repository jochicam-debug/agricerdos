"""Orquestación BD + dominio para pantallas de gestión."""
from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

import pandas as pd

from repositories.gestion_repository import (
    fetch_bajas_dataframe,
    fetch_destete_dataframe,
    fetch_objetivos_dataframe,
    fetch_recria_dataframe,
    fetch_terminacion_dataframe,
    insert_plan_reposicion,
    replace_objetivos_from_dataframe,
)
from services.gestion.domain import (
    OBJETIVOS_FORM_MAP,
    build_indicadores_objetivos_produccion,
    build_mortalidad_template_data,
    build_reposicion_computed,
    count_bajas_mes_from_df,
    count_madres_activas_from_df,
    objetivos_records_for_ver_template,
    objetivos_rows_for_edit_form,
)
from utils.poblacion_movimientos import (
    _pob_crear_tabla_si_no_existe,
    _pob_df_muertes_para_reporte,
    _pob_stock_dataframe,
)

logger = logging.getLogger("agricerdos")


def load_reposicion_inputs(
    conn,
    *,
    plantel_obj: int | None,
    objetivo_nuevas_madres: int | None,
    tasa_anual: float | None,
    bajas_imprevistas: int | None,
    descartes_programados: int | None,
    ingresos_planificados: int | None,
) -> dict[str, Any]:
    hoy = datetime.now()
    anio, mes = hoy.year, hoy.month
    tasa_default = 45
    bajas_imprevistas_default = 0
    descartes_programados_default = 0
    ingresos_planificados_default = 0

    try:
        df_m = fetch_madres_dataframe(conn)
        activos_excel = count_madres_activas_from_df(df_m)
    except Exception:
        activos_excel = None

    try:
        df_b = fetch_bajas_dataframe(conn)
        bajas_mes_excel = count_bajas_mes_from_df(df_b, anio, mes)
    except Exception:
        bajas_mes_excel = None

    plantel_actual = activos_excel if (isinstance(activos_excel, int) and activos_excel > 0) else 200
    if plantel_obj is None:
        plantel_obj = plantel_actual
    if objetivo_nuevas_madres is None:
        objetivo_nuevas_madres = 0
    if tasa_anual is None:
        tasa_anual = float(tasa_default)
    if bajas_imprevistas is None:
        bajas_imprevistas = (
            bajas_mes_excel if (isinstance(bajas_mes_excel, int) and bajas_mes_excel >= 0) else bajas_imprevistas_default
        )
    if descartes_programados is None:
        descartes_programados = descartes_programados_default
    if ingresos_planificados is None:
        ingresos_planificados = ingresos_planificados_default

    computed = build_reposicion_computed(
        hoy=hoy,
        plantel_obj=int(plantel_obj),
        objetivo_nuevas_madres=int(objetivo_nuevas_madres or 0),
        tasa_anual=float(tasa_anual),
        bajas_imprevistas=int(bajas_imprevistas or 0),
        descartes_programados=int(descartes_programados or 0),
        ingresos_planificados=int(ingresos_planificados or 0),
        plantel_actual=int(plantel_actual),
    )
    return {
        "hoy": hoy,
        "activos_excel": activos_excel,
        "bajas_mes_excel": bajas_mes_excel,
        "plantel_actual": plantel_actual,
        "plantel_obj": int(plantel_obj),
        "objetivo_nuevas_madres": int(objetivo_nuevas_madres or 0),
        "tasa_anual": float(tasa_anual),
        "bajas_imprevistas": int(bajas_imprevistas or 0),
        "descartes_programados": int(descartes_programados or 0),
        "ingresos_planificados": int(ingresos_planificados or 0),
        **computed,
    }


def save_plan_reposicion_from_computed(conn, plan_payload: dict[str, Any]) -> None:
    insert_plan_reposicion(conn, plan_payload)


def list_objetivos_ver(conn) -> list[dict] | None:
    """``None`` = error de esquema; ``[]`` = sin datos."""
    try:
        df = fetch_objetivos_dataframe(conn)
    except Exception as e:
        logger.error("Error al leer objetivos desde BD: %s", e, exc_info=True)
        return []
    if df.empty:
        return []
    rec = objetivos_records_for_ver_template(df)
    if rec is None:
        logger.warning("Faltan columnas necesarias en la tabla objetivos")
        return []
    return rec


def list_objetivos_edit_form(conn) -> list[dict]:
    try:
        df = fetch_objetivos_dataframe(conn)
    except Exception as e:
        logger.error("Error al leer objetivos (GET): %s", e, exc_info=True)
        return []
    return objetivos_rows_for_edit_form(df)


def replace_objetivos_from_form_rows(conn, nuevos_objetivos: list[dict]) -> None:
    if not nuevos_objetivos:
        return
    df = pd.DataFrame(nuevos_objetivos)
    df = df.rename(columns=OBJETIVOS_FORM_MAP)
    replace_objetivos_from_dataframe(conn, df)


def objetivos_produccion_indicadores(conn) -> dict[str, Any] | Exception:
    hoy = date.today()
    try:
        df_destete = fetch_destete_dataframe(conn)
        df_recria = fetch_recria_dataframe(conn)
        df_terminacion = fetch_terminacion_dataframe(conn)
        df_obj = fetch_objetivos_dataframe(conn)
    except Exception as e:
        return e
    return build_indicadores_objetivos_produccion(df_destete, df_recria, df_terminacion, df_obj, hoy)


def mortalidad_render_context(conn) -> dict[str, Any] | Exception:
    hoy = date.today()
    df_mort = pd.DataFrame()
    df_stock = pd.DataFrame(columns=["etapa", "ingresos", "egresos", "muertes"])
    try:
        df_mort = _pob_df_muertes_para_reporte(conn)
    except Exception as e:
        return e
    try:
        _pob_crear_tabla_si_no_existe(conn)
        df_stock = _pob_stock_dataframe(conn)
    except Exception:
        pass

    built = build_mortalidad_template_data(df_mort, df_stock, hoy)
    if built is None:
        return {"datos": {}, "etapas": []}
    datos, etapas = built
    return {"datos": datos, "etapas": etapas}
