"""Rutas de informes PDF y gráficos (matplotlib / pdfkit)."""
from __future__ import annotations

import base64
import os
from datetime import datetime
from io import BytesIO
from shutil import which

import pandas as pd
import pdfkit
from flask import (
    Blueprint,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)

from db.connection import db_conn
from services.inseminaciones_dias_caidos import leer_inseminaciones_dias_caidos
from services.indicadores_context import obtener_contexto_indicadores
from utils.poblacion_movimientos import (
    _pob_crear_tabla_si_no_existe,
    _pob_df_muertes_para_reporte,
    _pob_stock_dataframe,
)

reportes_bp = Blueprint("reportes", __name__)

WKHTMLTOPDF_PATH = r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe"


def obtener_logo_base64():
    logo_path = "static/logo.png"
    if os.path.exists(logo_path):
        with open(logo_path, "rb") as image_file:
            return f"data:image/png;base64,{base64.b64encode(image_file.read()).decode()}"
    return ""


@reportes_bp.route('/estadisticas_dias_caidos')
def estadisticas_dias_caidos():
    import os
    import pandas as pd
    import matplotlib.pyplot as plt
    from flask import render_template
    from utils.repro_normalization import normalizar_madre_key

    TEMP_IMG_FOLDER = 'static/graficos'
    os.makedirs(TEMP_IMG_FOLDER, exist_ok=True)

    aviso_inseminaciones = None

    try:
        with db_conn() as conn:
            # ====================== LECTURA DESDE POSTGRESQL ======================

            # Madres
            df_madres = pd.read_sql_query("SELECT * FROM madres", conn)
            df_madres.columns = df_madres.columns.str.strip().str.lower().str.replace(" ", "_")

            if 'estado' not in df_madres.columns or 'madre' not in df_madres.columns:
                return "La tabla 'madres' debe incluir las columnas 'madre' y 'estado'.", 400

            madres_activas = df_madres[
                df_madres['estado'].astype(str).str.lower().str.strip() == 'activa'
            ].copy()

            # Nacimientos
            df_nac = pd.read_sql_query("SELECT * FROM nacimientos", conn)
            df_nac.columns = df_nac.columns.str.strip().str.lower().str.replace(" ", "_")

            if 'fecha' not in df_nac.columns or 'madre' not in df_nac.columns:
                return "La tabla 'nacimientos' debe incluir las columnas 'madre' y 'fecha'.", 400

            df_nac['fecha'] = pd.to_datetime(df_nac['fecha'], errors='coerce')
            df_nac = df_nac[df_nac['fecha'].notna()].copy()

            df_ins, aviso_insem = leer_inseminaciones_dias_caidos(conn)
            if isinstance(aviso_insem, str) and "debe incluir" in aviso_insem.lower():
                return aviso_insem, 400
            aviso_inseminaciones = aviso_insem

            # Cruce por madre_key (misma regla que el resto de AgriCerdos): evita fallar si
            # madre es "042" en un lado y 42 en otro, o texto con prefijos distintos.
            madres_activas = madres_activas.copy()
            madres_activas["madre_key"] = madres_activas["madre"].map(normalizar_madre_key)
            madres_activas = madres_activas[madres_activas["madre_key"].notna()]
            # Una fila por madre en BD ≠ una hembra: contar claves únicas (como DNP / plantel real).
            cantidad_activas = int(madres_activas["madre_key"].nunique())
            df_nac = df_nac.copy()
            df_nac["madre_key"] = df_nac["madre"].map(normalizar_madre_key)
            df_nac = df_nac[df_nac["madre_key"].notna()]
            df_ins = df_ins.copy()
            df_ins["madre_key"] = df_ins["madre"].map(normalizar_madre_key)
            df_ins = df_ins[df_ins["madre_key"].notna()]

    except Exception as e:
        msg = str(e)
        extra = ""
        low = msg.lower()
        if "permiso denegado" in low or "permission denied" in low:
            extra = (
                "\n\n---\nSolución (PostgreSQL): el usuario de la app (variable PGUSER, por defecto "
                "'postgres') necesita permiso SELECT sobre la tabla indicada en el error.\n"
                "Conectate como superusuario y ejecutá, sustituyendo <PGUSER> por el usuario real:\n"
                "  GRANT SELECT ON TABLE inseminaciones TO <PGUSER>;\n"
                "Para alinear permisos en todo el esquema público:\n"
                "  GRANT SELECT ON ALL TABLES IN SCHEMA public TO <PGUSER>;\n"
                "  ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO <PGUSER>;"
            )
        return f"Error al leer datos desde PostgreSQL: {msg}{extra}", 500

    # ================== CÁLCULO DE DÍAS CAÍDOS ==================

    madres_keys = madres_activas["madre_key"].dropna().unique()
    dias_caidos_list = []

    for madre_key in madres_keys:
        madre_str = str(madre_key)

        # Nacimientos de esa madre
        nacimientos_madre = df_nac[df_nac["madre_key"] == madre_key].copy()

        # Inseminaciones de esa madre
        inseminaciones_madre = df_ins[df_ins["madre_key"] == madre_key].copy()

        if nacimientos_madre.empty or inseminaciones_madre.empty:
            continue

        nacimientos_madre = nacimientos_madre.sort_values('fecha')
        inseminaciones_madre = inseminaciones_madre.sort_values('fecha_inseminacion')

        inseminacion_idx = 0

        for _, parto_row in nacimientos_madre.iterrows():
            while (
                inseminacion_idx < len(inseminaciones_madre)
                and inseminaciones_madre.iloc[inseminacion_idx]['fecha_inseminacion'] <= parto_row['fecha']
            ):
                inseminacion_idx += 1

            if inseminacion_idx == 0:
                dias_caidos = None
            else:
                inseminacion = inseminaciones_madre.iloc[inseminacion_idx - 1]
                delta = (parto_row['fecha'] - inseminacion['fecha_inseminacion']).days
                dias_caidos = delta - 115

            dias_caidos_list.append({
                'madre': madre_str,
                'fecha': parto_row['fecha'],
                'dias_caidos': dias_caidos if dias_caidos is not None and dias_caidos >= 0 else 0
            })

    if not dias_caidos_list:
        return render_template(
            "estadisticas_dias_caidos.html",
            grafico_mensual=None,
            grafico_anual=None,
            total_acumulado=0,
            cantidad_activas=cantidad_activas,
            aviso_inseminaciones=aviso_inseminaciones,
            mostrar_graficos=False,
        )

    df_dias_caidos = pd.DataFrame(dias_caidos_list)

    # ================== AGREGADOS MENSUALES ==================
    # Mes calendario ISO (año-mes) de la fecha de parto: cada fila cuenta solo en ese mes,
    # sin arrastrar totales de meses anteriores.
    df_dias_caidos["mes_iso"] = df_dias_caidos["fecha"].dt.to_period("M")
    df_dias_caidos["año"] = df_dias_caidos["fecha"].dt.year
    df_dias_caidos["mes"] = df_dias_caidos["mes_iso"].astype(str)

    # Por madre y mes ISO: suma de días caídos de sus partos en ese mes; luego total del mes.
    mensual_por_madre = (
        df_dias_caidos.groupby(["mes_iso", "madre"], sort=True)["dias_caidos"]
        .sum()
        .reset_index()
    )
    mensual_total = mensual_por_madre.groupby("mes_iso")["dias_caidos"].sum().sort_index()

    # Barras solas (sin línea de referencia en el eje: evita escala 0–500+ y barras invisibles).
    fig_m, ax_m = plt.subplots(figsize=(14, 6))
    meses_lbl = [str(p) for p in mensual_total.index]
    x_pos = range(len(mensual_total))
    vals = mensual_total.values.astype(float)
    bars_m = ax_m.bar(x_pos, vals, color="steelblue", width=0.72, label="Total días caídos del mes (ISO)")
    ax_m.set_xticks(list(x_pos))
    ax_m.set_xticklabels(meses_lbl, rotation=45, ha="right")
    ax_m.set_ylabel("Total días caídos (partos con fecha en ese mes calendario)")
    ax_m.set_title("Días caídos por mes calendario ISO (sin acumular meses previos)")
    if len(vals) > 0:
        vmax = float(pd.Series(vals).max())
        ax_m.set_ylim(0, max(vmax * 1.18, 1.0))
    for bar in bars_m:
        h = bar.get_height()
        if h is None or pd.isna(h):
            continue
        ax_m.annotate(
            f"{int(round(h))}",
            xy=(bar.get_x() + bar.get_width() / 2, h),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=10,
            fontweight="bold",
            color="black",
        )
    ax_m.legend(loc="upper left")
    fig_m.tight_layout()

    path_mensual = os.path.join(TEMP_IMG_FOLDER, 'dias_caidos_mensual_total_promedio.png')
    fig_m.savefig(path_mensual)
    plt.close(fig_m)

    # ================== AGREGADOS ANUALES ==================
    # Año calendario de la fecha de parto (sin acumular años anteriores).
    anual_por_madre = (
        df_dias_caidos.groupby(["año", "madre"], sort=True)["dias_caidos"]
        .sum()
        .reset_index()
    )
    anual_total = anual_por_madre.groupby("año")["dias_caidos"].sum().sort_index()

    fig_a, ax_a = plt.subplots(figsize=(10, 6))
    años_lbl = [str(int(y)) for y in anual_total.index]
    x_a = range(len(anual_total))
    vals_a = anual_total.values.astype(float)
    bars_a = ax_a.bar(x_a, vals_a, color="skyblue", width=0.72, label="Total días caídos del año")
    ax_a.set_xticks(list(x_a))
    ax_a.set_xticklabels(años_lbl, rotation=0)
    ax_a.set_ylabel("Total días caídos (partos con fecha en ese año)")
    ax_a.set_title("Días caídos por año calendario (sin acumular años previos)")
    if len(vals_a) > 0:
        vmax_a = float(pd.Series(vals_a).max())
        ax_a.set_ylim(0, max(vmax_a * 1.18, 1.0))
    for bar in bars_a:
        h = bar.get_height()
        if h is None or pd.isna(h):
            continue
        ax_a.annotate(
            f"{int(round(h))}",
            xy=(bar.get_x() + bar.get_width() / 2, h),
            xytext=(0, 4),
            textcoords="offset points",
            ha="center",
            va="bottom",
            fontsize=10,
            fontweight="bold",
            color="black",
        )
    ax_a.legend(loc="upper left")
    fig_a.tight_layout()

    path_anual = os.path.join(TEMP_IMG_FOLDER, 'dias_caidos_anual_total_promedio.png')
    fig_a.savefig(path_anual)
    plt.close(fig_a)

    total_acumulado = int(df_dias_caidos['dias_caidos'].sum())

    return render_template(
        "estadisticas_dias_caidos.html",
        grafico_mensual=path_mensual,
        grafico_anual=path_anual,
        total_acumulado=total_acumulado,
        cantidad_activas=cantidad_activas,
        aviso_inseminaciones=aviso_inseminaciones,
        mostrar_graficos=True,
    )

