# -*- coding: utf-8 -*-
"""
Tasa de preñez por semana ISO de inseminación (fecha IA oficial normalizada).

- Datos: solo vía utils.repro_normalization (carga + enrich); el cálculo usa únicamente
  columnas canónicas: fecha_ia_oficial, madre_key, fecha_parto_oficial.
- Matching IA→parto: ventana principal 112–117 d; modo sensibilidad 110–130 d opcional.
- Censura: denominador = IA elegibles con antigüedad >= 130 d respecto a fecha de corte.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal, Optional

import numpy as np
import pandas as pd

from utils.repro import VENTANA_AMPLIA, VENTANA_ESTRICTA
from utils.repro_normalization import (
    enrich_inseminacion_dataframe,
    enrich_nacimientos_dataframe,
    get_inseminacion_table_name,
    load_inseminacion_dataframe,
    load_nacimientos_dataframe,
    normalize_header_name,
    read_sql_query_compat,
)

# Censura para tasa (días desde IA hasta fecha de corte)
DIAS_CENSURA_TASA = 130
# Semanas con n de censura menor a este umbral se marcan muestra insuficiente
N_MIN_CENSURA = 8
# Diferencia principal vs sensibilidad (p.p.) a partir de la cual se alerta fragilidad de matching
UMBRAL_DIFERENCIA_FRAGIL_PP = 15
# Minimo de semanas con tasa valida y muestra suficiente para estimar percentil 10 historico
MIN_SEMANAS_PARA_P10 = 10
# Minimo de semanas validas en la serie para calcular desvios vs mediana / media movil
MIN_SEMANAS_CONTEXTO_DESVIO = 10
# Semanas validas previas requeridas para la media movil (misma definicion de "valida": n_censura >= N_MIN)
ROLL_SEMANAS_VALIDAS_PREVIAS = 12

# Analisis operativo (analizar_semanas_criticas): umbral de rescate relativo para texto y meta
PCT_RESCATE_OPERATIVO_ALTO = 30.0
# Auditoria: fraccion de IA censuradas sin parto en ningun modo que dispara observacion
FRACCION_SIN_MATCH_ALTA = 0.30

RESUMEN_AUDITORIA_SEMANA_KEYS = [
    "semana_ia_iso",
    "n_ia_total_con_fecha_oficial",
    "n_ia_analizables",
    "n_ia_censura",
    "n_ia_con_parto_principal",
    "n_ia_con_parto_sensibilidad",
    "tasa_preniez_principal_pct",
    "tasa_preniez_sensibilidad_pct",
    "diferencia_pp",
    "estado_interpretacion",
    "banderas_activas",
    "matching_fragilidad_nivel",
    "n_rescatados_solo_sensibilidad",
    "pct_rescatados_sobre_censura",
    "lectura_diagnostica",
]

# Columnas minimas sugeridas para vista web (auditoria semanal); el helper puede proyectar solo estas.
COLUMNAS_WEB_AUDITORIA_PRINCIPAL: tuple[str, ...] = (
    "ia_identificador",
    "madre",
    "fecha_ia_oficial",
    "fecha_parto_match_principal",
    "dias_parto_minus_ia",
    "fuente_grupo",
)
COLUMNAS_WEB_AUDITORIA_RESCATADAS: tuple[str, ...] = (
    "ia_identificador",
    "madre",
    "fecha_ia_oficial",
    "fecha_parto_match_sensibilidad",
    "dias_parto_minus_ia",
    "motivo",
    "fuente_grupo",
)
COLUMNAS_WEB_AUDITORIA_SIN_MATCH: tuple[str, ...] = (
    "ia_identificador",
    "madre",
    "fecha_ia_oficial",
    "motivo",
    "fuente_grupo",
)
COLUMNAS_WEB_AUDITORIA_PENDIENTES: tuple[str, ...] = (
    "ia_identificador",
    "madre",
    "fecha_ia_oficial",
    "dias_desde_ia",
    "dias_restantes_censura",
    "parto_casado_principal",
    "fuente_grupo",
)

# Columnas del resumen para dashboard / validacion manual (no forman parte de la tabla KPI base)
CRITICAS_RESUMEN_COLUMNAS = [
    "semana_ia_iso",
    "n_ia_censura",
    "tasa_preniez_principal_pct",
    "tasa_preniez_sensibilidad_pct",
    "diferencia_pp",
    "estado_interpretacion",
    "banderas_activas",
    "matching_fragilidad_nivel",
    "n_rescatados_solo_sensibilidad",
    "pct_rescatados_sobre_censura",
    "lectura_diagnostica",
    "interpretacion_operativa",
]


def _as_date(d: Any) -> Optional[date]:
    if d is None or (isinstance(d, float) and pd.isna(d)):
        return None
    if isinstance(d, datetime):
        return d.date()
    if isinstance(d, date):
        return d
    if isinstance(d, pd.Timestamp):
        return d.date()
    return None


def _buscar_parto_en_ventana(
    fechas_parto: list[date],
    j_inicio: int,
    ia_d: date,
    vmin: int,
    vmax: int,
) -> tuple[Optional[date], int]:
    """fechas_parto ordenadas ascendente; devuelve (fecha parto o None, siguiente índice j)."""
    win_min = ia_d + timedelta(days=vmin)
    win_max = ia_d + timedelta(days=vmax)
    j = j_inicio
    while j < len(fechas_parto):
        p = fechas_parto[j]
        if p < win_min:
            j += 1
            continue
        if p <= win_max:
            return p, j + 1
        break
    return None, j_inicio


def match_ia_parto_normalizado(
    df_ia: pd.DataFrame,
    df_nac: pd.DataFrame,
    modo: Literal["principal", "sensibilidad"],
) -> pd.DataFrame:
    """
    Añade columnas (solo sobre filas ya filtradas con madre_key y fecha_ia_oficial):
      - parto_casado_fecha: date o NaT
      - parto_casado: bool

    df_ia debe incluir: madre_key, fecha_ia_oficial.
    df_nac debe incluir: madre_key, fecha_parto_oficial.
    """
    out = df_ia.copy()
    out["parto_casado_fecha"] = pd.NaT
    out["parto_casado"] = False

    v_strict = VENTANA_ESTRICTA
    v_wide = VENTANA_AMPLIA
    only_strict = modo == "principal"

    dn = df_nac.dropna(subset=["madre_key", "fecha_parto_oficial"]).copy()
    dn["fecha_parto_oficial"] = dn["fecha_parto_oficial"].map(_as_date)
    dn = dn.dropna(subset=["fecha_parto_oficial"])

    for mk, ia_g in out.dropna(subset=["madre_key", "fecha_ia_oficial"]).groupby("madre_key"):
        ia_ord = ia_g.sort_values("fecha_ia_oficial")
        nac_mk = dn[dn["madre_key"] == mk].sort_values("fecha_parto_oficial")
        fechas = [d for d in nac_mk["fecha_parto_oficial"].tolist() if d is not None]
        j = 0
        for idx in ia_ord.index:
            ia_d = _as_date(ia_ord.at[idx, "fecha_ia_oficial"])
            if not ia_d:
                continue
            parto_m, j_tmp = _buscar_parto_en_ventana(fechas, j, ia_d, v_strict[0], v_strict[1])
            if parto_m is None and not only_strict:
                parto_m, j_tmp = _buscar_parto_en_ventana(fechas, j, ia_d, v_wide[0], v_wide[1])
            if parto_m is not None:
                j = j_tmp
                out.at[idx, "parto_casado_fecha"] = pd.Timestamp(parto_m)
                out.at[idx, "parto_casado"] = True

    return out


def _semana_iso_from_date(d: Any) -> Optional[str]:
    dd = _as_date(d)
    if not dd:
        return None
    y, w, _ = dd.isocalendar()
    return f"{y}-W{w:02d}"


@dataclass
class TasaPreniezSemanalResult:
    """Resultado del cálculo (un modo: principal o sensibilidad)."""

    modo: str
    exclusiones: dict[str, Any]
    semanal: pd.DataFrame
    ia_enriquecida: pd.DataFrame = field(repr=False)


@dataclass
class TasaPreniezSemanalComparativaResult:
    """Tabla semanal principal + sensibilidad, banderas y lectura conservadora (sin cambiar la logica base)."""

    tabla: pd.DataFrame
    meta: dict[str, Any]
    exclusiones: dict[str, Any]


def calcular_tasa_preniez_semanal(
    conn: Any,
    fecha_corte: Optional[date | datetime | pd.Timestamp] = None,
    modo: Literal["principal", "sensibilidad"] = "principal",
) -> TasaPreniezSemanalResult:
    """
    Carga IA y nacimientos, enriquece con repro_normalization, aplica exclusiones,
    matchea partos y agrega por semana ISO de fecha_ia_oficial.

    Args:
        conn: conexión PostgreSQL (psycopg2).
        fecha_corte: día de referencia para censura (default: hoy UTC normalizado).
        modo: 'principal' → solo 112–117 d; 'sensibilidad' → 112–117 y si no hay, 110–130 d.
    """
    if fecha_corte is None:
        hoy = pd.Timestamp.now().normalize()
    else:
        hoy = pd.Timestamp(fecha_corte).normalize()
    hoy_d = hoy.date()

    raw_ia = load_inseminacion_dataframe(conn)
    raw_nac = load_nacimientos_dataframe(conn)

    n_carga_ia = len(raw_ia)
    n_carga_nac = len(raw_nac)

    df_ia = enrich_inseminacion_dataframe(raw_ia)
    df_nac = enrich_nacimientos_dataframe(raw_nac)

    n_sin_fecha_oficial = int(df_ia["fecha_ia_oficial"].isna().sum())
    n_sin_madre_key = int(df_ia["madre_key"].isna().sum())
    n_con_fecha_y_madre = int(
        (df_ia["fecha_ia_oficial"].notna() & df_ia["madre_key"].notna()).sum()
    )

    elegibles_match = df_ia[
        df_ia["fecha_ia_oficial"].notna() & df_ia["madre_key"].notna()
    ].copy()
    elegibles_match["fecha_ia_oficial"] = pd.to_datetime(elegibles_match["fecha_ia_oficial"])

    df_matched = match_ia_parto_normalizado(elegibles_match, df_nac, modo=modo)

    df_matched["semana_ia_iso"] = df_matched["fecha_ia_oficial"].map(_semana_iso_from_date)
    df_matched["dias_desde_ia"] = (
        hoy.normalize() - pd.to_datetime(df_matched["fecha_ia_oficial"]).dt.normalize()
    ).dt.days
    df_matched["en_denominador_tasa"] = df_matched["dias_desde_ia"] >= DIAS_CENSURA_TASA
    if "ia_reconstruida" in df_matched.columns:
        recon = df_matched["ia_reconstruida"].fillna(False).astype(bool)
        df_matched.loc[recon, "en_denominador_tasa"] = False

    # --- Totales por semana (sobre IA con fecha oficial, para reportar total vs analizables) ---
    con_fecha = df_ia[df_ia["fecha_ia_oficial"].notna()].copy()
    con_fecha["fecha_ia_oficial"] = pd.to_datetime(con_fecha["fecha_ia_oficial"])
    con_fecha["semana_ia_iso"] = con_fecha["fecha_ia_oficial"].map(_semana_iso_from_date)

    semanas = sorted(df_matched["semana_ia_iso"].dropna().unique().tolist())
    semanas_tot = sorted(con_fecha["semana_ia_iso"].dropna().unique().tolist())
    todas = sorted(set(semanas) | set(semanas_tot))
    rows = []
    for sem in todas:
        tot = con_fecha[con_fecha["semana_ia_iso"] == sem]
        sub = df_matched[df_matched["semana_ia_iso"] == sem]
        n_ia_total = len(tot)
        n_ia_analizables = len(sub)
        cens = sub[sub["en_denominador_tasa"]]
        n_censura = len(cens)
        n_parto = int(cens["parto_casado"].sum())
        tasa = (n_parto / n_censura * 100.0) if n_censura > 0 else np.nan
        rows.append(
            {
                "semana_iso_ia": sem,
                "n_ia_total_con_fecha_oficial": n_ia_total,
                "n_ia_analizables": n_ia_analizables,
                "n_ia_censura": n_censura,
                "n_ia_con_parto_casado": n_parto,
                "tasa_preniez_pct": round(tasa, 2) if tasa == tasa else np.nan,
                "muestra_insuficiente": n_censura < N_MIN_CENSURA,
            }
        )

    semanal = pd.DataFrame(rows)
    if not semanal.empty:
        semanal = semanal.sort_values("semana_iso_ia", kind="mergesort").reset_index(drop=True)

    exclusiones = {
        "fecha_corte": str(hoy_d),
        "modo_matching": modo,
        "ventana_principal_dias": list(VENTANA_ESTRICTA),
        "ventana_sensibilidad_dias": list(VENTANA_AMPLIA) if modo == "sensibilidad" else None,
        "dias_censura_denominador": DIAS_CENSURA_TASA,
        "n_min_censura_umbral": N_MIN_CENSURA,
        "n_filas_ia_carga": n_carga_ia,
        "n_filas_nacimientos_carga": n_carga_nac,
        "n_ia_sin_fecha_oficial": n_sin_fecha_oficial,
        "n_ia_sin_madre_key": n_sin_madre_key,
        "n_ia_con_fecha_y_madre_key": n_con_fecha_y_madre,
        "n_ia_excluidas_del_matching": int(n_carga_ia - len(elegibles_match)),
        "nota": "Solo filas con fecha_ia_oficial y madre_key entran al matching y al n_ia_analizables.",
    }

    return TasaPreniezSemanalResult(
        modo=modo,
        exclusiones=exclusiones,
        semanal=semanal,
        ia_enriquecida=df_matched,
    )


def _percentil_10_serie(s: pd.Series) -> Optional[float]:
    s = s.dropna()
    if len(s) < MIN_SEMANAS_PARA_P10:
        return None
    return float(np.percentile(s.astype(float), 10))


def _matching_fragilidad_nivel(diferencia_pp: Any) -> Any:
    """
    Etiqueta de magnitud del gap entre modos (solo |diferencia_pp|).
    No sustituye alerta_matching_fragil.
    No implica interpretabilidad estadistica: con muestra baja (n_ia_censura < N_MIN_CENSURA)
    el nivel puede mostrar 'moderada'/'alta' por azar o ruido; usar siempre flag_muestra_baja
    y estado_interpretacion antes de conclusiones.
    """
    if diferencia_pp is None or (isinstance(diferencia_pp, float) and np.isnan(diferencia_pp)):
        return pd.NA
    try:
        a = abs(float(diferencia_pp))
    except (TypeError, ValueError):
        return pd.NA
    if a < UMBRAL_DIFERENCIA_FRAGIL_PP:
        return "sin_fragilidad"
    if a < 25:
        return "moderada"
    return "alta"


def _alinear_ia_principal_sensibilidad(
    r_p: TasaPreniezSemanalResult, r_s: TasaPreniezSemanalResult
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Misma cohorte de filas para trazabilidad rescate (indice alineado)."""
    ip = r_p.ia_enriquecida.sort_index()
    isc = r_s.ia_enriquecida.sort_index()
    common = ip.index.intersection(isc.index)
    return ip.loc[common], isc.loc[common]


