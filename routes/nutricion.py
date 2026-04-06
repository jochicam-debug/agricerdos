"""
Nutrición (valor nutricional) y costo capón.

`costos_capon` usa helpers de precios desde `services.precios_insumos`.

Blueprint `nutricion` → `url_for('nutricion.nutricion')`, etc.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd
from flask import Blueprint, flash, redirect, render_template, request, url_for

from db.connection import db_conn
from repositories import formulas_matrix as _fmx
from repositories.madres_repository import fetch_nacimientos_dataframe
from services.costos_capon import (
    CATEGORIAS_COSTOS_FIJOS,
    NUCLEOS_PUROS_KEYS,
    NUCLEOS_PUROS_LABELS,
    aplicar_fila_precio_formulas_a_map,
    build_alimentacion_line_items,
    compute_alimentacion_totales_y_ajuste_peso,
    compute_desglose_incidencia,
    normalizar_iva_pct_guardado,
    normalizar_texto,
)
from services.precios_insumos import (
    FORMULAS_DEFAULT_DATA,
    NUCLEOS_PUROS_SLUG_MAP,
    _asegurar_tabla_precios,
    _df_precios_a_slug_precios,
    _expandir_precios_slug_a_claves,
    _precios_columna_precio,
    ensure_canonical_precios_rows,
    fetch_precios_dataframe,
    lookup_precio_by_insumo_text_ci,
)
from utils.poblacion_movimientos import _pob_agregar_desde_movimientos

nutricion_bp = Blueprint("nutricion", __name__)




# =========================
#  COSTO CAPÓN  (/costos_capon)
# =========================
def _costos_capon_tabla_consumo_existe(conn):
    cur = conn.cursor()
    cur.execute("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = 'costos_capon_consumo'
        )
    """)
    return cur.fetchone()[0]


def _costos_capon_crear_tabla_consumo(conn):
    """No-op: tabla creada por migraciones/baseline, no en runtime."""
    pass


def _costos_capon_agregar_precio_si_falta(conn):
    """No-op: columnas vía scripts/apply_baseline_schema.py (sin DDL en runtime)."""
    pass


def _costos_capon_agregar_iva_si_falta(conn):
    """No-op: esquema fijado por migraciones/baseline."""
    pass


def _costos_capon_prom_destetados_ultimo_mes(conn):
    """Promedio de destetados por madre del último mes (últimos 30 días)."""
    try:
        df = fetch_nacimientos_dataframe(conn)
        if df.empty:
            return None
        df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_")
        fecha_col = next((c for c in df.columns if c in ("fecha", "fecha_parto", "fecha_nacimiento")), None)
        dest_col = next((c for c in df.columns if "destetados" in c or c == "destetados"), None)
        if not fecha_col or not dest_col:
            return None
        df = df[[fecha_col, dest_col]].copy()
        df.columns = ["fecha", "destetados"]
        df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
        df = df.dropna(subset=["fecha"])
        df["destetados"] = pd.to_numeric(df["destetados"], errors="coerce").fillna(0)
        df = df[df["destetados"] > 0].sort_values("fecha", ascending=False)
        if df.empty:
            return None
        ffin = df.iloc[0]["fecha"]
        ini = ffin - pd.Timedelta(days=30)
        ventana = df[(df["fecha"] >= ini) & (df["fecha"] <= ffin)]
        if ventana.empty:
            return None
        prom = ventana["destetados"].mean()
        return round(float(prom), 2)
    except Exception:
        return None


# --- Costos fijos mensuales (imputación por capón) ---
def _costos_capon_mensual_tabla_existe(conn):
    cur = conn.cursor()
    cur.execute("""
        SELECT EXISTS (
            SELECT 1 FROM information_schema.tables
            WHERE table_schema = 'public' AND table_name = 'costos_capon_mensual'
        )
    """)
    return cur.fetchone()[0]