@reportes_bp.route('/peso_lechones')
def peso_lechones():
    import pandas as pd
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import io
    import base64
    from flask import request, render_template

    try:
        with db_conn() as conn:
            df = pd.read_sql_query("SELECT * FROM nacimientos", conn)
    except Exception as e:
        return f"Error al leer tabla nacimientos: {str(e)}", 500

    df.columns = df.columns.str.lower().str.strip().str.replace(' ', '_')
    if 'fecha' not in df.columns or 'peso_promedio' not in df.columns or 'nacidos_vivos' not in df.columns:
        return render_template('peso_lechones.html', error="❌ Faltan columnas necesarias en la tabla nacimientos.")

    df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
    df = df.dropna(subset=['fecha', 'peso_promedio', 'nacidos_vivos'])
    df = df[df['nacidos_vivos'] > 0]

    # Filtros
    desde = request.args.get("desde")
    hasta = request.args.get("hasta")
    frecuencia = request.args.get("frecuencia", "semanal")
    rango_peso = request.args.get("rango_peso", "")

    if desde:
        df = df[df['fecha'] >= pd.to_datetime(desde, errors='coerce')]
    if hasta:
        df = df[df['fecha'] <= pd.to_datetime(hasta, errors='coerce')]

    if df.empty:
        return render_template('peso_lechones.html', error="⚠️ No hay datos dentro del rango seleccionado.")

    # Clasificación por categoría
    df['categoria'] = pd.cut(
        df['peso_promedio'],
        bins=[0, 1, 1.2, 1.3, float('inf')],
        labels=['< 1.0 kg', '1.0 - 1.2 kg', '1.2 - 1.3 kg', '> 1.3 kg']
    )

    # Agrupación temporal
    if frecuencia == 'mensual':
        df['grupo'] = df['fecha'].dt.to_period('M').apply(lambda r: r.start_time)
        max_grupos = 12
    elif frecuencia == 'anual':
        df['grupo'] = df['fecha'].dt.to_period('Y').apply(lambda r: r.start_time)
        max_grupos = df['grupo'].nunique()
    else:
        df['grupo'] = df['fecha'].dt.to_period('W').apply(lambda r: r.start_time)
        max_grupos = 54

    df = df.sort_values('grupo', ascending=False)

    # Gráfico temporal por categoría si hay rango_peso seleccionado
    if rango_peso:
        # Total por grupo
        total_por_grupo = df.groupby('grupo')['nacidos_vivos'].sum()

        # Filtrar por categoría
        condiciones = {
            "<1": "< 1.0 kg",
            "1-1.2": "1.0 - 1.2 kg",
            "1.2-1.3": "1.2 - 1.3 kg",
            ">1.3": "> 1.3 kg"
        }

        cat_nombre = condiciones.get(rango_peso, None)
        if not cat_nombre:
            return render_template('peso_lechones.html', error="❌ Categoría de peso inválida.")

        df_filtrado = df[df['categoria'] == cat_nombre]
        cumple_por_grupo = df_filtrado.groupby('grupo')['nacidos_vivos'].sum()

        # Unir ambas series
        df_join = pd.DataFrame({
            'total': total_por_grupo,
            'cumple': cumple_por_grupo
        }).fillna(0).sort_index(ascending=True).tail(max_grupos)

        df_join['porcentaje'] = (df_join['cumple'] / df_join['total'] * 100).round(1)
        df_join = df_join.replace([float('inf'), -float('inf')], 0).fillna(0)

        # Gráfico de barras por grupo
        fig, ax1 = plt.subplots(figsize=(12, 5.5))
        ax1.bar(df_join.index.astype(str), df_join['cumple'])
        ax1.set_ylabel('Cantidad de lechones')
        ax1.set_title(f"Evolución de lechones en rango {cat_nombre}")

        _vals = df_join['cumple'].astype(float).tolist()
        if _vals:
            _top = max(_vals)
            ax1.set_ylim(0, _top * 1.14 + max(2.0, _top * 0.06))

        for i, (v, p) in enumerate(zip(df_join['cumple'], df_join['porcentaje'])):
            ax1.text(i, v + 0.5, f"{int(v)}\n({p}%)", ha='center', va='bottom', fontsize=8)

        plt.xticks(rotation=45, ha='right')
        plt.tight_layout()

        buffer = io.BytesIO()
        plt.savefig(buffer, format="png", bbox_inches="tight", pad_inches=0.25)
        buffer.seek(0)
        imagen_base64 = base64.b64encode(buffer.read()).decode('utf-8')
        buffer.close()
        plt.close()

        return render_template(
            'peso_lechones.html',
            imagen=imagen_base64,
            desde=desde,
            hasta=hasta,
            frecuencia=frecuencia,
            rango_peso=rango_peso,
            periodo=f"{desde} al {hasta}",
            total_lechones=int(df['nacidos_vivos'].sum()),
            cantidades=df_join['cumple'].to_dict(),
            viables=0,
            poco_viables=0,
            porc_viables=0,
            porc_poco_viables=0,
            error=None
        )

    # Si no hay filtro por rango_peso: gráfico acumulado
    totales_por_categoria = df.groupby('categoria')['nacidos_vivos'].sum()
    total_lechones = totales_por_categoria.sum()
    porcentajes = (totales_por_categoria / total_lechones * 100).fillna(0)

    viables = (
        totales_por_categoria.get('1.0 - 1.2 kg', 0) +
        totales_por_categoria.get('1.2 - 1.3 kg', 0) +
        totales_por_categoria.get('> 1.3 kg', 0)
    )
    poco_viables = totales_por_categoria.get('< 1.0 kg', 0)

    porc_viables = round((viables / total_lechones) * 100, 1) if total_lechones else 0
    porc_poco_viables = round((poco_viables / total_lechones) * 100, 1) if total_lechones else 0

    etiquetas = porcentajes.index.tolist()
    valores = [float(x) for x in porcentajes.tolist()]

    fig, ax = plt.subplots(figsize=(10, 5.5))
    ax.bar(etiquetas, valores, color="#0ea5e9", edgecolor="white", linewidth=0.4)
    ax.set_title("Distribución de peso - Rango acumulado")
    ax.set_ylabel("Porcentaje (%)")
    ax.set_xlabel("Categoría de peso promedio")

    if valores:
        _m = max(valores)
        # Espacio arriba para que el texto de la barra más alta no quede bajo el borde
        ax.set_ylim(0, min(105.0, _m * 1.22 + max(6.0, _m * 0.08)))

    for i, v in enumerate(valores):
        ax.text(i, v + 0.015 * (ax.get_ylim()[1] - ax.get_ylim()[0]), f"{v:.1f}%", ha="center", va="bottom", fontsize=10)

    plt.xticks(rotation=15, ha="right")
    plt.tight_layout()
    buffer = io.BytesIO()
    plt.savefig(buffer, format="png", bbox_inches="tight", pad_inches=0.28)
    buffer.seek(0)
    imagen_base64 = base64.b64encode(buffer.read()).decode('utf-8')
    buffer.close()
    plt.close()

    return render_template(
        'peso_lechones.html',
        imagen=imagen_base64,
        desde=desde,
        hasta=hasta,
        frecuencia=frecuencia,
        rango_peso=rango_peso,
        periodo=f"{desde} al {hasta}",
        total_lechones=int(total_lechones),
        cantidades=totales_por_categoria.to_dict(),
        viables=int(viables),
        poco_viables=int(poco_viables),
        porc_viables=porc_viables,
        porc_poco_viables=porc_poco_viables,
        error=None
    )