def _rescate_stats_por_semana(ip: pd.DataFrame, isc: pd.DataFrame) -> pd.DataFrame:
    """
    Casos 'rescatados': en denominador, parto en sensibilidad y no en principal.
    dias_* = parto fecha (sens) - fecha_ia_oficial (solo filas rescatadas).
    pct_* se completa en la tabla semanal (requiere n_ia_censura).
    """
    cens = ip["en_denominador_tasa"].astype(bool)
    rescued = cens & isc["parto_casado"].astype(bool) & (~ip["parto_casado"].astype(bool))
    if not rescued.any():
        return pd.DataFrame(
            columns=[
                "semana_ia_iso",
                "n_rescatados_solo_sensibilidad",
                "dias_parto_minus_ia_promedio_rescatados",
                "dias_parto_minus_ia_min_rescatados",
                "dias_parto_minus_ia_max_rescatados",
            ]
        )

    dias = (
        pd.to_datetime(isc.loc[rescued, "parto_casado_fecha"], errors="coerce")
        - pd.to_datetime(ip.loc[rescued, "fecha_ia_oficial"], errors="coerce")
    ).dt.days

    tmp = pd.DataFrame(
        {
            "semana_ia_iso": ip.loc[rescued, "semana_ia_iso"].values,
            "dias": dias.values,
        }
    ).dropna(subset=["semana_ia_iso"])
    tmp = tmp.dropna(subset=["dias"])
    if tmp.empty:
        return pd.DataFrame(
            columns=[
                "semana_ia_iso",
                "n_rescatados_solo_sensibilidad",
                "dias_parto_minus_ia_promedio_rescatados",
                "dias_parto_minus_ia_min_rescatados",
                "dias_parto_minus_ia_max_rescatados",
            ]
        )

    out = (
        tmp.groupby("semana_ia_iso", sort=False)
        .agg(
            n_rescatados_solo_sensibilidad=("dias", "count"),
            dias_parto_minus_ia_promedio_rescatados=("dias", "mean"),
            dias_parto_minus_ia_min_rescatados=("dias", "min"),
            dias_parto_minus_ia_max_rescatados=("dias", "max"),
        )
        .reset_index()
    )
    return out


def _banderas_y_estado_row(
    n_censura: int,
    diferencia_pp: Any,
    alerta_semana_extrema: bool,
) -> tuple[str, list[str]]:
    """
    estado_interpretacion + lista de claves de bandera (sin duplicar logica de alerta_* booleanas).
    """
    if n_censura < N_MIN_CENSURA:
        return "no_interpretable", ["muestra_baja"]

    flags: list[str] = []
    if (
        diferencia_pp == diferencia_pp
        and abs(float(diferencia_pp)) >= UMBRAL_DIFERENCIA_FRAGIL_PP
    ):
        flags.append("matching_fragil")
    if alerta_semana_extrema:
        flags.append("semana_extrema")
    return "interpretable", flags


def _lectura_diagnostica_desde_banderas(
    estado: str, alerta_matching_fragil: bool, alerta_semana_extrema: bool
) -> str:
    """
    Texto NO concluyente; combina banderas interpretables (matching / extrema),
    alineadas con alerta_matching_fragil y alerta_semana_extrema.
    """
    if estado == "no_interpretable":
        return "no interpretable por muestra baja"

    parts: list[str] = []
    if alerta_matching_fragil:
        parts.append("resultado sensible a la ventana de matching")
    if alerta_semana_extrema:
        parts.append("semana inusualmente baja vs histórico")
    if not parts:
        return "comportamiento dentro de rango"
    return " | ".join(parts)


