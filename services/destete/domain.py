"""
Dominio destete: tabular, comparativas con otras pantallas y armado del listado principal.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import numpy as np
import pandas as pd
from flask import url_for

from db.connection import db_conn
from repositories import destete as destete_repo


def cargar_datos_destete():
    try:
        with db_conn() as conn:
            df = destete_repo.fetch_destete_dataframe(conn)
    except Exception:
        return []

    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")

    if "fecha" not in df.columns or "cantidad" not in df.columns:
        return []

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce").dt.date
    df.dropna(subset=["fecha"], inplace=True)

    df["cantidad"] = pd.to_numeric(df["cantidad"], errors="coerce").fillna(0).astype(int)

    if "peso_total" not in df.columns:
        df["peso_total"] = 0
    df["peso_total"] = pd.to_numeric(df["peso_total"], errors="coerce").fillna(0)

    df["peso_promedio"] = df.apply(
        lambda row: round(row["peso_total"] / row["cantidad"], 2) if row["cantidad"] else 0,
        axis=1,
    )

    df.sort_values("fecha", inplace=True)
    df["iso_year"] = pd.to_datetime(df["fecha"]).apply(lambda x: x.isocalendar().year)
    df["iso_week"] = pd.to_datetime(df["fecha"]).apply(lambda x: x.isocalendar().week)
    df["mes"] = pd.to_datetime(df["fecha"]).dt.month
    df["año"] = pd.to_datetime(df["fecha"]).dt.year

    registros = []
    for idx, row in df.iterrows():
        registros.append(
            {
                "id": idx,
                "Resumenes": "",
                "Fecha": row["fecha"],
                "Sector": row.get("sector", ""),
                "Cantidad": row["cantidad"],
                "Peso Total": round(row["peso_total"], 2),
                "Peso Promedio": round(row["peso_promedio"], 2),
                "_order": 0,
            }
        )

    for (año, semana), grupo in df.groupby(["iso_year", "iso_week"]):
        total = grupo["cantidad"].sum()
        peso = grupo["peso_total"].sum()
        registros.append(
            {
                "id": None,
                "Resumenes": f"Resumen semana {semana}",
                "Fecha": grupo["fecha"].max(),
                "Sector": "",
                "Cantidad": total,
                "Peso Total": round(peso, 2),
                "Peso Promedio": round(peso / total, 2) if total else 0,
                "_order": 1,
            }
        )

    for (año, mes), grupo in df.groupby(["año", "mes"]):
        total = grupo["cantidad"].sum()
        peso = grupo["peso_total"].sum()
        registros.append(
            {
                "id": None,
                "Resumenes": f"Resumen mes {mes}/{año}",
                "Fecha": grupo["fecha"].max(),
                "Sector": "",
                "Cantidad": total,
                "Peso Total": round(peso, 2),
                "Peso Promedio": round(peso / total, 2) if total else 0,
                "_order": 2,
            }
        )

    for año, grupo in df.groupby(["año"]):
        total = grupo["cantidad"].sum()
        peso = grupo["peso_total"].sum()
        registros.append(
            {
                "id": None,
                "Resumenes": f"Resumen anual {año}",
                "Fecha": grupo["fecha"].max(),
                "Sector": "",
                "Cantidad": total,
                "Peso Total": round(peso, 2),
                "Peso Promedio": round(peso / total, 2) if total else 0,
                "_order": 3,
            }
        )

    total = df["cantidad"].sum()
    peso = df["peso_total"].sum()
    registros.append(
        {
            "id": None,
            "Resumenes": "Resumen General",
            "Fecha": df["fecha"].max(),
            "Sector": "",
            "Cantidad": total,
            "Peso Total": round(peso, 2),
            "Peso Promedio": round(peso / total, 2) if total else 0,
            "_order": 4,
        }
    )

    registros_ordenados = sorted(registros, key=lambda x: (x["Fecha"], x["_order"]))

    for i in range(1, len(registros_ordenados)):
        actual = registros_ordenados[i]
        anterior = registros_ordenados[i - 1]
        if actual.get("Resumenes") == "" and anterior.get("Resumenes") == "":
            delta = (actual["Fecha"] - anterior["Fecha"]).days
            registros_ordenados[i]["Dias Caidos"] = max(0, delta - 120)

    for r in registros_ordenados:
        if "Dias Caidos" not in r:
            r["Dias Caidos"] = ""

    return [{k: v for k, v in r.items() if k != "_order"} for r in registros_ordenados]


def destete_filas_redundantes(conn):
    """Delegación al repositorio (compatibilidad con rutas/helpers)."""
    return destete_repo.count_destete_redundant_duplicate_rows(conn)


def _col_pick_dr(cols, opciones):
    cols = list(cols)
    for op in opciones:
        if op in cols:
            return op
    low = {c.lower(): c for c in cols}
    for op in opciones:
        if op.lower() in low:
            return low[op.lower()]

    def n(s):
        return str(s).lower().replace(" ", "")

    for c in cols:
        for op in opciones:
            if n(op) in n(c):
                return c
    return None


def _normalizar_fecha_serie_dr(col, re_mod):
    s = pd.Series(col, dtype="object")
    base_excel = pd.Timestamp("1899-12-30")

    def _one(x):
        if pd.isna(x):
            return pd.NaT
        if isinstance(x, (pd.Timestamp,)):
            return pd.Timestamp(x).normalize()
        if isinstance(x, (int, float)) and not isinstance(x, bool):
            ni = int(x)
            if 60 <= ni <= 60000:
                try:
                    return (base_excel + pd.to_timedelta(ni, "D")).normalize()
                except Exception:
                    pass
        sx = str(x).strip()
        if not sx:
            return pd.NaT
        sx = sx.replace("\\", "-").replace("/", "-").replace(".", "-")
        if re_mod.fullmatch(r"\d{4}-\d{2}-\d{2}", sx):
            return pd.to_datetime(sx, format="%Y-%m-%d", errors="coerce")
        if re_mod.fullmatch(r"\d{8}", sx):
            return pd.to_datetime(sx, format="%Y%m%d", errors="coerce")
        dt = pd.to_datetime(sx, dayfirst=False, errors="coerce", infer_datetime_format=True)
        if pd.notna(dt):
            return dt.normalize()
        dt = pd.to_datetime(sx, dayfirst=True, errors="coerce", infer_datetime_format=True)
        return dt.normalize() if pd.notna(dt) else pd.NaT

    out = s.map(_one)
    out = out.mask(~out.dt.year.between(2000, 2100))
    return out


def _to_float_dr(x):
    try:
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return np.nan
        return float(str(x).replace(",", "."))
    except Exception:
        return np.nan


def destete_df_eventos_comparativa(raw_df):
    """Misma base que estadisticas_destete (dedupe, fechas) — pipeline unificado."""
    re_mod = re
    if raw_df is None or raw_df.empty:
        return pd.DataFrame()
    cols = raw_df.columns
    c_fecha = _col_pick_dr(cols, ["Fecha", "fecha"])
    c_cant = _col_pick_dr(cols, ["Cantidad", "cantidad", "cant"])
    c_ptot = _col_pick_dr(cols, ["Peso Total", "Peso Total (kg)", "peso total", "peso_total"])
    c_pprom = _col_pick_dr(cols, ["Peso Promedio", "Peso Promedio (kg)", "peso promedio", "peso_promedio"])
    c_res = _col_pick_dr(cols, ["Resumenes", "resumenes", "Resumen", "resumen"])
    if c_fecha is None or c_cant is None:
        return pd.DataFrame()
    df = raw_df.rename(
        columns={
            c_fecha: "Fecha",
            c_cant: "Cantidad",
            (c_ptot if c_ptot else "Peso Total"): "Peso Total",
            (c_pprom if c_pprom else "Peso Promedio"): "Peso Promedio",
            (c_res if c_res else "Resumenes"): "Resumenes",
        }
    ).copy()
    df["Fecha"] = _normalizar_fecha_serie_dr(df["Fecha"], re_mod)
    df = df.dropna(subset=["Fecha"])
    if "Resumenes" in df.columns:
        df = df[~df["Resumenes"].fillna("").astype(str).str.contains("resumen", case=False, na=False)]
    df["Cantidad"] = pd.to_numeric(df["Cantidad"], errors="coerce").fillna(0).astype(int)
    df["Peso Total"] = df.get("Peso Total", np.nan).apply(_to_float_dr)
    df["Peso Promedio"] = df.get("Peso Promedio", np.nan).apply(_to_float_dr)
    if df["Peso Total"].isna().all() and df["Peso Promedio"].notna().any():
        df["Peso Total"] = df["Peso Promedio"] * df["Cantidad"]
    mask_pp = df["Peso Promedio"].isna() & df["Peso Total"].notna() & (df["Cantidad"] > 0)
    df.loc[mask_pp, "Peso Promedio"] = df.loc[mask_pp, "Peso Total"] / df.loc[mask_pp, "Cantidad"]
    c_sector = _col_pick_dr(cols, ["Sector", "sector"])
    df["_sec"] = df[c_sector].fillna("").astype(str).str.strip() if c_sector else ""
    df["_fd"] = df["Fecha"].dt.normalize()
    df["_pt"] = pd.to_numeric(df["Peso Total"], errors="coerce").fillna(0.0).round(2)
    if "id" in df.columns:
        df["_eid"] = pd.to_numeric(df["id"], errors="coerce")
        df = df.sort_values("_eid", na_position="last")
    df = df.drop_duplicates(subset=["_fd", "_sec", "Cantidad", "_pt"], keep="first")
    df = df.drop(columns=[c for c in ("_sec", "_fd", "_pt", "_eid") if c in df.columns])
    hoy = pd.Timestamp.today().normalize()
    df = df[df["Fecha"] <= hoy]
    df = df[df["Cantidad"] > 0]
    return df


def destete_series_cantidad_como_estadisticas(df_d):
    """Igual que estadisticas_destete: últimas 54 semanas ISO y últimos 12 meses (meses sin datos = 0)."""
    LAST_WEEKS = 54
    ULTIMOS_MESES = 12
    if df_d is None or df_d.empty:
        return pd.DataFrame(), pd.DataFrame()
    hoy = pd.Timestamp.today().normalize()
    iso = df_d["Fecha"].dt.isocalendar()
    df = df_d.copy()
    df["iso_year"] = iso.year.astype(int)
    df["iso_week"] = iso.week.astype(int)
    semanal = df.groupby(["iso_year", "iso_week"], as_index=False).agg(
        Cantidad=("Cantidad", "sum"), Peso_Total=("Peso Total", "sum")
    )
    semanal = semanal.sort_values(["iso_year", "iso_week"]).tail(LAST_WEEKS)
    df["Mes"] = df["Fecha"].dt.to_period("M")
    mensual = df.groupby("Mes", as_index=False).agg(
        Cantidad=("Cantidad", "sum"), Peso_Total=("Peso Total", "sum")
    )
    fin = hoy.to_period("M")
    idx = pd.period_range(end=fin, periods=ULTIMOS_MESES, freq="M")
    mensual = mensual.set_index("Mes").reindex(idx, fill_value=0).reset_index().rename(columns={"index": "Mes"})
    return semanal, mensual


def prom_destete_sem_hasta_fecha(df_d, as_of, last_weeks):
    """Media de las últimas `last_weeks` barras semanales ISO con datos hasta as_of."""
    if df_d is None or df_d.empty:
        return None
    df = df_d[df_d["Fecha"] <= as_of]
    if df.empty:
        return None
    iso = df["Fecha"].dt.isocalendar()
    tmp = df.assign(iso_year=iso.year.astype(int), iso_week=iso.week.astype(int))
    semanal = tmp.groupby(["iso_year", "iso_week"], as_index=False).agg(Cantidad=("Cantidad", "sum"))
    semanal = semanal.sort_values(["iso_year", "iso_week"]).tail(int(last_weeks))
    if semanal.empty:
        return None
    return float(semanal["Cantidad"].mean())


def prom_destete_mes_hasta_fecha(df_d, as_of, last_months):
    if df_d is None or df_d.empty:
        return None
    df = df_d[df_d["Fecha"] <= as_of]
    if df.empty:
        return None
    fin = as_of.to_period("M")
    idx = pd.period_range(end=fin, periods=int(last_months), freq="M")
    tmp = df.copy()
    tmp["Mes"] = tmp["Fecha"].dt.to_period("M")
    mensual = tmp.groupby("Mes", as_index=False).agg(Cantidad=("Cantidad", "sum"))
    mensual = mensual.set_index("Mes").reindex(idx, fill_value=0).reset_index().rename(columns={"index": "Mes"})
    if mensual.empty:
        return None
    return float(mensual["Cantidad"].mean())


def _dup_count_ver() -> int:
    try:
        with db_conn() as c:
            return destete_repo.count_destete_redundant_duplicate_rows(c)
    except Exception:
        return 0


def empty_destete_ver_context(
    *,
    cols=None,
    diag=None,
) -> dict[str, Any]:
    base_cols = cols or ["Resumenes", "Fecha", "Sector", "Cantidad", "Peso Total", "Peso Promedio", "id"]
    return {
        "data": [],
        "columns": base_cols,
        "fechas": [],
        "cantidades": [],
        "pesos": [],
        "promedio_cant": 0,
        "promedio_peso": 0,
        "diag": diag,
        "destete_duplicados_extra": _dup_count_ver(),
    }


def build_destete_ver_list_context(
    df_raw: pd.DataFrame,
    request_args: Mapping[str, Any],
    destete_duplicados_extra: int,
    *,
    endpoint_edit: str = "edit_destete",
    endpoint_delete: str = "delete_destete",
) -> dict[str, Any]:
    """Contexto para ``destete.html`` (misma lógica que la antigua ``ver_destete``)."""

    def pick(df_cols, opciones):
        for op in opciones:
            if op in df_cols:
                return op
        lowmap = {c.lower(): c for c in df_cols}
        for op in opciones:
            if op.lower() in lowmap:
                return lowmap[op.lower()]

        def norm(s):
            return str(s).lower().replace(" ", "")

        for c in df_cols:
            cl = norm(c)
            for op in opciones:
                if norm(op) in cl:
                    return c
        return None

    def to_float(x):
        if pd.isna(x):
            return np.nan
        try:
            return float(str(x).replace(",", "."))
        except Exception:
            return np.nan

    def normalizar_fecha_serie(col):
        s = col.astype("object")
        base_excel = pd.Timestamp("1899-12-30")
        re_ymd_sep = re.compile(r"^\s*(\d{4})[ \-\/\.](\d{1,2})[ \-\/\.](\d{1,2})\s*$")
        re_dmy_sep = re.compile(r"^\s*(\d{1,2})[ \-\/\.](\d{1,2})[ \-\/\.](\d{4})\s*$")

        def _one(x):
            if pd.isna(x):
                return pd.NaT
            if isinstance(x, (int, float)) and not isinstance(x, bool):
                n = int(x)
                if 60 <= n <= 60000:
                    try:
                        return base_excel + pd.Timedelta(days=n)
                    except Exception:
                        return pd.NaT
            if isinstance(x, (pd.Timestamp, np.datetime64)):
                try:
                    return pd.to_datetime(x)
                except Exception:
                    return pd.NaT
            sx = str(x).strip()
            if not sx:
                return pd.NaT
            m = re_ymd_sep.match(sx)
            if m:
                y, mo, d = m.groups()
                try:
                    return pd.Timestamp(int(y), int(mo), int(d))
                except Exception:
                    return pd.NaT
            m2 = re_dmy_sep.match(sx)
            if m2:
                d, mo, y = m2.groups()
                try:
                    return pd.Timestamp(int(y), int(mo), int(d))
                except Exception:
                    return pd.NaT
            if re.fullmatch(r"\d{8}", sx):
                return pd.to_datetime(sx, format="%Y%m%d", errors="coerce")
            return pd.to_datetime(sx, dayfirst=True, errors="coerce")

        out = pd.to_datetime(s.map(_one), errors="coerce").dt.normalize()
        out = out.mask(~out.dt.year.between(2000, 2100))
        return out

    df = pd.DataFrame(df_raw).copy()

    diag = None
    if not df_raw.empty:
        col_f = pick(df_raw.columns, ["Fecha", "fecha"])
        if col_f:
            vals = df_raw[col_f].dropna().astype(str).str.strip()
            vals = vals[vals != ""]
            sample = vals.sort_values(ascending=False).head(3).tolist() if len(vals) else []
            diag = {
                "total_bd": len(df_raw),
                "fecha_min_raw": vals.min() if len(vals) else "—",
                "fecha_max_raw": vals.max() if len(vals) else "—",
                "fecha_sample": sample,
                "filas_validas": len(df),
            }
        else:
            diag = {"total_bd": len(df_raw), "fecha_min_raw": "—", "fecha_max_raw": "—", "fecha_sample": []}

    if df.empty:
        if diag:
            diag["filas_validas"] = 0
        return empty_destete_ver_context(diag=diag)

    cols = df.columns
    col_rid = pick(cols, ["__rid__"])
    col_id = pick(cols, ["id", "ID"])
    col_fecha = pick(cols, ["Fecha", "fecha"])
    col_sector = pick(cols, ["Sector", "sector"])
    col_cantidad = pick(cols, ["Cantidad", "cantidad", "cant"])
    col_peso_tot = pick(
        cols,
        ["Peso Total", "Peso Total (kg)", "peso total", "peso_total", "peso_total_kg"],
    )
    col_peso_prom = pick(cols, ["Peso Promedio", "Peso Promedio (kg)", "peso promedio", "peso_promedio"])
    col_resumenes = pick(cols, ["Resumenes", "resumenes", "Resumen", "resumen"])

    if col_fecha is None or col_cantidad is None:
        print("[destete] Faltan columnas mínimas: Fecha/Cantidad.")
        return empty_destete_ver_context()

    rename_map = {}
    if col_rid:
        rename_map[col_rid] = "__rid__"
    if col_id:
        rename_map[col_id] = "id"
    if col_fecha:
        rename_map[col_fecha] = "Fecha"
    if col_sector:
        rename_map[col_sector] = "Sector"
    if col_cantidad:
        rename_map[col_cantidad] = "Cantidad"
    if col_peso_tot:
        rename_map[col_peso_tot] = "Peso Total"
    if col_peso_prom:
        rename_map[col_peso_prom] = "Peso Promedio"
    if col_resumenes:
        rename_map[col_resumenes] = "Resumenes"
    df = df.rename(columns=rename_map)

    for c in ["Sector", "Peso Total", "Peso Promedio", "Resumenes", "id", "__rid__"]:
        if c not in df.columns:
            df[c] = np.nan

    df["Sector"] = df["Sector"].fillna("").astype(str).str.strip()

    df["_Fecha_original"] = df["Fecha"]
    df["Fecha"] = normalizar_fecha_serie(df["Fecha"])
    antes = len(df)
    df = df.dropna(subset=["Fecha"])
    if diag:
        diag["filas_validas"] = len(df)
        diag["filas_descartadas_fecha"] = antes - len(df)

    df["Cantidad"] = pd.to_numeric(df["Cantidad"], errors="coerce").fillna(0).astype(int)
    df["Peso Total"] = df["Peso Total"].apply(to_float)
    df["Peso Promedio"] = df["Peso Promedio"].apply(to_float)

    if df["Peso Total"].isna().all() and df["Peso Promedio"].notna().any():
        df["Peso Total"] = df["Peso Promedio"] * df["Cantidad"]

    mask_calc_pp = df["Peso Promedio"].isna() & df["Peso Total"].notna() & (df["Cantidad"] > 0)
    df.loc[mask_calc_pp, "Peso Promedio"] = df.loc[mask_calc_pp, "Peso Total"] / df.loc[mask_calc_pp, "Cantidad"]

    df["id"] = pd.to_numeric(df["id"], errors="coerce")
    df["__rid__"] = pd.to_numeric(df["__rid__"], errors="coerce")

    if df["id"].isna().any():
        df.loc[df["id"].isna(), "id"] = df.loc[df["id"].isna(), "__rid__"]

    df = df.dropna(subset=["id"])
    df["id"] = df["id"].astype(int)

    if "Resumenes" in df.columns:
        mask = df["Resumenes"].fillna("").astype(str).str.strip()
        df = df[~mask.str.contains("Resumen", case=False)]

    fecha_desde = (request_args.get("fecha_desde") or "").strip()
    fecha_hasta = (request_args.get("fecha_hasta") or "").strip()
    peso_min = request_args.get("peso_min", type=float)
    peso_max = request_args.get("peso_max", type=float)
    cant_min = request_args.get("cant_min", type=int)
    cant_max = request_args.get("cant_max", type=int)
    if fecha_desde:
        fd = pd.to_datetime(fecha_desde, errors="coerce")
        if pd.notna(fd):
            df = df[df["Fecha"] >= fd]
    if fecha_hasta:
        fh = pd.to_datetime(fecha_hasta, errors="coerce")
        if pd.notna(fh):
            df = df[df["Fecha"] <= fh]
    if peso_min is not None and not np.isnan(peso_min):
        df = df[(df["Peso Promedio"].isna()) | (df["Peso Promedio"] >= peso_min)]
    if peso_max is not None and not np.isnan(peso_max):
        df = df[(df["Peso Promedio"].isna()) | (df["Peso Promedio"] <= peso_max)]
    if cant_min is not None:
        df = df[df["Cantidad"] >= cant_min]
    if cant_max is not None:
        df = df[df["Cantidad"] <= cant_max]

    if df.empty:
        if diag:
            diag["filas_tras_filtro"] = 0
        return {
            "data": [],
            "columns": ["Resumenes", "Fecha", "Sector", "Cantidad", "Peso Total", "Peso Promedio", "Fecha Venta", "id"],
            "fechas": [],
            "cantidades": [],
            "pesos": [],
            "promedio_cant": 0,
            "promedio_peso": 0,
            "diag": diag,
            "destete_duplicados_extra": destete_duplicados_extra,
        }

    isocal = df["Fecha"].dt.isocalendar()
    df["iso_year"] = isocal.year
    df["iso_week"] = isocal.week
    df["mes"] = df["Fecha"].dt.month
    df["año"] = df["Fecha"].dt.year

    registros = []
    resumenes_insertados = {"mensual": set(), "anual": set()}

    semanas_ordenadas = sorted(
        df.groupby(["iso_year", "iso_week"]),
        key=lambda x: x[1]["Fecha"].max(),
        reverse=True,
    )

    for (anio, semana), gsem in semanas_ordenadas:
        g = gsem.sort_values("Fecha", ascending=False)

        for _, fila in g.iterrows():
            cant_i = int(fila.get("Cantidad", 0))
            peso_tot_i = float(fila["Peso Total"]) if pd.notna(fila["Peso Total"]) else None
            pp_i = float(fila["Peso Promedio"]) if pd.notna(fila["Peso Promedio"]) else None
            if pp_i is None and (peso_tot_i is not None) and cant_i > 0:
                pp_i = round(peso_tot_i / cant_i, 2)

            rid = int(fila["id"])
            registros.append(
                {
                    "id": rid,
                    "Resumenes": "",
                    "Fecha": fila["Fecha"],
                    "Sector": str(fila.get("Sector", "")).strip(),
                    "Cantidad": cant_i,
                    "Peso Total": peso_tot_i,
                    "Peso Promedio": pp_i,
                    "Fecha Venta": "",
                    "edit_url": url_for(endpoint_edit, event_id=rid),
                    "delete_url": url_for(endpoint_delete, event_id=rid) if endpoint_delete else None,
                }
            )

        ultima_fecha = g["Fecha"].max()
        g_dia = g[g["Fecha"] == ultima_fecha]

        cant_sem = int(g_dia["Cantidad"].sum())
        peso_tot_sem = float(g_dia["Peso Total"].fillna(0).sum())
        peso_prom_sem = round(peso_tot_sem / cant_sem, 2) if cant_sem > 0 else None

        fecha_venta_sem = (
            (ultima_fecha + pd.Timedelta(days=150)).strftime("%Y-%m-%d") if pd.notna(ultima_fecha) else ""
        )

        registros.append(
            {
                "id": None,
                "Resumenes": f"Resumen semana {semana}",
                "Fecha": ultima_fecha,
                "Sector": "",
                "Cantidad": cant_sem,
                "Peso Total": round(peso_tot_sem, 2),
                "Peso Promedio": peso_prom_sem,
                "Fecha Venta": fecha_venta_sem,
                "edit_url": None,
                "delete_url": None,
            }
        )

        mes = int(g["mes"].iloc[0])
        key_mes = (anio, mes)
        if key_mes not in resumenes_insertados["mensual"]:
            df_mes = df[(df["año"] == anio) & (df["mes"] == mes)]
            if not df_mes.empty:
                cant_m = int(df_mes["Cantidad"].sum())
                peso_tot_m = float(df_mes["Peso Total"].fillna(0).sum())
                peso_prom_m = round(peso_tot_m / cant_m, 2) if cant_m > 0 else None
                registros.append(
                    {
                        "id": None,
                        "Resumenes": f"Resumen mes {mes}/{anio}",
                        "Fecha": df_mes["Fecha"].max(),
                        "Sector": "",
                        "Cantidad": cant_m,
                        "Peso Total": round(peso_tot_m, 2),
                        "Peso Promedio": peso_prom_m,
                        "Fecha Venta": "",
                        "edit_url": None,
                        "delete_url": None,
                    }
                )
                resumenes_insertados["mensual"].add(key_mes)

        if anio not in resumenes_insertados["anual"]:
            df_anio = df[df["año"] == anio]
            if not df_anio.empty:
                cant_a = int(df_anio["Cantidad"].sum())
                peso_tot_a = float(df_anio["Peso Total"].fillna(0).sum())
                peso_prom_a = round(peso_tot_a / cant_a, 2) if cant_a > 0 else None
                registros.append(
                    {
                        "id": None,
                        "Resumenes": f"Resumen anual {anio}",
                        "Fecha": df_anio["Fecha"].max(),
                        "Sector": "",
                        "Cantidad": cant_a,
                        "Peso Total": round(peso_tot_a, 2),
                        "Peso Promedio": peso_prom_a,
                        "Fecha Venta": "",
                        "edit_url": None,
                        "delete_url": None,
                    }
                )
                resumenes_insertados["anual"].add(anio)

    cant_total = int(df["Cantidad"].sum())
    peso_tot = float(df["Peso Total"].fillna(0).sum())
    peso_prom = round(peso_tot / cant_total, 2) if cant_total > 0 else None
    registros.append(
        {
            "id": None,
            "Resumenes": "Resumen General",
            "Fecha": df["Fecha"].max(),
            "Sector": "",
            "Cantidad": cant_total,
            "Peso Total": round(peso_tot, 2),
            "Peso Promedio": peso_prom,
            "Fecha Venta": "",
            "edit_url": None,
            "delete_url": None,
        }
    )

    out = pd.DataFrame(registros)
    out["Fecha"] = pd.to_datetime(out["Fecha"], errors="coerce")

    def _tipo_idx(txt):
        t = str(txt).lower() if pd.notna(txt) else ""
        if t == "":
            return 0
        if "semana" in t:
            return 1
        if "mes" in t:
            return 2
        if "anual" in t:
            return 3
        if "general" in t:
            return 4
        return 5

    out["__tipo"] = out["Resumenes"].apply(_tipo_idx)
    out = out.sort_values(["Fecha", "__tipo"], ascending=[False, True], kind="mergesort")
    out["FechaStr"] = out["Fecha"].dt.strftime("%Y-%m-%d").fillna("")
    registros = out.drop(columns="__tipo").to_dict("records")

    df_g = (
        df.groupby("Fecha", as_index=False)
        .agg(Cantidad=("Cantidad", "sum"), PesoTotal=("Peso Total", "sum"))
        .sort_values("Fecha")
    )
    df_g["PesoProm"] = np.where(df_g["Cantidad"] > 0, df_g["PesoTotal"] / df_g["Cantidad"], np.nan)

    fechas = df_g["Fecha"].dt.strftime("%d/%m").tolist()
    cantidades = df_g["Cantidad"].astype(int).tolist()
    pesos = df_g["PesoProm"].round(2).fillna(0).tolist()

    promedio_cant = round(sum(cantidades) / len(cantidades), 2) if len(cantidades) else 0
    promedio_peso = round(sum(pesos) / len(pesos), 2) if len(pesos) else 0

    columnas = ["Resumenes", "Fecha", "Sector", "Cantidad", "Peso Total", "Peso Promedio", "Fecha Venta", "id"]

    if diag:
        diag["filas_mostradas"] = len([r for r in registros if r.get("id") is not None])
    return {
        "data": registros,
        "columns": columnas,
        "fechas": fechas,
        "cantidades": cantidades,
        "pesos": pesos,
        "promedio_cant": promedio_cant,
        "promedio_peso": promedio_peso,
        "diag": diag,
        "destete_duplicados_extra": destete_duplicados_extra,
    }