@reportes_bp.route('/indicadores_html_pdf')
def indicadores_html_pdf():
    ctx = obtener_contexto_indicadores()
    ctx['pdf'] = True
    ctx['MAX_FILAS_PDF'] = 150
    return render_template('indicadores.html', **ctx)

@reportes_bp.route('/indicadores_pdf')
def indicadores_pdf():
    config = pdfkit.configuration(wkhtmltopdf=WKHTMLTOPDF_PATH)

    options = {
        'page-size': 'A4',
        'orientation': 'Portrait',
        'margin-top': '12mm',
        'margin-bottom': '12mm',
        'margin-left': '12mm',
        'margin-right': '12mm',
        'encoding': 'UTF-8',
        'print-media-type': '',       # respeta @media print
        'quiet': ''                   # menos ruido
    }

    url_html = url_for('reportes.indicadores_html_pdf', _external=True)
    pdf_data = pdfkit.from_url(url_html, False, configuration=config, options=options)

    resp = make_response(pdf_data)
    resp.headers['Content-Type'] = 'application/pdf'
    resp.headers['Content-Disposition'] = 'attachment; filename=indicadores.pdf'
    return resp

@reportes_bp.route('/madres/<nombre>/pdf')
def ficha_madre_pdf(nombre):
    """Exporta la ficha de la madre como PDF descargable."""
    wk_path = current_app.config.get("WKHTMLTOPDF_PATH") or WKHTMLTOPDF_PATH
    config = pdfkit.configuration(wkhtmltopdf=wk_path)
    url_html = url_for('madre_ficha', nombre=nombre, pdf='1', _external=True)
    options = {
        'page-size': 'A4',
        'orientation': 'Portrait',
        'margin-top': '12mm',
        'margin-bottom': '12mm',
        'margin-left': '12mm',
        'margin-right': '12mm',
        'encoding': 'UTF-8',
        'print-media-type': '',
        'quiet': '',
    }
    try:
        pdf_bytes = pdfkit.from_url(url_html, False, configuration=config, options=options)
    except Exception as e:
        flash(f'Error al generar PDF: {e}', 'danger')
        return redirect(url_for('madre_ficha', nombre=nombre))
    safe_nombre = nombre.replace('/', '-').replace('\\', '-')[:50]
    return send_file(
        BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f'ficha_madre_{safe_nombre}.pdf',
    )