def _aplicar_desvios_contexto(tab: pd.DataFrame) -> pd.DataFrame:
    """
    desvio_vs_mediana_pp y desvio_vs_media_12s_pp (tasa principal vs referencias).
    Requiere >= MIN_SEMANAS_CONTEXTO_DESVIO semanas con muestra valida en total; si no, todo NaN.
    Media movil: ultimas ROLL_SEMANAS_VALIDAS_PREVIAS filas *previas* con muestra valida
    (orden cronologico semana_ia_iso).
    """
    t = tab.sort_values("semana_ia_iso", kind="mergesort").reset_index(drop=True)
    valid = (t["n_ia_censura"] >= N_MIN_CENSURA) & t["tasa_preniez_principal_pct"].notna()
    n_valid = int(valid.sum())
    if n_valid < MIN_SEMANAS_CONTEXTO_DESVIO:
        t["desvio_vs_mediana_pp"] = np.nan
        t["desvio_vs_media_12s_pp"] = np.nan
        return t

    med = float(t.loc[valid, "tasa_preniez_principal_pct"].median())
    t["desvio_vs_mediana_pp"] = np.where(
        valid, (t["tasa_preniez_principal_pct"].astype(float) - med), np.nan
    )

    media_12_col: list[float] = []
    sems = t["semana_ia_iso"].tolist()
    for i in range(len(t)):
        if not valid.iloc[i]:
            media_12_col.append(np.nan)
            continue
        sem_actual = sems[i]
        prev_valid = t.loc[valid & (t["semana_ia_iso"] < sem_actual)]
        tail = prev_valid.tail(ROLL_SEMANAS_VALIDAS_PREVIAS)
        if len(tail) < ROLL_SEMANAS_VALIDAS_PREVIAS:
            media_12_col.append(np.nan)
        else:
            m12 = float(tail["tasa_preniez_principal_pct"].mean())
            media_12_col.append(float(t.iloc[i]["tasa_preniez_principal_pct"]) - m12)
    t["desvio_vs_media_12s_pp"] = np.round(media_12_col, 2)
    t["desvio_vs_mediana_pp"] = np.round(t["desvio_vs_mediana_pp"], 2)
    return t


def _collect_warnings_comparativa(tab: pd.DataFrame) -> list[str]:
    """
    Validaciones ligeras post-tabla (no alteran datos). Avisos acumulados en meta['warnings'].
    """
    w: list[str] = []
    if tab.empty:
        return w

    if "alerta_muestra_baja" in tab.columns and "flag_muestra_baja" in tab.columns:
        if not tab["alerta_muestra_baja"].equals(tab["flag_muestra_baja"]):
            w.append("flag_muestra_baja no coincide con alerta_muestra_baja")
    if "alerta_matching_fragil" in tab.columns and "flag_matching_fragil" in tab.columns:
        if not tab["alerta_matching_fragil"].equals(tab["flag_matching_fragil"]):
            w.append("flag_matching_fragil no coincide con alerta_matching_fragil")
    if "alerta_semana_extrema" in tab.columns and "flag_semana_extrema" in tab.columns:
        if not tab["alerta_semana_extrema"].equals(tab["flag_semana_extrema"]):
            w.append("flag_semana_extrema no coincide con alerta_semana_extrema")

    if "banderas_activas" in tab.columns and all(
        c in tab.columns for c in ("flag_muestra_baja", "flag_matching_fragil", "flag_semana_extrema")
    ):
        inc = False
        for _, row in tab.iterrows():
            toks = {
                x.strip()
                for x in str(row.get("banderas_activas") or "").split("|")
                if x.strip()
            }
            if ("muestra_baja" in toks) != bool(row["flag_muestra_baja"]):
                inc = True
                break
            if ("matching_fragil" in toks) != bool(row["flag_matching_fragil"]):
                inc = True
                break
            if ("semana_extrema" in toks) != bool(row["flag_semana_extrema"]):
                inc = True
                break
        if inc:
            w.append("banderas_activas no alineada con flag_* (muestra_baja / matching_fragil / semana_extrema)")

    bad_ns = tab["n_rescatados_solo_sensibilidad"] > tab["n_ia_censura"]
    if bad_ns.any():
        n = int(bad_ns.sum())
        w.append(f"n_rescatados_solo_sensibilidad > n_ia_censura en {n} fila(s)")

    ok_cens = tab["n_ia_censura"] > 0
    if ok_cens.any():
        exp = (
            tab.loc[ok_cens, "n_rescatados_solo_sensibilidad"].astype(float)
            / tab.loc[ok_cens, "n_ia_censura"].astype(float)
            * 100.0
        ).round(2)
        got = tab.loc[ok_cens, "pct_rescatados_sobre_censura"].astype(float)
        both = exp.notna() & got.notna()
        if both.any() and not np.allclose(
            exp.loc[both].values, got.loc[both].values, rtol=0, atol=0.015
        ):
            w.append(
                "pct_rescatados_sobre_censura difiere del cociente recalculado (>0.015 pp) en al menos una fila"
            )

    delta = tab["n_ia_con_parto_sensibilidad"] - tab["n_ia_con_parto_principal"]
    if (delta < tab["n_rescatados_solo_sensibilidad"]).any():
        w.append(
            "n_ia_con_parto_sensibilidad - principal < n_rescatados_solo_sensibilidad en alguna semana"
        )

    has_r = tab["n_rescatados_solo_sensibilidad"] > 0
    if has_r.any():
        for _, r in tab.loc[has_r].iterrows():
            sem = r.get("semana_ia_iso", "?")
            mn = r["dias_parto_minus_ia_min_rescatados"]
            mx = r["dias_parto_minus_ia_max_rescatados"]
            pr = r["dias_parto_minus_ia_promedio_rescatados"]
            if pd.isna(mn) or pd.isna(mx) or pd.isna(pr):
                w.append(f"dias rescatados con NaN pese a n_rescatados>0 ({sem})")
                continue
            if float(mn) > float(mx):
                w.append(f"dias_parto_minus_ia_min > max en {sem}")
            if float(pr) < float(mn) - 1e-6 or float(pr) > float(mx) + 1e-6:
                w.append(f"dias_parto_minus_ia_promedio fuera de [min,max] en {sem}")
    return w


