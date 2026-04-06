"""Dominio inseminación: KPIs, gráficos, preparación de contexto Jinja (sin HTTP).

Para orquestación transaccional y rutas, usar ``services.inseminacion.use_cases``.
"""
from __future__ import annotations

import base64
import io
import re
import unicodedata
from datetime import datetime, timedelta

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np
import pandas as pd

from db.connection import db_conn
from services.repro_calculus import (
    dias_caidos_en_fila,
    dias_gestacion_abierta_en_fila,
    dnp_mostrar_en_fila,
)
from utils.repro import (
    _es_si_campo,
    calcular_dnp_y_matching,
    motivo_dnp_vacio,
    parse_fecha_columna_ia,
)


def crear_tabla_extracciones_semen(conn):
    """No-op: tabla extracciones_semen creada en db/migrations.py."""
    # tabla creada en db/migrations.py
    pass


def _padrillo_sort_key(x: str) -> tuple:
    s = str(x).strip()
    if s.isdigit():
        return (0, int(s), "")
    return (1, 0, s.lower())


_MESES_CORTO = (
    "",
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


def _estadisticas_padrillo_periodo(sub: pd.DataFrame) -> tuple[float, float, int, float, object]:
    """
    Para un subconjunto (un padrillo en un mes o en un año):
    suma cantidad, promedio semanal de cantidad (media de totales por semana ISO),
    suma dosis, promedio semanal de dosis (media de totales por semana ISO),
    fecha máxima.
    """
    sum_c = float(sub["cantidad_extraida"].fillna(0.0).sum())
    sum_d = float(sub["dosis"].fillna(0.0).sum())
    wk_c = sub.groupby(["iso_year", "iso_week"])["cantidad_extraida"].sum().fillna(0.0)
    wk_d = sub.groupby(["iso_year", "iso_week"])["dosis"].sum().fillna(0.0)
    prom_c = float(wk_c.mean()) if len(wk_c) else 0.0
    prom_d = float(wk_d.mean()) if len(wk_d) else 0.0
    fmax = sub["fecha"].max()
    fdate = fmax.date() if hasattr(fmax, "date") else fmax
    return sum_c, prom_c, int(round(sum_d)), prom_d, fdate


def preparar_filas_extracciones_semen_intercaladas(registros: list) -> list:
    """
    Lista para la vista: eventos por mes (más reciente primero) y, por cada mes,
    una fila de resumen por cada padrillo (sumatoria semen, promedio semanal cantidad,
    sumatoria dosis, promedio semanal dosis). Al cerrar cada año calendario, filas de
    resumen anual por padrillo con las mismas métricas. Sin resúmenes semanales.
    """
    if not registros:
        return []

    df = pd.DataFrame([dict(r) for r in registros])
    if df.empty or "fecha" not in df.columns:
        return []

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df = df[df["fecha"].notna()].copy()
    if df.empty:
        return []

    if "padrillo" not in df.columns:
        df["padrillo"] = ""
    df["padrillo"] = df["padrillo"].astype(str).str.strip()

    if "cantidad_extraida" not in df.columns:
        df["cantidad_extraida"] = np.nan
    df["cantidad_extraida"] = pd.to_numeric(df["cantidad_extraida"], errors="coerce")

    if "dosis" not in df.columns:
        df["dosis"] = np.nan
    df["dosis"] = pd.to_numeric(df["dosis"], errors="coerce")

    iso = df["fecha"].dt.isocalendar()
    df["iso_year"] = iso["year"].astype(int)
    df["iso_week"] = iso["week"].astype(int)
    df["mes"] = df["fecha"].dt.month.astype(int)
    df["año"] = df["fecha"].dt.year.astype(int)

    df_valid = df.copy()

    def fila_evento(row) -> dict:
        did = row["id"]
        try:
            eid = int(did) if did is not None else None
        except (TypeError, ValueError):
            eid = None
        dosis_v = row["dosis"]
        dosis_int = int(round(float(dosis_v))) if pd.notna(dosis_v) else None
        cant_v = row["cantidad_extraida"]
        return {
            "tipo": "evento",
            "id": eid,
            "resumen": "",
            "fecha": row["fecha"].date() if hasattr(row["fecha"], "date") else row["fecha"],
            "padrillo": str(row["padrillo"] or ""),
            "cantidad_extraida": float(cant_v) if pd.notna(cant_v) else None,
            "promedio_semanal_cantidad": None,
            "dosis": dosis_int,
            "promedio_semanal_dosis": None,
        }

    def filas_resumen_anual_por_padrillo(año: int) -> list[dict]:
        out: list[dict] = []
        sub_año = df_valid[df_valid["año"] == año]
        pads = sorted(
            {p for p in sub_año["padrillo"].tolist() if str(p).strip()},
            key=_padrillo_sort_key,
        )
        for pad in pads:
            g = sub_año[sub_año["padrillo"] == pad]
            sum_c, prom_c, sum_d, prom_d, fdate = _estadisticas_padrillo_periodo(g)
            out.append(
                {
                    "tipo": "anio_pad",
                    "id": None,
                    "resumen": f"Resumen anual {año}",
                    "fecha": fdate,
                    "padrillo": pad,
                    "cantidad_extraida": sum_c,
                    "promedio_semanal_cantidad": prom_c,
                    "dosis": sum_d,
                    "promedio_semanal_dosis": prom_d,
                }
            )
        return out

    mes_claves = (
        df_valid[["año", "mes"]]
        .drop_duplicates()
        .sort_values(["año", "mes"], ascending=[False, False])
        .to_records(index=False)
        .tolist()
    )

    registros_out: list[dict] = []
    prev_año: int | None = None

    for año, mes in mes_claves:
        if prev_año is not None and año != prev_año:
            registros_out.extend(filas_resumen_anual_por_padrillo(prev_año))
        prev_año = año

        mask_mes = (df_valid["año"] == año) & (df_valid["mes"] == mes)
        mes_df = df_valid.loc[mask_mes].sort_values("fecha", ascending=False)

        for _, row in mes_df.iterrows():
            registros_out.append(fila_evento(row))

        pads_mes = sorted(
            {p for p in mes_df["padrillo"].tolist() if str(p).strip()},
            key=_padrillo_sort_key,
        )
        etiqueta_mes = _MESES_CORTO[mes] if 1 <= mes <= 12 else str(mes)
        for pad in pads_mes:
            g = mes_df[mes_df["padrillo"] == pad]
            sum_c, prom_c, sum_d, prom_d, fdate = _estadisticas_padrillo_periodo(g)
            registros_out.append(
                {
                    "tipo": "mes_pad",
                    "id": None,
                    "resumen": f"Resumen mensual {etiqueta_mes} {año}",
                    "fecha": fdate,
                    "padrillo": pad,
                    "cantidad_extraida": sum_c,
                    "promedio_semanal_cantidad": prom_c,
                    "dosis": sum_d,
                    "promedio_semanal_dosis": prom_d,
                }
            )

    if prev_año is not None:
        registros_out.extend(filas_resumen_anual_por_padrillo(prev_año))

    return registros_out


def crear_tabla_catalogo_padrillos(conn):
    """No-op: tabla catalogo_padrillos creada en db/migrations.py."""
    # tabla creada en db/migrations.py
    pass


def normalizar_madre_valor(x) -> str:
    s = str(x) if x is not None else ""
    s = s.replace("'", "").strip()
    if s.isdigit():
        s = s.zfill(3)
    return s



def estadisticas_inseminacion_preparar_respuesta(
    df: pd.DataFrame,
    objetivos: pd.DataFrame,
    desde,
    hasta,
    tipo: str,
    frecuencia: str,
) -> dict:
    # ---------------------------
    # Utilidades de formato/etiquetas
    # ---------------------------
    MESES_ES = ["Enero","Febrero","Marzo","Abril","Mayo","Junio",
                "Julio","Agosto","Septiembre","Octubre","Noviembre","Diciembre"]

    def mes_es(ts):
        """Devuelve 'Mes Año' en español para un Timestamp."""
        try:
            return f"{MESES_ES[int(ts.month) - 1]} {int(ts.year)}"
        except Exception:
            return str(ts)

    def get_objetivo(obj_df, metrica, tipo):
        try:
            row = obj_df[
                (obj_df['seccion'] == 'inseminaciones') &
                (obj_df['metrica'] == metrica.strip().lower()) &
                (obj_df['tipo'] == tipo.strip().lower())
            ]
            if not row.empty:
                return float(str(row['valor'].values[0]).replace(',', '.'))
        except Exception:
            pass
        return None

    def xticks_escalonados(ax, labels):
        """
        Muestra ~12-16 etiquetas en X para evitar superposición.
        """
        n = len(labels)
        if n == 0:
            return
        paso = max(1, int(np.ceil(n / 14)))  # apunta a ~14 etiquetas visibles
        idx = np.arange(n)
        ax.set_xticks(idx[::paso])
        ax.set_xticklabels([labels[i] for i in range(0, n, paso)],
                           rotation=45, ha='right', fontsize=9)
        ax.tick_params(axis='x', which='both', length=3)

    def anotar_barras(ax, bars, valores, es_porcentaje=False):
        """
        Anota valores sin saturar: si hay demasiadas barras, anota saltando.
        """
        n = len(bars)
        if n == 0:
            return
        ymax = max(valores) if valores else 0
        if ymax == 0:
            return
        paso = max(1, int(np.ceil(n / 28)))
        for i, bar in enumerate(bars):
            if i % paso != 0:
                continue
            h = bar.get_height()
            if h <= 0:
                continue
            texto = (f"{h:.1f}%" if es_porcentaje else f"{int(h)}")
            ax.text(bar.get_x() + bar.get_width()/2.0,
                    h + ymax*0.015,
                    texto,
                    ha='center', va='bottom',
                    fontsize=8)

    # Normalizaciones
    df.columns = df.columns.str.lower().str.strip().str.replace(' ', '_')
    objetivos.columns = objetivos.columns.str.strip().str.lower()
    for c in ('seccion', 'metrica', 'tipo'):
        if c in objetivos.columns:
            objetivos[c] = objetivos[c].astype(str).str.strip().str.lower()

    if 'valor' in objetivos.columns:
        objetivos['valor'] = (
            objetivos['valor']
            .astype(str)
            .str.replace(',', '.', regex=False)
        )

    if 'fecha' not in df.columns:
        return {
            'imagen': None,
            'error': "❌ No se encontró la columna 'fecha' en la tabla 'inseminacion'.",
            'desde': None, 'hasta': None, 'tipo': None, 'frecuencia': None,
        }

    df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
    df = df.dropna(subset=['fecha'])

    # Normalizar columnas lógicas si existen
    def normalizar_logico(col):
        df[col] = (
            df[col]
            .astype(str)
            .str.lower()
            .str.strip()
            .replace({'sí': 'si', 'true': 'si', 'false': 'no'})
        )

    for col in ['llego_a_parto', 'repitio', 'aborto']:
        if col in df.columns:
            normalizar_logico(col)

    # ---------------------------
    # Filtros de la UI (parámetros)
    # ---------------------------

    if desde and hasta:
        desde_dt = pd.to_datetime(desde, errors='coerce')
        hasta_dt = pd.to_datetime(hasta, errors='coerce')
        if pd.notna(desde_dt) and pd.notna(hasta_dt) and desde_dt > hasta_dt:
            return {
                'imagen': None,
                'error': "⚠️ La fecha 'Desde' no puede ser posterior a 'Hasta'.",
                'desde': desde, 'hasta': hasta, 'tipo': tipo, 'frecuencia': frecuencia,
            }

    if desde:
        df = df[df['fecha'] >= pd.to_datetime(desde, errors='coerce')]
    if hasta:
        df = df[df['fecha'] <= pd.to_datetime(hasta, errors='coerce')]

    if df.empty:
        return {
            'imagen': None,
            'error': "⚠️ No hay datos disponibles para los filtros seleccionados.",
            'desde': desde, 'hasta': hasta, 'tipo': tipo, 'frecuencia': frecuencia,
        }

    # ---------------------------
    # Agrupación temporal
    # ---------------------------
    if frecuencia == 'mensual':
        df['grupo'] = df['fecha'].dt.to_period('M').apply(lambda p: p.start_time)
        etiqueta = lambda ts: mes_es(ts)
    elif frecuencia == 'anual':
        df['grupo'] = df['fecha'].dt.to_period('Y').apply(lambda p: p.start_time)
        etiqueta = lambda ts: str(ts.year)
    else:  # semanal
        df['grupo'] = df['fecha'].dt.to_period('W').apply(lambda p: p.start_time)
        etiqueta = lambda ts: f"{ts.isocalendar().year}-S{int(ts.isocalendar().week):02d}"

    # ---------------------------
    # Cálculo según "tipo"
    # ---------------------------
    es_porcentaje = (tipo == 'Tasa de Preñez (%)')

    if es_porcentaje:
        # Excluir inseminaciones recientes (<=115 días) para evitar sesgo
        fecha_max = df['fecha'].max()
        fecha_corte = fecha_max - pd.Timedelta(days=115)
        df_tasa = df[df['fecha'] <= fecha_corte]

        total = df_tasa.groupby('grupo').size()
        llegaron = pd.Series(dtype='int64')
        if 'llego_a_parto' in df_tasa.columns:
            llegaron = df_tasa[df_tasa['llego_a_parto'] == 'si'].groupby('grupo').size()

        tasa = (llegaron / total * 100).fillna(0).reset_index(name='valor')
        tasa = tasa.sort_values('grupo')
        valores = tasa['valor'].tolist()
        labels = [etiqueta(ts) for ts in tasa['grupo']]

        titulo = f"Tasa de preñez por {frecuencia}"
        ylabel = "Tasa (%)"
        objetivo_valor = get_objetivo(objetivos, 'tasa preñez', 'porcentaje')
    else:
        df_filtrado = df.copy()
        if tipo == 'Llegaron a Parto' and 'llego_a_parto' in df_filtrado.columns:
            df_filtrado = df_filtrado[df_filtrado['llego_a_parto'] == 'si']
        elif tipo == 'Repitieron' and 'repitio' in df_filtrado.columns:
            df_filtrado = df_filtrado[df_filtrado['repitio'] == 'si']
        elif tipo == 'Abortaron' and 'aborto' in df_filtrado.columns:
            df_filtrado = df_filtrado[df_filtrado['aborto'] == 'si']

        resumen = (
            df_filtrado.groupby('grupo')
            .size()
            .reset_index(name='valor')
            .sort_values('grupo')
        )
        valores = resumen['valor'].tolist()
        labels = [etiqueta(ts) for ts in resumen['grupo']]

        titulo = f"{tipo} por {frecuencia}"
        ylabel = "Cantidad"
        objetivo_valor = None  # se puede usar objetivos específicos si los definís

    if len(valores) == 0:
        return {
            'imagen': None,
            'error': "⚠️ No hay datos suficientes para mostrar el gráfico.",
            'desde': desde, 'hasta': hasta, 'tipo': tipo, 'frecuencia': frecuencia,
        }

    # ---------------------------
    # Gráfico con estilo mejorado
    # ---------------------------
    fig, ax = plt.subplots(figsize=(19, 6), dpi=160)

    color_barra = '#3D77B6'
    color_borde = '#2B5A8A'
    bars = ax.bar(np.arange(len(valores)), valores,
                  color=color_barra, edgecolor=color_borde, linewidth=0.6)

    ymax = max(valores)
    ax.set_ylim(0, ymax * 1.18 + (2 if es_porcentaje else 0))
    ax.grid(axis='y', linestyle='--', linewidth=0.6, alpha=0.35)
    for spine in ['top', 'right']:
        ax.spines[spine].set_visible(False)

    promedio = float(np.mean(valores)) if len(valores) else 0.0
    label_prom = f'Promedio: {promedio:.1f}%' if es_porcentaje else f'Promedio: {promedio:.1f}'
    ax.axhline(promedio, color='#D64545', linestyle='--', linewidth=1.6, label=label_prom)

    if es_porcentaje and objetivo_valor is not None:
        ax.axhline(
            float(str(objetivo_valor).replace(',', '.')),
            color='#1E9E55',
            linestyle=(0, (6, 4)),
            linewidth=1.8,
            label=f'Objetivo: {float(str(objetivo_valor).replace(",", ".")):.1f}%'
        )

    xticks_escalonados(ax, labels)

    ax.set_title(titulo, fontsize=16, pad=8)
    ax.set_xlabel('Periodo', fontsize=11)
    ax.set_ylabel(ylabel, fontsize=11)

    anotar_barras(ax, bars, valores, es_porcentaje=es_porcentaje)

    leg = ax.legend(loc='upper right', frameon=True)
    leg.get_frame().set_alpha(0.9)
    leg.get_frame().set_edgecolor('#ddd')

    plt.tight_layout()

    buffer = io.BytesIO()
    plt.savefig(buffer, format='png', bbox_inches='tight', pad_inches=0.1)
    buffer.seek(0)
    imagen_base64 = base64.b64encode(buffer.read()).decode('utf-8')
    buffer.close()
    plt.close(fig)

    return {
        'imagen': imagen_base64,
        'desde': desde,
        'hasta': hasta,
        'tipo': tipo,
        'frecuencia': frecuencia,
        'cantidad': len(df),
        'error': None,
    }


def informe_madres_inseminadas_preparar(df: pd.DataFrame, df_madres: pd.DataFrame):
    import unicodedata

    def normalizar(t):
        if not isinstance(t, str):
            return ''
        t = t.strip().lower()
        return ''.join(c for c in unicodedata.normalize('NFKD', t) if not unicodedata.combining(c))

    def calcular_semana_personalizada(fecha):
        primer_dia = datetime(fecha.year, 1, 1)
        primer_lunes = primer_dia + timedelta(days=(7 - primer_dia.weekday()) % 7)
        if fecha < primer_lunes:
            return 0
        return ((fecha - primer_lunes).days // 7) + 1

    def obtener_rango_semana(anio, semana):
        semana = int(semana)
        primer_dia = datetime(anio, 1, 1)
        primer_lunes = primer_dia + timedelta(days=(7 - primer_dia.weekday()) % 7)
        inicio_semana = primer_lunes + timedelta(weeks=semana - 1)
        fin_semana = inicio_semana + timedelta(days=6)
        return inicio_semana.strftime('%d/%m'), fin_semana.strftime('%d/%m')

    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "", regex=False)
    df = df.fillna('')

    if 'fecha' not in df.columns:
        return {'error': "❌ La tabla 'inseminacion' no tiene la columna 'fecha'.", 'status': 400}
    if 'madre' not in df.columns:
        return {'error': "❌ La tabla 'inseminacion' no tiene la columna 'madre'.", 'status': 400}

    df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
    df = df[df['fecha'].notna()]
    df['madre'] = pd.to_numeric(df['madre'], errors='coerce').astype('Int64')

    fecha_limite = datetime.now().date() - timedelta(days=118)
    df = df[df['fecha'].dt.date >= fecha_limite]

    # llego_a_parto puede venir como 'llego_a_parto' o 'llegoaparto'
    if 'llegoaparto' not in df.columns and 'llego_a_parto' in df.columns:
        df['llegoaparto'] = df['llego_a_parto']
    elif 'llegoaparto' not in df.columns:
        df['llegoaparto'] = ''

    df['llegoaparto_normalizado'] = df['llegoaparto'].apply(normalizar)
    estados_excluir_llegoaparto = {'aborto', 'repitio', 'murio', 'retirada'}
    df = df[~df['llegoaparto_normalizado'].isin(estados_excluir_llegoaparto)]

    # --- cruzar con madres para excluir retiradas/inactivas ---
    try:
        df_madres.columns = df_madres.columns.str.strip().str.lower().str.replace(" ", "", regex=False)
        df_madres = df_madres.fillna('')

        if 'madre' in df_madres.columns:
            df_madres['madre'] = pd.to_numeric(df_madres['madre'], errors='coerce').astype('Int64')
            if 'estado' in df_madres.columns:
                df_madres['estado_normalizado'] = df_madres['estado'].apply(normalizar)
            else:
                df_madres['estado_normalizado'] = ''
            if 'activa' in df_madres.columns:
                df_madres['activa_normalizado'] = df_madres['activa'].apply(lambda v: normalizar(str(v)))
            else:
                df_madres['activa_normalizado'] = ''

            estados_excluir_estado = {'retirada', 'retirado', 'baja', 'inactiva'}
            no_activa_mask = df_madres['activa_normalizado'].isin({'no', 'false', '0'})
            mascaras = (df_madres['estado_normalizado'].isin(estados_excluir_estado) | no_activa_mask)
            madres_retiradas = (
                df_madres.loc[mascaras, 'madre'].dropna().astype('Int64').unique().tolist()
            )
            if madres_retiradas:
                df = df[~df['madre'].isin(madres_retiradas)]
    except Exception:
        pass

    df['fechaparto_dt'] = df['fecha'] + timedelta(days=114)
    df = df[df['fechaparto_dt'].notna()].copy()
    df['año'] = df['fechaparto_dt'].dt.year
    df['semana_parto'] = df['fechaparto_dt'].apply(calcular_semana_personalizada)

    hoy = datetime.now().date()
    df = df[df['fechaparto_dt'].dt.date >= hoy]

    grp = (
        df.groupby(['año', 'semana_parto'], as_index=False)
          .agg(min_fechaparto=('fechaparto_dt', 'min'),
               cant_madres=('madre', 'count'))
          .sort_values('min_fechaparto', ascending=True)
    )

    orden_columnas = list(zip(grp['año'], grp['semana_parto']))

    tabla = df[['madre', 'fechaparto_dt', 'año', 'semana_parto']].copy()
    tabla['fechaparto'] = tabla['fechaparto_dt'].dt.strftime('%d/%m/%Y')
    tabla['madre'] = tabla['madre'].apply(lambda x: str(int(x)) if pd.notnull(x) else "")

    informe = {}
    rangos = {}
    semanas = []

    for anio, sem in orden_columnas:
        bloque = tabla[(tabla['año'] == anio) & (tabla['semana_parto'] == sem)][['madre', 'fechaparto', 'año']]
        informe[sem] = bloque.to_dict(orient='records')
        inicio, fin = obtener_rango_semana(anio, sem)
        rangos[sem] = f"{inicio} - {fin}"
        semanas.append(sem)

    total_madres = int(grp['cant_madres'].sum()) if not grp.empty else 0
    promedio_semana = round(total_madres / max(len(semanas), 1), 2)

    return {
        'informe': informe,
        'semanas': semanas,
        'rangos': rangos,
        'total_madres': total_madres,
        'promedio_semana': promedio_semana,
    }

def ver_inseminacion_preparar_contexto(
    df: pd.DataFrame,
    df_nac: pd.DataFrame,
    pk_ia_raw: str | None,
    tabla_insem: str,
    request_args,
) -> dict | tuple[str, int]:
    """Contexto para inseminacion.html o (mensaje, código HTTP)."""
    # ----------------- DB helpers (usa conexión global PostgreSQL) -----------------
    def table_exists(conn, name: str) -> bool:
        cur = conn.cursor()
        try:
            cur.execute(
                """
                SELECT 1 FROM information_schema.tables
                WHERE table_type = 'BASE TABLE'
                  AND table_name = %s
                  AND table_schema = ANY (current_schemas(true))
                LIMIT 1
                """,
                (name,),
            )
            return cur.fetchone() is not None
        finally:
            cur.close()

    # ----------------- utilidades locales -----------------
    def normalizar_texto(t):
        if not isinstance(t, str):
            return ''
        t = t.strip().lower()
        return ''.join(
            c for c in unicodedata.normalize('NFKD', t)
            if not unicodedata.combining(c)
        )

    def norm_header(x: str) -> str:
        x = str(x or '').strip().lower()
        x = ''.join(
            c for c in unicodedata.normalize('NFKD', x)
            if not unicodedata.combining(c)
        )
        return x.replace(' ', '').replace('\u00a0', '').replace('_', '')

    def extraer_numero_madre(valor):
        valor = str(valor).strip()
        m = re.search(r'(\d+)', valor)
        return int(m.group(1)) if m else None

    def formatear_madre(valor):
        try:
            if isinstance(valor, str) and valor.replace('.', '', 1).isdigit():
                num = float(valor)
                if num.is_integer():
                    return int(num)
            if isinstance(valor, (int, float)) and float(valor).is_integer():
                return int(valor)
        except Exception:
            pass
        return valor

    # Estandarizar encabezados
    df.columns = [norm_header(c) for c in df.columns]
    df_nac.columns = [norm_header(c) for c in df_nac.columns]

    # Enlace Editar: misma clave que en BD (p. ej. inseminacion_id si no hay id)
    pk_ia_norm = norm_header(pk_ia_raw) if pk_ia_raw else None
    if pk_ia_norm and pk_ia_norm in df.columns and pk_ia_norm != "id":
        df["id"] = df[pk_ia_norm]
    elif "id" not in df.columns:
        df.insert(0, "id", df.index.astype(int))

    for nombre, d in [('inseminacion', df), ('nacimientos', df_nac)]:
        if 'madre' not in d.columns or 'fecha' not in d.columns:
            return f"❌ La tabla {nombre} debe tener columnas 'madre' y 'fecha'.", 400

    df = df.fillna('')
    df_nac = df_nac.fillna('')

    for col in ['repitio', 'aborto', 'llegoaparto', 'fechaparto', 'observaciones', 'padrillo']:
        if col not in df.columns:
            df[col] = ''

    # inferir repitio/aborto desde llegoaparto
    texto_llego = df['llegoaparto'].astype(str).apply(normalizar_texto)

    mask_rep = texto_llego.isin(['repitio', 'repitió'])
    df['repitio'] = df['repitio'].astype(str)
    df.loc[mask_rep & (df['repitio'].str.strip() == ''), 'repitio'] = 'Si'

    mask_abo = texto_llego.isin(['aborto', 'abortó'])
    df['aborto'] = df['aborto'].astype(str)
    df.loc[mask_abo & (df['aborto'].str.strip() == ''), 'aborto'] = 'Si'

    # ISO primero, luego DD/MM; pd.to_datetime(dayfirst=False) interpreta 05/11/2025 como US (11-may) y rompe DNP
    df['fecha'] = df['fecha'].apply(parse_fecha_columna_ia)
    if 'fechaparto' in df.columns:
        df['fechaparto'] = df['fechaparto'].apply(parse_fecha_columna_ia)
    df_nac['fecha'] = df_nac['fecha'].apply(parse_fecha_columna_ia)
    for _c in ('fecha_destete', 'fechadestete'):
        if _c in df_nac.columns:
            df_nac[_c] = df_nac[_c].apply(parse_fecha_columna_ia)

    # Madre limpia
    df['madre'] = df['madre'].astype(str).str.strip()
    df_nac['madre'] = df_nac['madre'].astype(str).str.strip()
    df['madre_num'] = pd.to_numeric(df['madre'].apply(extraer_numero_madre), errors='coerce')
    df_nac['madre_num'] = pd.to_numeric(df_nac['madre'].apply(extraer_numero_madre), errors='coerce')

    # estado desde madres
    try:
        import warnings

        with db_conn() as conn:
            with warnings.catch_warnings(action="ignore", message=".*DBAPI2.*"):
                df_madres = pd.read_sql_query("SELECT * FROM madres", conn)

        df_madres.columns = [norm_header(c) for c in df_madres.columns]
        if 'madre' in df_madres.columns:
            df_madres['madre_num'] = pd.to_numeric(df_madres['madre'].apply(extraer_numero_madre), errors='coerce')
        else:
            df_madres['madre_num'] = None

        col_estado = None
        for c in ['estado', 'situacion', 'status']:
            if c in df_madres.columns:
                col_estado = c
                break
        if not col_estado:
            col_estado = 'estado'
            df_madres[col_estado] = 'Activa'

        df = df.merge(
            df_madres[['madre_num', col_estado]].drop_duplicates().rename(columns={col_estado: 'estado_madre'}),
            on='madre_num', how='left'
        )
        df['estado_madre'] = df['estado_madre'].fillna('Activa')
    except Exception:
        df['estado_madre'] = 'Activa'

    # Matching/DNP
    df = calcular_dnp_y_matching(df, df_nac)

    # Fecha de parto final
    df['fechaparto_real'] = df['match_parto']
    hoy = datetime.now().date()

    mask_sin_outcome = (
        df["fecha"].notna()
        & ~df["repitio"].apply(_es_si_campo)
        & ~df["aborto"].apply(_es_si_campo)
        & df["match_parto"].isna()
    )
    df['fechaparto_est'] = pd.NaT
    df.loc[mask_sin_outcome, 'fechaparto_est'] = df.loc[mask_sin_outcome, 'fecha'] + pd.to_timedelta(114, unit='D')

    df['fechaparto_final'] = (
        df['fechaparto_real']
        .combine_first(df['fechaparto_est'])
        .combine_first(df['fechaparto'])
    )

    df['llegoaparto'] = df['match_parto'].notna().map({True: 'Sí', False: 'No'})

    df['diasgestacion'] = df.apply(
        lambda r: dias_gestacion_abierta_en_fila(r, hoy), axis=1
    )
    df['diascaidos'] = df.apply(dias_caidos_en_fila, axis=1)
    df['dnp_mostrar'] = df.apply(dnp_mostrar_en_fila, axis=1)
    df['dnp_motivo'] = df.apply(motivo_dnp_vacio, axis=1)

    # Copia completa para paneles de advertencia (antes de filtros GET)
    df_completo_para_alertas = df.copy()

    # Persistir campos derivados (solo si la tabla tiene columna id real)
    try:
        with db_conn() as conn_upd:
            with conn_upd.cursor() as cur_check:
                cur_check.execute(
                    """
                    SELECT 1 FROM information_schema.columns
                    WHERE table_schema = ANY (current_schemas(true))
                      AND table_name = %s
                      AND column_name = 'id'
                    LIMIT 1
                    """,
                    (tabla_insem,),
                )
                tiene_col_id = cur_check.fetchone() is not None

            if tiene_col_id:
                with conn_upd.cursor() as cur_upd:
                    for _, row in df.iterrows():
                        inseminacion_id = row.get('id')
                        if pd.isna(inseminacion_id) or int(inseminacion_id) <= 0:
                            continue

                        llego = str(row.get('llegoaparto', '')).strip()
                        fparto = row.get('fechaparto_final')
                        madre_fmt = formatear_madre(row.get('madre', ''))
                        repitio_val = str(row.get('repitio', '')).strip()
                        aborto_val = str(row.get('aborto', '')).strip()

                        cur_upd.execute(
                            f"""
                            UPDATE {tabla_insem}
                            SET 
                                llego_a_parto = CASE
                                    WHEN (llego_a_parto IS NULL OR TRIM(llego_a_parto) = '')
                                         AND %s IS NOT NULL AND TRIM(%s) <> '' THEN %s
                                    ELSE llego_a_parto
                                END,
                                fecha_parto = CASE
                                    WHEN (fecha_parto IS NULL OR fecha_parto = '')
                                         AND %s IS NOT NULL THEN %s
                                    ELSE fecha_parto
                                END,
                                madre = CASE
                                    WHEN madre IS NULL OR TRIM(madre) = '' THEN %s
                                    ELSE madre
                                END,
                                repitio = CASE
                                    WHEN (repitio IS NULL OR TRIM(repitio) = '')
                                         AND %s IS NOT NULL AND TRIM(%s) <> '' THEN %s
                                    ELSE repitio
                                END,
                                aborto = CASE
                                    WHEN (aborto IS NULL OR TRIM(aborto) = '')
                                         AND %s IS NOT NULL AND TRIM(%s) <> '' THEN %s
                                    ELSE aborto
                                END
                            WHERE id = %s
                            """,
                            (
                                llego, llego, llego,
                                fparto, fparto,
                                str(madre_fmt) if madre_fmt is not None else None,
                                repitio_val, repitio_val, repitio_val,
                                aborto_val, aborto_val, aborto_val,
                                int(inseminacion_id),
                            )
                        )
    except Exception as e:
        print(f"⚠️ Error al actualizar campos derivados en BD: {e}")

    # ----------------- Filtros visuales -----------------
    madre_filtro = request_args.get('madre', '').strip()
    padrillo_filtro = request_args.get('padrillo', '').strip()
    fecha_filtro = request_args.get('fecha', '').strip()
    madre_desde = request_args.get('madre_desde', type=int)
    madre_hasta = request_args.get('madre_hasta', type=int)
    orden_madre_num = request_args.get('orden_madre_num', 'ninguno')

    min_dnp_total_thr = request_args.get('min_dnp_total', type=int) or 60
    min_dnp_avg_thr = request_args.get('min_dnp_avg', type=int) or 30
    min_ias_alert = request_args.get('min_ias', type=int) or 2
    min_ins_sin_parto = 2

    # --- Paneles de advertencia (toda la base, sin filtros de tabla) ---
    advertencias_sin_parto = []
    advertencias_alto_dnp = []
    try:
        dca = df_completo_para_alertas
        dca_ok = dca[dca['madre_num'].notna() & dca['fecha'].notna()]
        if not dca_ok.empty:
            g = dca_ok.groupby('madre_num')
            tiene_parto = g['match_parto'].apply(lambda x: x.notna().any())
            n_ins = g.size()
            for m in tiene_parto[~tiene_parto].index:
                try:
                    mi = int(m)
                except (TypeError, ValueError):
                    continue
                if int(n_ins.get(m, 0)) < min_ins_sin_parto:
                    continue
                sub = dca_ok[dca_ok['madre_num'] == m]
                ui = sub['fecha'].max()
                advertencias_sin_parto.append({
                    'madre_num': mi,
                    'madre': formatear_madre(sub.iloc[0].get('madre', '')),
                    'n_inseminaciones': int(len(sub)),
                    'ultima_ia': ui.strftime('%d/%m/%Y') if pd.notna(ui) else '—',
                })
            advertencias_sin_parto.sort(key=lambda r: (-r['n_inseminaciones'], r['madre_num']))

            dca_ok = dca_ok.copy()
            dca_ok['_dnp_val'] = pd.to_numeric(dca_ok['dnp_mostrar'], errors='coerce').fillna(0)
            agg_adv = (
                dca_ok.groupby('madre_num')['_dnp_val']
                .agg(cnt='count', total='sum', avg='mean')
                .reset_index()
            )
            mask_adv = (
                (agg_adv['cnt'] >= min_ias_alert)
                & ((agg_adv['total'] >= min_dnp_total_thr) | (agg_adv['avg'] >= min_dnp_avg_thr))
            )
            for _, ar in agg_adv[mask_adv].iterrows():
                m = ar['madre_num']
                try:
                    mi = int(m)
                except (TypeError, ValueError):
                    continue
                sub = dca_ok[dca_ok['madre_num'] == m]
                advertencias_alto_dnp.append({
                    'madre_num': mi,
                    'madre': formatear_madre(sub.iloc[0].get('madre', '')),
                    'total_dnp': int(ar['total']),
                    'promedio_dnp': round(float(ar['avg']), 1),
                    'n_inseminaciones': int(ar['cnt']),
                })
            advertencias_alto_dnp.sort(key=lambda r: (-r['total_dnp'], r['madre_num']))
    except Exception as e:
        print(f"⚠️ Advertencias inseminaciones: {e}")

    if madre_filtro:
        df = df[df['madre'].astype(str).str.contains(madre_filtro, case=False, na=False)]
    if madre_desde is not None:
        df = df[df['madre_num'].notna() & (df['madre_num'] >= madre_desde)]
    if madre_hasta is not None:
        df = df[df['madre_num'].notna() & (df['madre_num'] <= madre_hasta)]
    if padrillo_filtro and 'padrillo' in df.columns:
        df = df[df['padrillo'].astype(str).str.contains(padrillo_filtro, case=False, na=False)]
    if fecha_filtro:
        try:
            fecha_dt = datetime.strptime(fecha_filtro, "%Y-%m-%d").date()
            df = df[df['fecha'].notna() & (df['fecha'].dt.date == fecha_dt)]
        except Exception:
            pass

    # Filtro DNP
    dnp_filter_on = bool(request_args.get('dnp_filter'))
    min_ias = min_ias_alert
    min_dnp_total = min_dnp_total_thr
    min_dnp_avg = min_dnp_avg_thr

    if dnp_filter_on:
        df['_dnp_val'] = pd.to_numeric(df['dnp_mostrar'], errors='coerce').fillna(0)
        agg = (
            df[df['madre_num'].notna()]
            .groupby('madre_num')['_dnp_val']
            .agg(cnt='count', total='sum', avg='mean')
            .reset_index()
        )
        candidatas = agg[
            (agg['cnt'] >= min_ias) &
            ((agg['total'] >= min_dnp_total) | (agg['avg'] >= min_dnp_avg))
        ]['madre_num']
        df = df[df['madre_num'].isin(set(candidatas))]
        df.drop(columns=['_dnp_val'], errors='ignore', inplace=True)

    # Orden
    if orden_madre_num == 'asc':
        df = df.sort_values(['madre_num', 'madre', 'fecha'], ascending=[True, True, True])
    elif orden_madre_num == 'desc':
        df = df.sort_values(['madre_num', 'madre', 'fecha'], ascending=[False, False, False])
    else:
        df = df.sort_values('fecha', ascending=False)

    # ----------------- Construcción de tabla + resúmenes -----------------
    eventos = []
    resumen_general = {'Total eventos': 0, 'Llegaron': 0, 'Repitieron': 0, 'Abortaron': 0}

    df['semana'] = df['fecha'].dt.isocalendar().week.where(df['fecha'].notna())
    df['año'] = df['fecha'].dt.year.where(df['fecha'].notna())
    df['mes'] = df['fecha'].dt.month.where(df['fecha'].notna())

    semana_actual = mes_actual = año_actual = None
    resumen_semanal = {'Total': 0, 'Llegaron': 0}
    resumen_mensual = {'Total': 0, 'Llegaron': 0}
    resumen_anual = {'Total': 0, 'Llegaron': 0}

    for i in range(len(df)):
        fila = df.iloc[i].copy()
        fila_out = fila.to_dict()
        fila_out['madre'] = formatear_madre(fila.get('madre', ''))
        fila_out['fecha'] = fila['fecha'].strftime('%d/%m/%Y') if pd.notnull(fila['fecha']) else ''

        if pd.notnull(fila.get('fechaparto_final')):
            fila_out['fechaparto'] = fila['fechaparto_final'].strftime('%d/%m/%Y')
        else:
            fila_out['fechaparto'] = ''

        fila_out['estado_madre'] = (fila.get('estado_madre') or 'Activa')

        dnp_val = fila.get('dnp_mostrar')
        try:
            fila_out['dnp'] = int(dnp_val) if dnp_val not in ['–', None, ''] else '–'
        except Exception:
            fila_out['dnp'] = '–'

        # Evitar NaN en plantilla (Jinja no trata float('nan') como ausente y puede romper |int)
        if pd.isna(fila_out.get('dnp_ia')):
            fila_out['dnp_ia'] = None
        if pd.isna(fila_out.get('dnp_para_lista')):
            fila_out['dnp_para_lista'] = None

        _mv = fila.get('dnp_motivo')
        fila_out['dnp_motivo'] = '' if pd.isna(_mv) else str(_mv)

        eventos.append(fila_out)

        resumen_general['Total eventos'] += 1
        if normalizar_texto(fila.get('llegoaparto', '')) == 'si':
            resumen_general['Llegaron'] += 1
        if normalizar_texto(fila.get('repitio', '')) == 'si':
            resumen_general['Repitieron'] += 1
        if normalizar_texto(fila.get('aborto', '')) == 'si':
            resumen_general['Abortaron'] += 1

        semana, mes, año = fila['semana'], fila['mes'], fila['año']
        siguiente = df.iloc[i + 1] if i + 1 < len(df) else None

        if pd.isna(semana_actual) or (pd.notna(semana) and semana != semana_actual):
            resumen_semanal = {'Total': 0, 'Llegaron': 0}
            semana_actual = semana
        if pd.isna(mes_actual) or (pd.notna(mes) and mes != mes_actual):
            resumen_mensual = {'Total': 0, 'Llegaron': 0}
            mes_actual = mes
        if pd.isna(año_actual) or (pd.notna(año) and año != año_actual):
            resumen_anual = {'Total': 0, 'Llegaron': 0}
            año_actual = año

        resumen_semanal['Total'] += 1
        resumen_mensual['Total'] += 1
        resumen_anual['Total'] += 1
        if normalizar_texto(fila.get('llegoaparto', '')) == 'si':
            resumen_semanal['Llegaron'] += 1
            resumen_mensual['Llegaron'] += 1
            resumen_anual['Llegaron'] += 1

        cambio_semana = (
            siguiente is None or
            (pd.notna(getattr(siguiente, 'semana', None)) and pd.notna(semana) and siguiente['semana'] != semana)
        )
        cambio_mes = (
            siguiente is None or
            (pd.notna(getattr(siguiente, 'mes', None)) and pd.notna(mes) and siguiente['mes'] != mes)
        )
        cambio_año = (
            siguiente is None or
            (pd.notna(getattr(siguiente, 'año', None)) and pd.notna(año) and siguiente['año'] != año)
        )

        if cambio_semana:
            tasa = (resumen_semanal['Llegaron'] / resumen_semanal['Total'] * 100) if resumen_semanal['Total'] else 0
            eventos.append({
                'Resumen': f"Resumen semana {semana}/{año}",
                'Total eventos': resumen_semanal['Total'],
                'Llegaron': resumen_semanal['Llegaron'],
                'Tasa de preñez': f"{tasa:.1f}%"
            })
        if cambio_mes:
            tasa = (resumen_mensual['Llegaron'] / resumen_mensual['Total'] * 100) if resumen_mensual['Total'] else 0
            eventos.append({
                'Resumen': f"Resumen mensual {mes}/{año}",
                'Total eventos': resumen_mensual['Total'],
                'Llegaron': resumen_mensual['Llegaron'],
                'Tasa de preñez': f"{tasa:.1f}%"
            })
        if cambio_año:
            tasa = (resumen_anual['Llegaron'] / resumen_anual['Total'] * 100) if resumen_anual['Total'] else 0
            eventos.append({
                'Resumen': f"Resumen anual {año}",
                'Total eventos': resumen_anual['Total'],
                'Llegaron': resumen_anual['Llegaron'],
                'Tasa de preñez': f"{tasa:.1f}%"
            })

    tasa_gral = (resumen_general['Llegaron'] / resumen_general['Total eventos'] * 100) if resumen_general['Total eventos'] else 0
    eventos.append({'Resumen': "Resumen general", **resumen_general, 'Tasa de preñez': f"{tasa_gral:.1f}%"})

    columnas = [
        'fecha', 'madre', 'fechaparto', 'padrillo',
        'llegoaparto', 'diasgestacion', 'repitio',
        'aborto', 'observaciones', 'diascaidos'
    ]

    return {
        'datos': eventos,
        'columnas': columnas,
        'advertencias_sin_parto': advertencias_sin_parto,
        'advertencias_alto_dnp': advertencias_alto_dnp,
        'umbrales_alertas': {
            'min_ins_sin_parto': min_ins_sin_parto,
            'min_ias': min_ias_alert,
            'min_dnp_total': min_dnp_total_thr,
            'min_dnp_avg': min_dnp_avg_thr,
        },
    }
