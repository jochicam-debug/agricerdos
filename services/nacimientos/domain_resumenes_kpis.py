"""
Resúmenes semanales/mensuales/anuales, KPIs de destete y filtros sobre el DataFrame normalizado.

Sin umbrales de color ni estilos de celda; sin lectura de JSON de parámetros.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import numpy as np
import pandas as pd

from services.nacimientos_viabilidad import (
    as_int,
    resumen_viabilidad,
)


def apply_request_filters(df: pd.DataFrame, request_args: Mapping[str, Any]) -> pd.DataFrame:
    filtro_madre = (request_args.get("madre", "") or "").strip().lower()
    madre_desde = (request_args.get("desde_madre", "") or "").strip()
    madre_hasta = (request_args.get("hasta_madre", "") or "").strip()
    filtro_fecha_inicio = (request_args.get("inicio", "") or "").strip()
    filtro_fecha_fin = (request_args.get("fin", "") or "").strip()
    filtro_padrillo = (request_args.get("padrillo", "") or "").strip().lower()

    df_filtrado = df.copy()

    if filtro_madre:
        df_filtrado = df_filtrado[
            df_filtrado["madre"].astype(str).str.lower().str.contains(filtro_madre, na=False)
        ]

    if filtro_padrillo and "padrillo" in df_filtrado.columns:
        df_filtrado = df_filtrado[
            df_filtrado["padrillo"].astype(str).str.lower().str.contains(filtro_padrillo, na=False)
        ]

    madre_num = df_filtrado["madre"].astype(str).str.extract(r"(\d+)", expand=False)
    if madre_desde:
        df_filtrado = df_filtrado[madre_num.fillna("").astype(str) >= madre_desde]
    if madre_hasta:
        df_filtrado = df_filtrado[madre_num.fillna("").astype(str) <= madre_hasta]

    if filtro_fecha_inicio:
        try:
            df_filtrado = df_filtrado[df_filtrado["fecha"] >= pd.to_datetime(filtro_fecha_inicio)]
        except Exception:
            pass

    if filtro_fecha_fin:
        try:
            df_filtrado = df_filtrado[df_filtrado["fecha"] <= pd.to_datetime(filtro_fecha_fin)]
        except Exception:
            pass

    return df_filtrado


def calcular_tasa_destete(df_in: pd.DataFrame | None):
    if df_in is None or df_in.empty:
        return 0.0, df_in, pd.Series([], dtype=bool)

    hoy = datetime.now().date()
    d = df_in.copy()
    d["fecha"] = pd.to_datetime(d.get("fecha"), errors="coerce")
    d["fecha_destete"] = pd.to_datetime(d.get("fecha_destete"), errors="coerce")
    d["nacidos_vivos"] = pd.to_numeric(d.get("nacidos_vivos", 0), errors="coerce").fillna(0).astype(int)
    d["destetados"] = pd.to_numeric(d.get("destetados", 0), errors="coerce").fillna(0).astype(int)

    falta_fd = d["fecha_destete"].isna() & d["fecha"].notna()
    d.loc[falta_fd, "fecha_destete"] = d.loc[falta_fd, "fecha"] + pd.Timedelta(days=21)

    fecha21 = d["fecha_destete"].dt.date
    cero_real_inferido = d["destetados"].eq(0) & d["fecha_destete"].notna() & (fecha21 <= hoy)

    if "cero_real" in d.columns:
        flag_manual = (
            d["cero_real"]
            .astype(str)
            .str.strip()
            .str.lower()
            .isin(["si", "sí", "1", "true", "x"])
        )
        cero_real_inferido = cero_real_inferido | flag_manual

    mask_validos = d["destetados"].gt(0) | cero_real_inferido
    den = int(d.loc[mask_validos, "nacidos_vivos"].sum())
    num = int(d.loc[mask_validos, "destetados"].sum())
    tasa = round((num / den) * 100, 2) if den > 0 else 0.0
    return tasa, d, mask_validos


def tasa_destete_simple(df_in: pd.DataFrame | None) -> float:
    if df_in is None or df_in.empty:
        return 0.0

    hoy = datetime.now().date()
    d = df_in.copy()
    d["fecha"] = pd.to_datetime(d.get("fecha"), errors="coerce")
    d["fecha_destete"] = pd.to_datetime(d.get("fecha_destete"), errors="coerce")
    d["nacidos_vivos"] = pd.to_numeric(d.get("nacidos_vivos", 0), errors="coerce").fillna(0).astype(int)
    d["destetados"] = pd.to_numeric(d.get("destetados", 0), errors="coerce").fillna(0).astype(int)

    falta_fd = d["fecha_destete"].isna() & d["fecha"].notna()
    d.loc[falta_fd, "fecha_destete"] = d.loc[falta_fd, "fecha"] + pd.Timedelta(days=21)

    fecha21 = d["fecha_destete"].dt.date
    cero_real = d["destetados"].eq(0) & d["fecha_destete"].notna() & (fecha21 <= hoy)

    if "cero_real" in d.columns:
        m = (
            d["cero_real"]
            .astype(str)
            .str.strip()
            .str.lower()
            .isin(["si", "sí", "1", "true", "x"])
        )
        cero_real = cero_real | m

    mask = d["destetados"].gt(0) | cero_real
    den = int(d.loc[mask, "nacidos_vivos"].sum())
    num = int(d.loc[mask, "destetados"].sum())
    return round((num / den) * 100, 2) if den > 0 else 0.0


def build_resumen_filtro(df_filtrado: pd.DataFrame) -> dict | None:
    if df_filtrado.empty:
        return None

    df_validos_base = df_filtrado[df_filtrado["nacidos_vivos"] > 0].copy()

    nv_filtro = int(pd.to_numeric(df_validos_base["nacidos_vivos"], errors="coerce").fillna(0).sum())
    peso_total_f = float(pd.to_numeric(df_validos_base["peso_camada"], errors="coerce").fillna(0).sum())

    peso_prom_f = round(peso_total_f / nv_filtro, 2) if nv_filtro > 0 else 0.0

    viab_sum, base_sum, pct_viab = resumen_viabilidad(df_filtrado)

    tasa_destete_f, _, _ = calcular_tasa_destete(df_filtrado)

    lechones_filtro = int(
        (
            pd.to_numeric(df_validos_base["nacidos_vivos"], errors="coerce").fillna(0)
            + pd.to_numeric(df_validos_base["rec"], errors="coerce").fillna(0)
            - pd.to_numeric(df_validos_base["ced"], errors="coerce").fillna(0)
        ).clip(lower=0).sum()
    )

    nt_filtro = int(pd.to_numeric(df_validos_base["nacidos_totales"], errors="coerce").fillna(0).sum())

    return {
        "nacidos_vivos": nv_filtro,
        "nacidos_totales": nt_filtro,
        "destetados": int(df_validos_base.loc[df_validos_base["destetados"] > 0, "destetados"].sum()),
        "peso_total": round(peso_total_f, 2),
        "peso_promedio": peso_prom_f,
        "momias": int(df_validos_base["momias"].sum()),
        "muertos_maternidad": int(df_validos_base["muertos_maternidad"].sum()),
        "nacidos_muertos": int(df_validos_base["nacidos_muertos"].sum()),
        "ced": int(df_validos_base["ced"].sum()),
        "rec": int(df_validos_base["rec"].sum()),
        "tasa_destete": tasa_destete_f,
        "viables_gt1_0": int(viab_sum),
        "viables_gt0_95": int(viab_sum),
        "viables_base": int(base_sum),
        "viables_pct": float(pct_viab),
        "lechones_en_camada": lechones_filtro,
    }


def peso_prom_evento(row: dict) -> float:
    nv = float(row.get("nacidos_vivos", 0) or 0)
    pc = float(row.get("peso_camada", 0) or 0)
    if pc > 0 and nv > 0:
        return round(pc / nv, 2)
    return np.nan


def build_events_and_summaries(df: pd.DataFrame) -> tuple[list[dict], dict | None]:
    data: list[dict] = []
    month_tracker: set = set()
    year_tracker: set = set()
    processed_weeks: set = set()
    viabilidad_mes: dict | None = None

    for (anio, semana), grupo in df.groupby(["iso_year", "iso_week"], sort=False):
        g_sorted = grupo.sort_values("fecha", ascending=False)

        for _, row in g_sorted.iterrows():
            e = row.to_dict()
            e["tipo"] = "evento"
            e["tipo_fila"] = "Evento"
            e["peso_promedio_eff"] = peso_prom_evento(e)
            try:
                e["lechones_en_camada"] = int(
                    max(
                        (e.get("nacidos_vivos") or 0)
                        + (e.get("rec") or 0)
                        - (e.get("ced") or 0),
                        0,
                    )
                )
            except Exception:
                nv = as_int(e.get("nacidos_vivos", 0))
                rec = as_int(e.get("rec", 0))
                ced = as_int(e.get("ced", 0))
                e["lechones_en_camada"] = max(nv + rec - ced, 0)

            data.append(e)

        if (anio, semana) not in processed_weeks:
            ultima_fecha = grupo["fecha"].max()
            grupo_validos = grupo[grupo["nacidos_vivos"] > 0]

            eventos_sem = int(len(grupo_validos))
            nv_sem = int(grupo_validos["nacidos_vivos"].sum())
            nt_sem = int(grupo_validos["nacidos_totales"].sum())
            des_sem = int(grupo_validos.loc[grupo_validos["destetados"] > 0, "destetados"].sum())
            peso_total_sem = float(grupo_validos["peso_camada"].sum())
            peso_prom_sem = round(peso_total_sem / nv_sem, 2) if nv_sem > 0 else 0.0

            lech_sem_validos = int(
                (
                    grupo_validos["nacidos_vivos"].astype(float)
                    + grupo_validos["rec"].astype(float)
                    - grupo_validos["ced"].astype(float)
                ).clip(lower=0).sum()
            )

            data.append(
                {
                    "tipo": "resumen",
                    "tipo_fila": "Resumen semanal",
                    "resumen_tipo": "semanal",
                    "titulo": f"Resumen semana {semana} - {anio}",
                    "eventos": eventos_sem,
                    "nacidos_vivos": nv_sem,
                    "nacidos_totales": nt_sem,
                    "destetados": des_sem,
                    "peso_camada": round(peso_total_sem, 2),
                    "peso_promedio": peso_prom_sem,
                    "momias": int(grupo_validos["momias"].sum()),
                    "muertos_maternidad": int(grupo_validos["muertos_maternidad"].sum()),
                    "nacidos_muertos": int(grupo_validos["nacidos_muertos"].sum()),
                    "ced": int(grupo_validos["ced"].sum()),
                    "rec": int(grupo_validos["rec"].sum()),
                    "lechones_en_camada": lech_sem_validos,
                    "fecha": ultima_fecha,
                }
            )

            mes = ultima_fecha.to_period("M")
            if mes not in month_tracker:
                df_mes = df[(df["mes"] == mes) & (df["nacidos_vivos"] > 0)]

                eventos_m = int(len(df_mes))
                nv_m = int(df_mes["nacidos_vivos"].sum())
                nt_m = int(df_mes["nacidos_totales"].sum())
                des_m = int(df_mes.loc[df_mes["destetados"] > 0, "destetados"].sum())
                peso_total_m = float(df_mes["peso_camada"].sum())
                peso_prom_m = round(peso_total_m / nv_m, 2) if nv_m > 0 else 0.0

                lech_m = int(
                    (
                        df_mes["nacidos_vivos"].astype(float)
                        + df_mes["rec"].astype(float)
                        - df_mes["ced"].astype(float)
                    ).clip(lower=0).sum()
                )

                data.append(
                    {
                        "tipo": "resumen",
                        "tipo_fila": "Resumen mensual",
                        "resumen_tipo": "mensual",
                        "titulo": f"Resumen mes {mes}",
                        "eventos": eventos_m,
                        "nacidos_vivos": nv_m,
                        "nacidos_totales": nt_m,
                        "destetados": des_m,
                        "peso_camada": round(peso_total_m, 2),
                        "peso_promedio": peso_prom_m,
                        "momias": int(df_mes["momias"].sum()),
                        "muertos_maternidad": int(df_mes["muertos_maternidad"].sum()),
                        "nacidos_muertos": int(df_mes["nacidos_muertos"].sum()),
                        "ced": int(df_mes["ced"].sum()),
                        "rec": int(df_mes["rec"].sum()),
                        "lechones_en_camada": lech_m,
                        "fecha": ultima_fecha,
                    }
                )

                tasa_m = tasa_destete_simple(df[df["mes"] == mes])
                viab_sum_m, base_m, pct_viab_m = resumen_viabilidad(df_mes)

                viabilidad_mes = {
                    "viables_total": int(viab_sum_m),
                    "no_viables_total": int(base_m - viab_sum_m),
                    "total_lechones_mes": int(base_m),
                    "viables_pct": float(pct_viab_m),
                    "no_viables_pct": float(round(100 - pct_viab_m, 2)) if base_m else 0.0,
                }

                data.append(
                    {
                        "tipo": "tasa_destete",
                        "titulo": f"Tasa destete mensual {mes}: {tasa_m:.2f}%",
                        "tasa_destete": tasa_m,
                        **viabilidad_mes,
                        "nivel": "mensual",
                    }
                )

                month_tracker.add(mes)

            if anio not in year_tracker:
                df_anio = df[(df["anio"] == anio) & (df["nacidos_vivos"] > 0)]

                eventos_a = int(len(df_anio))
                nv_a = int(df_anio["nacidos_vivos"].sum())
                nt_a = int(df_anio["nacidos_totales"].sum())
                des_a = int(df_anio.loc[df_anio["destetados"] > 0, "destetados"].sum())
                peso_total_a = float(df_anio["peso_camada"].sum())
                peso_prom_a = round(peso_total_a / nv_a, 2) if nv_a > 0 else 0.0

                lech_a = int(
                    (
                        df_anio["nacidos_vivos"].astype(float)
                        + df_anio["rec"].astype(float)
                        - df_anio["ced"].astype(float)
                    ).clip(lower=0).sum()
                )

                data.append(
                    {
                        "tipo": "resumen",
                        "tipo_fila": "Resumen anual",
                        "resumen_tipo": "anual",
                        "titulo": f"Resumen anual {anio}",
                        "eventos": eventos_a,
                        "nacidos_vivos": nv_a,
                        "nacidos_totales": nt_a,
                        "destetados": des_a,
                        "peso_camada": round(peso_total_a, 2),
                        "peso_promedio": peso_prom_a,
                        "momias": int(df_anio["momias"].sum()),
                        "muertos_maternidad": int(df_anio["muertos_maternidad"].sum()),
                        "nacidos_muertos": int(df_anio["nacidos_muertos"].sum()),
                        "ced": int(df_anio["ced"].sum()),
                        "rec": int(df_anio["rec"].sum()),
                        "lechones_en_camada": lech_a,
                        "fecha": ultima_fecha,
                    }
                )

                tasa_a = (
                    round((df_anio["destetados"].sum() / df_anio["nacidos_vivos"].sum()) * 100, 2)
                    if df_anio["nacidos_vivos"].sum() > 0
                    else 0.0
                )

                data.append(
                    {
                        "tipo": "tasa_destete",
                        "titulo": f"Tasa destete anual {anio}: {tasa_a:.2f}%",
                        "tasa_destete": tasa_a,
                    }
                )

                year_tracker.add(anio)

            processed_weeks.add((anio, semana))

    df_total = df[df["nacidos_vivos"] > 0].copy()
    nv_total = int(df_total["nacidos_vivos"].sum())
    nt_total = int(df_total["nacidos_totales"].sum())
    peso_total = float(df_total["peso_camada"].sum())
    peso_prom_total = round(peso_total / nv_total, 2) if nv_total > 0 else 0.0
    des_total = int(df_total.loc[df_total["destetados"] > 0, "destetados"].sum())

    lech_total = int(
        (
            df_total["nacidos_vivos"].astype(float)
            + df_total["rec"].astype(float)
            - df_total["ced"].astype(float)
        ).clip(lower=0).sum()
    )

    data.append(
        {
            "tipo": "resumen",
            "tipo_fila": "Resumen general",
            "resumen_tipo": "general",
            "titulo": "Resumen General",
            "nacidos_vivos": nv_total,
            "nacidos_totales": nt_total,
            "destetados": des_total,
            "peso_camada": round(peso_total, 2),
            "peso_promedio": peso_prom_total,
            "momias": int(df_total["momias"].sum()),
            "muertos_maternidad": int(df_total["muertos_maternidad"].sum()),
            "nacidos_muertos": int(df_total["nacidos_muertos"].sum()),
            "ced": int(df_total["ced"].sum()),
            "rec": int(df_total["rec"].sum()),
            "lechones_en_camada": lech_total,
            "fecha": pd.Timestamp.today(),
        }
    )

    tasa_g = (
        round((df_total["destetados"].sum() / df_total["nacidos_vivos"].sum()) * 100, 2)
        if df_total["nacidos_vivos"].sum() > 0
        else 0.0
    )

    data.append(
        {
            "tipo": "tasa_destete",
            "titulo": f"Tasa destete general: {tasa_g:.2f}%",
            "tasa_destete": tasa_g,
        }
    )

    return data, viabilidad_mes