def calcular_tasa_preniez_semanal_comparativa(
    conn: Any,
    fecha_corte: Optional[date | datetime | pd.Timestamp] = None,
) -> TasaPreniezSemanalComparativaResult:
    """
    Ejecuta dos veces el mismo pipeline base (principal y sensibilidad), fusiona la tabla
    semanal y añade banderas + lectura_diagnostica sin modificar ventanas ni censura.

    Columnas de salida alineadas al contrato AgriCerdos (KPI interpretable).
    """
    r_p = calcular_tasa_preniez_semanal(conn, fecha_corte=fecha_corte, modo="principal")
    r_s = calcular_tasa_preniez_semanal(conn, fecha_corte=fecha_corte, modo="sensibilidad")

    p = r_p.semanal.rename(
        columns={
            "semana_iso_ia": "semana_ia_iso",
            "n_ia_con_parto_casado": "n_ia_con_parto_principal",
            "tasa_preniez_pct": "tasa_preniez_principal_pct",
        }
    )
    s_full = r_s.semanal.rename(
        columns={
            "semana_iso_ia": "semana_ia_iso",
            "n_ia_con_parto_casado": "n_ia_con_parto_sensibilidad",
            "tasa_preniez_pct": "tasa_preniez_sensibilidad_pct",
        }
    )
    s_keep = s_full[
        ["semana_ia_iso", "n_ia_con_parto_sensibilidad", "tasa_preniez_sensibilidad_pct"]
    ]

    tab = p.merge(s_keep, on="semana_ia_iso", how="inner", validate="one_to_one")

    tab["diferencia_pp"] = tab["tasa_preniez_sensibilidad_pct"] - tab["tasa_preniez_principal_pct"]
    tab["diferencia_pp"] = tab["diferencia_pp"].round(2)
    tab["matching_gap_pp"] = tab["diferencia_pp"]
    # Ver docstring _matching_fragilidad_nivel: solo magnitud de gap, no validez estadistica si muestra baja.
    tab["matching_fragilidad_nivel"] = tab["diferencia_pp"].apply(_matching_fragilidad_nivel)

    tab["alerta_muestra_baja"] = tab["n_ia_censura"] < N_MIN_CENSURA
    tab["alerta_matching_fragil"] = (
        (tab["n_ia_censura"] >= N_MIN_CENSURA)
        & tab["diferencia_pp"].notna()
        & (tab["diferencia_pp"].abs() >= UMBRAL_DIFERENCIA_FRAGIL_PP)
    )

    mask_suf = (tab["n_ia_censura"] >= N_MIN_CENSURA) & tab["muestra_insuficiente"].eq(False)
    sub_p = tab.loc[mask_suf, "tasa_preniez_principal_pct"]
    sub_s = tab.loc[mask_suf, "tasa_preniez_sensibilidad_pct"]
    p10_p = _percentil_10_serie(sub_p)
    p10_s = _percentil_10_serie(sub_s)

    def _extrema(row: pd.Series) -> bool:
        if row["n_ia_censura"] < N_MIN_CENSURA or row["muestra_insuficiente"]:
            return False
        tp = row["tasa_preniez_principal_pct"]
        ts = row["tasa_preniez_sensibilidad_pct"]
        abajo_p = p10_p is not None and tp == tp and float(tp) < p10_p
        abajo_s = p10_s is not None and ts == ts and float(ts) < p10_s
        return bool(abajo_p or abajo_s)

    tab["alerta_semana_extrema"] = tab.apply(lambda r: _extrema(r), axis=1)

    # Aliases explicitos (mismas reglas que alerta_* y banderas_activas).
    tab["flag_muestra_baja"] = tab["alerta_muestra_baja"].astype(bool)
    tab["flag_matching_fragil"] = tab["alerta_matching_fragil"].astype(bool)
    tab["flag_semana_extrema"] = tab["alerta_semana_extrema"].astype(bool)

    ip, isc = _alinear_ia_principal_sensibilidad(r_p, r_s)
    resc = _rescate_stats_por_semana(ip, isc)
    tab = tab.merge(resc, on="semana_ia_iso", how="left")
    tab["n_rescatados_solo_sensibilidad"] = (
        tab["n_rescatados_solo_sensibilidad"].fillna(0).astype(int)
    )
    tab["pct_rescatados_sobre_censura"] = np.where(
        tab["n_ia_censura"] > 0,
        (tab["n_rescatados_solo_sensibilidad"] / tab["n_ia_censura"] * 100.0).round(2),
        np.nan,
    )
    zresc = tab["n_rescatados_solo_sensibilidad"] == 0
    for col in (
        "dias_parto_minus_ia_promedio_rescatados",
        "dias_parto_minus_ia_min_rescatados",
        "dias_parto_minus_ia_max_rescatados",
    ):
        if col in tab.columns:
            tab.loc[zresc, col] = np.nan

    tab = _aplicar_desvios_contexto(tab)

    def _fila_diagnostico(row: pd.Series) -> tuple[str, str, str]:
        try:
            nc = int(row["n_ia_censura"])
        except (TypeError, ValueError):
            nc = 0
        est, flags = _banderas_y_estado_row(
            nc, row["diferencia_pp"], bool(row["alerta_semana_extrema"])
        )
        banderas_str = " | ".join(flags)
        lectura = _lectura_diagnostica_desde_banderas(
            est,
            bool(row["alerta_matching_fragil"]),
            bool(row["alerta_semana_extrema"]),
        )
        return est, banderas_str, lectura

    diag = tab.apply(_fila_diagnostico, axis=1, result_type="expand")
    tab["estado_interpretacion"] = diag[0]
    tab["banderas_activas"] = diag[1]
    tab["lectura_diagnostica"] = diag[2]

    orden = [
        "semana_ia_iso",
        "n_ia_total_con_fecha_oficial",
        "n_ia_analizables",
        "n_ia_censura",
        "n_ia_con_parto_principal",
        "tasa_preniez_principal_pct",
        "n_ia_con_parto_sensibilidad",
        "tasa_preniez_sensibilidad_pct",
        "diferencia_pp",
        "matching_gap_pp",
        "matching_fragilidad_nivel",
        "n_rescatados_solo_sensibilidad",
        "pct_rescatados_sobre_censura",
        "dias_parto_minus_ia_promedio_rescatados",
        "dias_parto_minus_ia_min_rescatados",
        "dias_parto_minus_ia_max_rescatados",
        "desvio_vs_mediana_pp",
        "desvio_vs_media_12s_pp",
        "muestra_insuficiente",
        "estado_interpretacion",
        "banderas_activas",
        "flag_muestra_baja",
        "flag_matching_fragil",
        "flag_semana_extrema",
        "alerta_muestra_baja",
        "alerta_matching_fragil",
        "alerta_semana_extrema",
        "lectura_diagnostica",
    ]
    tab = tab[[c for c in orden if c in tab.columns]].sort_values(
        "semana_ia_iso", kind="mergesort"
    ).reset_index(drop=True)

    warnings_list = _collect_warnings_comparativa(tab)

    meta = {
        "umbral_muestra_censura": N_MIN_CENSURA,
        "umbral_diferencia_fragil_pp": UMBRAL_DIFERENCIA_FRAGIL_PP,
        "matching_fragilidad_niveles": {
            "sin_fragilidad": f"|diferencia_pp| < {UMBRAL_DIFERENCIA_FRAGIL_PP}",
            "moderada": f"{UMBRAL_DIFERENCIA_FRAGIL_PP} <= |diferencia_pp| < 25",
            "alta": "|diferencia_pp| >= 25",
        },
        "matching_fragilidad_nivel_semantica": (
            "Solo clasifica la magnitud de |diferencia_pp| (matching_gap_pp). "
            "No indica significancia estadistica; con muestra baja el nivel puede ser engañoso."
        ),
        "nota_matching_fragil": "alerta_matching_fragil solo si n_ia_censura >= umbral y |diferencia_pp| >= umbral.",
        "min_semanas_para_p10": MIN_SEMANAS_PARA_P10,
        "min_semanas_contexto_desvios": MIN_SEMANAS_CONTEXTO_DESVIO,
        "roll_semanas_validas_previas_media": ROLL_SEMANAS_VALIDAS_PREVIAS,
        "desvio_vs_media_12s_pp_calculo": (
            "NO son 12 semanas calendario consecutivas. "
            "Para cada semana S (orden lexicografico semana_ia_iso = ISO ano-semana): "
            "se toman las ultimas N=" + str(ROLL_SEMANAS_VALIDAS_PREVIAS) + " semanas ESTRICTAMENTE anteriores a S "
            "que cumplan 'valida': n_ia_censura >= " + str(N_MIN_CENSURA) + " y tasa_preniez_principal_pct no NaN; "
            "se promedia la tasa principal de esas filas; desvio_vs_media_12s_pp = tasa actual - esa media. "
            "Si hay menos de N semanas validas previas o menos de " + str(MIN_SEMANAS_CONTEXTO_DESVIO) + " validas en toda la tabla, la celda queda NaN."
        ),
        "p10_historico_tasa_principal_pct": p10_p,
        "p10_historico_tasa_sensibilidad_pct": p10_s,
        "n_semanas_base_p10_principal": int(sub_p.notna().sum()),
        "n_semanas_base_p10_sensibilidad": int(sub_s.notna().sum()),
        "nota_p10": "Percentil 10 calculado solo sobre semanas con n_ia_censura >= umbral y tasa no NaN; "
        "misma tabla ( puede incluir la semana evaluada ).",
        "nota_desvios": "desvio_* en puntos porcentuales vs mediana global de la serie (validas) y vs "
        f"media de las {ROLL_SEMANAS_VALIDAS_PREVIAS} semanas validas previas; requiere "
        f">= {MIN_SEMANAS_CONTEXTO_DESVIO} semanas validas en total.",
        "nota_rescate": "Metricas rescate solo IA censuradas con parto en sensibilidad y no en principal.",
        "warnings": warnings_list,
    }

    ex = dict(r_p.exclusiones)
    ex["comparativa"] = {
        "modo_sensibilidad_computado": True,
        "ventana_sensibilidad_dias": list(VENTANA_AMPLIA),
    }

    return TasaPreniezSemanalComparativaResult(tabla=tab, meta=meta, exclusiones=ex)


def _banderas_tokens_desde_celda(s: Any) -> set[str]:
    return {x.strip() for x in str(s or "").split("|") if x.strip()}


def _matching_fragil_en_fila(row: pd.Series) -> bool:
    if "flag_matching_fragil" in row.index:
        return bool(row["flag_matching_fragil"])
    return "matching_fragil" in _banderas_tokens_desde_celda(row.get("banderas_activas"))


def _semana_extrema_en_fila(row: pd.Series) -> bool:
    if "flag_semana_extrema" in row.index:
        return bool(row["flag_semana_extrema"])
    return "semana_extrema" in _banderas_tokens_desde_celda(row.get("banderas_activas"))


def _pct_rescate_alto_en_fila(
    row: pd.Series, umbral: float = PCT_RESCATE_OPERATIVO_ALTO
) -> bool:
    try:
        nc = int(row.get("n_ia_censura", 0) or 0)
    except (TypeError, ValueError):
        nc = 0
    if nc <= 0:
        return False
    p = row.get("pct_rescatados_sobre_censura")
    if p is None or (isinstance(p, float) and pd.isna(p)):
        return False
    try:
        return float(p) > umbral
    except (TypeError, ValueError):
        return False


def _interpretacion_operativa_desde_fila(row: pd.Series) -> str:
    """
    Texto operativo para analisis (no reemplaza lectura_diagnostica del KPI).

    Orden de mensajes si varios aplican: > muestra baja > matching > extrema > rescate alto.
    """
    partes: list[str] = []
    if row.get("estado_interpretacion") == "no_interpretable":
        partes.append("Semana no confiable por baja cantidad de datos")
    if _matching_fragil_en_fila(row):
        partes.append(
            "El resultado depende fuertemente de la ventana de matching, revisar consistencia de fechas"
        )
    if _semana_extrema_en_fila(row):
        partes.append(
            "Semana con desempeño anormalmente bajo respecto del histórico"
        )
    if _pct_rescate_alto_en_fila(row):
        partes.append(
            "Muchos casos dependen de matching extendido, posible problema de registro o definición de ventana"
        )
    if not partes:
        return "Semana dentro de comportamiento esperado"
    return " | ".join(partes)


