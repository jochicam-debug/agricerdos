"""
Transformación de datos para la plantilla ``nacimientos_informe_pdf.html`` (sin HTTP ni pdfkit).
"""
from __future__ import annotations

import unicodedata
from datetime import timedelta
from typing import Any, Optional

import pandas as pd


def build_informe_pdf_template_context_from_df(
    df: pd.DataFrame,
    semana: Optional[int],
    anio: int,
) -> tuple[Optional[tuple[str, int]], dict[str, Any]]:
    """
    Retorna ``(None, ctx)`` si OK, o ``((mensaje, status), {})`` si falla validación de columnas.
    ``ctx`` incluye ``semana``, ``anio``, ``datos``, ``totales``.
    """

    def norm_header(x: str) -> str:
        x = str(x or "").strip().lower()
        x = "".join(c for c in unicodedata.normalize("NFKD", x) if not unicodedata.combining(c))
        return x.replace(" ", "").replace("\u00a0", "")

    def find_col(frame, *cands):
        for c in cands:
            if c in frame.columns:
                return c
        return None

    def to_int(v):
        try:
            v = pd.to_numeric(v)
            if pd.isna(v):
                return 0
            return int(v)
        except Exception:
            return 0

    df = df.copy()
    df.columns = [norm_header(c) for c in df.columns]
    if "fecha" not in df.columns or "madre" not in df.columns:
        return ("❌ La tabla nacimientos debe tener columnas 'fecha' y 'madre'.", 400), {}

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce", dayfirst=True)
    iso = df["fecha"].dt.isocalendar()
    df["iso_year"] = iso["year"]
    df["iso_week"] = iso["week"]

    datos: list[dict[str, Any]] = []
    totales = dict(
        vivos=0,
        muertos=0,
        maternidad=0,
        momias=0,
        aplastados=0,
        destetados=0,
        ced=0,
        rec=0,
    )

    if semana:
        df_f = df[(df["iso_week"] == semana) & (df["iso_year"] == anio)].copy()
        df_f = df_f.sort_values("fecha", na_position="last")

        c_vivos = find_col(df_f, "nacidosvivos", "nacidos_vivos", "vivos")
        c_muertos = find_col(df_f, "nacidosmuertos", "nacidos_muertos", "muertos")
        c_mat = find_col(
            df_f,
            "muertosenmaternidad",
            "muertos_en_maternidad",
            "maternidad",
            "muertosmaternidad",
        )
        c_mom = find_col(df_f, "momias")
        c_apl = find_col(df_f, "aplastados")
        c_dest = find_col(df_f, "destetados")
        c_ced = find_col(df_f, "ced")
        c_rec = find_col(df_f, "rec")
        c_padr = find_col(df_f, "padrillo")
        c_pprom = find_col(
            df_f,
            "pesopromedio(kg)",
            "pesopromedio",
            "peso_promedio(kg)",
            "peso_promedio",
        )
        c_pcam = find_col(df_f, "pesocamada(kg)", "pesocamada", "peso_camada(kg)", "peso_camada")
        c_obs = find_col(df_f, "observaciones", "observacion")

        c_fdest = None
        for c in ["fechadestete", "fechadest", "destete", "fecha_destete"]:
            if c in df_f.columns:
                c_fdest = c
                df_f[c] = pd.to_datetime(df_f[c], errors="coerce", dayfirst=True)
                break

        for _, r in df_f.iterrows():
            if c_fdest and pd.notna(r.get(c_fdest)):
                fd = r.get(c_fdest)
            elif pd.notna(r.get("fecha")):
                fd = r["fecha"] + timedelta(days=21)
            else:
                fd = None

            fila = {
                "madre": r.get("madre", ""),
                "fecha_nac": r["fecha"].strftime("%Y-%m-%d") if pd.notna(r["fecha"]) else "—",
                "fecha_dest": fd.strftime("%Y-%m-%d") if pd.notna(fd) else "—",
                "padrillo": r.get(c_padr, "") if c_padr else "",
                "vivos": to_int(r.get(c_vivos)) if c_vivos else 0,
                "muertos": to_int(r.get(c_muertos)) if c_muertos else 0,
                "maternidad": to_int(r.get(c_mat)) if c_mat else 0,
                "momias": to_int(r.get(c_mom)) if c_mom else 0,
                "aplastados": to_int(r.get(c_apl)) if c_apl else 0,
                "destetados": to_int(r.get(c_dest)) if c_dest else 0,
                "ced": to_int(r.get(c_ced)) if c_ced else 0,
                "rec": to_int(r.get(c_rec)) if c_rec else 0,
                "peso_prom": r.get(c_pprom) if (c_pprom and c_pprom in df_f.columns) else None,
                "peso_camada": r.get(c_pcam) if (c_pcam and c_pcam in df_f.columns) else None,
                "obs": r.get(c_obs, "") if c_obs else "",
            }
            datos.append(fila)
            totales["vivos"] += fila["vivos"]
            totales["muertos"] += fila["muertos"]
            totales["maternidad"] += fila["maternidad"]
            totales["momias"] += fila["momias"]
            totales["aplastados"] += fila["aplastados"]
            totales["destetados"] += fila["destetados"]
            totales["ced"] += fila["ced"]
            totales["rec"] += fila["rec"]

    return None, {
        "semana": semana,
        "anio": anio,
        "datos": datos,
        "totales": totales,
    }
