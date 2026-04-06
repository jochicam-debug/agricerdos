"""Lectura y KPIs de la tabla ``ventas`` (pantalla /ventas)."""
from __future__ import annotations

import pandas as pd

from repositories import finanzas_repository as fin_repo

VENTAS_TABLE = "ventas"

COLS = [
    "fecha",
    "cliente",
    "cantidad",
    "peso total",
    "peso promedio",
    "precio kg",
    "precio total",
    "iva (%)",
    "iva ($)",
    "total con iva",
    "observaciones",
]

IVA_DEFAULT = 10.5


def read_ventas_dataframe(conn) -> pd.DataFrame:
    try:
        df = pd.read_sql_query(f"SELECT * FROM {VENTAS_TABLE}", conn)
    except Exception:
        df = pd.DataFrame(columns=COLS)

    id_series = df["id"].copy() if "id" in df.columns else None

    for c in COLS:
        if c not in df.columns:
            if c == "iva (%)":
                df[c] = IVA_DEFAULT
            elif c in ["iva ($)", "total con iva", "precio total"]:
                df[c] = 0.0
            else:
                df[c] = pd.NA

    if not df.empty:
        if "fecha" in df.columns:
            df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce").dt.date
            df = df.sort_values("fecha", ascending=False)
        if "cantidad" in df.columns:
            df["cantidad"] = pd.to_numeric(df["cantidad"], errors="coerce").fillna(0).astype(int)
        for c in [
            "peso total",
            "peso promedio",
            "precio kg",
            "precio total",
            "iva (%)",
            "iva ($)",
            "total con iva",
        ]:
            if c in df.columns:
                df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)

    for c in COLS:
        if c not in df.columns:
            df[c] = pd.NA
    df = df[COLS].copy()

    if id_series is not None and len(id_series) == len(df):
        df.insert(0, "id", id_series.values)

    return df


def append_venta_row(conn, row: dict) -> None:
    payload = {k: row.get(k) for k in COLS}
    fin_repo.insert_venta_row(conn, payload, COLS)


def _calc_rinde_row(row):
    try:
        pc = row.get("peso criadero", pd.NA)
        pf = row.get("peso faena", pd.NA)
        if pd.notna(pc) and pd.notna(pf):
            pc = float(pc)
            pf = float(pf)
            if pc > 0 and pf > 0:
                return round((pf / pc) * 100.0, 1)
    except Exception:
        pass
    return row.get("rinde (%)", pd.NA)


def _calc_diff_row(row):
    try:
        pc = row.get("peso criadero", pd.NA)
        pf = row.get("peso faena", pd.NA)
        if pd.notna(pc) and pd.notna(pf):
            pc = float(pc)
            pf = float(pf)
            if pc > 0 and pf > 0:
                return round(pc - pf, 3)
    except Exception:
        pass
    return row.get("diferencia (kg)", pd.NA)


def _pick_weight(row, key):
    v = row.get(key, pd.NA)
    if pd.notna(v):
        try:
            v = float(v)
            return v if v > 0 else 0.0
        except Exception:
            return 0.0
    return 0.0


def _peso_efectivo(row):
    pf = _pick_weight(row, "peso faena")
    if pf > 0:
        return pf
    pt = _pick_weight(row, "peso total")
    if pt > 0:
        return pt
    pc = _pick_weight(row, "peso criadero")
    if pc > 0:
        return pc
    return 0.0


def enrich_ventas_display_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """Columnas derivadas para filas legacy en listado /ventas (solo vista)."""
    if df.empty:
        return df
    df = df.copy()
    for col in ["peso criadero", "peso faena", "diferencia (kg)", "rinde (%)"]:
        if col not in df.columns:
            df[col] = pd.NA
    for col in [
        "peso total",
        "peso promedio",
        "precio kg",
        "precio total",
        "iva (%)",
        "iva ($)",
        "total con iva",
        "observaciones",
    ]:
        if col not in df.columns:
            df[col] = pd.NA
    df["rinde (%)"] = df.apply(_calc_rinde_row, axis=1)
    df["diferencia (kg)"] = df.apply(_calc_diff_row, axis=1)
    df["__peso_eff"] = df.apply(_peso_efectivo, axis=1)
    return df


