"""Agregaciones y gráficos Plotly para ``/estadisticas_ventas_animales`` (sin rutas HTTP)."""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Mapping

import numpy as np
import pandas as pd
import plotly.graph_objs as go
import plotly.io as pio

from services.finanzas.ventas_animales_domain import canon_metrica_estadisticas


def _is_datetime_index(idx: Any) -> bool:
    try:
        if isinstance(idx, (pd.DatetimeIndex, pd.PeriodIndex)):
            return True
        if len(idx) == 0:
            return False
        return isinstance(idx[0], pd.Timestamp)
    except Exception:
        return False


def _grafico_mensual_simple(
    etiquetas: list[str],
    valores: list[float],
    titulo: str,
    y_title: str,
    formato: str = "%.0f",
) -> str | None:
    if not etiquetas or not valores:
        return None
    valores_arr = np.array(valores, dtype=float)
    prom = float(np.mean(valores_arr))
    textos = [f"{x}<br>{formato % v}" for x, v in zip(etiquetas, valores)]
    legend_prom = f"📈 Promedio: {formato % prom}"
    fig_m = go.Figure(
        data=[
            go.Bar(
                x=etiquetas,
                y=valores,
                width=[0.6] * len(etiquetas),
                text=textos,
                textposition="auto",
                hoverinfo="text",
                name="📊 Datos",
            ),
            go.Scatter(
                x=[None],
                y=[None],
                mode="lines",
                line=dict(dash="dash", width=2),
                name=legend_prom,
            ),
        ]
    )
    fig_m.update_layout(
        title=dict(text=titulo, font=dict(size=16), x=0.5),
        xaxis=dict(title="Mes", tickangle=45, type="category"),
        yaxis=dict(title=y_title),
        height=420,
        margin=dict(l=60, r=220, t=50, b=90),
        plot_bgcolor="#f9f9f9",
        paper_bgcolor="#ffffff",
        bargap=0.15,
        bargroupgap=0.05,
        shapes=[
            dict(
                type="line",
                y0=prom,
                y1=prom,
                x0=-0.5,
                x1=len(etiquetas) - 0.5,
                line=dict(dash="dash", width=2, color="#e74c3c"),
            )
        ],
        legend=dict(
            orientation="v",
            x=1.02,
            xanchor="left",
            y=0.98,
            yanchor="top",
            font=dict(size=16, color="#2c3e50"),
            bgcolor="rgba(255,255,255,0.95)",
            bordercolor="rgba(0,0,0,.2)",
            borderwidth=1,
        ),
        annotations=[
            dict(
                x=0.99,
                y=0.5,
                xanchor="left",
                yanchor="middle",
                xref="paper",
                yref="paper",
                text=f"<b>PROMEDIO</b><br><span style='font-size:22px;'>{formato % prom}</span>",
                showarrow=False,
                font=dict(size=14),
                align="left",
                bgcolor="rgba(231,76,60,0.15)",
                borderpad=10,
            )
        ],
    )
    return pio.to_html(fig_m, full_html=False)