@reportes_bp.route('/grafico_mortalidad.png')
def grafico_mortalidad():
    import pandas as pd
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import MaxNLocator
    from io import BytesIO
    from flask import send_file

    df_mort = pd.DataFrame()
    df_stock = pd.DataFrame(columns=['etapa', 'ingresos', 'egresos', 'muertes'])
    with db_conn() as conn:
        try:
            df_mort = _pob_df_muertes_para_reporte(conn)
        except Exception:
            pass
        try:
            _pob_crear_tabla_si_no_existe(conn)
            df_stock = _pob_stock_dataframe(conn)
        except Exception:
            pass

    if df_mort.empty:
        # gráfico vacío
        fig, ax = plt.subplots(figsize=(8, 4))
        ax.set_title("Sin datos de mortalidad")
        img = BytesIO()
        plt.tight_layout()
        plt.savefig(img, format='png')
        img.seek(0)
        plt.close()
        return send_file(img, mimetype='image/png')

    # Mortalidad
    df_mort['fecha'] = pd.to_datetime(df_mort['fecha'], errors='coerce')
    df_mort = df_mort[df_mort['fecha'].notna()]
    df_mort['mes'] = df_mort['fecha'].dt.to_period('M').astype(str)
    df_mortalidad = df_mort.groupby(['mes', 'etapa'], as_index=False)['cantidad'].sum()

    # Stock
    df_stock['ingresos'] = pd.to_numeric(df_stock['ingresos'], errors='coerce').fillna(0)
    df_stock['egresos'] = pd.to_numeric(df_stock['egresos'], errors='coerce').fillna(0)
    df_stock['muertes'] = pd.to_numeric(df_stock['muertes'], errors='coerce').fillna(0)
    df_stock['stock_actual'] = df_stock['ingresos'] - df_stock['egresos'] - df_stock['muertes']
    stock_por_etapa = df_stock.groupby('etapa')['stock_actual'].sum().to_dict()

    # Tasas
    datos = {}
    for _, row in df_mortalidad.iterrows():
        mes = row['mes']
        etapa = row['etapa']
        muertes = row['cantidad']
        stock = stock_por_etapa.get(etapa, 0)
        tasa = round((muertes / stock) * 100, 1) if stock > 0 else 0
        datos.setdefault(mes, {})[etapa] = tasa

    etapas = sorted(set(df_mortalidad['etapa']))
    meses = sorted(datos.keys())
    valores = {etapa: [] for etapa in etapas}
    for mes in meses:
        for etapa in etapas:
            valores[etapa].append(datos[mes].get(etapa, 0))

    fig, ax = plt.subplots(figsize=(10, 6))
    ancho = 0.25
    x = range(len(meses))

    for i, etapa in enumerate(etapas):
        posiciones = [pos + i * ancho for pos in x]
        ax.bar(posiciones, valores[etapa], width=ancho, label=etapa)

    ax.set_xticks([r + ancho for r in x])
    ax.set_xticklabels(meses, rotation=45)
    ax.set_ylabel("Tasa de mortalidad (%)")
    ax.set_title("Tasa de mortalidad mensual por etapa")
    ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.legend()

    img = BytesIO()
    plt.tight_layout()
    plt.savefig(img, format='png')
    img.seek(0)
    plt.close()

    return send_file(img, mimetype='image/png')

