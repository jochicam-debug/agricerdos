"""
Listado operativo de Recría (vista ``ver_recria``).

Normalización tabular, orden y filas con resúmenes semana / mes / año / general.
Independiente del dominio estadístico analítico (``domain_estadisticas``).
"""
from __future__ import annotations

import pandas as pd

RECRIA_LISTADO_COLUMNAS = [
    "id",
    "Resumenes",
    "Fecha",
    "Sector",
    "Cantidad",
    "Peso Total",
    "Peso Promedio",
]


def build_recria_listado_from_dataframe(df: pd.DataFrame) -> tuple[list[dict], list[str]]:
    """
    Arma ``data`` y ``columns`` para ``recria.html`` a partir del DataFrame crudo de SQL.
    """
    columnas = list(RECRIA_LISTADO_COLUMNAS)

    if df.empty:
        return [], columnas

    df = df.copy()

    lower_to_canon = {
        "fecha": "Fecha",
        "sector": "Sector",
        "cantidad": "Cantidad",
        "peso_total": "Peso Total",
        "peso_promedio": "Peso Promedio",
    }
    for orig, canon in lower_to_canon.items():
        if orig in df.columns and canon not in df.columns:
            df = df.rename(columns={orig: canon})

    if "Fecha" not in df.columns:
        df["Fecha"] = pd.NaT
    for col, default in [("Sector", ""), ("Cantidad", 0), ("Peso Total", 0.0), ("Peso Promedio", 0.0)]:
        if col not in df.columns:
            df[col] = default

    df["Sector"] = df["Sector"].astype(str).fillna("").str.strip()

    df["Fecha"] = pd.to_datetime(df["Fecha"], errors="coerce")

    df["fecha_valida"] = df["Fecha"].notna()

    for col in ["Cantidad", "Peso Total", "Peso Promedio"]:
        if col in df.columns:
            df[col] = (
                df[col]
                .astype(str)
                .str.replace(",", ".", regex=False)
                .str.strip()
            )
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df["Cantidad"] = df["Cantidad"].fillna(0).astype(int)
    df["Peso Total"] = df["Peso Total"].fillna(0.0)
    df["Peso Promedio"] = df["Peso Promedio"].fillna(0.0)

    mask_pp = (df["Peso Promedio"] == 0) & (df["Cantidad"] > 0) & (df["Peso Total"] > 0)
    df.loc[mask_pp, "Peso Promedio"] = df.loc[mask_pp, "Peso Total"] / df.loc[mask_pp, "Cantidad"]

    df_valid = df[df["fecha_valida"]].copy()

    if df_valid.empty:
        df_orden = df.sort_values("id", ascending=False)
        registros = []
        for _, row in df_orden.iterrows():
            fecha_mostrar = row["Fecha"] if pd.notna(row["Fecha"]) else None
            registros.append(
                {
                    "id": int(row["id"]) if pd.notna(row["id"]) else None,
                    "Resumenes": "",
                    "Fecha": fecha_mostrar.date() if fecha_mostrar is not None else None,
                    "Sector": row["Sector"] if pd.notna(row["Sector"]) else "",
                    "Cantidad": int(row["Cantidad"]) if pd.notna(row["Cantidad"]) else 0,
                    "Peso Total": round(float(row["Peso Total"]), 2) if pd.notna(row["Peso Total"]) else 0.0,
                    "Peso Promedio": round(float(row["Peso Promedio"]), 2)
                    if pd.notna(row["Peso Promedio"])
                    else 0.0,
                }
            )
        return registros, columnas

    iso = df_valid["Fecha"].dt.isocalendar()
    df_valid = df_valid.copy()
    df_valid["iso_year"] = iso["year"]
    df_valid["iso_week"] = iso["week"]
    df_valid["mes"] = df_valid["Fecha"].dt.month
    df_valid["año"] = df_valid["Fecha"].dt.year

    df_valid = df_valid.sort_values(
        ["año", "mes", "iso_week", "Fecha"],
        ascending=[False, False, False, False],
    )

    claves = (
        df_valid.groupby(["año", "mes", "iso_week"])
        .size()
        .reset_index()[["año", "mes", "iso_week"]]
        .sort_values(["año", "mes", "iso_week"], ascending=[False, False, False])
        .to_records(index=False)
        .tolist()
    )

    registros: list[dict] = []

    def resumen_semana(año, mes, semana):
        g = df_valid[
            (df_valid["año"] == año) & (df_valid["mes"] == mes) & (df_valid["iso_week"] == semana)
        ]
        total = int(g["Cantidad"].sum())
        peso = float(g["Peso Total"].sum())
        return {
            "id": None,
            "Resumenes": f"Resumen semana {semana}",
            "Fecha": g["Fecha"].max().date(),
            "Sector": "",
            "Cantidad": total,
            "Peso Total": round(peso, 2),
            "Peso Promedio": round(peso / total, 2) if total else 0,
        }

    def resumen_mes(año, mes):
        g = df_valid[(df_valid["año"] == año) & (df_valid["mes"] == mes)]
        total = int(g["Cantidad"].sum())
        peso = float(g["Peso Total"].sum())
        return {
            "id": None,
            "Resumenes": f"Resumen mes {mes}/{año}",
            "Fecha": g["Fecha"].max().date(),
            "Sector": "",
            "Cantidad": total,
            "Peso Total": round(peso, 2),
            "Peso Promedio": round(peso / total, 2) if total else 0,
        }

    def resumen_anio(año):
        g = df_valid[df_valid["año"] == año]
        total = int(g["Cantidad"].sum())
        peso = float(g["Peso Total"].sum())
        return {
            "id": None,
            "Resumenes": f"Resumen anual {año}",
            "Fecha": g["Fecha"].max().date(),
            "Sector": "",
            "Cantidad": total,
            "Peso Total": round(peso, 2),
            "Peso Promedio": round(peso / total, 2) if total else 0,
        }

    for i, (año, mes, semana) in enumerate(claves):
        grupo = df_valid[
            (df_valid["año"] == año) & (df_valid["mes"] == mes) & (df_valid["iso_week"] == semana)
        ].sort_values("Fecha", ascending=False)

        for _, row in grupo.iterrows():
            registros.append(
                {
                    "id": int(row["id"]) if pd.notna(row["id"]) else None,
                    "Resumenes": "",
                    "Fecha": row["Fecha"].date(),
                    "Sector": row["Sector"] if pd.notna(row["Sector"]) else "",
                    "Cantidad": int(row["Cantidad"]) if pd.notna(row["Cantidad"]) else 0,
                    "Peso Total": round(float(row["Peso Total"]), 2) if pd.notna(row["Peso Total"]) else 0.0,
                    "Peso Promedio": round(float(row["Peso Promedio"]), 2)
                    if pd.notna(row["Peso Promedio"])
                    else 0.0,
                }
            )

        registros.append(resumen_semana(año, mes, semana))

        es_ultima_semana_mes = True
        if i - 1 >= 0:
            año_ant, mes_ant, _ = claves[i - 1]
            if (año_ant == año) and (mes_ant == mes):
                es_ultima_semana_mes = False

        if es_ultima_semana_mes:
            registros.append(resumen_mes(año, mes))

            es_ultimo_mes_anio = True
            if i - 1 >= 0:
                año_ant, mes_ant, _ = claves[i - 1]
                if año_ant == año:
                    es_ultimo_mes_anio = False

            if es_ultimo_mes_anio:
                registros.append(resumen_anio(año))

    total_general = int(df_valid["Cantidad"].sum())
    peso_general = float(df_valid["Peso Total"].sum())
    registros.append(
        {
            "id": None,
            "Resumenes": "Resumen General",
            "Fecha": df_valid["Fecha"].max().date(),
            "Sector": "",
            "Cantidad": total_general,
            "Peso Total": round(peso_general, 2),
            "Peso Promedio": round(peso_general / total_general, 2) if total_general else 0,
        }
    )

    df_invalid = df[~df["fecha_valida"]].copy()
    if not df_invalid.empty:
        df_invalid = df_invalid.sort_values("id", ascending=False)
        for _, row in df_invalid.iterrows():
            registros.append(
                {
                    "id": int(row["id"]) if pd.notna(row["id"]) else None,
                    "Resumenes": "(fecha inválida)",
                    "Fecha": None,
                    "Sector": row["Sector"] if pd.notna(row["Sector"]) else "",
                    "Cantidad": int(row["Cantidad"]) if pd.notna(row["Cantidad"]) else 0,
                    "Peso Total": round(float(row["Peso Total"]), 2) if pd.notna(row["Peso Total"]) else 0.0,
                    "Peso Promedio": round(float(row["Peso Promedio"]), 2)
                    if pd.notna(row["Peso Promedio"])
                    else 0.0,
                }
            )

    return registros, columnas
