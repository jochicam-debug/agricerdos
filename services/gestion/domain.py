"""Cálculos y transformaciones puras — gestión (sin Flask ni conexiones)."""
from __future__ import annotations

import math
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd


def expansion_28_sem_a_mes(objetivo_nuevas: int, hoy: datetime) -> dict:
    """
    Reparte ``objetivo_nuevas`` en 28 semanas (uniforme + resto) empezando esta semana.
    Devuelve dict {Period('YYYY-MM'): cantidad_del_mes}.
    """
    objetivo_nuevas = int(max(objetivo_nuevas or 0, 0))
    if objetivo_nuevas == 0:
        return {}

    inicio_semana = hoy - timedelta(days=hoy.weekday())

    base = objetivo_nuevas // 28
    resto = objetivo_nuevas % 28

    fechas = []
    cantidades = []
    for i in range(28):
        fecha_i = inicio_semana + timedelta(weeks=i)
        add_i = base + (1 if i < resto else 0)
        fechas.append(pd.Timestamp(fecha_i))
        cantidades.append(add_i)

    df = pd.DataFrame({"fecha": fechas, "add": cantidades})
    df["periodo"] = df["fecha"].dt.to_period("M")
    grup = df.groupby("periodo")["add"].sum()
    return grup.to_dict()


def count_madres_activas_from_df(df_m: pd.DataFrame) -> int | None:
    """Cuenta madres activas desde DataFrame ``madres`` (columna que contenga 'estado')."""
    if df_m.empty:
        return None
    df_m = df_m.copy()
    df_m.columns = [c.strip().lower() for c in df_m.columns]
    col_estado = next((c for c in df_m.columns if "estado" in c), None)
    if not col_estado:
        return int(len(df_m))
    return int(df_m[col_estado].astype(str).str.lower().str.contains("act", na=False).sum())


def count_bajas_mes_from_df(df_b: pd.DataFrame, anio: int, mes: int) -> int | None:
    if df_b.empty:
        return None
    df_b = df_b.copy()
    df_b.columns = [c.strip().lower() for c in df_b.columns]
    col_fecha = next((c for c in df_b.columns if "fecha" in c), None)
    if not col_fecha:
        return None
    df_b[col_fecha] = pd.to_datetime(df_b[col_fecha], errors="coerce")
    return int(((df_b[col_fecha].dt.year == anio) & (df_b[col_fecha].dt.month == mes)).sum())


def build_reposicion_computed(
    *,
    hoy: datetime,
    plantel_obj: int,
    objetivo_nuevas_madres: int,
    tasa_anual: float,
    bajas_imprevistas: int,
    descartes_programados: int,
    ingresos_planificados: int,
    plantel_actual: int,
) -> dict[str, Any]:
    """Valores numéricos y listas para plantilla ``reposicion.html`` y payload SQL."""
    anio, mes = hoy.year, hoy.month
    plantel_obj_efectivo = max(plantel_obj + int(objetivo_nuevas_madres or 0), 1)
    tasa_frac = float(tasa_anual) / 100.0
    rep_prog_mensual = math.ceil((plantel_obj_efectivo * tasa_frac) / 12.0)

    mapa_mes = expansion_28_sem_a_mes(int(objetivo_nuevas_madres or 0), hoy)
    periodo_actual = pd.Timestamp(year=anio, month=mes, day=1).to_period("M")
    expansion_mes_actual = int(mapa_mes.get(periodo_actual, 0))

    rep_total_mes = (
        rep_prog_mensual
        + int(bajas_imprevistas or 0)
        + int(descartes_programados or 0)
        - int(ingresos_planificados or 0)
        + expansion_mes_actual
    )
    rep_total_mes = max(rep_total_mes, 0)

    rep_40 = math.ceil((plantel_obj_efectivo * 0.40) / 12.0)
    rep_45 = math.ceil((plantel_obj_efectivo * 0.45) / 12.0)
    rep_50 = math.ceil((plantel_obj_efectivo * 0.50) / 12.0)

    resumen = [
        ("Plantel actual (madres)", plantel_actual),
        ("Plantel objetivo ingresado (madres)", plantel_obj),
        ("Objetivo nuevas madres (a sumar)", int(objetivo_nuevas_madres or 0)),
        ("Plantel objetivo EFECTIVO (objetivo + nuevas)", plantel_obj_efectivo),
        (f"Reposición programada (tasa {int(tasa_anual)}% a/a) / mes", rep_prog_mensual),
        ("Bajas imprevistas del mes (actual)", int(bajas_imprevistas or 0)),
        ("Descartes programados del mes (actual)", int(descartes_programados or 0)),
        ("Ingresos ya planificados del mes (actual)", int(ingresos_planificados or 0)),
        ("Expansión planificada este mes (plan 28 semanas)", expansion_mes_actual),
        ("👉 Reposición total a ingresar este mes", rep_total_mes),
    ]
    referencia = [
        ("Con 40% anual (sobre objetivo final)", rep_40),
        ("Con 45% anual (sobre objetivo final)", rep_45),
        ("Con 50% anual (sobre objetivo final)", rep_50),
    ]
    sugerencia = (
        f"Las {int(objetivo_nuevas_madres or 0)} nuevas madres se reparten en 28 semanas. "
        f"Este mes corresponden {expansion_mes_actual}. La reposición de sostén es {rep_prog_mensual}/mes. "
        f"Total a ingresar este mes: {rep_total_mes}."
    )
    payload = {
        "fecha_iso": hoy.strftime("%Y-%m-%d"),
        "anio": anio,
        "mes": mes,
        "plantel_actual": plantel_actual,
        "plantel_obj_ingresado": plantel_obj,
        "objetivo_nuevas_madres": int(objetivo_nuevas_madres or 0),
        "plantel_obj_efectivo": plantel_obj_efectivo,
        "tasa_anual_pct": int(tasa_anual),
        "rep_prog_mensual_sobre_obj_efectivo": int(rep_prog_mensual),
        "bajas_imprevistas": int(bajas_imprevistas or 0),
        "descartes_programados": int(descartes_programados or 0),
        "ingresos_planificados": int(ingresos_planificados or 0),
        "expansion_mes_actual_28s": int(expansion_mes_actual),
        "rep_total_mes": int(rep_total_mes),
        "nota": "Plan 28 semanas para nuevas madres",
    }
    return {
        "anio": anio,
        "mes": mes,
        "resumen": resumen,
        "referencia": referencia,
        "rep_total_mes": rep_total_mes,
        "sugerencia": sugerencia,
        "plan_payload": payload,
    }


