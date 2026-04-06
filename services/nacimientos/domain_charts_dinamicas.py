"""
Estadísticas dinámicas de nacimientos (Plotly). Sin acceso a BD.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Any, Mapping, Optional, Union

import numpy as np
import pandas as pd
import plotly.graph_objs as go
import plotly.io as pio


def estadisticas_nacimientos_dinamicas_template_kwargs(
    df: pd.DataFrame, args: Mapping[str, Any]
) -> Union[dict[str, Any], tuple[str, int]]:
    """
    Retorna dict con grafico_html, mensaje para estadisticas_dinamicas.html,
    o (mensaje_error, status_code).
    """
    def _norm_token(s: str) -> str:
        s = (s or "").strip().lower()
        s = "".join(
            c for c in unicodedata.normalize("NFD", s)
            if unicodedata.category(c) != "Mn"
        )
        return re.sub(r"\W+", " ", s).strip()

    def _canon_metric(m_raw: str) -> str:

        t = _norm_token(m_raw)

        mapping = {
            "nacidos vivos": "nacidos_vivos",
            "nacidos total": "nacidos_totales",
            "nacidos totales": "nacidos_totales",
            "totales nacidos": "nacidos_totales",
            "destetados": "destetados",
            "peso promedio": "peso_promedio",
            "tasa de destete": "tasa_destete",
            "promedio de nacidos por madre": "promedio_nacidos_x_madre",
            "promedio nacidos por madre": "promedio_nacidos_x_madre",
            "promedio de destetados por madre": "promedio_destetados_x_madre",
            "promedio destetados por madre": "promedio_destetados_x_madre",
            "partos": "partos",
            "partos conteo": "partos",
            "partos conteo de eventos": "partos",
            "conteo de eventos": "partos",
            "eventos": "partos",
        }

        return mapping.get(t, t)

    MESES_ES = (
        "Ene",
        "Feb",
        "Mar",
        "Abr",
        "May",
        "Jun",
        "Jul",
        "Ago",
        "Sep",
        "Oct",
        "Nov",
        "Dic",
    )

    def _mes_etiqueta(ts: pd.Timestamp) -> str:
        return f"{MESES_ES[int(ts.month) - 1]} {int(ts.year)}"
    # -------------------------------------------------------
    # Normalización columnas
    # -------------------------------------------------------

    df.columns = (
        df.columns
        .str.strip()
        .str.lower()
        .str.replace(" ", "_")
    )

    if "madre" not in df.columns or "fecha" not in df.columns:
        return "La tabla nacimientos debe incluir columnas madre y fecha.", 400

    # -------------------------------------------------------
    # Limpieza
    # -------------------------------------------------------

    df = df[
        ~df["madre"]
        .astype(str)
        .str.lower()
        .str.contains("resumen|total|semanal|mensual|anual", na=False)
    ]

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce", dayfirst=True)
    df = df[df["fecha"].notna()]

    # Quitar fechas fuera de rango razonable (evita eje 1970… por epoch / basura)
    _hoy = pd.Timestamp.today().normalize()
    _min_op = pd.Timestamp("1990-01-01")
    _max_op = _hoy + pd.Timedelta(days=800)
    df = df[(df["fecha"] >= _min_op) & (df["fecha"] <= _max_op)]

    # Numérico solo para filtros por rango de madre (no pisar la columna madre)
    df["_madre_num"] = pd.to_numeric(df["madre"], errors="coerce")

    # -------------------------------------------------------
    # Asegurar columnas
    # -------------------------------------------------------

    for c in (
        "nacidos_vivos",
        "destetados",
        "peso_promedio",
        "nacidos_muertos",
        "momias",
    ):

        if c not in df.columns:
            df[c] = 0

        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)

    # nacidos totales
    df["nacidos_totales"] = (
        df["nacidos_vivos"]
        + df["nacidos_muertos"]
        + df["momias"]
    )

    # -------------------------------------------------------
    # Filtros GET
    # -------------------------------------------------------

    inicio = (args.get("inicio") or "").strip()
    fin = (args.get("fin") or "").strip()

    agrupamiento = (
        args.get("agrupamiento", "mes") or "mes"
    ).lower()

    metrica = _canon_metric(
        args.get("metrica", "nacidos_vivos")
    )

    def _opt_float(m: Mapping[str, Any], key: str):
        v = m.get(key)
        if v is None or v == "":
            return None
        try:
            return float(str(v).replace(",", "."))
        except (TypeError, ValueError):
            return None

    madre_min = _opt_float(args, "madre_min")
    madre_max = _opt_float(args, "madre_max")

    if madre_min is not None or madre_max is not None:
        mn = df["_madre_num"]
        mask = mn.notna()
        if madre_min is not None:
            mask = mask & (mn >= madre_min)
        if madre_max is not None:
            mask = mask & (mn <= madre_max)
        df = df[mask]

    if inicio:
        t0 = pd.to_datetime(inicio, errors="coerce", dayfirst=True)
        if pd.notna(t0):
            df = df[df["fecha"] >= t0.normalize()]

    if fin:
        t1 = pd.to_datetime(fin, errors="coerce", dayfirst=True)
        if pd.notna(t1):
            df = df[df["fecha"] <= t1.normalize() + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)]

    # excluir eventos sin destete cuando corresponde

    if metrica in (
        "destetados",
        "peso_promedio",
        "tasa_destete",
        "promedio_destetados_x_madre",
    ):
        df = df[df["destetados"] > 0]

    if df.empty:
        return {
            "grafico_html": None,
            "mensaje": "No hay datos para mostrar (revisá filtros o fechas en la base).",
        }

    # -------------------------------------------------------
    # Etiquetas de eje X y orden cronológico (evita Timestamp → eje tipo fecha en Plotly)
    # -------------------------------------------------------

    def _assign_grupo_temporal(dfx: pd.DataFrame, agr: str) -> pd.DataFrame:
        """Añade columna 'grupo' (str) y '_grupo_ord' (int) para ordenar."""
        out = dfx.copy()
        if agr == "semana":
            ic = out["fecha"].dt.isocalendar()
            y = ic["year"].astype(int)
            w = ic["week"].astype(int)
            out["_grupo_ord"] = y * 100 + w
            out["grupo"] = y.astype(str) + "-S" + w.astype(str).str.zfill(2)
        elif agr == "mes":
            per = out["fecha"].dt.to_period("M")
            out["_grupo_ord"] = (
                out["fecha"].dt.year.astype(int) * 100
                + out["fecha"].dt.month.astype(int)
            )
            out["grupo"] = per.astype(str)
        elif agr in ("anio", "año", "ano"):
            out["_grupo_ord"] = out["fecha"].dt.year.astype(int)
            out["grupo"] = out["fecha"].dt.year.astype(str)
        else:
            raise ValueError("agrupamiento temporal inválido")
        return out

    xaxis_title = "Período"
    use_category_axis = True

    try:

        if metrica == "promedio_nacidos_x_madre":
            # Siempre por madre (una barra por ID), orden numérico cuando se puede
            df_ok = df[df["nacidos_vivos"] > 0].copy()
            df_ok = df_ok[df_ok["_madre_num"].notna()]
            if df_ok.empty:
                agrupado = pd.Series(dtype=float)
            else:
                agrupado = df_ok.groupby("_madre_num", sort=False)["nacidos_vivos"].mean()
                agrupado.index = agrupado.index.astype(int).astype(str)

                def _mid_sort(k):
                    try:
                        return int(float(str(k)))
                    except Exception:
                        return 10**9

                agrupado = agrupado.reindex(sorted(agrupado.index, key=_mid_sort))
            xaxis_title = "Madre (ID)"
            use_category_axis = True

        elif agrupamiento == "madre":
            df = df[df["_madre_num"].notna()]
            df["grupo"] = df["_madre_num"].astype(int).astype(str)
            df["_grupo_ord"] = df["_madre_num"].astype(int)

            if metrica == "nacidos_vivos":
                agrupado = df.groupby("grupo", sort=False)["nacidos_vivos"].sum()
            elif metrica == "nacidos_totales":
                agrupado = df.groupby("grupo", sort=False)["nacidos_totales"].sum()
            elif metrica == "destetados":
                agrupado = df.groupby("grupo", sort=False)["destetados"].sum()
            elif metrica == "peso_promedio":
                df["_pw"] = df["peso_promedio"] * df["destetados"]
                _num = df.groupby("grupo", sort=False)["_pw"].sum()
                _den = df.groupby("grupo", sort=False)["destetados"].sum()
                agrupado = (_num / _den.replace(0, np.nan)).fillna(0.0)
                df.drop(columns=["_pw"], errors="ignore", inplace=True)
            elif metrica == "tasa_destete":
                datos = df.groupby("grupo", sort=False)[["nacidos_vivos", "destetados"]].sum()
                datos = datos[datos["nacidos_vivos"] > 0]
                agrupado = (datos["destetados"] / datos["nacidos_vivos"]) * 100
            elif metrica == "promedio_destetados_x_madre":
                df_des = df[(df["destetados"] > 0)]
                dest_sum = df_des.groupby("grupo", sort=False)["destetados"].sum()
                madres_u = df_des.groupby("grupo", sort=False)["_madre_num"].nunique()
                agrupado = dest_sum / madres_u.replace(0, np.nan)
            elif metrica == "partos":
                agrupado = df[df["nacidos_vivos"] > 0].groupby("grupo", sort=False).size()
            else:
                return "Métrica inválida", 400

            order_map = df.groupby("grupo")["_grupo_ord"].min().sort_values()
            agrupado = agrupado.reindex(order_map.index.astype(str)).dropna()
            xaxis_title = "Madre (ID)"

        else:
            df = _assign_grupo_temporal(df, agrupamiento)

            if metrica == "nacidos_vivos":
                tmp = df.groupby(["grupo", "_grupo_ord"], sort=False)["nacidos_vivos"].sum().reset_index()
            elif metrica == "nacidos_totales":
                tmp = df.groupby(["grupo", "_grupo_ord"], sort=False)["nacidos_totales"].sum().reset_index()
            elif metrica == "destetados":
                tmp = df.groupby(["grupo", "_grupo_ord"], sort=False)["destetados"].sum().reset_index()
            elif metrica == "peso_promedio":
                df["_pw"] = df["peso_promedio"] * df["destetados"]
                _num = df.groupby(["grupo", "_grupo_ord"], sort=False)["_pw"].sum()
                _den = df.groupby(["grupo", "_grupo_ord"], sort=False)["destetados"].sum()
                ser_p = (_num / _den.replace(0, np.nan)).fillna(0.0)
                tmp = ser_p.reset_index(name="valor")
                df.drop(columns=["_pw"], errors="ignore", inplace=True)
            elif metrica == "tasa_destete":
                tmp = df.groupby(["grupo", "_grupo_ord"], sort=False)[["nacidos_vivos", "destetados"]].sum()
                tmp = tmp[tmp["nacidos_vivos"] > 0].reset_index()
                tmp["valor"] = (tmp["destetados"] / tmp["nacidos_vivos"]) * 100
                tmp = tmp[["grupo", "_grupo_ord", "valor"]]
            elif metrica == "promedio_destetados_x_madre":
                df_des = df[(df["destetados"] > 0) & (df["_madre_num"].notna())]
                dest_sum = df_des.groupby(["grupo", "_grupo_ord"], sort=False)["destetados"].sum()
                madres_u = df_des.groupby(["grupo", "_grupo_ord"], sort=False)["_madre_num"].nunique()
                tmp = (dest_sum / madres_u.replace(0, np.nan)).reset_index(name="valor")
            elif metrica == "partos":
                tmp = (
                    df[df["nacidos_vivos"] > 0]
                    .groupby(["grupo", "_grupo_ord"], sort=False)
                    .size()
                    .reset_index(name="valor")
                )
            else:
                return "Métrica inválida", 400

            tmp = tmp.sort_values("_grupo_ord")
            if "valor" not in tmp.columns:
                val_col = [c for c in tmp.columns if c not in ("grupo", "_grupo_ord")][0]
                agrupado = pd.Series(tmp[val_col].values, index=tmp["grupo"].astype(str))
            else:
                agrupado = pd.Series(tmp["valor"].values, index=tmp["grupo"].astype(str))

            # Etiquetas de eje más legibles para mes / año
            if agrupamiento == "mes":
                xaxis_title = "Mes"
                new_idx = []
                for g in agrupado.index.astype(str):
                    try:
                        per = pd.Period(g, freq="M")
                        ts = per.to_timestamp()
                        new_idx.append(_mes_etiqueta(ts))
                    except Exception:
                        new_idx.append(g)
                agrupado.index = new_idx
            elif agrupamiento == "semana":
                xaxis_title = "Semana (ISO)"
            elif agrupamiento in ("anio", "año", "ano"):
                xaxis_title = "Año"

    except Exception as e:

        return f"Error procesando métrica: {str(e)}", 500

    agrupado = agrupado.replace([np.inf, -np.inf], np.nan).dropna()
    if hasattr(agrupado, "index") and len(agrupado) == 0:
        return {
            "grafico_html": None,
            "mensaje": "No hay datos para mostrar con la combinación elegida.",
        }

    etiquetas = [str(e) for e in agrupado.index.tolist()]
    valores = np.asarray(agrupado.values, dtype=float)
    mean_value = float(np.nanmean(valores)) if len(valores) else 0.0

    # -------------------------------------------------------
    # Texto eje Y / hover
    # -------------------------------------------------------

    metric_titles = {
        "nacidos_vivos": "Nacidos vivos",
        "nacidos_totales": "Nacidos totales",
        "destetados": "Destetados",
        "peso_promedio": "Peso promedio (kg)",
        "tasa_destete": "Tasa de destete (%)",
        "promedio_nacidos_x_madre": "Promedio nacidos vivos por madre",
        "promedio_destetados_x_madre": "Promedio destetados por madre",
        "partos": "Cantidad de partos",
    }
    y_title = metric_titles.get(metrica, metrica.replace("_", " ").title())
    is_percent = metrica == "tasa_destete"

    def _fmt_val(v: float) -> str:
        if is_percent:
            return f"{v:.1f}%"
        if isinstance(v, float) and abs(v - round(v)) > 1e-6:
            return f"{v:.2f}"
        return f"{v:.0f}"

    customdata = list(zip(etiquetas, [_fmt_val(float(v)) for v in valores]))

    BG_DARK = "#0f172a"
    BG_PLOT = "#020617"
    TEXT_MAIN = "#e2e8f0"
    TEXT_MUTED = "#94a3b8"
    ACCENT = "#38bdf8"

    series = [
        go.Bar(
            x=etiquetas,
            y=valores,
            name="Datos",
            marker_color=ACCENT,
            marker_line_width=0,
            text=[_fmt_val(float(v)) for v in valores],
            textposition="outside",
            textfont=dict(size=10, color=TEXT_MAIN),
            customdata=customdata,
            hovertemplate=(
                "<b>%{customdata[0]}</b><br>"
                + y_title
                + ": %{customdata[1]}<extra></extra>"
            ),
            hoverlabel=dict(bgcolor="#1e293b", font_size=12, font_color=TEXT_MAIN),
        )
    ]

    shapes = [
        dict(
            type="line",
            y0=mean_value,
            y1=mean_value,
            x0=-0.5,
            x1=len(etiquetas) - 0.5,
            line=dict(dash="dash", color="#facc15", width=2),
            layer="below",
        )
    ]

    annotations = [
        dict(
            x=1.01,
            y=mean_value,
            xref="paper",
            yref="y",
            xanchor="left",
            text=f"Prom: {_fmt_val(mean_value)}",
            showarrow=False,
            font=dict(size=12, color="#facc15"),
            bgcolor="rgba(15,23,42,0.92)",
            borderpad=4,
        )
    ]

    layout = go.Layout(
        title=dict(text="Estadísticas dinámicas", font=dict(size=16, color=TEXT_MAIN)),
        font=dict(color=TEXT_MUTED, size=11),
        paper_bgcolor=BG_DARK,
        plot_bgcolor=BG_PLOT,
        height=600,
        margin=dict(l=56, r=120, t=56, b=140),
        xaxis=dict(
            title=dict(text=xaxis_title, font=dict(color=TEXT_MUTED)),
            type="category" if use_category_axis else "-",
            categoryorder="array",
            categoryarray=etiquetas,
            tickangle=-45,
            tickfont=dict(size=9, color=TEXT_MUTED),
            gridcolor="rgba(148,163,184,0.12)",
            zeroline=False,
        ),
        yaxis=dict(
            title=dict(text=y_title, font=dict(color=TEXT_MUTED)),
            tickfont=dict(color=TEXT_MUTED),
            gridcolor="rgba(148,163,184,0.12)",
            zeroline=False,
        ),
        shapes=shapes,
        annotations=annotations,
        showlegend=False,
    )

    fig = go.Figure(data=series, layout=layout)

    plot_html = pio.to_html(
        fig,
        full_html=False,
        include_plotlyjs="cdn",
        config={"displayModeBar": True, "responsive": True},
    )

    return {
        "grafico_html": plot_html,
        "mensaje": None,
    }
