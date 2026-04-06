"""
Gráficos Plotly reutilizables: fragmentos HTML (`pio.to_html`) para inyectar en plantillas.
"""
from __future__ import annotations

import unicodedata

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio


def produccion_por_genetica_charts_and_resumen(
    df_madres: pd.DataFrame, df_nacimientos: pd.DataFrame
) -> tuple[str, str, list]:
    """
    A partir de tablas `madres` y `nacimientos`, devuelve (html_grafico1, html_grafico2, resumen_filas).
    """
    df_madres = df_madres.copy()
    df_nacimientos = df_nacimientos.copy()

    if df_madres.shape[1] == 0:
        df_madres = pd.DataFrame(columns=["madre", "genetica", "estado"])
    if df_nacimientos.shape[1] == 0:
        df_nacimientos = pd.DataFrame(columns=["madre", "destetados", "nacidos_vivos", "peso_promedio"])

    df_madres.columns = df_madres.columns.str.strip().str.lower().str.replace(" ", "_")
    df_nacimientos.columns = df_nacimientos.columns.str.strip().str.lower().str.replace(" ", "_")

    def normalizar_texto(texto):
        if pd.isna(texto):
            return "sin dato"
        texto = str(texto).strip().lower()
        texto = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
        return texto if texto else "sin dato"

    if "genetica" not in df_madres.columns:
        df_madres["genetica"] = "sin dato"
    if "estado" not in df_madres.columns:
        df_madres["estado"] = "desconocido"

    df_madres["genetica_normalizada"] = df_madres["genetica"].apply(normalizar_texto)

    df_activas = df_madres[df_madres["estado"].astype(str).str.lower() == "activa"]
    total_activas = len(df_activas)

    if total_activas == 0:
        conteo_activas = pd.DataFrame(columns=["genetica", "cantidad", "porcentaje"])
    else:
        conteo_activas = df_activas["genetica_normalizada"].value_counts().reset_index()
        conteo_activas.columns = ["genetica", "cantidad"]
        conteo_activas["porcentaje"] = conteo_activas["cantidad"] / total_activas * 100

    labels_pie = list(conteo_activas["genetica"]) if not conteo_activas.empty else ["Sin datos"]
    values_pie = list(conteo_activas["cantidad"]) if not conteo_activas.empty else [1]

    fig1 = go.Figure(
        data=[
            go.Pie(
                labels=labels_pie,
                values=values_pie,
                textinfo="label+percent",
                texttemplate="%{label} — %{percent:.1%}",
                textposition="outside",
                insidetextorientation="radial",
                hovertemplate=(
                    "<b>%{label}</b><br>"
                    "Cantidad: %{value}<br>"
                    "%{percent:.1%} del total<br>"
                    "<extra></extra>"
                ),
                hole=0.45,
                pull=[0.02] * len(labels_pie) if labels_pie else [0],
                marker=dict(line=dict(color="#fff", width=1.5)),
                legendgroup="genetica",
            )
        ]
    )
    fig1.update_layout(
        title=dict(
            text="Distribución de Madres Activas por Genética",
            font=dict(size=20, color="#e2e8f0"),
            x=0.5,
            xanchor="center",
        ),
        annotations=[
            dict(
                text=f"Total<br>{total_activas}",
                x=0.5,
                y=0.5,
                font=dict(size=20, color="#94a3b8"),
                showarrow=False,
            )
        ]
        if total_activas > 0
        else [],
        width=1000,
        height=620,
        margin=dict(l=20, r=20, t=80, b=20),
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.14,
            xanchor="center",
            x=0.5,
            font=dict(size=12, color="#94a3b8"),
            itemsizing="constant",
            itemwidth=35,
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        uniformtext=dict(minsize=14, mode="hide"),
        font=dict(color="#94a3b8", family="Inter, system-ui, sans-serif", size=13),
    )
    fig1.update_traces(
        textfont=dict(size=15, color="#e2e8f0"),
        outsidetextfont=dict(size=14, color="#e2e8f0"),
    )
    grafico1 = pio.to_html(fig1, full_html=False)

    df_madres["madre"] = df_madres["madre"].astype(str).str.extract(r"(\d+)")[0]
    df_nacimientos["madre"] = df_nacimientos["madre"].astype(str).str.extract(r"(\d+)")[0]

    df_combinado = df_nacimientos.merge(
        df_madres[["madre", "genetica_normalizada"]],
        on="madre",
        how="left",
    )

    for c in ["destetados", "nacidos_vivos", "peso_promedio"]:
        if c not in df_combinado.columns:
            df_combinado[c] = 0

    df_validos = df_combinado[df_combinado["destetados"] > 0].copy()
    if df_validos.empty:
        resumen = pd.DataFrame(
            columns=[
                "genetica_normalizada",
                "total_eventos",
                "total_destetados",
                "total_nacidos",
                "total_peso",
                "prom_nacidos",
                "prom_destetados",
                "peso_prom_destetado",
            ]
        )
    else:
        df_validos["total_peso_destetado"] = df_validos["peso_promedio"] * df_validos["destetados"]

        resumen = (
            df_validos.groupby("genetica_normalizada")
            .agg(
                total_eventos=("madre", "count"),
                total_destetados=("destetados", "sum"),
                total_nacidos=("nacidos_vivos", "sum"),
                total_peso=("total_peso_destetado", "sum"),
            )
            .reset_index()
        )

        resumen["prom_nacidos"] = resumen["total_nacidos"] / resumen["total_eventos"]
        resumen["prom_destetados"] = resumen["total_destetados"] / resumen["total_eventos"]
        resumen["peso_prom_destetado"] = resumen["total_peso"] / resumen["total_destetados"]

    labels2 = list(resumen["genetica_normalizada"]) if not resumen.empty else ["Sin datos"]
    values2 = list(resumen["total_destetados"]) if not resumen.empty else [1]

    fig2 = go.Figure(
        data=[
            go.Pie(
                labels=labels2,
                values=values2,
                textinfo="label+percent",
                texttemplate="%{label} — %{percent:.1%}",
                textposition="outside",
                insidetextorientation="radial",
                hovertemplate=(
                    "<b>%{label}</b><br>"
                    "Total destetados: %{value}<br>"
                    "%{percent:.1%} del total<br>"
                    "<extra></extra>"
                ),
                hole=0.45,
                pull=[0.02] * len(labels2) if labels2 else [0],
                marker=dict(line=dict(color="#fff", width=1.5)),
            )
        ]
    )
    fig2.update_layout(
        title=dict(
            text="Producción Promedio por Genética (Destetados)",
            font=dict(size=20, color="#e2e8f0"),
            x=0.5,
            xanchor="center",
        ),
        width=1000,
        height=620,
        margin=dict(l=20, r=20, t=60, b=20),
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.14,
            xanchor="center",
            x=0.5,
            font=dict(size=12, color="#94a3b8"),
            itemsizing="constant",
            itemwidth=35,
        ),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        uniformtext=dict(minsize=12, mode="hide"),
        font=dict(color="#94a3b8", family="Inter, system-ui, sans-serif", size=13),
    )
    fig2.update_traces(
        textfont=dict(size=14, color="#e2e8f0"),
        outsidetextfont=dict(size=13, color="#e2e8f0"),
    )
    grafico2 = pio.to_html(fig2, full_html=False)

    return grafico1, grafico2, resumen.to_dict("records")