def build_estadisticas_ventas_animales_context(
    rows: list[Mapping[str, Any]],
    args: Mapping[str, Any],
) -> dict[str, Any] | tuple[str, int]:
    """
    Retorna kwargs para ``estadisticas_ventas_animales.html`` o ``(mensaje_error, código_http)``.
    """
    empty = {
        "grafico_html": None,
        "grafico_capones": None,
        "grafico_madres_descarte": None,
        "grafico_facturacion": None,
        "grafico_precio_prom_capon": None,
        "grafico_peso_prom_capon": None,
        "mensaje": None,
    }

    if not rows:
        return {**empty, "mensaje": "No hay ventas cargadas para mostrar."}

    df = pd.DataFrame(rows)
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")

    if "fecha" not in df.columns:
        return "La tabla 'ventas' debe incluir la columna 'fecha'.", 400

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df = df[df["fecha"].notna()].copy()

    if df.empty:
        return {**empty, "mensaje": "No hay fechas válidas en la tabla de ventas."}

    for c in ["cantidad", "peso_total", "peso_promedio", "precio_kg", "precio_total", "peso_res", "rinde"]:
        if c not in df.columns:
            df[c] = 0
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0)

    if "cliente" not in df.columns:
        df["cliente"] = ""
    df["cliente"] = df["cliente"].fillna("").astype(str).str.strip()

    if "tipo_venta" not in df.columns:
        df["tipo_venta"] = "capones"
    df["tipo_venta"] = df["tipo_venta"].fillna("capones").astype(str).str.strip().str.lower()

    inicio = args.get("inicio")
    fin = args.get("fin")
    agrupamiento = (args.get("agrupamiento", "mes") or "mes").lower()
    metrica = canon_metrica_estadisticas(str(args.get("metrica", "cantidad")))
    cliente = (args.get("cliente") or "").strip().lower()
    tipo_venta = (args.get("tipo_venta") or "").strip().lower()

    if inicio:
        fecha_inicio = pd.to_datetime(inicio, errors="coerce")
        if pd.notna(fecha_inicio):
            df = df[df["fecha"] >= fecha_inicio]

    if fin:
        fecha_fin = pd.to_datetime(fin, errors="coerce")
        if pd.notna(fecha_fin):
            df = df[df["fecha"] <= fecha_fin]

    if cliente:
        df = df[df["cliente"].str.lower().str.contains(cliente, na=False)]

    if tipo_venta:
        df = df[df["tipo_venta"] == tipo_venta]

    if df.empty:
        return {**empty, "mensaje": "No hay datos para mostrar con los filtros seleccionados."}

    if agrupamiento == "cliente":
        df["grupo"] = df["cliente"].replace("", "Sin cliente")
        agrupamiento_real = "cliente"
    elif agrupamiento == "semana":
        df["grupo"] = df["fecha"].dt.to_period("W").dt.start_time
        agrupamiento_real = "semana"
    elif agrupamiento == "mes":
        df["grupo"] = df["fecha"].dt.to_period("M").dt.start_time
        agrupamiento_real = "mes"
    elif agrupamiento in ("anio", "año", "ano"):
        df["grupo"] = pd.to_datetime(df["fecha"].dt.year.astype(str), format="%Y", errors="coerce")
        agrupamiento_real = "anio"
    else:
        return "Agrupamiento inválido", 400

    try:
        if metrica == "cantidad":
            agrupado = df.groupby("grupo")["cantidad"].sum()
        elif metrica == "peso_total":
            agrupado = df.groupby("grupo")["peso_total"].sum()
        elif metrica == "peso_promedio":
            datos = df.groupby("grupo")[["peso_total", "cantidad"]].sum()
            datos = datos[datos["cantidad"] > 0]
            agrupado = datos["peso_total"] / datos["cantidad"]
        elif metrica == "precio_kg":
            datos = df.groupby("grupo")[["precio_total", "peso_total"]].sum()
            datos = datos[datos["peso_total"] > 0]
            agrupado = datos["precio_total"] / datos["peso_total"]
        elif metrica == "peso_res":
            datos = df[df["peso_res"] > 0].copy()
            agrupado = datos.groupby("grupo")["peso_res"].sum()
        elif metrica == "rinde":
            datos = df[df["peso_res"] > 0].copy()
            if datos.empty:
                agrupado = pd.Series(dtype="float64")
            else:
                sumas = datos.groupby("grupo")[["peso_res", "peso_total"]].sum()
                sumas = sumas[sumas["peso_total"] > 0]
                agrupado = (sumas["peso_res"] / sumas["peso_total"]) * 100
        else:
            return "Métrica inválida", 400
    except Exception as e:
        return f"Error al procesar la métrica: {str(e)}", 500

    agrupado = agrupado.dropna()
    if agrupado.empty:
        return {**empty, "mensaje": "No hay datos luego del agrupamiento."}

    idx = agrupado.index

    if agrupamiento_real in ("semana", "mes", "anio") and _is_datetime_index(idx):
        if agrupamiento_real == "semana":
            etiquetas = []
            for e in idx:
                f0 = pd.to_datetime(e, errors="coerce")
                if pd.isna(f0):
                    etiquetas.append(str(e))
                else:
                    etiquetas.append(f"{f0.strftime('%d %b')} - {(f0 + timedelta(days=6)).strftime('%d %b')}")
        elif agrupamiento_real == "mes":
            etiquetas = []
            for e in idx:
                d = pd.to_datetime(e, errors="coerce")
                etiquetas.append(d.strftime("%b %Y") if not pd.isna(d) else str(e))
        else:
            etiquetas = []
            for e in idx:
                d = pd.to_datetime(e, errors="coerce")
                etiquetas.append(d.strftime("%Y") if not pd.isna(d) else str(e))
    else:
        etiquetas = [str(e) for e in idx]

    valores = agrupado.values

    titulos_metricas = {
        "cantidad": "Cantidad",
        "peso_total": "Peso Total (kg)",
        "peso_promedio": "Peso Promedio (kg)",
        "precio_kg": "Precio por Kg",
        "peso_res": "Peso Res (kg)",
        "rinde": "Rinde (%)",
    }
    y_title_text = titulos_metricas.get(metrica, metrica.replace("_", " ").title())

    mean_value = float(pd.Series(valores).mean())
    mean_name = f"📈 Promedio: {mean_value:.2f}"

    textos = [f"{x}<br>{y_title_text}: {round(float(v), 2)}" for x, v in zip(etiquetas, valores)]

    series = [
        go.Bar(
            x=etiquetas,
            y=valores,
            width=[0.6] * len(etiquetas),
            name="📊 Datos",
            text=textos,
            textposition="auto",
            hoverinfo="text",
        ),
        go.Scatter(
            x=[None],
            y=[None],
            mode="lines",
            line=dict(dash="dash", width=2),
            name=mean_name,
        ),
    ]

    shapes = [
        dict(
            type="line",
            y0=mean_value,
            y1=mean_value,
            x0=-0.5,
            x1=len(etiquetas) - 0.5,
            line=dict(dash="dash"),
        )
    ]

    height = 600 if agrupamiento_real in ("semana", "mes", "anio") else 500

    layout = go.Layout(
        title=dict(text="📊 Estadísticas Dinámicas de Ventas", font=dict(size=20, color="#2c3e50"), x=0.5),
        xaxis=dict(
            title=dict(text=agrupamiento_real.title(), font=dict(size=14)),
            tickangle=45,
            tickfont=dict(size=12),
            type="category",
            automargin=True,
        ),
        yaxis=dict(title=dict(text=y_title_text, font=dict(size=14)), tickfont=dict(size=12)),
        plot_bgcolor="#f9f9f9",
        paper_bgcolor="#ffffff",
        hovermode="closest",
        margin=dict(l=60, r=360, t=90, b=100),
        height=height,
        bargap=0.15,
        bargroupgap=0.1,
        shapes=shapes,
        legend=dict(
            orientation="v",
            x=1.02,
            xanchor="left",
            y=1.0,
            yanchor="top",
            bgcolor="rgba(255,255,255,0.95)",
            bordercolor="rgba(0,0,0,.12)",
            borderwidth=1,
            font=dict(size=16),
            traceorder="normal",
        ),
        annotations=[
            dict(
                x=0.99,
                y=0.5,
                xanchor="left",
                yanchor="middle",
                xref="paper",
                yref="paper",
                text=f"<b>PROMEDIO</b><br><span style='font-size:22px;'>{mean_value:.2f}</span>",
                showarrow=False,
                font=dict(size=14),
                align="left",
                bgcolor="rgba(231,76,60,0.15)",
                borderpad=10,
            )
        ],
        barmode="group",
    )

    fig = go.Figure(data=series, layout=layout)
    fig.update_traces(hovertemplate="%{text}<extra></extra>", selector=dict(type="bar"))
    plot_html = pio.to_html(fig, full_html=False)

    df["mes"] = df["fecha"].dt.to_period("M").dt.start_time
    graficos_mensuales: dict[str, str | None] = {}

    df_cap = df[df["tipo_venta"] == "capones"]
    if not df_cap.empty:
        ag_cap = df_cap.groupby("mes")["cantidad"].sum()
        etq = [pd.to_datetime(e).strftime("%b %Y") for e in ag_cap.index]
        graficos_mensuales["capones"] = _grafico_mensual_simple(
            etq, ag_cap.values.tolist(), "Capones vendidos por mes", "Cantidad"
        )

    df_mad = df[df["tipo_venta"] == "madres_descarte"]
    if not df_mad.empty:
        ag_mad = df_mad.groupby("mes")["cantidad"].sum()
        etq = [pd.to_datetime(e).strftime("%b %Y") for e in ag_mad.index]
        graficos_mensuales["madres_descarte"] = _grafico_mensual_simple(
            etq, ag_mad.values.tolist(), "Madres de descarte por mes", "Cantidad"
        )

    ag_fac = df.groupby("mes")["precio_total"].sum()
    if not ag_fac.empty:
        etq = [pd.to_datetime(e).strftime("%b %Y") for e in ag_fac.index]
        graficos_mensuales["facturacion"] = _grafico_mensual_simple(
            etq, ag_fac.values.tolist(), "Facturación total por mes", "$", "%.2f"
        )

    if not df_cap.empty:
        ag_cap2 = df_cap.groupby("mes").agg({"precio_total": "sum", "cantidad": "sum"})
        ag_cap2 = ag_cap2[ag_cap2["cantidad"] > 0]
        ag_cap2["precio_prom"] = ag_cap2["precio_total"] / ag_cap2["cantidad"]
        if not ag_cap2.empty:
            etq = [pd.to_datetime(e).strftime("%b %Y") for e in ag_cap2.index]
            graficos_mensuales["precio_prom_capon"] = _grafico_mensual_simple(
                etq, ag_cap2["precio_prom"].values.tolist(), "Precio promedio capón por mes", "$", "%.2f"
            )

        ag_cap3 = df_cap.groupby("mes").agg({"peso_total": "sum", "cantidad": "sum"})
        ag_cap3 = ag_cap3[ag_cap3["cantidad"] > 0]
        ag_cap3["peso_prom"] = ag_cap3["peso_total"] / ag_cap3["cantidad"]
        if not ag_cap3.empty:
            etq = [pd.to_datetime(e).strftime("%b %Y") for e in ag_cap3.index]
            graficos_mensuales["peso_prom_capon"] = _grafico_mensual_simple(
                etq, ag_cap3["peso_prom"].values.tolist(), "Peso promedio capón por mes", "kg", "%.2f"
            )

    return {
        "grafico_html": plot_html,
        "grafico_capones": graficos_mensuales.get("capones"),
        "grafico_madres_descarte": graficos_mensuales.get("madres_descarte"),
        "grafico_facturacion": graficos_mensuales.get("facturacion"),
        "grafico_precio_prom_capon": graficos_mensuales.get("precio_prom_capon"),
        "grafico_peso_prom_capon": graficos_mensuales.get("peso_prom_capon"),
        "mensaje": None,
    }
