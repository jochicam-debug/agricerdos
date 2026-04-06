"""
Gráficos del listado de terminación (misma salida base64 que la vista histórica).
"""
from __future__ import annotations

import base64
import os
from io import BytesIO

import matplotlib

matplotlib.use(os.environ.get("MPLBACKEND", "Agg"))
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd


def _generar_grafico(df_eventos: pd.DataFrame, columna: str, titulo: str, ylabel: str, color: str) -> str:
    df_plot = df_eventos.copy()

    if "observaciones" not in df_plot.columns:
        df_plot["observaciones"] = ""

    df_plot["observaciones"] = df_plot["observaciones"].fillna("").astype(str)
    df_plot = df_plot[df_plot["observaciones"].str.strip() == ""].copy()

    df_plot["fecha"] = pd.to_datetime(df_plot.get("fecha"), errors="coerce", dayfirst=True)
    df_plot = df_plot[df_plot["fecha"].notna()].copy()

    df_plot[columna] = pd.to_numeric(df_plot.get(columna), errors="coerce")
    df_plot = df_plot[df_plot[columna].notna()].copy()
    df_plot = df_plot.sort_values("fecha", ascending=False)

    if df_plot.empty:
        return ""

    etiquetas = df_plot["fecha"].dt.strftime("%d/%m/%Y")
    valores = df_plot[columna].astype(float)

    if valores.empty:
        return ""

    promedio = float(valores.mean())
    max_valor = float(valores.max()) if float(valores.max()) > 0 else 1.0

    fig, ax = plt.subplots(figsize=(12, 5))
    bars = ax.bar(etiquetas, valores, color=color)

    for bar in bars:
        h = float(bar.get_height())
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + (max_valor * 0.02),
            f"{h:.2f}",
            ha="center",
            va="bottom",
            fontsize=9,
            fontweight="bold",
        )

    ax.axhline(promedio, color="red", linestyle="--", linewidth=2)
    ax.text(
        len(etiquetas) - 1,
        promedio + (max_valor * 0.02),
        f"Prom: {promedio:.2f}",
        color="red",
        fontsize=11,
        ha="right",
        va="bottom",
        fontweight="bold",
    )

    ax.set_title(titulo)
    ax.set_ylabel(ylabel)
    ax.set_ylim(0, max_valor * 1.2)
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()

    buffer = BytesIO()
    plt.savefig(buffer, format="png")
    buffer.seek(0)
    img_base64 = base64.b64encode(buffer.read()).decode("utf-8")
    plt.close(fig)

    return img_base64


def build_graficos_terminacion_listado(df: pd.DataFrame) -> tuple[str, str]:
    """
    Devuelve ``(grafico_cantidad, grafico_peso)`` en base64 PNG.
    ``df`` debe ser el DataFrame ya preparado por ``prepare_terminacion_listado_dataframe``.
    """
    grafico_cantidad = _generar_grafico(
        df,
        "cantidad",
        "Cantidad de Ingreso por Fecha",
        "Cantidad",
        "#2980B9",
    )
    grafico_peso = _generar_grafico(
        df,
        "peso_promedio",
        "Peso Promedio por Fecha",
        "Peso promedio (kg)",
        "#27AE60",
    )
    return grafico_cantidad, grafico_peso