def ventas_index_context(df: pd.DataFrame) -> dict:
    df = enrich_ventas_display_dataframe(df)
    if df.empty:
        kpi = {
            "capones": 0,
            "peso_promedio": 0.0,
            "precio_promedio": 0.0,
            "ingreso_total": 0.0,
            "ingreso_total_bruto": 0.0,
            "ingreso_prom_cerdo": 0.0,
            "ingreso_prom_cerdo_bruto": 0.0,
        }
        return {"df": df, "kpi": kpi, "resumen_mensual": [], "resumen_anual": []}

    capones = int(df["cantidad"].sum()) if "cantidad" in df.columns else 0
    ingreso_total_neto = float(df["precio total"].sum()) if "precio total" in df.columns else 0.0
    ingreso_total_bruto = float(df["total con iva"].sum()) if "total con iva" in df.columns else 0.0
    total_peso = float(df["__peso_eff"].sum()) if "__peso_eff" in df.columns else 0.0
    peso_prom_global = round(total_peso / capones, 3) if capones > 0 else 0.0

    if total_peso > 0 and "precio kg" in df.columns:
        try:
            precio_prom_kg = round((df["precio kg"] * df["__peso_eff"]).sum() / total_peso, 2)
        except Exception:
            precio_prom_kg = 0.0
    else:
        precio_prom_kg = 0.0

    ingreso_prom_cerdo = round(ingreso_total_neto / capones, 2) if capones > 0 else 0.0
    ingreso_prom_cerdo_bruto = round(ingreso_total_bruto / capones, 2) if capones > 0 else 0.0

    kpi = {
        "capones": capones,
        "peso_promedio": peso_prom_global,
        "precio_promedio": precio_prom_kg,
        "ingreso_total": round(ingreso_total_neto, 2),
        "ingreso_total_bruto": round(ingreso_total_bruto, 2),
        "ingreso_prom_cerdo": ingreso_prom_cerdo,
        "ingreso_prom_cerdo_bruto": ingreso_prom_cerdo_bruto,
    }

    fdt = pd.to_datetime(df["fecha"], errors="coerce") if "fecha" in df.columns else pd.to_datetime([], errors="coerce")
    base = df.assign(__fecha=fdt)

    def _agg_summary(g):
        cap = g["cantidad"].sum() if "cantidad" in g.columns else 0
        pes = g["__peso_eff"].sum() if "__peso_eff" in g.columns else 0.0
        ing_neto = g["precio total"].sum() if "precio total" in g.columns else 0.0
        ing_bruto = g["total con iva"].sum() if "total con iva" in g.columns else 0.0
        if pes > 0 and "precio kg" in g.columns and "__peso_eff" in g.columns:
            try:
                precio_prom = (g["precio kg"] * g["__peso_eff"]).sum() / pes
            except Exception:
                precio_prom = 0.0
        else:
            precio_prom = 0.0
        return pd.Series(
            {
                "capones": int(cap),
                "peso_total": float(pes),
                "peso_prom_kg": float(pes / cap) if cap > 0 else 0.0,
                "precio_prom_kg": float(precio_prom),
                "ingreso_total": float(ing_neto),
                "ingreso_total_bruto": float(ing_bruto),
                "ingreso_prom_cerdo": float(ing_neto / cap) if cap > 0 else 0.0,
            }
        )

    mgrp = base.groupby(base["__fecha"].dt.to_period("M"), dropna=True).apply(_agg_summary).reset_index(names=["periodo"])
    mgrp = mgrp.sort_values("periodo", ascending=False)
    mgrp["periodo"] = mgrp["periodo"].astype(str)
    resumen_mensual = mgrp.to_dict("records")

    ygrp = base.groupby(base["__fecha"].dt.year, dropna=True).apply(_agg_summary).reset_index(names=["anio"])
    ygrp = ygrp.sort_values("anio", ascending=False)
    ygrp["periodo"] = ygrp["anio"].astype("Int64").astype(str)
    ygrp = ygrp.drop(columns=["anio"])
    resumen_anual = ygrp.to_dict("records")

    df = df.drop(columns=["__peso_eff"], errors="ignore")
    return {"df": df, "kpi": kpi, "resumen_mensual": resumen_mensual, "resumen_anual": resumen_anual}