def _semana_con_alerta_operativa(tab: pd.DataFrame) -> pd.Series:
    """True si la fila amerita revision operativa (coherente con interpretacion_operativa)."""
    if tab.empty:
        return pd.Series(dtype=bool)
    s = pd.Series(False, index=tab.index)
    if "estado_interpretacion" in tab.columns:
        s = s | tab["estado_interpretacion"].eq("no_interpretable")
    if "flag_matching_fragil" in tab.columns:
        s = s | tab["flag_matching_fragil"].astype(bool)
    elif "alerta_matching_fragil" in tab.columns:
        s = s | tab["alerta_matching_fragil"].astype(bool)
    elif "banderas_activas" in tab.columns:
        s = s | (
            tab["banderas_activas"]
            .fillna("")
            .astype(str)
            .str.contains("matching_fragil", regex=False)
        )
    if "flag_semana_extrema" in tab.columns:
        s = s | tab["flag_semana_extrema"].astype(bool)
    elif "alerta_semana_extrema" in tab.columns:
        s = s | tab["alerta_semana_extrema"].astype(bool)
    elif "banderas_activas" in tab.columns:
        s = s | (
            tab["banderas_activas"]
            .fillna("")
            .astype(str)
            .str.contains("semana_extrema", regex=False)
        )
    if "pct_rescatados_sobre_censura" in tab.columns and "n_ia_censura" in tab.columns:
        p = pd.to_numeric(tab["pct_rescatados_sobre_censura"], errors="coerce")
        s = s | (
            (p > PCT_RESCATE_OPERATIVO_ALTO)
            & tab["n_ia_censura"].astype(float).gt(0)
        )
    return s


def _top_peores_tasas(tab: pd.DataFrame, top_n: int) -> pd.DataFrame:
    """Semanas con menor tasa principal entre filas con tasa definida."""
    if tab.empty or top_n <= 0:
        return tab.iloc[0:0].copy()
    base = tab[tab["tasa_preniez_principal_pct"].notna()].copy()
    if base.empty:
        return base
    return base.sort_values(
        "tasa_preniez_principal_pct", ascending=True, kind="mergesort"
    ).head(top_n)


def _top_mayor_gap(tab: pd.DataFrame, top_n: int) -> pd.DataFrame:
    """Mayor |diferencia_pp| (solo filas con diferencia no NaN)."""
    if tab.empty or top_n <= 0:
        return tab.iloc[0:0].copy()
    base = tab[tab["diferencia_pp"].notna()].copy()
    if base.empty:
        return base
    base = base.assign(_abs_gap=base["diferencia_pp"].abs())
    out = base.sort_values("_abs_gap", ascending=False, kind="mergesort").head(top_n)
    return out.drop(columns=["_abs_gap"])


def _top_mayor_rescate_relativo(tab: pd.DataFrame, top_n: int) -> pd.DataFrame:
    """Mayor pct_rescatados_sobre_censura con n_ia_censura > 0."""
    if tab.empty or top_n <= 0:
        return tab.iloc[0:0].copy()
    base = tab[tab["n_ia_censura"].astype(float) > 0].copy()
    if base.empty:
        return base
    return base.sort_values(
        "pct_rescatados_sobre_censura",
        ascending=False,
        na_position="last",
        kind="mergesort",
    ).head(top_n)


def _dataframe_resumen_criticas(fragmento: pd.DataFrame) -> pd.DataFrame:
    """
    Columnas de resumen + interpretacion_operativa (solo en dataframes de analisis, no en KPI).
    """
    if fragmento.empty:
        return pd.DataFrame(columns=CRITICAS_RESUMEN_COLUMNAS)
    work = fragmento.copy()
    work["interpretacion_operativa"] = work.apply(_interpretacion_operativa_desde_fila, axis=1)
    for c in CRITICAS_RESUMEN_COLUMNAS:
        if c not in work.columns:
            work[c] = np.nan
    return work[CRITICAS_RESUMEN_COLUMNAS].copy().reset_index(drop=True)


def analizar_semanas_criticas_tasa_preniez(
    conn: Any,
    fecha_corte: Optional[date | datetime | pd.Timestamp] = None,
    top_n: int = 10,
) -> dict[str, Any]:
    """
    Validacion y ranking sobre una sola ejecucion de calcular_tasa_preniez_semanal_comparativa.

    Grupos devueltos:
    - peores_semanas: menor tasa_preniez_principal_pct (solo filas con tasa no NaN).
    - mayor_gap_matching: mayor abs(diferencia_pp) (solo diferencia no NaN).
    - mayor_rescate: mayor pct_rescatados_sobre_censura (solo n_ia_censura > 0).

    meta:
    - total_semanas: filas en la tabla comparativa.
    - semanas_validas: filas con n_ia_censura >= N_MIN_CENSURA.
    - porcentaje_semanas_con_alertas: %% de filas con no_interpretable, matching fragil,
      semana extrema (flags/banderas) o pct_rescatados > PCT_RESCATE_OPERATIVO_ALTO.

    Ejemplo::

        out = analizar_semanas_criticas_tasa_preniez(conn, top_n=10)
        exportar_validacion_tasa_preniez_excel(out, r"D:\\tmp\\revision_tasa_preniez.xlsx")

    """
    cmp = calcular_tasa_preniez_semanal_comparativa(conn, fecha_corte=fecha_corte)
    tab = cmp.tabla
    ntot = int(len(tab))
    nvalid = (
        int((tab["n_ia_censura"] >= N_MIN_CENSURA).sum())
        if ntot and "n_ia_censura" in tab.columns
        else 0
    )
    alertas = _semana_con_alerta_operativa(tab)
    pct_alert = (float(alertas.sum()) / ntot * 100.0) if ntot else 0.0

    df_a = _dataframe_resumen_criticas(_top_peores_tasas(tab, top_n))
    df_b = _dataframe_resumen_criticas(_top_mayor_gap(tab, top_n))
    df_c = _dataframe_resumen_criticas(_top_mayor_rescate_relativo(tab, top_n))

    return {
        "peores_semanas": df_a,
        "mayor_gap_matching": df_b,
        "mayor_rescate": df_c,
        "meta": {
            "total_semanas": ntot,
            "semanas_validas": nvalid,
            "porcentaje_semanas_con_alertas": round(pct_alert, 2),
        },
    }


def exportar_validacion_tasa_preniez_excel(resultado: dict[str, Any], path: str) -> None:
    """
    Hojas: peores_semanas, mayor_gap_matching, mayor_rescate, meta. Requiere openpyxl.
    """
    peores = resultado.get("peores_semanas", pd.DataFrame())
    gap = resultado.get("mayor_gap_matching", pd.DataFrame())
    resc = resultado.get("mayor_rescate", pd.DataFrame())
    meta = resultado.get("meta", {})
    meta_df = pd.DataFrame([{"clave": k, "valor": str(v)} for k, v in meta.items()])
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        peores.to_excel(writer, sheet_name="peores_semanas", index=False)
        gap.to_excel(writer, sheet_name="mayor_gap_matching", index=False)
        resc.to_excel(writer, sheet_name="mayor_rescate", index=False)
        meta_df.to_excel(writer, sheet_name="meta", index=False)


def _coercer_etiqueta_semana_ia_iso(semana_ia_iso: str) -> str:
    """Unifica AAAA-Ww a AAAA-Www (misma convencion que _semana_iso_from_date)."""
    s = str(semana_ia_iso or "").strip()
    m = re.match(r"^(\d{4})-W(\d{1,2})$", s, flags=re.IGNORECASE)
    if not m:
        return s
    y, w = int(m.group(1)), int(m.group(2))
    return f"{y}-W{w:02d}"


def normalizar_entrada_semana_ia_iso(valor: str) -> str:
    """
    Normaliza lo que escribe el usuario a la etiqueta interna AAAA-Www (igual que el KPI).

    Acepta:
    - 2025-W5, 2025-W25 (con o sin cero en semana, W mayuscula o minuscula)
    - 25-2025  (semana-año, formato frecuente en UI)
    - 2025-25  (año-semana sin prefijo W)
    """
    s = str(valor or "").strip()
    if not s:
        return s
    m = re.match(r"^(\d{4})-W(\d{1,2})$", s, flags=re.IGNORECASE)
    if m:
        return _coercer_etiqueta_semana_ia_iso(s)
    # WW-AAAA (ej. 25-2025)
    m2 = re.match(r"^(\d{1,2})-(\d{4})$", s)
    if m2:
        w, y = int(m2.group(1)), int(m2.group(2))
        if 1 <= w <= 53 and 1990 <= y <= 2100:
            return f"{y}-W{w:02d}"
    # AAAA-WW sin letra W (ej. 2025-25)
    m3 = re.match(r"^(\d{4})-(\d{1,2})$", s)
    if m3:
        y, w = int(m3.group(1)), int(m3.group(2))
        if 1 <= w <= 53 and 1990 <= y <= 2100:
            return f"{y}-W{w:02d}"
    return _coercer_etiqueta_semana_ia_iso(s)


def obtener_semanas_disponibles(conn: Any) -> list[dict[str, str]]:
    """
    Semanas ISO presentes en la columna fecha de la tabla de IA (mismo nombre que resuelve el KPI).

    - value: YYYY-Www (alineado con _semana_iso_from_date)
    - label: Semana ww - YYYY
    - sin duplicados, orden DESC (mas reciente primero)
    """
    tabla = get_inseminacion_table_name(conn)
    if not tabla:
        return []
    df = read_sql_query_compat(f"SELECT fecha FROM {tabla}", conn)
    if df.empty:
        return []
    df.columns = [str(c).strip().lower() for c in df.columns]
    if "fecha" not in df.columns:
        return []
    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df = df.dropna(subset=["fecha"])
    if df.empty:
        return []
    iso = df["fecha"].dt.isocalendar()
    tmp = pd.DataFrame(
        {
            "y": iso["year"].astype(int),
            "w": iso["week"].astype(int),
        }
    )
    tmp = tmp.drop_duplicates()
    tmp = tmp.sort_values(["y", "w"], ascending=[False, False])
    out: list[dict[str, str]] = []
    for _, row in tmp.iterrows():
        y, w = int(row["y"]), int(row["w"])
        out.append(
            {
                "value": f"{y}-W{w:02d}",
                "label": f"Semana {w} - {y}",
            }
        )
    return out


