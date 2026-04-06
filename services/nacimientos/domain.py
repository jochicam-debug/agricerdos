"""
Dominio nacimientos: composición del contexto de página, umbrales/colores y estilos.

Resúmenes, KPIs y filtros sobre el DataFrame: ``domain_resumenes_kpis``.
Sin acceso HTTP ni transacciones; los datos llegan como DataFrames ya cargados
desde ``repositories.nacimientos_repository`` vía ``use_cases``.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any, Mapping, MutableMapping, Optional

import pandas as pd
from flask import url_for

from services.nacimientos_conflictos_ignorados import filtrar_conflictos_ignorados
from services.nacimientos_intervalo import (
    DIAS_MIN_ENTRE_PARTOS,
    conflictos_intervalo_en_dataframe,
)
from services.nacimientos.domain_normalize_merge import (
    merge_padrillo_from_inseminacion,
    normalize_nacimientos_dataframe,
    records_to_nacimientos_df,
    recalc_muertos_maternidad_row,
    safe_int,
)
from services.nacimientos.domain_resumenes_kpis import (
    apply_request_filters,
    build_events_and_summaries,
    build_resumen_filtro,
)

DEFAULTS_UMBRAL: dict[str, dict[str, float | int]] = {
    "vivos": {"verde": 12, "amarillo": 10},
    "destetados": {"verde": 10, "amarillo": 8},
    "peso": {"verde": 1.3, "amarillo": 1.0},
    "tasa": {"verde": 85, "amarillo": 78},
}

PALETA_BASE = {
    "azul_fondo": "#1976d2",
    "azul_container": "#2196f3",
    "azul_encabezado": "#1565c0",
    "texto_claro": "#f4f4f4",
    "resumen_semanal_bg": "#b0bec5",
    "resumen_semanal_bd": "#90a4ae",
    "resumen_mensual_bg": "#ffcc80",
    "resumen_mensual_bd": "#ffa726",
    "resumen_anual_bg": "#fff59d",
    "resumen_anual_bd": "#fdd835",
    "resumen_general_bg": "#ede7f6",
    "resumen_general_bd": "#673ab7",
    "tasa_verde_bg": "#c8e6c9",
    "tasa_verde_bd": "#2e7d32",
    "tasa_verde_tx": "#1b5e20",
    "tasa_amarilla_bg": "#fff9c4",
    "tasa_amarilla_bd": "#f9a825",
    "tasa_amarilla_tx": "#7f6000",
    "tasa_roja_bg": "#ffcdd2",
    "tasa_roja_bd": "#c62828",
    "tasa_roja_tx": "#b71c1c",
    "celda_verde_bg": "#388e3c",
    "celda_verde_bd": "#2e7d32",
    "celda_amarilla_bg": "#fdd835",
    "celda_amarilla_bd": "#fbc02d",
    "celda_roja_bg": "#e53935",
    "celda_roja_bd": "#c62828",
}

METRIC_MAP = {
    "nacidos_vivos": "vivos",
    "destetados": "destetados",
    "peso_promedio": "peso",
    "tasa_destete": "tasa",
}


@dataclass
class NacimientosPageResult:
    """Resultado de armado del contexto para nacimientos.html."""

    context: Optional[dict[str, Any]] = None
    error_text: Optional[str] = None
    error_status: int = 400


def load_parametros_nacimientos_json(parametros_json_path: str) -> dict:
    if os.path.exists(parametros_json_path):
        try:
            with open(parametros_json_path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
            if "colores" not in data and any(k in data for k in ("vivos", "destetados", "peso")):
                data = {"colores": data}
            return data
        except Exception:
            return {}
    return {}


def deep_merge(a: Optional[dict], b: Optional[dict]) -> dict:
    out = dict(a or {})
    for k, v in (b or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def palette_with_metric_overrides(base: dict, colores_cfg: dict) -> dict:
    pal = dict(base or {})
    cols = colores_cfg or {}

    def put(metric: str, nivel: str) -> None:
        suf = {"verde": "verde", "amarillo": "amarilla", "rojo": "roja"}[nivel]
        trip = (cols.get(metric, {}) or {}).get(nivel, {}) or {}
        if trip:
            pal[f"celda_{metric}_{suf}_bg"] = trip.get("bg")
            pal[f"celda_{metric}_{suf}_bd"] = trip.get("bd")
            pal[f"celda_{metric}_{suf}_tx"] = trip.get("tx")

    for m in ("vivos", "destetados", "peso", "tasa"):
        for n in ("verde", "amarillo", "rojo"):
            put(m, n)
    return pal


def leer_modo_y_bandas(colores_cfg: dict, key: str):
    cfg_m = (colores_cfg or {}).get(key, {}) or {}
    modo = (cfg_m.get("modo") or "").strip().lower()
    verde = cfg_m.get("verde") or {}
    amarillo = cfg_m.get("amarillo") or {}
    rojo = cfg_m.get("rojo") or {}
    return modo, verde, amarillo, rojo


def nivel_por_valor(valor: Any, key_cfg: str, colores_cfg: dict, umbrales_simples: dict) -> Optional[str]:
    try:
        v = float(valor)
    except Exception:
        return None

    modo, verde, amarillo, rojo = leer_modo_y_bandas(colores_cfg, key_cfg)

    if modo in ("rangos", "rangos (min–max)", "rangos (min-max)"):

        def in_band(b: dict) -> bool:
            mn = b.get("min")
            mx = b.get("max")
            ok_min = True if mn in (None, "") else v >= float(str(mn).replace(",", "."))
            ok_max = True if mx in (None, "") else v <= float(str(mx).replace(",", "."))
            return ok_min and ok_max

        if in_band(verde):
            return "verde"
        if in_band(amarillo):
            return "amarillo"
        return "rojo"

    thr = (umbrales_simples or {}).get(key_cfg, {}) or {}
    v_verde = thr.get("verde")
    v_ama = thr.get("amarillo")

    try:
        if v_verde is not None and v >= float(v_verde):
            return "verde"
        if v_ama is not None and v >= float(v_ama):
            return "amarillo"
    except Exception:
        pass

    return "rojo"


def apply_umbrales_avanzados(
    umbrales_cfg: MutableMapping[str, Any],
    colores_cfg: MutableMapping[str, Any],
    adv: dict,
) -> None:
    def _apply_adv(metric: str) -> None:
        m = adv.get(metric) or {}
        if (m.get("modo") or "").lower() == "range" and isinstance(m.get("rangos"), dict):
            r = m["rangos"] or {}
            v_band = r.get("verde") or {}
            a_band = r.get("amarillo") or {}

            v_min = v_band.get("min")
            a_min = a_band.get("min")

            if v_min is not None:
                umbrales_cfg.setdefault(metric, {})["verde"] = v_min
            if a_min is not None:
                umbrales_cfg.setdefault(metric, {})["amarillo"] = a_min

            colores_cfg.setdefault(metric, {})
            colores_cfg[metric]["modo"] = "rangos"
            colores_cfg[metric]["verde"] = {
                "min": v_band.get("min"),
                "max": v_band.get("max"),
            }
            colores_cfg[metric]["amarillo"] = {
                "min": a_band.get("min"),
                "max": a_band.get("max"),
            }
            colores_cfg[metric]["rojo"] = {
                "min": (r.get("rojo", {}) or {}).get("min"),
                "max": (r.get("rojo", {}) or {}).get("max"),
            }

    for _m in ("vivos", "destetados", "peso", "tasa"):
        _apply_adv(_m)


def apply_metric_levels(data: list[dict], colores_cfg: dict, umbrales_cfg: dict) -> None:
    for it in data:
        if "nacidos_vivos" in it:
            it["nivel_nv"] = nivel_por_valor(
                it["nacidos_vivos"],
                METRIC_MAP["nacidos_vivos"],
                colores_cfg,
                umbrales_cfg,
            )

        if "destetados" in it:
            it["nivel_des"] = nivel_por_valor(
                it["destetados"],
                METRIC_MAP["destetados"],
                colores_cfg,
                umbrales_cfg,
            )

        if "peso_promedio" in it:
            it["nivel_peso"] = nivel_por_valor(
                it["peso_promedio"],
                METRIC_MAP["peso_promedio"],
                colores_cfg,
                umbrales_cfg,
            )

        if it.get("tipo") == "tasa_destete" and "tasa_destete" in it:
            it["nivel_tasa"] = nivel_por_valor(
                it["tasa_destete"],
                METRIC_MAP["tasa_destete"],
                colores_cfg,
                umbrales_cfg,
            )


def style_for(metric: str, level: str, pal: dict) -> str:
    suf = {"verde": "verde", "amarillo": "amarilla", "rojo": "roja"}.get(level or "rojo", "roja")
    bg = pal.get(f"celda_{metric}_{suf}_bg") or pal.get(f"celda_{suf}_bg")
    bd = pal.get(f"celda_{metric}_{suf}_bd") or pal.get(f"celda_{suf}_bd")
    tx = pal.get(f"celda_{metric}_{suf}_tx") or pal.get(f"tasa_{suf}_tx") or "#fff"

    parts = []
    if bg:
        parts.append(f"background-color:{bg}")
    if bd:
        parts.append(f"border:2px solid {bd}")
    if tx:
        parts.append(f"color:{tx}")

    parts.append("text-align:center;font-weight:600;border-radius:6px;")
    return ";".join(parts)


def apply_cell_styles(data: list[dict], paleta: dict) -> None:
    for it in data:
        if "nivel_nv" in it:
            it["style_nv"] = style_for("vivos", it["nivel_nv"], paleta)
        if "nivel_des" in it:
            it["style_des"] = style_for("destetados", it["nivel_des"], paleta)
        if "nivel_peso" in it:
            it["style_peso"] = style_for("peso", it["nivel_peso"], paleta)
        if "nivel_tasa" in it:
            it["style_tasa"] = style_for("tasa", it["nivel_tasa"], paleta)


def resolve_param_ruta() -> str:
    try:
        return url_for("parametros.ver", seccion="nacimientos")
    except Exception:
        try:
            return url_for("nacimientos.parametros_nacimientos")
        except Exception:
            try:
                return url_for("parametros")
            except Exception:
                return "/parametros/nacimientos"


def build_nacimientos_page_context(
    *,
    df_nacimientos: pd.DataFrame,
    ins_df: Optional[pd.DataFrame] = None,
    request_args: Mapping[str, Any],
    db_path_display: str,
    perfil_granja: Any,
    parametros_json_path: str,
) -> NacimientosPageResult:
    """
    Arma el dict para render_template('nacimientos.html', **context).
    Errores de validación (ej. sin columna fecha) → error_text + error_status.
    """
    perfil_activo = (perfil_granja or "default").strip() or "default"

    df, err = normalize_nacimientos_dataframe(df_nacimientos, ins_df)
    if err:
        return NacimientosPageResult(error_text=err, error_status=400)

    conflictos_intervalo = conflictos_intervalo_en_dataframe(df)
    conflictos_intervalo = filtrar_conflictos_ignorados(conflictos_intervalo)

    df_filtrado = apply_request_filters(df, request_args)
    resumen_filtro = build_resumen_filtro(df_filtrado)

    # Usar df_filtrado: si no, la tabla muestra eventos/resúmenes de toda la base
    # aunque el usuario haya filtrado por madre, fechas o padrillo.
    data, viabilidad_mes = build_events_and_summaries(df_filtrado)

    filtros_ui = {
        "madre": (request_args.get("madre", "") or "").strip(),
        "desde_madre": (request_args.get("desde_madre", "") or "").strip(),
        "hasta_madre": (request_args.get("hasta_madre", "") or "").strip(),
        "padrillo": (request_args.get("padrillo", "") or "").strip(),
        "inicio": (request_args.get("inicio", "") or "").strip(),
        "fin": (request_args.get("fin", "") or "").strip(),
    }

    cfg = load_parametros_nacimientos_json(parametros_json_path)
    colores_cfg = dict(cfg.get("colores") or {})
    umbrales_cfg = deep_merge(DEFAULTS_UMBRAL, cfg.get("umbrales") or {})
    adv = cfg.get("umbrales_avanzados") or {}

    apply_umbrales_avanzados(umbrales_cfg, colores_cfg, adv)
    paleta = palette_with_metric_overrides(PALETA_BASE, colores_cfg)

    apply_metric_levels(data, colores_cfg, umbrales_cfg)
    apply_cell_styles(data, paleta)

    param_ruta = resolve_param_ruta()

    return NacimientosPageResult(
        context={
            "data": data,
            "resumen_filtro": resumen_filtro,
            "paleta": paleta,
            "umbrales": umbrales_cfg,
            "param_ruta": param_ruta,
            "viabilidad_mes": viabilidad_mes,
            "perfil_activo": perfil_activo,
            "db_path": db_path_display,
            "filtros_ui": filtros_ui,
            "conflictos_intervalo_partos": conflictos_intervalo[:80],
            "conflictos_intervalo_partos_total": len(conflictos_intervalo),
            "dias_min_entre_partos": DIAS_MIN_ENTRE_PARTOS,
        }
    )