@reportes_bp.route('/costos_capon/pdf')
def costos_capon_pdf():
    """Genera y descarga el PDF de Costo Capón."""
    try:
        wk_candidates = [
            current_app.config.get('WKHTMLTOPDF_PATH'),
            r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe",
            r"C:\Program Files (x86)\wkhtmltopdf\bin\wkhtmltopdf.exe",
            r"C:\Archivos de programa\wkhtmltopdf\bin\wkhtmltopdf.exe",
        ]
        which_path = which("wkhtmltopdf")
        if which_path:
            wk_candidates.insert(1, which_path)
        wk_path = None
        for p in wk_candidates:
            if p and os.path.exists(str(p)):
                wk_path = str(p)
                break
        if not wk_path:
            flash('wkhtmltopdf no encontrado. Usá Imprimir → Guardar como PDF.', 'warning')
            return redirect(url_for('nutricion.costos_capon'))
        config = pdfkit.configuration(wkhtmltopdf=wk_path)
    except Exception as e:
        flash(f'Error configurando PDF: {e}. Usá Imprimir → Guardar como PDF.', 'warning')
        return redirect(url_for('nutricion.costos_capon'))
    try:
        with current_app.test_client() as client:
            qs = {k: v for k, v in request.args.items() if k != 'pdf'}
            rv = client.get(url_for('nutricion.costos_capon', pdf='1', **qs))
        html = rv.data.decode('utf-8') if isinstance(rv.data, bytes) else str(rv.data)
        options = {
            'page-size': 'A4',
            'orientation': 'Portrait',
            'margin-top': '12mm',
            'margin-bottom': '12mm',
            'margin-left': '12mm',
            'margin-right': '12mm',
            'encoding': 'UTF-8',
            'print-media-type': '',
            'quiet': '',
            'enable-local-file-access': '',
            'load-error-handling': 'ignore',
        }
        pdf_bytes = pdfkit.from_string(html, False, configuration=config, options=options)
        resp = make_response(pdf_bytes)
        resp.headers['Content-Type'] = 'application/pdf'
        resp.headers['Content-Disposition'] = 'attachment; filename="costo_capon.pdf"'
        resp.headers['Content-Length'] = len(pdf_bytes)
        return resp
    except Exception as e:
        flash(f'No se pudo generar el PDF: {e}. Usá Imprimir → Guardar como PDF.', 'warning')
        return redirect(url_for('nutricion.costos_capon'))