def _inv_headers(df: pd.DataFrame) -> dict[str, str]:
    return {normalize_header_name(c): c for c in df.columns}


def _columna_ia_identificador(df: pd.DataFrame) -> Optional[str]:
    """Mejor columna tipo id en filas IA enriquecidas; si no hay, None (se usa indice)."""
    inv = _inv_headers(df)
    for alias in (
        "id",
        "idinseminacion",
        "id_inseminacion",
        "id_ia",
        "nro",
        "numero",
        "codigo",
    ):
        nk = normalize_header_name(alias)
        if nk in inv:
            return inv[nk]
    return None


def _columna_madre_texto(df: pd.DataFrame) -> Optional[str]:
    """Columna madre legible; si falta, usar madre_key en armado de tablas."""
    inv = _inv_headers(df)
    for alias in ("madre", "cerda", "hembra", "animal"):
        nk = normalize_header_name(alias)
        if nk in inv:
            return inv[nk]
    return None


def _dias_parto_menos_ia(
    fecha_parto: pd.Series | Any, fecha_ia: pd.Series | Any
) -> pd.Series | Any:
    p = pd.to_datetime(fecha_parto, errors="coerce")
    i = pd.to_datetime(fecha_ia, errors="coerce")
    if isinstance(p, pd.Series) and isinstance(i, pd.Series):
        return (p - i).dt.days
    delta = pd.to_datetime(fecha_parto, errors="coerce") - pd.to_datetime(
        fecha_ia, errors="coerce"
    )
    if hasattr(delta, "days"):
        return delta.days
    return pd.NA


def _dict_resumen_desde_fila_comparativa(row: pd.Series) -> dict[str, Any]:
    d: dict[str, Any] = {}
    for k in RESUMEN_AUDITORIA_SEMANA_KEYS:
        d[k] = row[k] if k in row.index else None
    return d


