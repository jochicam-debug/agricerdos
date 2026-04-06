"""
Gráficos estáticos (matplotlib) para estadísticas de destete.

Pipeline de datos unificado con ``destete_df_eventos_comparativa`` (indicadores / comparativas).
"""
from __future__ import annotations

import base64
import re
from io import BytesIO

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

import numpy as np
import pandas as pd

from .domain import destete_df_eventos_comparativa

ULTIMOS_MESES = 12
LAST_WEEKS = 54
FIGSIZE = (19, 6)
DPI = 160

MESES_ES = [
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
]


def _mes_es(p):
    try:
        if isinstance(p, pd.Period):
            return f"{MESES_ES[p.month - 1]} {p.year}"
        if isinstance(p, pd.Timestamp):
            return f"{MESES_ES[p.month - 1]} {p.year}"
        s = str(p)
        if re.fullmatch(r"\d{4}-\d{2}", s):
            y, m = s.split("-")
            return f"{MESES_ES[int(m) - 1]} {int(y)}"
    except Exception:
        pass
    return str(p)


def _grafico_barras(valores, etiquetas, titulo, ylabel, color="#F39C12", value_fmt="{:.0f}"):
    n = len(valores)
    if n == 0:
        return None

    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)

    arr = np.array(valores, dtype=float)
    promedio = float(arr.mean()) if arr.size else 0.0
    ymax = float(arr.max()) if arr.size else 0.0

    x = np.arange(n)
    bars = ax.bar(x, arr, color=color, edgecolor="#2b5a8a", linewidth=0.6)

    step_xtick = max(1, int(np.ceil(n / 14)))
    ax.set_xticks(x[::step_xtick])
    ax.set_xticklabels([etiquetas[i] for i in range(0, n, step_xtick)], rotation=45, ha="right", fontsize=9)

    step_lbl = max(1, int(np.ceil(n / 28)))
    offset = (ymax * 0.015) if ymax > 0 else 0.4
    for i, bar in enumerate(bars):
        if i % step_lbl != 0:
            continue
        h = bar.get_height()
        if h <= 0:
            continue
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            h + offset,
            value_fmt.format(h),
            ha="center",
            va="bottom",
            fontsize=8,
            fontweight="bold",
            color="#263445",
        )

    ax.axhline(promedio, color="#D64545", linestyle="--", linewidth=1.8)

    ax.set_xlim(-0.5, n - 0.5 + 1.2)
    ax.annotate(
        f"Promedio: {promedio:.1f}",
        xy=(n - 1, promedio),
        xycoords="data",
        xytext=(10, 8),
        textcoords="offset points",
        ha="left",
        va="bottom",
        color="#D64545",
        fontsize=12,
        fontweight="bold",
        bbox=dict(boxstyle="round,pad=0.25", fc="white", ec="#D64545", lw=1),
        clip_on=False,
    )

    ax.set_title(titulo, fontsize=13, pad=8)
    ax.set_ylabel(ylabel)
    ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.35)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)

    ax.set_ylim(0, ymax * 1.18 + (0.1 if ymax == 0 else 0))
    plt.tight_layout()

    buf = BytesIO()
    plt.savefig(buf, format="png", dpi=DPI, bbox_inches="tight", pad_inches=0.1)
    buf.seek(0)
    out = base64.b64encode(buf.read()).decode("utf-8")
    plt.close(fig)
    return out


def _grafico_boxplot_peso(series_por_periodo, etiquetas, titulo, ylabel):
    pairs = [
        (np.asarray(x, dtype=float), lab)
        for x, lab in zip(series_por_periodo, etiquetas)
        if x is not None and len(x) > 0
    ]
    if not pairs:
        return None
    data, labels_used = zip(*pairs)
    fig, ax = plt.subplots(figsize=FIGSIZE, dpi=DPI)
    try:
        bp = ax.boxplot(
            data,
            tick_labels=labels_used,
            showmeans=True,
            meanline=True,
            patch_artist=True,
        )
    except TypeError:
        bp = ax.boxplot(
            data,
            labels=labels_used,
            showmeans=True,
            meanline=True,
            patch_artist=True,
        )
    for patch in bp["boxes"]:
        patch.set_facecolor("#A9DFBF")
        patch.set_edgecolor("#1E8449")
        patch.set_alpha(0.88)
    ax.set_title(titulo, fontsize=13, pad=8)
    ax.set_ylabel(ylabel)
    ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.35)
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right", fontsize=9)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    plt.tight_layout()
    buf = BytesIO()
    plt.savefig(buf, format="png", dpi=DPI, bbox_inches="tight", pad_inches=0.1)
    buf.seek(0)
    out = base64.b64encode(buf.read()).decode("utf-8")
    plt.close(fig)
    return out


def _empty_charts_context() -> dict:
    return {
        "grafico_semanal": None,
        "grafico_peso_semanal": None,
        "grafico_mensual": None,
        "grafico_peso_mensual": None,
        "grafico_box_peso_semanal": None,
        "grafico_box_peso_mensual": None,
    }


def empty_estadisticas_destete_charts_context() -> dict:
    """Plantilla sin gráficos (error de lectura o sin datos)."""
    return _empty_charts_context()


