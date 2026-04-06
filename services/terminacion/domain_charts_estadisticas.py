"""
Gráficos de estadísticas terminación (misma salida base64 que la vista histórica).
"""
from __future__ import annotations

import base64
import os
from io import BytesIO
from typing import Any

import matplotlib

matplotlib.use(os.environ.get("MPLBACKEND", "Agg"))
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np
import pandas as pd
from matplotlib.dates import DateFormatter

from .domain_estadisticas import EstadisticasTerminacionChartInputs


def _grafico_barras(
    x: Any,
    y: Any,
    titulo: str,
    ylabel: str,
    color: str,
    objetivo=None,
    freq: str = "week",
    decimales: int = 1,
) -> str:
    fig, ax = plt.subplots(figsize=(10, 4))
    width = 5 if freq == "week" else 20
    x = pd.to_datetime(x)
    y = pd.to_numeric(y, errors="coerce").astype(float)

    barras = ax.bar(x, y, color=color, width=width, align="center")

    ymax = float(np.nanmax(y)) if np.isfinite(np.nanmax(y)) else 1.0
    for bar in barras:
        h = bar.get_height()
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + 0.01 * ymax,
            f"{h:.{decimales}f}",
            ha="center",
            va="bottom",
            fontsize=8,
        )

    if y.size and np.isfinite(np.nanmean(y)):
        prom = float(np.nanmean(y))
        ax.axhline(
            prom,
            color="red",
            linestyle="--",
            linewidth=2,
            label=f"Promedio: {prom:.{decimales}f}",
        )

    try:
        if objetivo is not None and not np.isnan(float(objetivo)):
            objv = float(objetivo)
            ax.axhline(
                objv,
                color="blue",
                linestyle="-.",
                linewidth=2,
                label=f"Objetivo: {objv:.{decimales}f}",
            )
    except Exception:
        pass

    ax.set_title(titulo)
    ax.set_ylabel(ylabel)
    ax.legend()

    ax.xaxis_date()
    ax.xaxis.set_major_formatter(
        DateFormatter("%d/%m" if freq == "week" else "%b-%Y")
    )
    fig.autofmt_xdate()

    buf = BytesIO()
    plt.tight_layout()
    plt.savefig(buf, format="png")
    plt.close(fig)
    buf.seek(0)
    return base64.b64encode(buf.getvalue()).decode()


def build_imagenes_estadisticas_terminacion(
    inputs: EstadisticasTerminacionChartInputs,
) -> dict[str, str]:
    """Devuelve claves ``img_cant_sem``, ``img_cant_mes``, ``img_peso_sem``, ``img_peso_mes``."""
    img_cant_sem = _grafico_barras(
        inputs.cantidad_semana.index,
        inputs.cantidad_semana.astype(float),
        "Cantidad por Semana",
        "Cantidad",
        "#4c9ed9",
        objetivo=inputs.obj_cant_sem,
        freq="week",
        decimales=0,
    )
    img_cant_mes = _grafico_barras(
        inputs.cantidad_mes.index,
        inputs.cantidad_mes.astype(float),
        "Cantidad por Mes",
        "Cantidad",
        "#7cb342",
        objetivo=inputs.obj_cant_mes,
        freq="month",
        decimales=0,
    )
    img_peso_sem = _grafico_barras(
        inputs.peso_semana.index,
        inputs.peso_semana.astype(float),
        "Peso Promedio por Semana (ponderado)",
        "Peso (kg)",
        "#ff7043",
        objetivo=inputs.obj_peso_sem,
        freq="week",
        decimales=2,
    )
    img_peso_mes = _grafico_barras(
        inputs.peso_mes.index,
        inputs.peso_mes.astype(float),
        "Peso Promedio por Mes (ponderado)",
        "Peso (kg)",
        "#ba68c8",
        objetivo=inputs.obj_peso_mes,
        freq="month",
        decimales=2,
    )
    return {
        "img_cant_sem": img_cant_sem,
        "img_cant_mes": img_cant_mes,
        "img_peso_sem": img_peso_sem,
        "img_peso_mes": img_peso_mes,
    }
