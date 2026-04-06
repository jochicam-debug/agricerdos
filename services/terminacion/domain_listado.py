"""
Listado terminación (``ver_terminacion``): normalización de DataFrame y filas para plantilla.

Sin I/O ni Flask; pandas puro. Debe mantener paridad con la lógica histórica en rutas.
"""
from __future__ import annotations

import pandas as pd


def prepare_terminacion_listado_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normaliza columnas, tipos, fecha estimada (+65 d), peso promedio y claves de agrupación.
    Filtra filas sin fecha válida. Devuelve copia ordenada lista para resúmenes y gráficos.
    """
    df = df.copy()
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    df = df.loc[:, ~df.columns.duplicated()].copy()

    for col in [
        "id",
        "fecha",
        "cantidad",
        "peso_tropa",
        "fecha_estimada_de_salida",
        "observaciones",
        "pistas",
        "peso_promedio",
    ]:
        if col not in df.columns:
            df[col] = None

    df["fecha"] = pd.to_datetime(df["fecha"], dayfirst=True, errors="coerce")
    df = df[df["fecha"].notna()].copy()

    df["id"] = pd.to_numeric(df["id"], errors="coerce")
    df["cantidad"] = pd.to_numeric(df["cantidad"], errors="coerce").fillna(0)
    df["peso_tropa"] = pd.to_numeric(df["peso_tropa"], errors="coerce").fillna(0)

    df["observaciones"] = df["observaciones"].fillna("").astype(str)
    df["pistas"] = df["pistas"].fillna("").astype(str)

    df["fecha_estimada_de_salida"] = pd.to_datetime(
        df["fecha_estimada_de_salida"],
        dayfirst=True,
        errors="coerce",
    )
    mask_fes = df["fecha_estimada_de_salida"].isna() & df["fecha"].notna()
    df.loc[mask_fes, "fecha_estimada_de_salida"] = df.loc[
        mask_fes, "fecha"
    ] + pd.Timedelta(days=65)

    df["peso_promedio"] = pd.to_numeric(df["peso_promedio"], errors="coerce")
    mask_pp = df["peso_promedio"].isna() & (df["cantidad"] > 0)
    df.loc[mask_pp, "peso_promedio"] = (
        df.loc[mask_pp, "peso_tropa"] / df.loc[mask_pp, "cantidad"]
    ).round(2)
    df["peso_promedio"] = df["peso_promedio"].fillna(0).astype(float)

    df["anio"] = df["fecha"].dt.year.astype(int)
    df["mes"] = df["fecha"].dt.month.astype(int)
    df["semana_num"] = df["fecha"].dt.isocalendar().week.astype(int)
    df["semana_iso"] = df["fecha"].dt.to_period("W")

    return df.sort_values(["fecha", "id"], ascending=[False, False]).reset_index(drop=True)


def build_terminacion_listado_datos(df: pd.DataFrame) -> list[dict]:
    """
    Construye la lista ``datos`` para ``terminacion.html`` (eventos + resúmenes, fechas como str).
    ``df`` debe ser el resultado de ``prepare_terminacion_listado_dataframe``.
    """
    filas: list[dict] = []

    for anio in sorted(df["anio"].unique(), reverse=True):
        df_anio = df[df["anio"] == anio]

        for mes in sorted(df_anio["mes"].unique(), reverse=True):
            df_mes = df_anio[df_anio["mes"] == mes]

            semanas = df_mes["semana_iso"].dropna().unique()
            semanas_ordenadas = sorted(semanas, key=lambda x: x.start_time, reverse=True)

            for semana in semanas_ordenadas:
                grupo = df_mes[df_mes["semana_iso"] == semana].copy()
                grupo = grupo.sort_values(["fecha", "id"], ascending=[False, False])

                for _, r in grupo.iterrows():
                    _id = None if pd.isna(r.get("id")) else int(r.get("id"))
                    filas.append(
                        {
                            "id": _id,
                            "fecha": r.get("fecha"),
                            "cantidad": int(r.get("cantidad", 0)),
                            "peso_promedio": float(r.get("peso_promedio", 0.0)),
                            "peso_tropa": float(r.get("peso_tropa", 0.0)),
                            "fecha_estimada_de_salida": r.get("fecha_estimada_de_salida"),
                            "pistas": str(r.get("pistas", "")).strip(),
                            "observaciones": str(r.get("observaciones", "")).strip(),
                            "es_resumen": False,
                        }
                    )

                suma_cant = float(grupo["cantidad"].sum())
                suma_peso = float(grupo["peso_tropa"].sum())
                prom_peso = round(suma_peso / suma_cant, 2) if suma_cant > 0 else 0
                semana_num = int(grupo["semana_num"].max()) if not grupo.empty else 0

                filas.append(
                    {
                        "id": None,
                        "fecha": grupo["fecha"].max() if not grupo.empty else pd.NaT,
                        "cantidad": int(round(suma_cant, 0)),
                        "peso_promedio": float(prom_peso),
                        "peso_tropa": float(suma_peso),
                        "fecha_estimada_de_salida": pd.NaT,
                        "pistas": "",
                        "observaciones": f"Resumen semana {semana_num}",
                        "es_resumen": True,
                    }
                )

            suma_cant_mes = float(df_mes["cantidad"].sum())
            suma_peso_mes = float(df_mes["peso_tropa"].sum())
            prom_mes = round(suma_peso_mes / suma_cant_mes, 2) if suma_cant_mes > 0 else 0

            filas.append(
                {
                    "id": None,
                    "fecha": df_mes["fecha"].max() if not df_mes.empty else pd.NaT,
                    "cantidad": int(round(suma_cant_mes, 0)),
                    "peso_promedio": float(prom_mes),
                    "peso_tropa": float(suma_peso_mes),
                    "fecha_estimada_de_salida": pd.NaT,
                    "pistas": "",
                    "observaciones": f"Resumen mensual {anio}-{mes:02d}",
                    "es_resumen": True,
                }
            )

        suma_cant_anio = float(df_anio["cantidad"].sum())
        suma_peso_anio = float(df_anio["peso_tropa"].sum())
        prom_anio = round(suma_peso_anio / suma_cant_anio, 2) if suma_cant_anio > 0 else 0

        filas.append(
            {
                "id": None,
                "fecha": df_anio["fecha"].max() if not df_anio.empty else pd.NaT,
                "cantidad": int(round(suma_cant_anio, 0)),
                "peso_promedio": float(prom_anio),
                "peso_tropa": float(suma_peso_anio),
                "fecha_estimada_de_salida": pd.NaT,
                "pistas": "",
                "observaciones": f"Resumen anual {anio}",
                "es_resumen": True,
            }
        )

    suma_cant_gen = float(df["cantidad"].sum())
    suma_peso_gen = float(df["peso_tropa"].sum())
    prom_gen = round(suma_peso_gen / suma_cant_gen, 2) if suma_cant_gen > 0 else 0

    filas.append(
        {
            "id": None,
            "fecha": df["fecha"].max() if not df.empty else pd.NaT,
            "cantidad": int(round(suma_cant_gen, 0)),
            "peso_promedio": float(prom_gen),
            "peso_tropa": float(suma_peso_gen),
            "fecha_estimada_de_salida": pd.NaT,
            "pistas": "",
            "observaciones": "Resumen general",
            "es_resumen": True,
        }
    )

    for f in filas:
        if isinstance(f.get("fecha"), pd.Timestamp) and pd.notna(f.get("fecha")):
            f["fecha"] = f["fecha"].strftime("%d/%m/%Y")
        else:
            f["fecha"] = ""

        if isinstance(f.get("fecha_estimada_de_salida"), pd.Timestamp) and pd.notna(
            f.get("fecha_estimada_de_salida")
        ):
            f["fecha_estimada_de_salida"] = f["fecha_estimada_de_salida"].strftime("%d/%m/%Y")
        else:
            f["fecha_estimada_de_salida"] = ""

        f["observaciones"] = str(f.get("observaciones", "") or "")
        f["pistas"] = str(f.get("pistas", "") or "")

    return filas