def build_estadisticas_destete_charts_context(raw: pd.DataFrame) -> dict:
    """Contexto para ``estadisticas_destete.html`` (mismas claves que antes)."""
    empty = _empty_charts_context()
    if raw is None or raw.empty:
        return empty

    df = destete_df_eventos_comparativa(raw)
    if df.empty:
        return empty

    hoy = pd.Timestamp.today().normalize()

    iso = df["Fecha"].dt.isocalendar()
    df = df.copy()
    df["iso_year"] = iso.year.astype(int)
    df["iso_week"] = iso.week.astype(int)

    semanal = df.groupby(["iso_year", "iso_week"], as_index=False).agg(
        Cantidad=("Cantidad", "sum"),
        Peso_Total=("Peso Total", "sum"),
    )
    semanal["Peso Promedio"] = np.where(
        semanal["Cantidad"] > 0,
        semanal["Peso_Total"] / semanal["Cantidad"],
        np.nan,
    )
    semanal = semanal.sort_values(["iso_year", "iso_week"]).tail(LAST_WEEKS)

    etiquetas_sem_cant = [f"Semana {int(w):02d} ({int(y)})" for y, w in zip(semanal["iso_year"], semanal["iso_week"])]
    etiquetas_sem_peso = [f"{int(y)}-S{int(w):02d}" for y, w in zip(semanal["iso_year"], semanal["iso_week"])]

    grafico_semanal = _grafico_barras(
        semanal["Cantidad"].tolist(),
        etiquetas_sem_cant,
        f"Destetados por Semana (últimas {LAST_WEEKS})",
        "Cantidad",
        "#2E86C1",
        value_fmt="{:.0f}",
    )
    grafico_peso_semanal = _grafico_barras(
        semanal["Peso Promedio"].fillna(0).round(2).tolist(),
        etiquetas_sem_peso,
        f"Peso Promedio por Semana (últimas {LAST_WEEKS})",
        "Peso (kg)",
        "#28B463",
        value_fmt="{:.1f}",
    )

    df["Mes"] = df["Fecha"].dt.to_period("M")
    mensual = df.groupby("Mes", as_index=False).agg(
        Cantidad=("Cantidad", "sum"),
        Peso_Total=("Peso Total", "sum"),
    )
    mensual["Peso Promedio"] = np.where(
        mensual["Cantidad"] > 0,
        mensual["Peso_Total"] / mensual["Cantidad"],
        np.nan,
    )

    fin = hoy.to_period("M")
    idx = pd.period_range(end=fin, periods=ULTIMOS_MESES, freq="M")
    mensual = mensual.set_index("Mes").reindex(idx, fill_value=0).reset_index().rename(columns={"index": "Mes"})
    etiquetas_mes = [_mes_es(p) for p in mensual["Mes"]]

    grafico_mensual = _grafico_barras(
        mensual["Cantidad"].tolist(),
        etiquetas_mes,
        f"Destetados por Mes (últimos {ULTIMOS_MESES} meses)",
        "Cantidad",
        "#F39C12",
        value_fmt="{:.0f}",
    )
    grafico_peso_mensual = _grafico_barras(
        mensual["Peso Promedio"].fillna(0).round(2).tolist(),
        etiquetas_mes,
        f"Peso Promedio por Mes (últimos {ULTIMOS_MESES} meses)",
        "Peso (kg)",
        "#D35400",
        value_fmt="{:.1f}",
    )

    df_box = df[
        (df["Cantidad"] > 0)
        & df["Peso Promedio"].notna()
        & (pd.to_numeric(df["Peso Promedio"], errors="coerce") > 0)
    ].copy()
    grafico_box_peso_semanal = None
    grafico_box_peso_mensual = None
    if not df_box.empty:
        iso_b = df_box["Fecha"].dt.isocalendar()
        df_box["iso_year"] = iso_b.year.astype(int)
        df_box["iso_week"] = iso_b.week.astype(int)
        g_sem = (
            df_box.groupby(["iso_year", "iso_week"], sort=True)["Peso Promedio"]
            .apply(lambda s: s.dropna().astype(float).tolist())
            .reset_index(name="pesos")
        )
        g_sem = g_sem.sort_values(["iso_year", "iso_week"]).tail(LAST_WEEKS)
        if not g_sem.empty:
            series_sem = g_sem["pesos"].tolist()
            lab_sem = [f"{int(y)}-S{int(w):02d}" for y, w in zip(g_sem["iso_year"], g_sem["iso_week"])]
            grafico_box_peso_semanal = _grafico_boxplot_peso(
                series_sem,
                lab_sem,
                f"Distribución de peso promedio por destete — por semana (últimas {LAST_WEEKS})",
                "Peso promedio del evento (kg)",
            )

        df_box["Mes_p"] = df_box["Fecha"].dt.to_period("M")
        fin_p = hoy.to_period("M")
        idx_m = pd.period_range(end=fin_p, periods=ULTIMOS_MESES, freq="M")
        series_mes = []
        lab_mes = []
        for p in idx_m:
            vals = df_box[df_box["Mes_p"] == p]["Peso Promedio"].dropna().tolist()
            if not vals:
                continue
            series_mes.append([float(x) for x in vals])
            lab_mes.append(_mes_es(p))
        if series_mes:
            grafico_box_peso_mensual = _grafico_boxplot_peso(
                series_mes,
                lab_mes,
                f"Distribución de peso promedio por destete — por mes (últimos {ULTIMOS_MESES} meses)",
                "Peso promedio del evento (kg)",
            )

    return {
        "grafico_semanal": grafico_semanal,
        "grafico_peso_semanal": grafico_peso_semanal,
        "grafico_mensual": grafico_mensual,
        "grafico_peso_mensual": grafico_peso_mensual,
        "grafico_box_peso_semanal": grafico_box_peso_semanal,
        "grafico_box_peso_mensual": grafico_box_peso_mensual,
    }
