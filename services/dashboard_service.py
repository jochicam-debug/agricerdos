"""Consultas y agregados para el dashboard principal (solo lectura)."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

import pandas as pd

from utils.repro_normalization import get_inseminacion_table_name, read_sql_query_compat

logger = logging.getLogger("agricerdos")

MAX_DIAS_TERMINACION = 75


def get_kpis(conn) -> dict:
    """kpi_madres, kpi_capones_engorde, kpi_destetados_mes, kpi_inseminaciones_mes."""
    hoy = datetime.now().date()
    defaults = {
        "kpi_madres": 0,
        "kpi_capones_engorde": 0,
        "kpi_destetados_mes": 0,
        "kpi_inseminaciones_mes": 0,
    }
    cur = None
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM madres WHERE LOWER(TRIM(estado)) = 'activa'")
        r = cur.fetchone()
        kpi_madres = r[0] if r else 0

        cur.execute(
            """
            SELECT COALESCE(SUM(cantidad::numeric), 0)
            FROM terminacion
            WHERE fecha IS NOT NULL
              AND (CURRENT_DATE - fecha::date) >= 0
              AND (CURRENT_DATE - fecha::date) < %s
            """,
            (MAX_DIAS_TERMINACION,),
        )
        r = cur.fetchone()
        kpi_capones_engorde = int(float(r[0])) if r else 0

        inicio_mes = date(hoy.year, hoy.month, 1)
        if hoy.month == 12:
            fin_mes = date(hoy.year + 1, 1, 1)
        else:
            fin_mes = date(hoy.year, hoy.month + 1, 1)
        cur.execute(
            """
            SELECT COALESCE(SUM(COALESCE(cantidad, 0)::numeric), 0)
            FROM destete
            WHERE fecha::date >= %s AND fecha::date < %s
            """,
            (inicio_mes, fin_mes),
        )
        r = cur.fetchone()
        kpi_destetados_mes = int(float(r[0])) if r else 0

        tabla_ia = get_inseminacion_table_name(conn)
        if tabla_ia:
            cur.execute(
                f"""
                SELECT COUNT(*)
                FROM {tabla_ia}
                WHERE fecha::date >= %s AND fecha::date < %s
                """,
                (inicio_mes, fin_mes),
            )
            r = cur.fetchone()
            kpi_inseminaciones_mes = r[0] if r else 0
        else:
            kpi_inseminaciones_mes = 0

        return {
            "kpi_madres": kpi_madres,
            "kpi_capones_engorde": kpi_capones_engorde,
            "kpi_destetados_mes": kpi_destetados_mes,
            "kpi_inseminaciones_mes": kpi_inseminaciones_mes,
        }
    except Exception as e:
        logger.warning("Error cargando KPIs del dashboard: %s", e)
        return defaults.copy()
    finally:
        if cur is not None:
            cur.close()


def get_ventas_mes(conn) -> dict:
    """Métricas de ventas del mes calendario actual (tabla ventas)."""
    hoy = datetime.now().date()
    out = {
        "ventas_animales_mes": 0,
        "kg_vendidos_mes": 0.0,
        "precio_promedio_kg_mes": 0.0,
        "facturacion_mes": 0.0,
    }
    try:
        df_v = read_sql_query_compat(
            """
            SELECT fecha, cantidad, peso_total, peso_promedio, precio_kg, precio_total
            FROM ventas
            """,
            conn,
        )
        if df_v is None or df_v.empty:
            return out

        df_v.columns = (
            df_v.columns.str.strip().str.lower().str.replace(" ", "_", regex=False)
        )

        if "fecha" in df_v.columns:
            df_v["fecha"] = pd.to_datetime(df_v["fecha"], dayfirst=False, errors="coerce")
        else:
            df_v["fecha"] = pd.NaT

        for col in ["cantidad", "peso_total", "peso_promedio", "precio_kg", "precio_total"]:
            if col in df_v.columns:
                df_v[col] = pd.to_numeric(df_v[col], errors="coerce")
            else:
                df_v[col] = 0

        df_v = df_v[df_v["fecha"].notna()].copy()
        if df_v.empty:
            return out

        inicio_mes = pd.Timestamp(hoy.replace(day=1))
        if hoy.month == 12:
            inicio_mes_siguiente = pd.Timestamp(date(hoy.year + 1, 1, 1))
        else:
            inicio_mes_siguiente = pd.Timestamp(date(hoy.year, hoy.month + 1, 1))

        df_mes = df_v[
            (df_v["fecha"] >= inicio_mes) & (df_v["fecha"] < inicio_mes_siguiente)
        ].copy()
        if df_mes.empty:
            return out

        ventas_animales_mes = int(df_mes["cantidad"].fillna(0).sum())
        kg_vendidos_mes = float(df_mes["peso_total"].fillna(0).sum())
        facturacion_mes = float(df_mes["precio_total"].fillna(0).sum())

        kilos_validos = df_mes["peso_total"].fillna(0).sum()
        if kilos_validos > 0:
            precio_promedio_kg_mes = float(facturacion_mes / kilos_validos)
        else:
            precio_promedio_kg_mes = 0.0

        return {
            "ventas_animales_mes": ventas_animales_mes,
            "kg_vendidos_mes": kg_vendidos_mes,
            "precio_promedio_kg_mes": precio_promedio_kg_mes,
            "facturacion_mes": facturacion_mes,
        }
    except Exception as e:
        logger.warning("Error cargando resumen de ventas de animales: %s", e)
        return out


def get_capones_listos(conn, rango_dias: int) -> list:
    """
    Alertas por semana ISO: capones que alcanzan MAX_DIAS_TERMINACION en la ventana
    [hoy, hoy + rango_dias].
    """
    hoy = datetime.now().date()
    fin_rango = hoy + timedelta(days=rango_dias)
    alertas_venta: list = []

    try:
        df = read_sql_query_compat("SELECT fecha, cantidad FROM terminacion", conn)
        if df is None or df.empty:
            return alertas_venta

        if "fecha" not in df.columns or "cantidad" not in df.columns:
            return alertas_venta

        df["fecha"] = pd.to_datetime(df["fecha"], dayfirst=False, errors="coerce")
        df["cantidad"] = pd.to_numeric(df["cantidad"], errors="coerce")
        df = df[df["fecha"].notna() & df["cantidad"].notna()].copy()

        df["dias_en_terminacion"] = (pd.Timestamp(hoy) - df["fecha"]).dt.days
        df = df[
            (df["dias_en_terminacion"] >= 0)
            & (df["dias_en_terminacion"] < MAX_DIAS_TERMINACION)
        ].copy()

        df["fecha_objetivo_75"] = df["fecha"] + pd.Timedelta(days=MAX_DIAS_TERMINACION)

        df_filtrado = df[
            (df["fecha_objetivo_75"].dt.date >= hoy)
            & (df["fecha_objetivo_75"].dt.date <= fin_rango)
        ].copy()

        if df_filtrado.empty:
            return alertas_venta

        df_filtrado["semana"] = df_filtrado["fecha_objetivo_75"].dt.isocalendar().week.astype(
            int
        )
        resumen = (
            df_filtrado.groupby("semana", as_index=False)["cantidad"]
            .sum()
            .sort_values("semana")
        )

        for _, row in resumen.iterrows():
            semana = int(row["semana"])
            cantidad = int(row["cantidad"])
            alertas_venta.append(
                f"📆 Semana {semana}: {cantidad} capones alcanzan "
                f"{MAX_DIAS_TERMINACION} días de terminación"
            )
        return alertas_venta
    except Exception as e:
        logger.warning("Error cargando capones a venta: %s", e)
        return []


def _norm_madre_series(s: pd.Series) -> pd.Series:
    return s.astype(str).str.extract(r"(\d+)", expand=False).fillna("").str.strip()


def get_madres_inactivas(conn, limite_dias: int = 140) -> list:
    """
    Madres activas sin evento reciente en nacimientos o inseminación
    (ventana limite_dias hacia atrás desde hoy).
    """
    hoy = datetime.now().date()
    limite = hoy - timedelta(days=limite_dias)
    alertas_madres: list = []

    try:
        df_m = pd.read_sql_query("SELECT * FROM madres", conn)
        df_m.columns = df_m.columns.str.strip().str.lower().str.replace(" ", "_", regex=False)
        df_m["madre"] = _norm_madre_series(df_m["madre"])
        base_madres = df_m.loc[
            df_m["estado"].astype(str).str.strip().str.lower().eq("activa")
            & df_m["madre"].ne(""),
            "madre",
        ].unique()

        df_nac = read_sql_query_compat("SELECT madre, fecha FROM nacimientos", conn)
        df_nac.columns = (
            df_nac.columns.str.strip().str.lower().str.replace(" ", "_", regex=False)
        )
        df_nac["madre"] = _norm_madre_series(df_nac["madre"])
        df_nac["fecha"] = pd.to_datetime(df_nac["fecha"], errors="coerce")

        tabla_ia = get_inseminacion_table_name(conn)
        if tabla_ia:
            df_ins = read_sql_query_compat(
                f"SELECT madre, fecha FROM {tabla_ia}",
                conn,
            )
        else:
            df_ins = pd.DataFrame(columns=["madre", "fecha"])
        df_ins.columns = (
            df_ins.columns.str.strip().str.lower().str.replace(" ", "_", regex=False)
        )
        df_ins["madre"] = _norm_madre_series(df_ins["madre"])
        df_ins["fecha"] = pd.to_datetime(df_ins["fecha"], errors="coerce")

        eventos = pd.concat(
            [df_nac[["madre", "fecha"]], df_ins[["madre", "fecha"]]],
            ignore_index=True,
        )

        if eventos.empty:
            return alertas_madres

        eventos = eventos[eventos["madre"].ne("")]
        eventos["fecha"] = pd.to_datetime(eventos["fecha"], errors="coerce")
        eventos = eventos[eventos["fecha"].notna() & (eventos["fecha"].dt.date <= hoy)]

        base = pd.DataFrame({"madre": base_madres})
        ult = (
            eventos.groupby("madre", as_index=False)["fecha"]
            .max()
            .rename(columns={"fecha": "last_activity"})
        )
        base = base.merge(ult, how="left", on="madre")

        inactivas = base[
            base["last_activity"].isna() | (base["last_activity"].dt.date < limite)
        ].copy()

        for _, r in inactivas.sort_values(
            ["last_activity", "madre"], na_position="first"
        ).iterrows():
            if pd.isna(r["last_activity"]):
                alertas_madres.append(
                    f"⚠️ Madre {r['madre']} sin registros en Nacimientos ni Inseminación."
                )
            else:
                dias = (hoy - r["last_activity"].date()).days
                alertas_madres.append(
                    f"⚠️ Madre {r['madre']} sin actividad desde "
                    f"{r['last_activity'].date().isoformat()} ({dias} días)."
                )
        return alertas_madres
    except Exception as e:
        logger.warning("Error evaluando madres inactivas: %s", e)
        return []