OBJETIVOS_FORM_MAP = {"indicador": "metrica", "periodicidad": "tipo"}


def objetivos_records_for_ver_template(df: pd.DataFrame) -> list[dict] | None:
    """
    Normaliza DataFrame ``objetivos`` para ``ver_objetivos.html``.
    Retorna ``None`` si faltan columnas críticas.
    """
    if df.empty:
        return []
    df = df.copy()
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    needed = ["seccion", "metrica", "tipo"]
    if not all(col in df.columns for col in needed):
        return None
    if "valor" in df.columns:
        df.rename(columns={"valor": "valor_objetivo"}, inplace=True)
    elif "objetivo" in df.columns:
        df.rename(columns={"objetivo": "valor_objetivo"}, inplace=True)
    else:
        df["valor_objetivo"] = None
    return df.to_dict(orient="records")


def objetivos_rows_for_edit_form(df: pd.DataFrame) -> list[dict]:
    """GET editar objetivos: nombres de columnas del formulario."""
    if df.empty:
        return []
    df = df.copy()
    df.columns = df.columns.str.strip().str.lower()
    rename_back = {v: k for k, v in OBJETIVOS_FORM_MAP.items()}
    df = df.rename(columns=rename_back)
    df = df.fillna("")
    return df.to_dict(orient="records")


def resumen_produccion(
    df: pd.DataFrame, posibles_col_fecha: list[str], ultimos_30: date, ultimos_7: date
) -> tuple[int, int]:
    if df.empty:
        return 0, 0
    df = df.copy()
    col_fecha = None
    for c in posibles_col_fecha:
        if c.lower() in df.columns.str.lower():
            col_fecha = c
            break
    if not col_fecha:
        return 0, 0
    real_col_fecha = [c for c in df.columns if c.lower() == col_fecha.lower()][0]
    df[real_col_fecha] = pd.to_datetime(df[real_col_fecha], errors="coerce")

    col_cant = None
    for c in ["cantidad", "Cantidad"]:
        if c.lower() in df.columns.str.lower():
            col_cant = c
            break
    if not col_cant:
        return 0, 0
    real_col_cant = [c for c in df.columns if c.lower() == col_cant.lower()][0]

    df = df.dropna(subset=[real_col_fecha, real_col_cant])
    df[real_col_cant] = pd.to_numeric(df[real_col_cant], errors="coerce")

    mensual = int(df[df[real_col_fecha] >= pd.Timestamp(ultimos_30)][real_col_cant].sum())
    semanal = int(df[df[real_col_fecha] >= pd.Timestamp(ultimos_7)][real_col_cant].sum())
    return mensual, semanal


def normalize_objetivos_produccion_df(df_obj: pd.DataFrame) -> pd.DataFrame:
    if df_obj.empty:
        return pd.DataFrame(columns=["seccion", "metrica", "tipo", "valor"])
    df_obj = df_obj.dropna(subset=["seccion", "metrica", "tipo"], how="any").copy()
    df_obj["seccion"] = df_obj["seccion"].astype(str).str.lower().str.strip()
    df_obj["metrica"] = df_obj["metrica"].astype(str).str.lower().str.strip()
    df_obj["tipo"] = df_obj["tipo"].astype(str).str.lower().str.strip()
    if "valor" not in df_obj.columns:
        if "objetivo" in df_obj.columns:
            df_obj["valor"] = df_obj["objetivo"]
        else:
            df_obj["valor"] = None
    return df_obj