# ================== EXPORTAR PDF ELABORACIONES (SQL) ==================
@reportes_bp.route('/exportar-pdf-elaboraciones')
def exportar_pdf_elaboraciones():
    try:
        with db_conn() as conn:
            df = pd.read_sql_query("SELECT * FROM historial_elaboraciones", conn)
    except Exception as e:
        flash(f"No se pudieron leer elaboraciones desde BD: {e}", "danger")
        return redirect(url_for('alimentacion.historial_elaboraciones'))

    if df.empty:
        flash("No hay datos para exportar.", "warning")
        return redirect(url_for('alimentacion.historial_elaboraciones'))

    try:
        df.columns = df.columns.str.strip()
        df = df.fillna('')
        if 'Fecha' in df.columns:
            df['Fecha'] = pd.to_datetime(df['Fecha'], errors='coerce')
            df = df.sort_values('Fecha', ascending=False)

        # Filtros
        fecha_desde = request.args.get('fecha_desde')
        fecha_hasta = request.args.get('fecha_hasta')
        etapa_filtro = (request.args.get('etapa') or '').strip().lower()
        insumo_filtro = (request.args.get('insumo') or '').strip()

        if fecha_desde and 'Fecha' in df.columns:
            df = df[df['Fecha'] >= fecha_desde]
        if fecha_hasta and 'Fecha' in df.columns:
            df = df[df['Fecha'] <= fecha_hasta]
        if etapa_filtro and 'Etapa' in df.columns:
            df['Etapa'] = df['Etapa'].astype(str).str.strip().str.lower()
            df = df[df['Etapa'] == etapa_filtro]
        if insumo_filtro and insumo_filtro in df.columns:
            df = df[df[insumo_filtro].astype(str) != '0']

        # Suma de totales
        suma_dict = {'Fecha': '', 'Etapa': 'Σ Total'}
        for col in df.columns:
            if col in ['Fecha', 'Etapa']:
                continue
            try:
                suma_dict[col] = round(pd.to_numeric(df[col], errors='coerce').sum(), 3)
            except Exception:
                suma_dict[col] = ''

        df_final = pd.concat([pd.DataFrame([suma_dict]), df], ignore_index=True)
        if 'Fecha' in df_final.columns:
            df_final['Fecha'] = df_final['Fecha'].apply(
                lambda x: x.strftime('%d/%m/%Y') if hasattr(x, 'strftime') else x
            )

        html = render_template(
            "pdf_export.html",
            titulo="Historial de Elaboraciones",
            fecha_export=datetime.now().strftime('%d/%m/%Y %H:%M'),
            logo_path=obtener_logo_base64(),
            columnas=df_final.columns.tolist(),
            datos=df_final.to_dict(orient='records')
        )

        config = pdfkit.configuration(wkhtmltopdf=WKHTMLTOPDF_PATH)
        pdf_bytes = pdfkit.from_string(html, False, configuration=config)
        return send_file(
            BytesIO(pdf_bytes),
            download_name="historial_elaboraciones.pdf",
            as_attachment=True,
            mimetype='application/pdf'
        )

    except Exception as e:
        flash(f"Error al generar PDF: {e}", "danger")
        return redirect(url_for('alimentacion.historial_elaboraciones'))


