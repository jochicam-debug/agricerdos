"""
Normalización de columnas, merge de padrillo desde inseminación y columnas derivadas.

Sin umbrales ni presentación; sin lectura de archivos de configuración.
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any, Mapping, Optional

import numpy as np
import pandas as pd

from services.nacimientos_viabilidad import agregar_indicadores_viabilidad


def safe_int(x: Any) -> int:
    try:
        return 0 if pd.isna(x) else int(x)
    except Exception:
        try:
            return int(float(str(x).replace(",", ".")))
        except Exception:
            return 0


def recalc_muertos_maternidad_row(row: Mapping[str, Any]) -> int:
    nv = safe_int(row.get("nacidos_vivos", 0))
    des = safe_int(row.get("destetados", 0))
    nm = safe_int(row.get("nacidos_muertos", 0))
    mo = safe_int(row.get("momias", 0))
    ced = safe_int(row.get("ced", 0))
    rec = safe_int(row.get("rec", 0))
    mm = safe_int(row.get("muertos_maternidad", 0))

    if des <= 0:
        return 0
    if mm > 0:
        return mm

    calc = nv - des - nm - mo - ced + rec
    return max(0, calc)


def records_to_nacimientos_df(records: list[dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(records)
    if df.empty:
        return df
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    return df


def merge_padrillo_from_inseminacion(
    df: pd.DataFrame, ins_df: Optional[pd.DataFrame]
) -> None:
    if ins_df is None or ins_df.empty:
        if "padrillo" not in df.columns:
            df["padrillo"] = pd.NA
        return

    try:
        ins = ins_df.copy()
        ins.columns = ins.columns.str.strip().str.lower().str.replace(" ", "_")

        if {"madre", "fecha"}.issubset(set(ins.columns)):
            ins["fecha"] = pd.to_datetime(ins["fecha"], errors="coerce")
            ins = ins[ins["fecha"].notna()].copy()

            df["madre_norm"] = df["madre"].astype(str).str.extract(r"(\d+)", expand=False)
            ins["madre_norm"] = ins["madre"].astype(str).str.extract(r"(\d+)", expand=False)

            if "padrillo" not in ins.columns:
                ins["padrillo"] = np.nan

            def padrillo_para_evento(row):
                m = row["madre_norm"]
                f = row["fecha"]
                if pd.isna(m) or pd.isna(f):
                    return np.nan

                f_desde = f - pd.Timedelta(days=125)
                f_hasta = f - pd.Timedelta(days=110)

                cand = ins[
                    (ins["madre_norm"] == m)
                    & (ins["fecha"] >= f_desde)
                    & (ins["fecha"] <= f_hasta)
                ]
                if cand.empty:
                    return np.nan

                val = cand.sort_values("fecha").iloc[-1]["padrillo"]
                return pd.to_numeric(val, errors="coerce")

            df["padrillo_insem"] = df.apply(padrillo_para_evento, axis=1)

            if "padrillo" in df.columns:
                base_num = pd.to_numeric(df["padrillo"], errors="coerce")
                df["padrillo"] = base_num.fillna(df["padrillo_insem"])
            else:
                df["padrillo"] = df["padrillo_insem"]

            df["padrillo"] = pd.to_numeric(df["padrillo"], errors="coerce").astype("Int64")
            df.drop(columns=["padrillo_insem", "madre_norm"], inplace=True, errors="ignore")
        else:
            if "padrillo" not in df.columns:
                df["padrillo"] = pd.NA

    except Exception:
        if "padrillo" not in df.columns:
            df["padrillo"] = pd.NA


def normalize_nacimientos_dataframe(
    df: pd.DataFrame, ins_df: Optional[pd.DataFrame] = None
) -> tuple[pd.DataFrame | None, str | None]:
    """Devuelve (df_enriquecido, None) o (None, mensaje_error)."""
    if "ced" not in df.columns and "cedidos" in df.columns:
        df["ced"] = pd.to_numeric(df["cedidos"], errors="coerce").fillna(0).astype("Int64")

    if "rec" not in df.columns and "recibidos" in df.columns:
        df["rec"] = pd.to_numeric(df["recibidos"], errors="coerce").fillna(0).astype("Int64")

    if "muertos_postparto" not in df.columns:
        df["muertos_postparto"] = 0

    if "ced" in df.columns and "cedidos" in df.columns:
        cnum = pd.to_numeric(df["ced"], errors="coerce")
        cnum2 = pd.to_numeric(df["cedidos"], errors="coerce")
        df["ced"] = pd.Series(np.where(cnum.notna(), cnum, cnum2), index=df.index).fillna(0).astype("Int64")

    if "rec" in df.columns and "recibidos" in df.columns:
        rnum = pd.to_numeric(df["rec"], errors="coerce")
        rnum2 = pd.to_numeric(df["recibidos"], errors="coerce")
        df["rec"] = pd.Series(np.where(rnum.notna(), rnum, rnum2), index=df.index).fillna(0).astype("Int64")

    for col in ("ced", "rec", "muertos_postparto", "ced_post_parto"):
        if col not in df.columns:
            df[col] = 0

    if "madre" in df.columns:
        df = df[
            ~df["madre"].astype(str).str.lower().str.contains(r"resumen|total|semanal|mensual|anual", na=False)
        ]

    if "fecha" not in df.columns:
        return None, "La tabla 'nacimientos' no tiene columna 'fecha'."

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df = df[df["fecha"].notna()].copy()

    merge_padrillo_from_inseminacion(df, ins_df)

    df["fecha_destete"] = pd.to_datetime(df.get("fecha_destete"), errors="coerce")
    df["fecha_destete"] = df.apply(
        lambda r: r["fecha_destete"] if pd.notnull(r["fecha_destete"]) else (r["fecha"] + timedelta(days=21)),
        axis=1,
    )

    if "id" not in df.columns:
        df["id"] = [str(uuid.uuid4()) for _ in range(len(df))]
    else:
        df["id"] = df["id"].astype(str).fillna("")
        mask_empty = df["id"].str.strip().eq("")
        if mask_empty.any():
            nuevos_ids = [str(uuid.uuid4()) for _ in range(int(mask_empty.sum()))]
            df.loc[mask_empty, "id"] = nuevos_ids

    for c in ("peso_promedio", "peso_camada"):
        if c not in df.columns:
            df[c] = np.nan
        df[c] = pd.to_numeric(df[c], errors="coerce")

    for c in (
        "destetados",
        "nacidos_vivos",
        "momias",
        "muertos_maternidad",
        "nacidos_muertos",
        "ced",
        "rec",
        "muertos_postparto",
        "ced_post_parto",
    ):
        if c not in df.columns:
            df[c] = 0
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype("Int64").clip(lower=0)

    df["nacidos_totales"] = (
        df["nacidos_vivos"].astype(float)
        + df["nacidos_muertos"].astype(float)
        + df["momias"].astype(float)
    ).fillna(0).round().astype("Int64")

    df["muertos_maternidad"] = df.apply(lambda r: recalc_muertos_maternidad_row(r), axis=1).astype("Int64")

    df["camada_ajustada"] = (
        df["nacidos_vivos"].astype(float)
        + df["rec"].astype(float)
        - df["ced"].astype(float)
        - df["muertos_postparto"].astype(float)
    )
    df.loc[df["camada_ajustada"] <= 0, "camada_ajustada"] = np.nan

    df["peso_prom_calc"] = np.where(
        df["nacidos_vivos"] > 0,
        df["peso_camada"] / df["nacidos_vivos"],
        np.nan,
    )

    df["lechones_en_camada"] = (
        df["nacidos_vivos"].astype(float)
        + df["rec"].astype(float)
        - df["ced"].astype(float)
    )
    df["lechones_en_camada"] = df["lechones_en_camada"].clip(lower=0).round().astype("Int64")

    df = agregar_indicadores_viabilidad(df)

    df["anio"] = df["fecha"].dt.year
    df["mes"] = df["fecha"].dt.to_period("M")
    df["iso_year"] = df["fecha"].apply(lambda x: x.isocalendar()[0])
    df["iso_week"] = df["fecha"].apply(lambda x: x.isocalendar()[1])
    df = df.sort_values(by="fecha", ascending=False).reset_index(drop=True)
    return df, None