def obtener_objetivos_cantidad(df_obj: pd.DataFrame, seccion: str) -> dict:
    f_m = (df_obj["seccion"] == seccion) & (df_obj["metrica"] == "cantidad") & (df_obj["tipo"] == "mensual")
    f_s = (df_obj["seccion"] == seccion) & (df_obj["metrica"] == "cantidad") & (df_obj["tipo"] == "semanal")
    obj_m = df_obj.loc[f_m, "valor"]
    obj_s = df_obj.loc[f_s, "valor"]
    return {
        "objetivo_mensual": float(obj_m.values[0]) if not obj_m.empty else None,
        "objetivo_semanal": float(obj_s.values[0]) if not obj_s.empty else None,
    }


def build_indicadores_objetivos_produccion(
    df_destete: pd.DataFrame,
    df_recria: pd.DataFrame,
    df_terminacion: pd.DataFrame,
    df_obj: pd.DataFrame,
    hoy: date,
) -> dict[str, Any]:
    ultimos_30 = hoy - timedelta(days=30)
    ultimos_7 = hoy - timedelta(days=7)
    df_obj = normalize_objetivos_produccion_df(df_obj)
    return {
        "destete": {
            "mensual": resumen_produccion(df_destete, ["fecha", "Fecha"], ultimos_30, ultimos_7)[0],
            "semanal": resumen_produccion(df_destete, ["fecha", "Fecha"], ultimos_30, ultimos_7)[1],
            **obtener_objetivos_cantidad(df_obj, "destete"),
        },
        "recria": {
            "mensual": resumen_produccion(df_recria, ["fecha", "Fecha"], ultimos_30, ultimos_7)[0],
            "semanal": resumen_produccion(df_recria, ["fecha", "Fecha"], ultimos_30, ultimos_7)[1],
            **obtener_objetivos_cantidad(df_obj, "recria"),
        },
        "terminacion": {
            "mensual": resumen_produccion(df_terminacion, ["fecha"], ultimos_30, ultimos_7)[0],
            "semanal": resumen_produccion(df_terminacion, ["fecha"], ultimos_30, ultimos_7)[1],
            **obtener_objetivos_cantidad(df_obj, "terminacion"),
        },
    }


def build_mortalidad_template_data(
    df_mort: pd.DataFrame, df_stock: pd.DataFrame, hoy: date
) -> tuple[dict, list] | None:
    """
    Retorna ``(datos_ordenados, etapas)`` o ``None`` si no hay mortalidad para mostrar.
    """
    if df_mort.empty:
        return None
    df_mort = df_mort.copy()
    df_mort["fecha"] = pd.to_datetime(df_mort["fecha"], errors="coerce")
    df_mort = df_mort[df_mort["fecha"].notna()]
    df_mort["mes"] = df_mort["fecha"].dt.to_period("M").astype(str)
    df_agrupado = df_mort.groupby(["mes", "etapa"], as_index=False)["cantidad"].sum()

    df_stock = df_stock.copy() if not df_stock.empty else pd.DataFrame(
        columns=["etapa", "ingresos", "egresos", "muertes"]
    )
    if not df_stock.empty:
        df_stock["ingresos"] = pd.to_numeric(df_stock["ingresos"], errors="coerce").fillna(0)
        df_stock["egresos"] = pd.to_numeric(df_stock["egresos"], errors="coerce").fillna(0)
        df_stock["muertes"] = pd.to_numeric(df_stock["muertes"], errors="coerce").fillna(0)
        df_stock["stock_actual"] = df_stock["ingresos"] - df_stock["egresos"] - df_stock["muertes"]
        stock_por_etapa = df_stock.groupby("etapa")["stock_actual"].sum().to_dict()
    else:
        stock_por_etapa = {}

    resultado: dict[str, dict] = {}
    mes_actual = hoy.strftime("%Y-%m")

    for _, row in df_agrupado.iterrows():
        mes = row["mes"]
        etapa = row["etapa"]
        muertes = row["cantidad"]
        stock = stock_por_etapa.get(etapa, 0)
        tasa = None if stock == 0 else round((muertes / stock) * 100, 1)
        if mes not in resultado:
            resultado[mes] = {}
        resultado[mes][etapa] = {"tasa": tasa, "parcial": mes == mes_actual}

    resultado_ordenado = dict(sorted(resultado.items(), reverse=True))
    etapas = sorted(set(df_agrupado["etapa"]))
    return resultado_ordenado, etapas
