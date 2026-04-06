"""
Cálculo de viabilidad por peso (nacimientos) — extraído del monolito sin cambiar reglas.
"""
from __future__ import annotations

import re
from typing import Any, List, Tuple

import numpy as np
import pandas as pd

VIABLE_THRESHOLD_KG = 1.00


def to_float_kg(value: Any) -> float | None:
    if value is None:
        return None
    s = str(value).strip().lower().replace(",", ".")
    try:
        if re.search(r"\b(g|gr|gramo)s?\b", s):
            nums = re.findall(r"[-+]?\d*\.?\d+", s)
            if not nums:
                return None
            return float(nums[0]) / 1000.0
        m = re.search(r"[-+]?\d*\.?\d+", s)
        return float(m.group(0)) if m else None
    except Exception:
        return None


def as_int(v: Any) -> int:
    try:
        if pd.isna(v):
            return 0
    except Exception:
        pass
    try:
        return int(v)
    except Exception:
        try:
            return int(float(str(v).replace(",", ".")))
        except Exception:
            return 0


def parse_observaciones_pesos(texto: Any) -> List[Tuple[int, float]]:
    if not isinstance(texto, str) or not texto.strip():
        return []
    t = texto.replace(",", ".")
    grupos = []
    patron = r"(\d+)\s*[xX]\s*([0-9]+(?:\.[0-9]+)?)"
    for m in re.finditer(patron, t):
        n = int(m.group(1))
        kg_total = float(m.group(2))
        if n > 0 and kg_total >= 0:
            grupos.append((n, kg_total))
    return grupos


def expandir_pesos(grupos: List[Tuple[int, float]]) -> List[float]:
    pesos = []
    for n, kg_total in grupos:
        if n > 0:
            peso_ind = float(kg_total) / float(n)
            pesos.extend([peso_ind] * n)
    return pesos


def rangos_viabilidad(pesos_ind: List[float]) -> dict:
    res = {
        "gt_1_3": 0,
        "1_3_1_2": 0,
        "1_2_1_0": 0,
        "le_1_0": 0,
        "viables_gt1_0": 0,
    }
    for p in pesos_ind:
        if p > 1.3:
            res["gt_1_3"] += 1
        elif p > 1.2:
            res["1_3_1_2"] += 1
        elif p > 1.0:
            res["1_2_1_0"] += 1
        else:
            res["le_1_0"] += 1

        if p > VIABLE_THRESHOLD_KG:
            res["viables_gt1_0"] += 1
    return res


