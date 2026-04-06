"""
Gráficos estadísticas fijas de nacimientos (Plotly). Sin acceso a BD.
"""
from __future__ import annotations

import base64
import os
from io import BytesIO

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
import numpy as np
import pandas as pd
import plotly.graph_objs as go
import plotly.io as pio


def estadisticas_nacimientos_template_kwargs(
    df: pd.DataFrame, objetivos_df: pd.DataFrame
):
    """
    Retorna (ctx_dict, None) o (None, (mensaje_error, status_code)).
    ctx_dict tiene keys imagenes, graficos_fijos para estadisticas_nacimientos.html.
    """
    os.environ.setdefault("MPLBACKEND", "Agg")

    MESES_ES = [
        "Enero","Febrero","Marzo","Abril","Mayo","Junio",
        "Julio","Agosto","Septiembre","Octubre","Noviembre","Diciembre"
    ]

    def mes_es(periodo):
        try:
            if hasattr(periodo, 'month') and hasattr(periodo, 'year'):
                return f"{MESES_ES[int(periodo.month) - 1]} {int(periodo.year)}"
        except Exception:
            pass
        return str(periodo)

    def get_objetivo(metrica, tipo):
        try:
            if objetivos_df.empty:
                return None
            row = objetivos_df[
                (objetivos_df['metrica'] == metrica.strip().lower()) &
                (objetivos_df['tipo'] == tipo.strip().lower())
            ]
            if not row.empty:
                return float(str(row['valor'].values[0]).replace(",", "."))
        except Exception:
            pass
        return None

    # Normalizar columnas
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
    if 'madre' in df.columns:
        df = df[~df['madre'].astype(str).str.lower().str.contains("resumen|total|semanal|mensual|anual", na=False)]

    if 'fecha' not in df.columns:
        return None, ("La tabla 'nacimientos' no tiene columna 'fecha'.", 500)

    df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
    df = df[df['fecha'].notna()]

    # Derivados temporales
    ic = df['fecha'].dt.isocalendar()
    df['semana'] = ic.week.astype(int)
    df['año'] = ic.year.astype(int)
    df['mes'] = df['fecha'].dt.to_period('M')
    df['año_semana'] = df['año'].astype(str) + '-' + df['semana'].astype(str).str.zfill(2)
    df['año_mes'] = df['fecha'].dt.to_period('M')

    # Subconjuntos temporales (usar misma definición de semana que el groupby)
    ultimas_54 = df.sort_values('fecha').drop_duplicates('año_semana', keep='last').tail(54)
    df_54 = df[df['año_semana'].isin(ultimas_54['año_semana'])]
    semanal_54 = df_54.groupby(['año', 'semana']).agg({'nacidos_vivos': 'sum'}).reset_index()

    partos_semanal_54 = df_54.groupby(['año', 'semana']).size().reset_index(name='partos')

    ultimos_12 = df.sort_values('fecha').drop_duplicates('año_mes', keep='last').tail(12)
    df_12 = df[df['año_mes'].isin(ultimos_12['año_mes'])]
    mensual_12 = df_12.groupby(['año', 'mes']).agg({'nacidos_vivos': 'sum'}).reset_index()

    partos_mensual_12 = df_12.groupby(['año', 'mes']).size().reset_index(name='partos')

    # Asegurar numéricos
    df['destetados'] = pd.to_numeric(df.get('destetados', 0), errors='coerce').fillna(0)
    df['nacidos_vivos'] = pd.to_numeric(df.get('nacidos_vivos', 0), errors='coerce').fillna(0)
    df['peso_promedio'] = pd.to_numeric(df.get('peso_promedio', 0), errors='coerce').fillna(0)

    destetados_semanal = df[df['destetados'] > 0].groupby(['año', 'semana'])['destetados'].sum().reset_index()
    destetados_mensual = df[df['destetados'] > 0].groupby(['año', 'mes'])['destetados'].sum().reset_index()

    def peso_ponderado(g):
        total_dest = g['destetados'].sum()
        return (g['peso_promedio'] * g['destetados']).sum() / total_dest if total_dest > 0 else 0

    peso_semanal = df.groupby(['año', 'semana']).apply(peso_ponderado).reset_index(name='peso_promedio')
    peso_mensual = df.groupby(['año', 'mes']).apply(peso_ponderado).reset_index(name='peso_promedio')

    tasa_destete = df.groupby(['año', 'mes'])[['destetados', 'nacidos_vivos']].sum().reset_index()
    tasa_destete = tasa_destete[tasa_destete['destetados'] > 0]
    tasa_destete['tasa'] = (tasa_destete['destetados'] / tasa_destete['nacidos_vivos']) * 100

    def promedio_x_madre(df_, columna, grupo):
        df_filtrado = df_[pd.to_numeric(df_[columna], errors='coerce') > 0]
        datos = df_filtrado.groupby(grupo).agg({
            columna: 'sum',
            'madre': pd.Series.nunique
        })
        datos = datos[datos['madre'] > 0]
        datos['promedio'] = datos[columna] / datos['madre']
        return datos

    nacidos_semana = promedio_x_madre(df, 'nacidos_vivos', ['año', 'semana'])
    nacidos_mes = promedio_x_madre(df, 'nacidos_vivos', ['año', 'mes'])
    destetados_semana = promedio_x_madre(df, 'destetados', ['año', 'semana'])
    destetados_mes = promedio_x_madre(df, 'destetados', ['año', 'mes'])

    for dfx in [nacidos_mes, destetados_mes]:
        dfx.sort_index(inplace=True)
        dfx['etiqueta'] = dfx.index.get_level_values('mes').map(mes_es)
        dfx.set_index('etiqueta', inplace=True)

    for dfx in [nacidos_semana, destetados_semana]:
        dfx['etiqueta'] = dfx.index.to_series().apply(lambda x: f"{int(x[0])}-S{int(x[1])}")
        dfx.set_index('etiqueta', inplace=True)

    # Paleta moderna (tema oscuro, acentos vibrantes)
    COLOR_ACENTO = "#0ea5e9"      # cyan/azul
    COLOR_OK = "#22c55e"          # verde
    COLOR_BASE = "#6366f1"        # índigo
    BG_DARK = "#0f172a"
    BG_CARD = "#1e293b"
    TEXT_MAIN = "#e2e8f0"
    TEXT_MUTED = "#94a3b8"
    GRID_ALPHA = 0.15

    def plot_to_base64(fig):
        buffer = BytesIO()
        fig.savefig(buffer, format='png', dpi=150, bbox_inches='tight', facecolor=BG_DARK)
        buffer.seek(0)
        return base64.b64encode(buffer.read()).decode('utf-8')

    def make_bar(df_, col, title, avg_line=True, objetivo=None, fmt="{:.0f}", percent=False):
        plt.style.use('dark_background')
        fig, ax = plt.subplots(figsize=(12, 6), facecolor=BG_DARK)
        ax.set_facecolor(BG_DARK)
        fig.patch.set_facecolor(BG_DARK)

        if len(df_) == 0:
            ax.set_facecolor(BG_DARK)
            ax.set_title(title, fontsize=14, fontweight=700, color=TEXT_MAIN, pad=12)
            ax.text(0.5, 0.5, "Sin datos", ha="center", va="center", transform=ax.transAxes,
                    fontsize=16, color=TEXT_MUTED)
            ax.set_xticks([])
            ax.set_yticks([])
            for spine in ax.spines.values():
                spine.set_visible(False)
            plt.tight_layout()
            return fig

        bar_width = 0.65 if len(df_) < 25 else 0.45

        valores = df_[col].astype(float).values
        indices = np.arange(len(df_))

        if objetivo is not None:
            colores = [COLOR_OK if v >= float(objetivo) else COLOR_BASE for v in valores]
        else:
            colores = [COLOR_ACENTO] * len(valores)

        bars = ax.bar(indices, valores, width=bar_width, color=colores, edgecolor="none", alpha=0.92)

        handles, labels = [], []
        if avg_line and len(valores) > 0:
            avg = float(np.mean(valores))
            h_avg = ax.axhline(
                avg, linestyle="--", linewidth=2, alpha=0.8, color="#facc15",
                label=f'Prom: {fmt.format(avg)}' + ('%' if percent else '')
            )
            handles.append(h_avg)
            labels.append(h_avg.get_label())

        if objetivo is not None:
            h_obj = ax.axhline(
                float(objetivo), linestyle="-.", linewidth=2, alpha=0.9, color="#a78bfa",
                label=f'Objetivo: {fmt.format(float(objetivo))}' + ('%' if percent else '')
            )
            handles.append(h_obj)
            labels.append(h_obj.get_label())

        if len(valores) > 0:
            y_top = max(valores)
            offset = 0.02 * max(1.0, y_top)
            for i, bar in enumerate(bars):
                h = bar.get_height()
                if h > 0:
                    ax.text(
                        bar.get_x() + bar.get_width() / 2.0,
                        h + offset,
                        fmt.format(h) + ('%' if percent else ''),
                        ha='center', va='bottom',
                        fontsize=8 if len(df_) > 25 else 9,
                        fontweight=600,
                        color=TEXT_MAIN
                    )

        ax.set_title(title, fontsize=14, fontweight=700, color=TEXT_MAIN, pad=14)
        ax.set_ylabel(col.replace("_", " ").title(), fontsize=11, color=TEXT_MUTED)
        ax.tick_params(axis='x', labelrotation=45, colors=TEXT_MUTED, labelsize=9)
        ax.tick_params(axis='y', colors=TEXT_MUTED, labelsize=9)
        ax.set_xticks(indices)
        xticklabels = [str(x) for x in df_.index]
        ax.set_xticklabels(xticklabels, ha='right', fontsize=8)
        ax.spines['top'].set_visible(False)
        ax.spines['right'].set_visible(False)
        ax.spines['left'].set_color(TEXT_MUTED)
        ax.spines['bottom'].set_color(TEXT_MUTED)

        legend_patches = []
        if objetivo is not None:
            legend_patches = [
                Patch(facecolor=COLOR_OK, label='Cumple objetivo'),
                Patch(facecolor=COLOR_BASE, label='No cumple')
            ]
        if legend_patches or handles:
            leg = ax.legend(
                legend_patches + handles,
                [p.get_label() for p in legend_patches] + labels,
                loc='upper center', bbox_to_anchor=(0.5, -0.18),
                ncol=2, frameon=True, fontsize=10,
                facecolor=BG_CARD, edgecolor=(0.58, 0.64, 0.72, 0.3)
            )
            try:
                leg.get_frame().set_alpha(0.95)
            except Exception:
                pass

        ax.grid(True, axis='y', linestyle='-', linewidth=0.5, alpha=GRID_ALPHA, color=TEXT_MUTED)
        ax.set_axisbelow(True)
        plt.tight_layout(pad=2)
        return fig

    def make_bar_plotly(df_, col, title, avg_line=True, objetivo=None, fmt="{:.0f}", percent=False):
        """Gráfico de barras interactivo con Plotly (tooltip: fecha + valor)."""
        if len(df_) == 0:
            fig = go.Figure()
            fig.add_annotation(
                text="Sin datos",
                xref="paper", yref="paper", x=0.5, y=0.5,
                showarrow=False, font=dict(size=16, color=TEXT_MUTED)
            )
            fig.update_layout(
                title=dict(text=title, font=dict(size=14, color=TEXT_MAIN)),
                paper_bgcolor=BG_DARK, plot_bgcolor=BG_DARK,
                xaxis=dict(visible=False), yaxis=dict(visible=False),
                height=300
            )
            return pio.to_html(fig, full_html=False, include_plotlyjs=False, config={'displayModeBar': True})

        etiquetas = list(df_.index.astype(str))
        valores = np.asarray(df_[col].astype(float)).flatten()
        valores_list = [float(v) for v in valores]
        sufijo = '%' if percent else ''

        texto_barras = [fmt.format(v) + sufijo for v in valores_list]
        customdata = [[e, fmt.format(v) + sufijo] for e, v in zip(etiquetas, valores_list)]

        x_numeric = list(range(len(valores_list)))

        if objetivo is not None:
            y_cumple = [v if v >= float(objetivo) else None for v in valores_list]
            y_no = [v if v < float(objetivo) else None for v in valores_list]
            trace_cumple = go.Bar(
                x=x_numeric, y=y_cumple, name='Cumple objetivo',
                orientation='v',
                marker_color=COLOR_OK, marker_line_width=0,
                text=[fmt.format(v) + sufijo if v is not None else '' for v in y_cumple],
                textposition='outside', textfont=dict(size=10 if len(df_) > 25 else 11, color=TEXT_MAIN),
                customdata=customdata,
                hovertemplate='<b>Período:</b> %{customdata[0]}<br><b>Valor:</b> %{customdata[1]}<extra></extra>',
                hoverlabel=dict(bgcolor=BG_CARD, font_size=12, font_color=TEXT_MAIN)
            )
            trace_no = go.Bar(
                x=x_numeric, y=y_no, name='No cumple',
                orientation='v',
                marker_color=COLOR_BASE, marker_line_width=0,
                text=[fmt.format(v) + sufijo if v is not None else '' for v in y_no],
                textposition='outside', textfont=dict(size=10 if len(df_) > 25 else 11, color=TEXT_MAIN),
                customdata=customdata,
                hovertemplate='<b>Período:</b> %{customdata[0]}<br><b>Valor:</b> %{customdata[1]}<extra></extra>',
                hoverlabel=dict(bgcolor=BG_CARD, font_size=12, font_color=TEXT_MAIN)
            )
            data = [trace_cumple, trace_no]
        else:
            bar_trace = go.Bar(
                x=x_numeric, y=valores_list,
                orientation='v',
                marker_color=COLOR_ACENTO, marker_line_width=0,
                text=texto_barras, textposition='outside',
                textfont=dict(size=10 if len(df_) > 25 else 11, color=TEXT_MAIN),
                customdata=customdata,
                hovertemplate='<b>Período:</b> %{customdata[0]}<br><b>Valor:</b> %{customdata[1]}<extra></extra>',
                hoverlabel=dict(bgcolor=BG_CARD, font_size=12, font_color=TEXT_MAIN)
            )
            data = [bar_trace]
        shapes = []
        annotations = []

        if avg_line and len(valores) > 0:
            avg = float(np.mean(valores_list))
            shapes.append(dict(
                type='line', x0=-0.5, x1=len(valores_list) - 0.5, y0=avg, y1=avg,
                line=dict(dash='dash', color='#facc15', width=3),
                layer='below'
            ))
            annotations.append(dict(
                x=1.02, y=avg, xanchor='left', text=f'Prom: {fmt.format(avg)}{sufijo}',
                showarrow=False, xref='paper', yref='y', font=dict(size=14, color='#facc15'),
                bgcolor='rgba(15,23,42,0.9)', borderpad=5, yshift=-12
            ))

        if objetivo is not None:
            obj_val = float(objetivo)
            shapes.append(dict(
                type='line', x0=-0.5, x1=len(valores_list) - 0.5, y0=obj_val, y1=obj_val,
                line=dict(dash='dot', color='#a78bfa', width=3),
                layer='below'
            ))
            annotations.append(dict(
                x=1.02, y=obj_val, xanchor='left', text=f'Objetivo: {fmt.format(obj_val)}{sufijo}',
                showarrow=False, xref='paper', yref='y', font=dict(size=14, color='#a78bfa'),
                bgcolor='rgba(15,23,42,0.9)', borderpad=5, yshift=12
            ))

        layout = go.Layout(
            title=dict(text=title, font=dict(size=14, color=TEXT_MAIN)),
            paper_bgcolor=BG_DARK, plot_bgcolor=BG_DARK,
            font=dict(color=TEXT_MUTED, size=11),
            xaxis=dict(
                tickmode='array', tickvals=x_numeric, ticktext=etiquetas,
                tickangle=-45, tickfont=dict(size=8, color=TEXT_MUTED),
                gridcolor='rgba(148,163,184,0.15)', zeroline=False
            ),
            yaxis=dict(
                title=dict(text=col.replace('_', ' ').title(), font=dict(color=TEXT_MUTED)),
                tickfont=dict(color=TEXT_MUTED), gridcolor='rgba(148,163,184,0.15)'
            ),
            barmode='overlay',
            bargap=0.15,
            height=520,
            margin=dict(b=130, t=55, r=160),
            showlegend=bool(objetivo is not None),
            legend=dict(
                orientation='h',
                yanchor='top', y=-0.22, xanchor='center', x=0.5,
                font=dict(color=TEXT_MAIN), bgcolor=BG_CARD,
                bordercolor='rgba(148,163,184,0.3)', borderwidth=1
            ),
            shapes=shapes,
            annotations=annotations
        )

        fig = go.Figure(data=data, layout=layout)
        return pio.to_html(fig, full_html=False, include_plotlyjs=False, config={'displayModeBar': True})

    fijos, textos = [], []

    def agregar(df_, col, titulo, metrica, tipo, fmt="{:.2f}", percent=False):
        objetivo = get_objetivo(metrica, tipo)
        html = make_bar_plotly(df_, col, titulo, objetivo=objetivo, fmt=fmt, percent=percent)
        fijos.append(html)
        promedio_real = df_[col].mean() if len(df_) > 0 else 0
        if objetivo is not None:
            if promedio_real >= objetivo:
                texto = f"✅ Objetivo cumplido para {metrica}"
            else:
                texto = f"❌ Objetivo NO cumplido para {metrica}"
        else:
            texto = f"🌟 Sin objetivo definido para {metrica}"
        textos.append(texto)

    agregar(nacidos_semana, 'promedio', 'Prom. nacidos por madre - semanal',
            'promedio nacidos vivos por madre', 'promedio')
    agregar(nacidos_mes, 'promedio', 'Prom. nacidos por madre - mensual',
            'promedio nacidos vivos por madre', 'promedio')
    agregar(destetados_semana, 'promedio', 'Prom. destetados por madre - semanal',
            'promedio destetados por madre', 'promedio')
    agregar(destetados_mes, 'promedio', 'Prom. destetados por madre - mensual',
            'promedio destetados por madre', 'promedio')

    graficos_objetivos = list(zip(fijos, textos))

    mensual_12 = mensual_12.sort_values(['año', 'mes'])
    mensual_12['etiqueta'] = mensual_12['mes'].apply(mes_es)
    mensual_12.set_index('etiqueta', inplace=True)

    destetados_mensual = destetados_mensual.sort_values(['año', 'mes'])
    destetados_mensual['etiqueta'] = destetados_mensual['mes'].apply(mes_es)
    destetados_mensual.set_index('etiqueta', inplace=True)

    peso_mensual = peso_mensual.sort_values(['año', 'mes'])
    peso_mensual['etiqueta'] = peso_mensual['mes'].apply(mes_es)
    peso_mensual.set_index('etiqueta', inplace=True)

    tasa_destete = tasa_destete.sort_values(['año', 'mes'])
    tasa_destete['etiqueta'] = tasa_destete['mes'].apply(mes_es)
    tasa_destete.set_index('etiqueta', inplace=True)

    figs = []

    figs_html = []

    tmp_sem = semanal_54.copy()
    if not tmp_sem.empty:
        tmp_sem['etiqueta'] = tmp_sem.apply(lambda r: f"{int(r['año'])}-S{int(r['semana'])}", axis=1)
        tmp_sem.set_index('etiqueta', inplace=True)
        figs_html.append(make_bar_plotly(
            tmp_sem, 'nacidos_vivos',
            'Nacidos vivos - últimas 54 semanas',
            objetivo=get_objetivo('nacidos vivos', 'semanal')
        ))

    tmp_dest_sem = destetados_semanal.copy()
    if not tmp_dest_sem.empty:
        tmp_dest_sem['etiqueta'] = tmp_dest_sem.apply(lambda r: f"{int(r['año'])}-S{int(r['semana'])}", axis=1)
        tmp_dest_sem.set_index('etiqueta', inplace=True)
        figs_html.append(make_bar_plotly(
            tmp_dest_sem, 'destetados',
            'Destetados - semanal',
            objetivo=get_objetivo('destetados', 'semanal')
        ))

    if not mensual_12.empty:
        figs_html.append(make_bar_plotly(
            mensual_12, 'nacidos_vivos',
            'Nacidos vivos - últimos 12 meses',
            objetivo=get_objetivo('nacidos vivos', 'mensual')
        ))

    if not destetados_mensual.empty:
        figs_html.append(make_bar_plotly(
            destetados_mensual, 'destetados',
            'Destetados - mensual',
            objetivo=get_objetivo('destetados', 'mensual')
        ))

    if not peso_mensual.empty:
        figs_html.append(make_bar_plotly(
            peso_mensual, 'peso_promedio',
            'Peso promedio - mensual',
            fmt="{:.1f}",
            objetivo=get_objetivo('peso destete', 'mensual')
        ))

    if not tasa_destete.empty:
        figs_html.append(make_bar_plotly(
            tasa_destete, 'tasa',
            'Tasa de destete - mensual',
            fmt="{:.1f}", percent=True,
            objetivo=get_objetivo('tasa destete', 'porcentaje')
        ))

    tmp_w = partos_semanal_54.copy()
    if not tmp_w.empty:
        tmp_w = tmp_w.sort_values(['año', 'semana'])
        tmp_w['etiqueta'] = tmp_w.apply(lambda r: f"{int(r['año'])}-S{int(r['semana'])}", axis=1)
        tmp_w = tmp_w.set_index('etiqueta')[['partos']]
        figs_html.append(make_bar_plotly(
            tmp_w, 'partos',
            'Cantidad de partos - últimas 54 semanas',
            objetivo=None, fmt="{:.0f}"
        ))

    tmp_m = partos_mensual_12.copy()
    if not tmp_m.empty:
        tmp_m = tmp_m.sort_values(['año', 'mes'])
        tmp_m['etiqueta'] = tmp_m['mes'].apply(mes_es)
        tmp_m = tmp_m.set_index('etiqueta')[['partos']]
        figs_html.append(make_bar_plotly(
            tmp_m, 'partos',
            'Cantidad de partos - últimos 12 meses',
            objetivo=None, fmt="{:.0f}"
        ))

    plt.close('all')

    return {"imagenes": figs_html, "graficos_fijos": graficos_objetivos}, None