def _entero_resumen_o_none(v: Any) -> Optional[int]:
    if v is None:
        return None
    if isinstance(v, float) and pd.isna(v):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _armar_df_ia_principal(ip: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    sub = ip.loc[mask].copy()
    if sub.empty:
        return pd.DataFrame(
            columns=[
                "ia_identificador",
                "madre",
                "fecha_ia_oficial",
                "fecha_parto_match_principal",
                "dias_parto_minus_ia",
                "modo_match",
                "fuente_grupo",
            ]
        )
    id_col = _columna_ia_identificador(ip)
    madre_col = _columna_madre_texto(ip)
    ids = sub[id_col] if id_col else sub.index.astype(object)
    madre = sub[madre_col] if madre_col else sub.get("madre_key", pd.Series(index=sub.index))
    fia = pd.to_datetime(sub["fecha_ia_oficial"], errors="coerce").dt.date
    fp = pd.to_datetime(sub["parto_casado_fecha"], errors="coerce").dt.date
    return pd.DataFrame(
        {
            "ia_identificador": ids,
            "madre": madre,
            "fecha_ia_oficial": fia,
            "fecha_parto_match_principal": fp,
            "dias_parto_minus_ia": _dias_parto_menos_ia(
                sub["parto_casado_fecha"], sub["fecha_ia_oficial"]
            ),
            "modo_match": "principal",
            "fuente_grupo": "principal",
        }
    ).reset_index(drop=True)


def _armar_df_ia_rescatadas(
    ip: pd.DataFrame, isc: pd.DataFrame, mask: pd.Series
) -> pd.DataFrame:
    subp = ip.loc[mask]
    subs = isc.loc[mask]
    if subp.empty:
        return pd.DataFrame(
            columns=[
                "ia_identificador",
                "madre",
                "fecha_ia_oficial",
                "fecha_parto_match_sensibilidad",
                "dias_parto_minus_ia",
                "motivo",
                "fuente_grupo",
            ]
        )
    id_col = _columna_ia_identificador(ip)
    madre_col = _columna_madre_texto(ip)
    ids = subp[id_col] if id_col else subp.index.astype(object)
    madre = subp[madre_col] if madre_col else subp.get("madre_key", pd.Series(index=subp.index))
    return pd.DataFrame(
        {
            "ia_identificador": ids,
            "madre": madre,
            "fecha_ia_oficial": pd.to_datetime(subp["fecha_ia_oficial"], errors="coerce").dt.date,
            "fecha_parto_match_sensibilidad": pd.to_datetime(
                subs["parto_casado_fecha"], errors="coerce"
            ).dt.date,
            "dias_parto_minus_ia": _dias_parto_menos_ia(
                subs["parto_casado_fecha"], subp["fecha_ia_oficial"]
            ),
            "motivo": "rescatada_por_sensibilidad",
            "fuente_grupo": "rescatada_sensibilidad",
        }
    ).reset_index(drop=True)


def _armar_df_ia_sin_match(ip: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    sub = ip.loc[mask]
    if sub.empty:
        return pd.DataFrame(
            columns=[
                "ia_identificador",
                "madre",
                "fecha_ia_oficial",
                "motivo",
                "fuente_grupo",
            ]
        )
    id_col = _columna_ia_identificador(ip)
    madre_col = _columna_madre_texto(ip)
    ids = sub[id_col] if id_col else sub.index.astype(object)
    madre = sub[madre_col] if madre_col else sub.get("madre_key", pd.Series(index=sub.index))
    return pd.DataFrame(
        {
            "ia_identificador": ids,
            "madre": madre,
            "fecha_ia_oficial": pd.to_datetime(sub["fecha_ia_oficial"], errors="coerce").dt.date,
            "motivo": "sin_match",
            "fuente_grupo": "sin_match",
        }
    ).reset_index(drop=True)


def _armar_df_ia_pendientes_censura(ip: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    """
    IA de la semana ISO elegida que aún no cumplen en_denominador_tasa (días desde IA < DIAS_CENSURA_TASA).
    Permite ver datos en auditoría para semanas recientes aunque n_ia_censura del KPI sea 0.
    """
    sub = ip.loc[mask]
    if sub.empty:
        return pd.DataFrame(
            columns=[
                "ia_identificador",
                "madre",
                "fecha_ia_oficial",
                "dias_desde_ia",
                "dias_restantes_censura",
                "parto_casado_principal",
                "fuente_grupo",
            ]
        )
    id_col = _columna_ia_identificador(ip)
    madre_col = _columna_madre_texto(ip)
    ids = sub[id_col] if id_col else sub.index.astype(object)
    madre = sub[madre_col] if madre_col else sub.get("madre_key", pd.Series(index=sub.index))
    dias = pd.to_numeric(sub["dias_desde_ia"], errors="coerce").fillna(0).astype(int)
    restantes = (DIAS_CENSURA_TASA - dias).clip(lower=0)
    parto_txt = sub["parto_casado"].map(lambda x: "sí" if bool(x) else "no")
    return pd.DataFrame(
        {
            "ia_identificador": ids,
            "madre": madre,
            "fecha_ia_oficial": pd.to_datetime(sub["fecha_ia_oficial"], errors="coerce").dt.date,
            "dias_desde_ia": dias,
            "dias_restantes_censura": restantes,
            "parto_casado_principal": parto_txt,
            "fuente_grupo": "pendiente_censura",
        }
    ).reset_index(drop=True)


def auditar_semana_tasa_preniez(
    conn: Any,
    semana_ia_iso: str,
    fecha_corte: Optional[date | datetime | pd.Timestamp] = None,
) -> dict[str, Any]:
    """
    Auditoria de una semana ISO: reutiliza KPI comparativo + filas IA alineadas (principal/sensibilidad).

    resumen_semana sale de la tabla de calcular_tasa_preniez_semanal_comparativa (sin recalcular reglas).
    Detalle IA: misma cohorte que el KPI, vía dos ejecuciones extra de calcular_tasa_preniez_semanal
    alineadas con _alinear_ia_principal_sensibilidad (4 corridas de matching en total).

    ia_identificador: columna id de BD si existe; si no, indice interno del DataFrame enriquecido.
    madre: columna madre/cerda si existe; si no, madre_key.
    meta.checks_integridad y meta.warnings_integridad contrastan conteos del detalle con el resumen KPI.
    meta.porcentajes_denominador_* documenta la base de los porcentajes (censura reconstruida vs KPI).
    Para plantillas web usar preparar_auditoria_semana_contexto_jinja(resultado).

    Ejemplo::

        r = auditar_semana_tasa_preniez(conn, "2024-W15")
        exportar_auditoria_semana_tasa_preniez_excel(r, r"D:\\tmp\\aud_2024_W15.xlsx")

    """
    sem_label = normalizar_entrada_semana_ia_iso(semana_ia_iso)

    cmp = calcular_tasa_preniez_semanal_comparativa(conn, fecha_corte=fecha_corte)
    tab = cmp.tabla
    hit = tab[tab["semana_ia_iso"].astype(str) == sem_label]

    r_p = calcular_tasa_preniez_semanal(conn, fecha_corte=fecha_corte, modo="principal")
    r_s = calcular_tasa_preniez_semanal(conn, fecha_corte=fecha_corte, modo="sensibilidad")
    ip, isc = _alinear_ia_principal_sensibilidad(r_p, r_s)

    msem = ip["semana_ia_iso"].astype(str) == sem_label
    cens = ip["en_denominador_tasa"].astype(bool)
    mask_pendiente_censura = msem & (~cens)

    mask_principal = msem & cens & ip["parto_casado"].astype(bool)
    mask_rescate = (
        msem
        & cens
        & (~ip["parto_casado"].astype(bool))
        & isc["parto_casado"].astype(bool)
    )
    mask_sin = (
        msem
        & cens
        & (~ip["parto_casado"].astype(bool))
        & (~isc["parto_casado"].astype(bool))
    )

    df_principal = _armar_df_ia_principal(ip, mask_principal)
    df_resc = _armar_df_ia_rescatadas(ip, isc, mask_rescate)
    df_sin = _armar_df_ia_sin_match(ip, mask_sin)
    df_pendientes = _armar_df_ia_pendientes_censura(ip, mask_pendiente_censura)

    n_ia_semana_cohorte = int(msem.sum())
    n_ia_pendientes_censura = int(mask_pendiente_censura.sum())

    n_cens = int(mask_principal.sum() + mask_rescate.sum() + mask_sin.sum())
    c_prin = int(len(df_principal))
    c_resc = int(len(df_resc))
    c_sin = int(len(df_sin))

    if hit.empty:
        resumen = {k: None for k in RESUMEN_AUDITORIA_SEMANA_KEYS}
        resumen["semana_ia_iso"] = sem_label
        obs = [
            "Semana no encontrada en tabla comparativa (revisar corte o formato AAAA-Www, p.ej. 2024-W05)"
        ]
        if n_cens == 0:
            obs.append("Sin IA censuradas en matching para esa etiqueta con la fecha de corte actual")
    else:
        row = hit.iloc[0]
        resumen = _dict_resumen_desde_fila_comparativa(row)
        obs: list[str] = []
        if row.get("estado_interpretacion") == "no_interpretable":
            obs.append("Semana con baja base de análisis")
        try:
            pct_r = float(row.get("pct_rescatados_sobre_censura"))
            if pct_r == pct_r and pct_r > PCT_RESCATE_OPERATIVO_ALTO:
                obs.append("Alta dependencia del matching extendido")
        except (TypeError, ValueError):
            pass
        fe = bool(row.get("flag_semana_extrema", row.get("alerta_semana_extrema", False)))
        if fe:
            obs.append("Desempeño bajo respecto del histórico")

    if n_ia_pendientes_censura > 0:
        obs.insert(
            0,
            (
                f"Hay {n_ia_pendientes_censura} inseminación(es) en esta semana ISO en la cohorte analizable, "
                f"pero aún no cumplen la censura de {DIAS_CENSURA_TASA} días desde la IA hasta la fecha de corte: "
                "no entran al denominador de la tasa de preñez ni a las tablas filtradas por censura. "
                "Consulte la tabla «Pendientes de censura» (muestra días transcurridos, días restantes y si ya hubo "
                "parto en ventana principal)."
            ),
        )

    denom = n_cens if n_cens > 0 else 0
    msg_sin = "Muchas IA censuradas quedaron sin parto asociado"
    if denom > 0 and (c_sin / denom) > FRACCION_SIN_MATCH_ALTA and msg_sin not in obs:
        obs.append(msg_sin)

    pct = lambda x: round(100.0 * x / denom, 2) if denom else 0.0

    suma_det = c_prin + c_resc + c_sin
    n_kpi_cens = _entero_resumen_o_none(resumen.get("n_ia_censura"))
    n_kpi_prin = _entero_resumen_o_none(resumen.get("n_ia_con_parto_principal"))
    n_kpi_resc = _entero_resumen_o_none(resumen.get("n_rescatados_solo_sensibilidad"))

    if n_kpi_cens is not None:
        diferencia_conteo_censura = int(suma_det - n_kpi_cens)
        cierra_conteo_censura = diferencia_conteo_censura == 0
    else:
        diferencia_conteo_censura = int(suma_det)
        cierra_conteo_censura = False

    if n_kpi_prin is not None:
        cierra_principal = c_prin == n_kpi_prin
    else:
        cierra_principal = False

    if n_kpi_resc is not None:
        cierra_rescatadas = c_resc == n_kpi_resc
    else:
        cierra_rescatadas = False

    warnings_integridad: list[str] = []
    if n_kpi_cens is None:
        warnings_integridad.append(
            "Integridad: n_ia_censura ausente en resumen_semana; cierra_conteo_censura=False. "
            f"diferencia_conteo_censura={diferencia_conteo_censura} es la suma de conteos detalle (sin restar KPI)."
        )
    elif not cierra_conteo_censura:
        warnings_integridad.append(
            f"Integridad: cantidad_principal+cantidad_rescatadas+cantidad_sin_match ({suma_det}) "
            f"!= n_ia_censura del resumen ({n_kpi_cens}); diferencia_conteo_censura={diferencia_conteo_censura}."
        )

    if n_kpi_prin is None:
        warnings_integridad.append(
            "Integridad: n_ia_con_parto_principal ausente en resumen_semana; cierra_principal no evaluable contra KPI."
        )
    elif not cierra_principal:
        warnings_integridad.append(
            f"Integridad: cantidad_principal ({c_prin}) != n_ia_con_parto_principal del resumen ({n_kpi_prin})."
        )

    if n_kpi_resc is None:
        warnings_integridad.append(
            "Integridad: n_rescatados_solo_sensibilidad ausente en resumen_semana; cierra_rescatadas no evaluable."
        )
    elif not cierra_rescatadas:
        warnings_integridad.append(
            f"Integridad: cantidad_rescatadas ({c_resc}) != n_rescatados_solo_sensibilidad del resumen ({n_kpi_resc})."
        )

    checks_integridad = {
        "cierra_conteo_censura": cierra_conteo_censura,
        "diferencia_conteo_censura": int(diferencia_conteo_censura),
        "cierra_principal": cierra_principal,
        "cierra_rescatadas": cierra_rescatadas,
    }

    id_src = _columna_ia_identificador(ip) or "(indice_interno_enriquecido)"
    madre_src = _columna_madre_texto(ip) or "madre_key"

    meta = {
        "semana_ia_iso_consultada": sem_label,
        "dias_censura_tasa": DIAS_CENSURA_TASA,
        "n_ia_semana_cohorte": n_ia_semana_cohorte,
        "n_ia_pendientes_censura": n_ia_pendientes_censura,
        "cantidad_principal": c_prin,
        "cantidad_rescatadas": c_resc,
        "cantidad_sin_match": c_sin,
        "porcentaje_principal_sobre_censura": pct(c_prin),
        "porcentaje_rescatadas_sobre_censura": pct(c_resc),
        "porcentaje_sin_match_sobre_censura": pct(c_sin),
        "observaciones_automaticas": obs,
        "columna_id_ia_fuente": id_src,
        "columna_madre_fuente": madre_src,
        "nota_rendimiento": (
            "Incluye 1x calcular_tasa_preniez_semanal_comparativa + 2x calcular_tasa_preniez_semanal "
            "para reconstruir filas IA (4 pasadas de match; coherente con KPI)."
        ),
        "checks_integridad": checks_integridad,
        "warnings_integridad": warnings_integridad,
        "porcentajes_denominador_numero": int(denom),
        "porcentajes_denominador_base": "censura_reconstruida_auditoria",
        "porcentajes_denominador_explicacion": (
            "Los porcentajes meta.porcentaje_* se calculan como cantidad_* / denominador. "
            "El denominador es la censura RECONSTRUIDA en esta funcion: numero de IA con "
            "en_denominador_tasa y semana_ia_iso igual a la semana auditada (igual a "
            "cantidad_principal+cantidad_rescatadas+cantidad_sin_match y a n_cens interno). "
            "Eso es lo mismo que el KPI usa por filosofia (IA censuradas en esa semana ISO), "
            "y debe coincidir numericamente con resumen_semana['n_ia_censura'] del comparativo "
            "cuando no hay desalineacion (checks_integridad.cierra_conteo_censura=True). "
            "Si cierra_conteo_censura=False, el denominador sigue siendo el conteo reconstruido "
            "(porcentajes_denominador_numero); no forzar contra n_ia_censura del resumen hasta "
            "resolver la discrepancia. El resumen sigue siendo la verdad del KPI agregado."
        ),
    }

    return {
        "resumen_semana": resumen,
        "ia_principal": df_principal,
        "ia_rescatadas_sensibilidad": df_resc,
        "ia_sin_match": df_sin,
        "ia_pendientes_censura": df_pendientes,
        "meta": meta,
    }


def _serializar_valor_web(v: Any, *, nan_como_vacio: bool = False) -> Any:
    """
    Valores aptos para Jinja/JSON: fechas ISO, NaN/NaT -> None o '', numpy escalares nativos.
    """
    vacio = "" if nan_como_vacio else None

    if isinstance(v, dict):
        return {
            str(k): _serializar_valor_web(val, nan_como_vacio=nan_como_vacio)
            for k, val in v.items()
        }
    if isinstance(v, (list, tuple)):
        return [_serializar_valor_web(x, nan_como_vacio=nan_como_vacio) for x in v]

    if v is None:
        return vacio

    if isinstance(v, (pd.Timestamp, datetime)):
        ts = pd.Timestamp(v)
        if pd.isna(ts):
            return vacio
        return ts.isoformat()

    if isinstance(v, date) and not isinstance(v, datetime):
        return v.isoformat()

    if isinstance(v, (str, bool)):
        return v

    if isinstance(v, (int, np.integer)):
        return int(v)

    if isinstance(v, (float, np.floating)):
        if pd.isna(v):
            return vacio
        return float(v)

    try:
        if pd.isna(v):
            return vacio
    except (TypeError, ValueError):
        pass

    return str(v)


def _dataframe_a_tabla_web(
    df: pd.DataFrame,
    columnas: tuple[str, ...],
    *,
    solo_columnas_sugeridas: bool,
    nan_como_vacio: bool,
) -> dict[str, Any]:
    if solo_columnas_sugeridas:
        use = [c for c in columnas if c in df.columns]
        sub = df[use].copy() if use else df.iloc[0:0].copy()
    else:
        sub = df.copy()
    filas: list[dict[str, Any]] = []
    recs = sub.astype(object).where(pd.notnull(sub), None).to_dict(orient="records")
    for rec in recs:
        filas.append(
            {
                k: _serializar_valor_web(rec.get(k), nan_como_vacio=nan_como_vacio)
                for k in sub.columns
            }
        )
    return {
        "columnas": list(sub.columns),
        "filas": filas,
        "n_filas": int(len(filas)),
    }


def preparar_auditoria_semana_contexto_jinja(
    resultado: dict[str, Any],
    *,
    solo_columnas_web: bool = True,
    nan_como_vacio: bool = False,
) -> dict[str, Any]:
    """
    Convierte la salida de auditar_semana_tasa_preniez en un dict listo para render_template.

    Incluye resumen y meta serializados, conteos, tablas como lista de dicts (fechas ISO, sin NaN crudo),
    checks/warnings de integridad y la guia de columnas_web.

    Args:
        resultado: dict devuelto por auditar_semana_tasa_preniez.
        solo_columnas_web: si True, cada tabla solo expone COLUMNAS_WEB_AUDITORIA_* (orden fijo).
        nan_como_vacio: si True, nulos/NaN pasan a '' (util si en plantilla no se usa ``val or ''``).

    Ejemplo Flask::

        from flask import render_template
        from services.repro_tasa_preniez_semanal import (
            auditar_semana_tasa_preniez,
            preparar_auditoria_semana_contexto_jinja,
        )

        @app.get("/repro/auditoria-semana")
        def vista_auditoria_semana():
            sem = request.args.get("semana", "").strip()
            if not sem:
                return render_template("repro/auditoria_semana.html", audit=None)
            raw = auditar_semana_tasa_preniez(g.db, semana_ia_iso=sem)
            audit = preparar_auditoria_semana_contexto_jinja(raw)
            return render_template("repro/auditoria_semana.html", audit=audit)

    En Jinja (pasar un solo dict ``audit=...``): iterar ``audit.tabla_ia_principal.filas``,
    badges con ``audit.conteos``, integridad con ``audit.checks_integridad`` / ``audit.warnings_integridad``.
    ``audit.meta`` repite el meta completo serializado (incluye observaciones y checks anidados).
    """
    resumen = resultado.get("resumen_semana") or {}
    meta = dict(resultado.get("meta") or {})
    obs = meta.get("observaciones_automaticas") or []
    checks = dict(meta.get("checks_integridad") or {})
    warns = list(meta.get("warnings_integridad") or [])

    df_p = resultado.get("ia_principal", pd.DataFrame())
    df_r = resultado.get("ia_rescatadas_sensibilidad", pd.DataFrame())
    df_s = resultado.get("ia_sin_match", pd.DataFrame())
    df_pe = resultado.get("ia_pendientes_censura", pd.DataFrame())

    tabla_p = _dataframe_a_tabla_web(
        df_p,
        COLUMNAS_WEB_AUDITORIA_PRINCIPAL,
        solo_columnas_sugeridas=solo_columnas_web,
        nan_como_vacio=nan_como_vacio,
    )
    tabla_r = _dataframe_a_tabla_web(
        df_r,
        COLUMNAS_WEB_AUDITORIA_RESCATADAS,
        solo_columnas_sugeridas=solo_columnas_web,
        nan_como_vacio=nan_como_vacio,
    )
    tabla_s = _dataframe_a_tabla_web(
        df_s,
        COLUMNAS_WEB_AUDITORIA_SIN_MATCH,
        solo_columnas_sugeridas=solo_columnas_web,
        nan_como_vacio=nan_como_vacio,
    )
    tabla_pe = _dataframe_a_tabla_web(
        df_pe,
        COLUMNAS_WEB_AUDITORIA_PENDIENTES,
        solo_columnas_sugeridas=solo_columnas_web,
        nan_como_vacio=nan_como_vacio,
    )

    integridad_ok = bool(
        checks.get("cierra_conteo_censura")
        and checks.get("cierra_principal")
        and checks.get("cierra_rescatadas")
    )

    n_cens_res = _entero_resumen_o_none(resumen.get("n_ia_censura"))

    return {
        "resumen_semana": _serializar_valor_web(resumen, nan_como_vacio=nan_como_vacio),
        "meta": _serializar_valor_web(meta, nan_como_vacio=nan_como_vacio),
        "conteos": {
            "ia_principal_filas": tabla_p["n_filas"],
            "ia_rescatadas_filas": tabla_r["n_filas"],
            "ia_sin_match_filas": tabla_s["n_filas"],
            "ia_pendientes_censura_filas": tabla_pe["n_filas"],
            "n_ia_censura_resumen": n_cens_res,
            "n_ia_semana_cohorte": meta.get("n_ia_semana_cohorte"),
            "n_ia_pendientes_censura": meta.get("n_ia_pendientes_censura"),
            "dias_censura_tasa": meta.get("dias_censura_tasa"),
            "cantidad_principal_meta": meta.get("cantidad_principal"),
            "cantidad_rescatadas_meta": meta.get("cantidad_rescatadas"),
            "cantidad_sin_match_meta": meta.get("cantidad_sin_match"),
            "porcentajes_denominador_numero": meta.get("porcentajes_denominador_numero"),
        },
        "observaciones_automaticas": _serializar_valor_web(
            list(obs), nan_como_vacio=nan_como_vacio
        ),
        "checks_integridad": _serializar_valor_web(checks, nan_como_vacio=nan_como_vacio),
        "warnings_integridad": _serializar_valor_web(
            warns, nan_como_vacio=nan_como_vacio
        ),
        "hay_warnings_integridad": bool(warns),
        "integridad_ok": integridad_ok,
        "tabla_ia_principal": tabla_p,
        "tabla_ia_rescatadas_sensibilidad": tabla_r,
        "tabla_ia_sin_match": tabla_s,
        "tabla_ia_pendientes_censura": tabla_pe,
        "columnas_web": {
            "ia_principal": list(COLUMNAS_WEB_AUDITORIA_PRINCIPAL),
            "ia_rescatadas_sensibilidad": list(COLUMNAS_WEB_AUDITORIA_RESCATADAS),
            "ia_sin_match": list(COLUMNAS_WEB_AUDITORIA_SIN_MATCH),
            "ia_pendientes_censura": list(COLUMNAS_WEB_AUDITORIA_PENDIENTES),
        },
        "nota_columnas_web": (
            "Vista compacta: principal = id/madre/fechas/dias/fuente; rescatadas agrega parto sensibilidad y motivo; "
            "sin_match solo identificacion y fechas; pendientes_censura = cohorte de la semana sin umbral de días cumplido. "
            "modo_match omitido en web (redundante con fuente_grupo). Para tabla completa usar DataFrames del resultado crudo."
        ),
    }


def exportar_auditoria_semana_tasa_preniez_excel(resultado: dict[str, Any], path: str) -> None:
    """
    Hojas: resumen_semana, ia_principal, ia_rescatadas_sensibilidad, ia_sin_match,
    ia_pendientes_censura, meta.
    Export auxiliar minimo: str() en celdas meta.
    """
    rs = resultado.get("resumen_semana") or {}
    df_p = resultado.get("ia_principal", pd.DataFrame())
    df_r = resultado.get("ia_rescatadas_sensibilidad", pd.DataFrame())
    df_s = resultado.get("ia_sin_match", pd.DataFrame())
    df_pe = resultado.get("ia_pendientes_censura", pd.DataFrame())
    meta = dict(resultado.get("meta") or {})
    oa = meta.get("observaciones_automaticas", [])
    meta_export = {
        **{k: v for k, v in meta.items() if k != "observaciones_automaticas"},
        "observaciones_automaticas": " | ".join(str(x) for x in oa) if oa else "",
    }
    meta_df = pd.DataFrame([{"clave": k, "valor": str(v)} for k, v in meta_export.items()])
    resumen_df = pd.DataFrame([rs]) if rs else pd.DataFrame()

    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        resumen_df.to_excel(writer, sheet_name="resumen_semana", index=False)
        df_p.to_excel(writer, sheet_name="ia_principal", index=False)
        df_r.to_excel(writer, sheet_name="ia_rescatadas_sensibilidad", index=False)
        df_s.to_excel(writer, sheet_name="ia_sin_match", index=False)
        df_pe.to_excel(writer, sheet_name="ia_pendientes_censura", index=False)
        meta_df.to_excel(writer, sheet_name="meta", index=False)