def agregar_indicadores_viabilidad(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()

    cols_new = [
        "viab_gt1_3",
        "viab_1_3_1_2",
        "viab_1_2_1_0",
        "viab_le_1_0",
        "viab_total_gt1_0",
        "viab_pct_gt1_0",
        "peso_cv",
        "peso_prom_calc",
        "obs_cierra_con_peso",
        "obs_cierra_con_cant",
        "base_viabilidad",
        "viab_total_gt0_95",
        "viab_pct_gt0_95",
    ]
    for c in cols_new:
        if c not in df.columns:
            df[c] = np.nan

    col_nv = "nacidos_vivos"
    col_pc = "peso_camada"
    col_obs = "observaciones"
    col_pp = "peso_promedio"

    if col_obs not in df.columns:
        df[col_obs] = ""

    for idx, row in df.iterrows():
        try:
            nv = as_int(row.get(col_nv, 0))
            pc = row.get(col_pc, np.nan)
            pp = row.get(col_pp, np.nan)
            obs = row.get(col_obs, "")

            ced = as_int(row.get("ced", 0))
            rec = as_int(row.get("rec", 0))
            mpp = as_int(row.get("muertos_postparto", 0))
            _ = max(nv + rec - ced - mpp, 0)

            grupos = parse_observaciones_pesos(obs)
            pesos_obs = expandir_pesos(grupos)
            obs_cnt = len(pesos_obs)

            peso_sum_obs = float(np.sum(pesos_obs)) if obs_cnt else np.nan
            peso_ok = (
                pd.notna(pc)
                and obs_cnt
                and float(pc) > 0
                and abs(peso_sum_obs - float(pc)) <= 0.05 * float(pc)
            )
            cant_ok = (obs_cnt == nv) if nv > 0 else False

            prom_evento = None
            pp_kg = to_float_kg(pp)
            if pp_kg is not None and pp_kg > 0:
                prom_evento = pp_kg

            if prom_evento is None:
                try:
                    pepc = row.get("peso_prom_calc", np.nan)
                    if pd.notna(pepc) and float(pepc) > 0:
                        prom_evento = float(pepc)
                except Exception:
                    pass

            if prom_evento is None and pd.notna(pc):
                try:
                    pc_val = float(pc)
                    if pc_val > 0 and nv > 0:
                        prom_evento = pc_val / float(nv)
                except Exception:
                    pass

            arr_vals = []
            if nv > 0:
                arr_vals = list(pesos_obs[:nv])
                faltan = nv - len(arr_vals)
                if faltan > 0:
                    arr_vals.extend([prom_evento if prom_evento is not None else 0.0] * faltan)

            if nv <= 0:
                df.at[idx, "base_viabilidad"] = 0
                df.at[idx, "obs_cierra_con_cant"] = bool(cant_ok)
                df.at[idx, "obs_cierra_con_peso"] = bool(peso_ok)
                continue

            df.at[idx, "base_viabilidad"] = nv
            arr = np.array(arr_vals, dtype=float) if arr_vals else np.array([0.0] * nv, dtype=float)

            prom_calc = float(arr.mean()) if arr.size > 0 else np.nan
            if not np.isnan(prom_calc):
                df.at[idx, "peso_prom_calc"] = round(prom_calc, 3)
                if pd.isna(pp) or to_float_kg(pp) in (None, 0):
                    df.at[idx, "peso_promedio"] = round(prom_calc, 2)

            cv = (arr.std(ddof=1) / arr.mean()) if arr.mean() > 0 else np.nan
            df.at[idx, "peso_cv"] = round(cv, 4) if not np.isnan(cv) else np.nan

            rg = rangos_viabilidad(arr.tolist())
            viab_cnt = int(rg["viables_gt1_0"])

            df.at[idx, "viab_gt1_3"] = rg["gt_1_3"]
            df.at[idx, "viab_1_3_1_2"] = rg["1_3_1_2"]
            df.at[idx, "viab_1_2_1_0"] = rg["1_2_1_0"]
            df.at[idx, "viab_le_1_0"] = rg["le_1_0"]
            df.at[idx, "viab_total_gt1_0"] = viab_cnt
            df.at[idx, "viab_pct_gt1_0"] = round((viab_cnt / nv) * 100, 2) if nv > 0 else np.nan
            df.at[idx, "viab_total_gt0_95"] = viab_cnt
            df.at[idx, "viab_pct_gt0_95"] = df.at[idx]["viab_pct_gt1_0"]
            df.at[idx, "obs_cierra_con_cant"] = bool(cant_ok)
            df.at[idx, "obs_cierra_con_peso"] = bool(peso_ok)

        except Exception:
            continue

    cast_int = [
        "viab_gt1_3",
        "viab_1_3_1_2",
        "viab_1_2_1_0",
        "viab_le_1_0",
        "viab_total_gt1_0",
        "viab_total_gt0_95",
        "base_viabilidad",
    ]
    for c in cast_int:
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0).astype("Int64")

    return df


def resumen_viabilidad(df_scope: pd.DataFrame | None) -> tuple[int, int, float]:
    if df_scope is None or df_scope.empty:
        return 0, 0, 0.0

    d = df_scope.copy()
    if "base_viabilidad" not in d.columns or "viab_total_gt1_0" not in d.columns:
        d = agregar_indicadores_viabilidad(d)

    d = d[d["base_viabilidad"].fillna(0) > 0]
    base_sum = int(pd.to_numeric(d["base_viabilidad"], errors="coerce").fillna(0).sum())
    viab_sum = int(pd.to_numeric(d["viab_total_gt1_0"], errors="coerce").fillna(0).sum())
    pct = round((viab_sum / base_sum) * 100, 2) if base_sum else 0.0
    return viab_sum, base_sum, pct