def _costos_capon_mensual_crear_tabla(conn):
    # tabla costos_capon_mensual creada en db/migrations.py
    pass


def _costos_capon_mensual_agregar_columnas_nuevas(conn):
    """Sin DDL en runtime; ver db/migrations._SCHEMA_ALTER_PATCHES."""
    pass


def _to_num(val, default=0):
    if val is None or (isinstance(val, str) and val.strip() == ''):
        return default
    try:
        s = str(val).replace(',', '.').strip()
        return float(s) if s else default
    except (ValueError, TypeError):
        return default


def _calc_costo_por_capon(gasto, poblacion, meses_engorde=5):
    """costo_por_capon = (gasto / poblacion) * meses_engorde. Meses que cada capón pasa en engorde (default 5)."""
    if poblacion is None or poblacion <= 0:
        return 0.0
    gasto = _to_num(gasto, 0)
    meses = _to_num(meses_engorde, 5)
    return round((gasto / poblacion) * meses, 2)


def _costos_fijos_poblacion_total_actual(conn):
    """Población total (Destete + Recría + Engorde) desde poblacion_movimientos.
    Mismo cálculo que 'Población total en engorde' en /poblacion."""
    try:
        animales = _pob_agregar_desde_movimientos(conn)
        ETAPAS = ['Destete', 'Recría', 'Engorde']
        MAP = {'destete': 'Destete', 'recria': 'Recría', 'recría': 'Recría',
               'engorde': 'Engorde', 'terminacion': 'Engorde', 'terminación': 'Engorde'}
        datos = {e: {'ingresos': 0, 'egresos': 0, 'muertes': 0} for e in ETAPAS}
        for r in animales:
            etapa_raw = str(r.get('etapa') or r.get('Etapa') or '').strip().lower()
            etapa_norm = MAP.get(etapa_raw, etapa_raw.title() if etapa_raw else None)
            if etapa_norm and etapa_norm in datos:
                datos[etapa_norm]['ingresos'] += int(r.get('ingresos') or r.get('Ingresos') or 0)
                datos[etapa_norm]['egresos'] += int(r.get('egresos') or r.get('Egresos') or 0)
                datos[etapa_norm]['muertes'] += int(r.get('muertes') or r.get('Muertes') or 0)
        total = 0
        for etapa in ETAPAS:
            d = datos[etapa]
            total += max(0, d['ingresos'] - d['egresos'] - d['muertes'])
        return total
    except Exception:
        return 0


CATEGORIAS_COSTOS_FIJOS = ['sueldos','energia','sanidad','mantenimiento','combustible','reposicion_madres','reposicion_padrillo','otros_gastos']

def _costos_fijos_row_calculados(row, poblacion_sistema):
    """Añade columnas calculadas: costo_X_por_capon = (gasto_X / poblacion_total) * meses_engorde."""
    pop_reg = _to_num(row.get('poblacion_promedio_engorde'), 0)
    pop = pop_reg if pop_reg > 0 else (poblacion_sistema or 0)
    meses = _to_num(row.get('meses_promedio_engorde'), 5)
    cols = ['id','periodo','poblacion_promedio_engorde','meses_promedio_engorde',
            'sueldos','energia','sanidad','mantenimiento','combustible',
            'reposicion_madres','reposicion_padrillo','otros_gastos']
    r = dict(row) if hasattr(row, 'keys') else dict(zip(cols, list(row[:13]) + [0] * max(0, 13 - len(row))))
    for k in CATEGORIAS_COSTOS_FIJOS:
        r[f'costo_{k}_por_capon'] = _calc_costo_por_capon(r.get(k), pop, meses)
    r['costo_total_fijo_por_capon'] = round(
        sum(r.get(f'costo_{k}_por_capon', 0) for k in CATEGORIAS_COSTOS_FIJOS), 2
    )
    return r