# ================== EXPORTAR PDF COSTOS (SQL) ==================
@reportes_bp.route('/exportar-pdf-costos')
def exportar_pdf_costos():
    try:
        with db_conn() as conn:
            df = pd.read_sql_query("SELECT * FROM costos_alimentacion", conn)
    except Exception as e:
        flash(f"No se pudieron leer costos desde BD: {e}", "danger")
        return redirect(url_for('alimentacion.costos_alimentacion'))

    if df.empty:
        flash("No hay datos para exportar.", "warning")
        return redirect(url_for('alimentacion.costos_alimentacion'))

    try:
        df.columns = df.columns.str.strip()
        df = df.fillna('')
        if 'Fecha' in df.columns:
            df['Fecha'] = pd.to_datetime(df['Fecha'], errors='coerce')
            df = df.sort_values('Fecha', ascending=False)

        # Filtros
        fecha_desde = request.args.get('fecha_desde')
        fecha_hasta = request.args.get('fecha_hasta')
        etapa_filtro = (request.args.get('etapa') or '').strip().lower()
        insumo_filtro = (request.args.get('insumo') or '').strip()

        if fecha_desde and 'Fecha' in df.columns:
            df = df[df['Fecha'] >= fecha_desde]
        if fecha_hasta and 'Fecha' in df.columns:
            df = df[df['Fecha'] <= fecha_hasta]
        if etapa_filtro and 'Etapa' in df.columns:
            df['Etapa'] = df['Etapa'].astype(str).str.strip().str.lower()
            df = df[df['Etapa'] == etapa_filtro]
        if insumo_filtro and insumo_filtro in df.columns:
            df = df[df[insumo_filtro].astype(str) != '0']

        suma_dict = {'Fecha': '', 'Etapa': 'Σ Total'}
        for col in df.columns:
            if col in ['Fecha', 'Etapa']:
                continue
            try:
                suma_dict[col] = round(pd.to_numeric(df[col], errors='coerce').sum(), 3)
            except Exception:
                suma_dict[col] = ''

        df_final = pd.concat([pd.DataFrame([suma_dict]), df], ignore_index=True)
        if 'Fecha' in df_final.columns:
            df_final['Fecha'] = df_final['Fecha'].apply(
                lambda x: x.strftime('%d/%m/%Y') if hasattr(x, 'strftime') else x
            )

        html = render_template(
            "pdf_export.html",
            titulo="Costos de Alimentación",
            fecha_export=datetime.now().strftime('%d/%m/%Y %H:%M'),
            logo_path=obtener_logo_base64(),
            columnas=df_final.columns.tolist(),
            datos=df_final.to_dict(orient='records')
        )

        config = pdfkit.configuration(wkhtmltopdf=WKHTMLTOPDF_PATH)
        pdf_bytes = pdfkit.from_string(html, False, configuration=config)
        return send_file(
            BytesIO(pdf_bytes),
            download_name="costos_alimentacion.pdf",
            as_attachment=True,
            mimetype='application/pdf'
        )

    except Exception as e:
        flash(f"Error al generar PDF: {e}", "danger")
        return redirect(url_for('alimentacion.costos_alimentacion'))