def _costos_capon_peso_promedio_venta(conn):
    """Peso promedio de venta de capones (kg) desde ventas.
    Usa el último mes con ventas de tipo capones. Si no hay ventas, retorna None (se usa 110 kg como referencia)."""
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT
                COALESCE(SUM(peso_total), 0)::float AS peso_total,
                COALESCE(SUM(cantidad), 0)::float AS cantidad
            FROM ventas
            WHERE LOWER(TRIM(COALESCE(tipo_venta, 'capones'))) = 'capones'
              AND fecha >= (
                  SELECT DATE_TRUNC('month', MAX(fecha))::date
                  FROM ventas
                  WHERE LOWER(TRIM(COALESCE(tipo_venta, 'capones'))) = 'capones'
              )
              AND fecha < (
                  SELECT DATE_TRUNC('month', MAX(fecha))::date + INTERVAL '1 month'
                  FROM ventas
                  WHERE LOWER(TRIM(COALESCE(tipo_venta, 'capones'))) = 'capones'
              )
        """)
        row = cur.fetchone()
        if row:
            try:
                if hasattr(row, 'get'):
                    peso = float(row.get('peso_total') or 0)
                    cant = float(row.get('cantidad') or 0)
                else:
                    peso = float(row[0]) if len(row) > 0 else 0.0
                    cant = float(row[1]) if len(row) > 1 else 0.0
                if cant > 0:
                    return round(peso / cant, 2)
            except (IndexError, TypeError, ValueError, KeyError):
                pass
        return None
    except Exception:
        return None


@nutricion_bp.route("/costos_capon", methods=["GET", "POST"])
def costos_capon():
    from flask import render_template, flash, redirect, url_for

    alimentacion: list = []

    try:
        with db_conn() as conn:
            _asegurar_tabla_precios(conn)
            ensure_canonical_precios_rows(conn, normalizar_texto)

            # Asegurar que existe la tabla de consumos y tiene precio_kg
            if not _costos_capon_tabla_consumo_existe(conn):
                _costos_capon_crear_tabla_consumo(conn)
            else:
                _costos_capon_agregar_precio_si_falta(conn)
            _costos_capon_agregar_iva_si_falta(conn)

            # Promedio destetados por madre del último mes (para lactancia y terminación)
            prom_destetados = _costos_capon_prom_destetados_ultimo_mes(conn)

            # Cargar consumos, precios e IVA guardados
            consumo_por_alimento = {}
            precio_por_alimento = {}
            iva_por_alimento = {}
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT alimento, consumo_kg, precio_kg, iva_pct FROM costos_capon_consumo"
                )
                for row in cur.fetchall():
                    alimento = row[0]
                    kg = row[1]
                    precio = row[2] if len(row) > 2 else None
                    consumo_por_alimento[alimento] = float(kg) if kg is not None else 0.0
                    if precio is not None:
                        try:
                            precio_por_alimento[alimento] = float(precio)
                        except (ValueError, TypeError):
                            pass
                    if len(row) > 3 and row[3] is not None:
                        iv = normalizar_iva_pct_guardado(row[3])
                        if iv is not None:
                            iva_por_alimento[alimento] = iv
            except Exception:
                pass

            # Precios por insumo (catálogo completo vía fetch_precios_dataframe)
            precios_por_insumo = {}
            dfp_precios = None
            try:
                dfp_precios = fetch_precios_dataframe(conn)
                dfp = dfp_precios
                dcols = {str(c).strip().lower(): c for c in dfp.columns}
                col_ins = (
                    dcols.get("insumo")
                    or dcols.get("ingrediente")
                    or dcols.get("nombre")
                    or dcols.get("producto")
                )
                col_precio_n = _precios_columna_precio(conn)
                col_p = dcols.get(str(col_precio_n).strip().lower())
                if not col_p:
                    for c in dfp.columns:
                        lc = str(c).strip().lower()
                        if col_ins and lc == str(col_ins).strip().lower():
                            continue
                        if "precio" in lc:
                            col_p = c
                            break
                if col_ins and col_p:
                    slug_p = _df_precios_a_slug_precios(dfp, col_ins, col_p, normalizar_texto)
                    precios_por_insumo = _expandir_precios_slug_a_claves(slug_p, normalizar_texto)
            except Exception:
                pass

            # Matriz de formulación (formula_rows): costo $/kg por etapa
            df_form_raw, _ = _fmx.wide_dataframe_from_storage(
                conn, default_column_order=list(FORMULAS_DEFAULT_DATA[0].keys())
            )
            df_form_raw.columns = [str(c).strip() for c in df_form_raw.columns]
            col_etapa = next((c for c in df_form_raw.columns if normalizar_texto(c) == 'etapa'), 'etapa')
            mask_precio = df_form_raw[col_etapa].astype(str).str.lower().str.strip().str.startswith('precio')
            idx_precio_list = df_form_raw[mask_precio].index.tolist()
            fila_precio_form = None
            if idx_precio_list:
                fila_precio_form = df_form_raw.iloc[idx_precio_list[0]]
                df_datos = df_form_raw.drop(index=idx_precio_list[0]).copy()
            else:
                df_datos = df_form_raw.copy()

            aplicar_fila_precio_formulas_a_map(
                precios_por_insumo, fila_precio_form, normalizar_texto
            )

            # Núcleos puros en 0: misma fuente que el catálogo (lookup sobre fetch_precios_dataframe)
            if any(precios_por_insumo.get(k, 0) == 0 for k in NUCLEOS_PUROS_KEYS):
                try:
                    for np_key in NUCLEOS_PUROS_KEYS:
                        if precios_por_insumo.get(np_key, 0) != 0:
                            continue
                        for buscar in (
                            np_key,
                            NUCLEOS_PUROS_LABELS.get(np_key, np_key),
                            NUCLEOS_PUROS_SLUG_MAP.get(np_key),
                        ):
                            if not buscar:
                                continue
                            p = lookup_precio_by_insumo_text_ci(
                                conn, str(buscar), dfp=dfp_precios
                            )
                            if p is not None:
                                precios_por_insumo[np_key] = round(float(p), 2)
                                break
                except Exception:
                    pass

            alimentacion = build_alimentacion_line_items(
                df_datos,
                col_etapa,
                precios_por_insumo,
                consumo_por_alimento,
                precio_por_alimento,
                iva_por_alimento,
                prom_destetados,
                normalizar_texto,
            )

            # POST: guardar consumos y precios (formulados: precio_kg = costo actual de formulas, no el del form)
            if request.method == 'POST':
                cur = conn.cursor()
                for i, item in enumerate(alimentacion):
                    val_c = request.form.get(f'consumo_{i}', '')
                    val_p = request.form.get(f'precio_{i}', '')
                    try:
                        consumo_kg = float(str(val_c).replace(',', '.')) if val_c not in (None, '') else 0.0
                    except (ValueError, TypeError):
                        consumo_kg = 0.0
                    if item.get('tipo') == 'formulado':
                        precio_kg = round(float(item.get('precio', 0) or 0), 2)
                    else:
                        try:
                            precio_kg = round(float(str(val_p).replace(',', '.')), 2) if val_p not in (None, '') else None
                        except (ValueError, TypeError):
                            precio_kg = None
                    val_iva = request.form.get(f'iva_{i}', '')
                    if val_iva == '10.5':
                        iva_pct = 10.5
                    elif val_iva == '21':
                        iva_pct = 21.0
                    else:
                        iva_pct = None
                    nombre = item['nombre']
                    cur.execute(
                        """
                        INSERT INTO costos_capon_consumo (alimento, consumo_kg, precio_kg, iva_pct)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (alimento) DO UPDATE SET
                            consumo_kg = EXCLUDED.consumo_kg,
                            precio_kg = EXCLUDED.precio_kg,
                            iva_pct = EXCLUDED.iva_pct
                        """,
                        (nombre, consumo_kg, precio_kg, iva_pct)
                    )
                flash("Consumos y precios guardados correctamente.", "success")
                return redirect(url_for("nutricion.costos_capon"))

    except Exception as e:
        flash(f"Error al cargar datos de Costo Capón: {e}", "danger")

    # --- Costos fijos mensuales ---
    costos_fijos = []
    resumen_fijos = {}
    poblacion_total = 0
    peso_prom_venta = None
    try:
        with db_conn() as conn:
            if not _costos_capon_mensual_tabla_existe(conn):
                _costos_capon_mensual_crear_tabla(conn)
            poblacion_total = _costos_fijos_poblacion_total_actual(conn)
            cur = conn.cursor()
            ano = request.args.get('ano', '').strip()
            mes_inicio = request.args.get('mes_inicio', '').strip()
            mes_fin = request.args.get('mes_fin', '').strip()
            where, params = [], []
            if ano:
                where.append("periodo LIKE %s")
                params.append(f"{ano}-%")
            if mes_inicio:
                where.append("periodo >= %s")
                params.append(mes_inicio)
            if mes_fin:
                where.append("periodo <= %s")
                params.append(mes_fin)
            _costos_capon_mensual_agregar_columnas_nuevas(conn)
            sql = "SELECT id, periodo, poblacion_promedio_engorde, meses_promedio_engorde, sueldos, energia, sanidad, mantenimiento, combustible, reposicion_madres, reposicion_padrillo, otros_gastos FROM costos_capon_mensual"
            if where:
                sql += " WHERE " + " AND ".join(where)
            sql += " ORDER BY periodo DESC"
            cur.execute(sql, params or None)
            rows = cur.fetchall()
            cols = ['id','periodo','poblacion_promedio_engorde','meses_promedio_engorde','sueldos','energia','sanidad','mantenimiento','combustible','reposicion_madres','reposicion_padrillo','otros_gastos']
            for r in rows:
                d = {k: (float(v) if v is not None and isinstance(v, (int, float)) else v) for k, v in zip(cols, r)}
                costos_fijos.append(_costos_fijos_row_calculados(d, poblacion_total))
            # Resumen
            if costos_fijos:
                totales = sum(x['costo_total_fijo_por_capon'] for x in costos_fijos)
                resumen_fijos = {
                    'ultimo_costo': costos_fijos[0]['costo_total_fijo_por_capon'],
                    'promedio': round(totales / len(costos_fijos), 2),
                    'categoria_mayor': max(
                        [(k, sum(x.get(f'costo_{k}_por_capon', 0) for x in costos_fijos)) for k in CATEGORIAS_COSTOS_FIJOS],
                        key=lambda t: t[1]
                    )[0],
                    'cantidad_meses': len(costos_fijos)
                }
            peso_prom_venta = _costos_capon_peso_promedio_venta(conn)
    except Exception as e:
        flash(f"Error cargando costos fijos: {e}", "warning")
        poblacion_total = 0

    costo_fijo_ultimo = resumen_fijos.get('ultimo_costo', 0) if resumen_fijos else 0
    _tot = compute_alimentacion_totales_y_ajuste_peso(
        alimentacion, peso_prom_venta, normalizar_texto
    )
    alimentacion_total_inicial = _tot["alimentacion_total_inicial"]
    alimentacion_total = _tot["alimentacion_total"]
    ajuste_peso_kg = _tot["ajuste_peso_kg"]
    ajuste_peso_valor = _tot["ajuste_peso_valor"]

    _des = compute_desglose_incidencia(
        alimentacion,
        alimentacion_total,
        costo_fijo_ultimo,
        costos_fijos,
        ajuste_peso_valor,
        ajuste_peso_kg,
        peso_prom_venta,
    )
    desglose_alimentos = _des["desglose_alimentos"]
    desglose_fijos = _des["desglose_fijos"]
    suma_porcentaje_alimentos = _des["suma_porcentaje_alimentos"]
    suma_valor_alimentos = _des["suma_valor_alimentos"]

    if request.args.get('pdf') == '1':
        from datetime import datetime
        return render_template(
            "costos_capon_pdf.html",
            alimentacion_total_inicial=alimentacion_total_inicial,
            alimentacion_total=alimentacion_total,
            costo_fijo_ultimo=costo_fijo_ultimo,
            desglose_alimentos=desglose_alimentos,
            desglose_fijos=desglose_fijos,
            suma_porcentaje_alimentos=round(suma_porcentaje_alimentos, 1),
            suma_valor_alimentos=round(suma_valor_alimentos, 2),
            peso_prom_venta=peso_prom_venta,
            ajuste_peso_kg=ajuste_peso_kg,
            ajuste_peso_valor=ajuste_peso_valor,
            now=datetime.now()
        )
    return render_template(
        "costos_capon.html",
        alimentacion=alimentacion,
        costos_fijos=costos_fijos,
        resumen_fijos=resumen_fijos,
        poblacion_total=poblacion_total,
        costo_fijo_ultimo=costo_fijo_ultimo,
        alimentacion_total_inicial=alimentacion_total_inicial,
        alimentacion_total=alimentacion_total,
        desglose_alimentos=desglose_alimentos,
        desglose_fijos=desglose_fijos,
        suma_porcentaje_alimentos=round(suma_porcentaje_alimentos, 1),
        suma_valor_alimentos=round(suma_valor_alimentos, 2),
        peso_prom_venta=peso_prom_venta,
        ajuste_peso_kg=ajuste_peso_kg,
        ajuste_peso_valor=ajuste_peso_valor
    )


@nutricion_bp.route("/costos_capon/fijos/nuevo", methods=["GET", "POST"])
def costos_capon_fijos_nuevo():
    if request.method == 'POST':
        periodo = (request.form.get('periodo') or '').strip()
        if not periodo or len(periodo) < 6:
            flash('Periodo inválido (use YYYY-MM).', 'danger')
            return redirect(url_for("nutricion.costos_capon_fijos_nuevo"))
        with db_conn() as conn:
            try:
                if not _costos_capon_mensual_tabla_existe(conn):
                    _costos_capon_mensual_crear_tabla(conn)
                _costos_capon_mensual_agregar_columnas_nuevas(conn)
                cur = conn.cursor()
                cur.execute("""
                    INSERT INTO costos_capon_mensual
                    (periodo, poblacion_promedio_engorde, meses_promedio_engorde, sueldos, energia, sanidad, mantenimiento, combustible, reposicion_madres, reposicion_padrillo, otros_gastos)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (periodo) DO UPDATE SET
                        poblacion_promedio_engorde = EXCLUDED.poblacion_promedio_engorde,
                        meses_promedio_engorde = EXCLUDED.meses_promedio_engorde,
                        sueldos = EXCLUDED.sueldos, energia = EXCLUDED.energia,
                        sanidad = EXCLUDED.sanidad, mantenimiento = EXCLUDED.mantenimiento,
                        combustible = EXCLUDED.combustible,
                        reposicion_madres = EXCLUDED.reposicion_madres,
                        reposicion_padrillo = EXCLUDED.reposicion_padrillo,
                        otros_gastos = EXCLUDED.otros_gastos,
                        updated_at = CURRENT_TIMESTAMP
                """, (
                    periodo,
                    _to_num(request.form.get('poblacion_promedio_engorde'), 0),
                    _to_num(request.form.get('meses_promedio_engorde'), 5),
                    _to_num(request.form.get('sueldos'), 0),
                    _to_num(request.form.get('energia'), 0),
                    _to_num(request.form.get('sanidad'), 0),
                    _to_num(request.form.get('mantenimiento'), 0),
                    _to_num(request.form.get('combustible'), 0),
                    _to_num(request.form.get('reposicion_madres'), 0),
                    _to_num(request.form.get('reposicion_padrillo'), 0),
                    _to_num(request.form.get('otros_gastos'), 0),
                ))
                flash('Registro guardado correctamente.', 'success')
            except Exception as e:
                conn.rollback()
                flash(f'Error al guardar: {e}', 'danger')
        return redirect(url_for("nutricion.costos_capon") + "#costos-fijos")
    with db_conn() as conn:
        poblacion_total = _costos_fijos_poblacion_total_actual(conn)
    return render_template('costos_capon_fijos_form.html', registro=None, poblacion_total=poblacion_total, now=datetime.now())


@nutricion_bp.route("/costos_capon/fijos/editar/<int:id>", methods=["GET", "POST"])
def costos_capon_fijos_editar(id):
    with db_conn() as conn:
        _costos_capon_mensual_agregar_columnas_nuevas(conn)
        cur = conn.cursor()
        cur.execute("""
            SELECT id, periodo, poblacion_promedio_engorde, meses_promedio_engorde, sueldos, energia, sanidad, mantenimiento, combustible, reposicion_madres, reposicion_padrillo, otros_gastos
            FROM costos_capon_mensual WHERE id = %s
        """, (id,))
        row = cur.fetchone()
        if not row:
            flash('Registro no encontrado.', 'danger')
            return redirect(url_for("nutricion.costos_capon"))
        cols = ['id','periodo','poblacion_promedio_engorde','meses_promedio_engorde','sueldos','energia','sanidad','mantenimiento','combustible','reposicion_madres','reposicion_padrillo','otros_gastos']
        row_vals = list(row)[:13] + [0] * max(0, 13 - len(row))
        registro = dict(zip(cols, row_vals))
    if request.method == 'POST':
        with db_conn() as conn:
            try:
                cur = conn.cursor()
                cur.execute("""
                    UPDATE costos_capon_mensual SET
                        poblacion_promedio_engorde = %s, meses_promedio_engorde = %s,
                        sueldos = %s, energia = %s, sanidad = %s, mantenimiento = %s, combustible = %s,
                        reposicion_madres = %s, reposicion_padrillo = %s, otros_gastos = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                """, (
                    _to_num(request.form.get('poblacion_promedio_engorde'), 0),
                    _to_num(request.form.get('meses_promedio_engorde'), 5),
                    _to_num(request.form.get('sueldos'), 0),
                    _to_num(request.form.get('energia'), 0),
                    _to_num(request.form.get('sanidad'), 0),
                    _to_num(request.form.get('mantenimiento'), 0),
                    _to_num(request.form.get('combustible'), 0),
                    _to_num(request.form.get('reposicion_madres'), 0),
                    _to_num(request.form.get('reposicion_padrillo'), 0),
                    _to_num(request.form.get('otros_gastos'), 0),
                    id
                ))
                flash('Registro actualizado.', 'success')
            except Exception as e:
                conn.rollback()
                flash(f'Error al actualizar: {e}', 'danger')
        return redirect(url_for("nutricion.costos_capon") + "#costos-fijos")
    return render_template('costos_capon_fijos_form.html', registro=registro, poblacion_sugerida=0, now=datetime.now())


@nutricion_bp.route("/costos_capon/fijos/eliminar/<int:id>", methods=["POST"])
def costos_capon_fijos_eliminar(id):
    with db_conn() as conn:
        try:
            cur = conn.cursor()
            cur.execute("DELETE FROM costos_capon_mensual WHERE id = %s", (id,))
            if cur.rowcount:
                flash('Registro eliminado.', 'success')
            else:
                flash('Registro no encontrado.', 'warning')
        except Exception as e:
            conn.rollback()
            flash(f'Error al eliminar: {e}', 'danger')
    return redirect(url_for("nutricion.costos_capon") + "#costos-fijos")


# ========================= NUTRICIÓN (SQL) =========================
@nutricion_bp.route("/nutricion", methods=["GET", "POST"])
def nutricion():
    from flask import render_template, flash

    try:
        with db_conn() as conn:
            df_raw = pd.read_sql_query("SELECT * FROM valor_nutricional", conn)
    except Exception as e:
        flash(f"❌ Error al leer tabla 'valor_nutricional': {e}", "danger")
        return render_template("nutricion.html", tabla=[], columnas=[], kcal_por_insumo={}, prot_por_insumo={})

    if df_raw.empty:
        return render_template("nutricion.html", tabla=[], columnas=[], kcal_por_insumo={}, prot_por_insumo={})

    # eliminar columnas duplicadas si las hubiera
    df_raw = df_raw.loc[:, ~df_raw.columns.duplicated()]

    # Se mantiene la lógica de filas fijas (0–6 fórmulas, 7 kcal, 8 proteína)
    df_formulas = df_raw.iloc[0:7].copy()
    fila_kcal = df_raw.iloc[7].fillna(0).to_dict()
    fila_prot = df_raw.iloc[8].fillna(0).to_dict()

    df_formulas.fillna(0, inplace=True)
    columnas = df_formulas.columns.tolist()

    kcal_por_fila = []
    prot_por_fila = []

    for _, row in df_formulas.iterrows():
        total_kcal = 0.0
        total_prot = 0.0
        total_kg = 0.0

        for col in columnas:
            if col.lower() == 'etapa':
                continue
            cantidad = float(row[col])
            kcal = float(fila_kcal.get(col, 0))
            prot = float(fila_prot.get(col, 0))
            total_kcal += cantidad * kcal
            total_prot += cantidad * prot
            total_kg += cantidad

        kcal_kg = round(total_kcal, 2)
        prot_pct = round(total_prot / total_kg, 2) if total_kg > 0 else 0

        kcal_por_fila.append(kcal_kg)
        prot_por_fila.append(prot_pct)

    df_formulas['kcal/kg'] = kcal_por_fila
    df_formulas['proteina %'] = prot_por_fila

    return render_template(
        "nutricion.html",
        tabla=df_formulas.to_dict(orient='records'),
        columnas=list(df_formulas.columns),
        kcal_por_insumo=fila_kcal,
        prot_por_insumo=fila_prot
    )


@nutricion_bp.route("/guardar_nutricion", methods=["POST"])
def guardar_nutricion():
    from flask import request, redirect, url_for, flash

    try:
        with db_conn() as conn:
            df = pd.read_sql_query("SELECT * FROM valor_nutricional", conn)
            df = df.loc[:, ~df.columns.duplicated()]

            # filas 7 y 8
            fila_kcal = df.iloc[7].copy()
            fila_prot = df.iloc[8].copy()

            for key, valor in request.form.items():
                try:
                    valor_float = float(valor)
                except ValueError:
                    continue

                if key.startswith("kcal_insumo_"):
                    insumo = key.replace("kcal_insumo_", "")
                    fila_kcal[insumo] = valor_float
                elif key.startswith("prot_insumo_"):
                    insumo = key.replace("prot_insumo_", "")
                    fila_prot[insumo] = valor_float

            df.iloc[7] = fila_kcal
            df.iloc[8] = fila_prot

            try:
                cur = conn.cursor()
                cur.execute("DELETE FROM valor_nutricional")
                df.to_sql('valor_nutricional', conn, if_exists='append', index=False)
                flash('✅ Datos nutricionales actualizados correctamente.', 'success')
            except Exception as e:
                try:
                    conn.rollback()
                except Exception:
                    pass
                flash(f"❌ Error al guardar datos nutricionales: {e}", 'danger')
    except Exception as e:
        flash(f"❌ Error al leer tabla 'valor_nutricional': {e}", "danger")
        return redirect(url_for("nutricion.nutricion"))

    return redirect(url_for("nutricion.nutricion"))
