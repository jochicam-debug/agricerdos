"""Rutas HTTP de población e historial (poblacion_movimientos)."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
from flask import Blueprint, flash, redirect, render_template, request, url_for

from db.connection import get_connection
from utils.poblacion_movimientos import (
    _pob_agregar_desde_movimientos,
    _pob_balance_netos_hasta,
    _pob_crear_tabla_si_no_existe,
    _pob_mortalidad_periodo,
    _pob_tarjetas_desde_balance,
    _pob_to_int,
    norm_etapa,
    norm_tipo,
)

poblacion_bp = Blueprint("poblacion", __name__)


@poblacion_bp.route('/poblacion', methods=['GET', 'POST'])
def poblacion():
    conn = get_connection()
    _pob_crear_tabla_si_no_existe(conn)

    # POST: agregar movimiento a PostgreSQL
    if request.method == 'POST':
        try:
            from utils.repro_validation import validar_fecha_operativa

            cantidad = _pob_to_int(request.form.get('cantidad'))
            if cantidad <= 0:
                conn.close()
                flash('La cantidad debe ser mayor que 0.', 'danger')
                return redirect(url_for('poblacion.poblacion'))
            tipo = norm_tipo(request.form.get('tipo_movimiento'))
            etapa = norm_etapa(request.form.get('etapa'))
            usuario = (request.form.get('usuario') or '').strip()
            observacion = (request.form.get('observacion') or '').strip()
            fecha_txt = (request.form.get('fecha') or '').strip()
            if not fecha_txt:
                conn.close()
                flash('❌ Indicá la fecha del movimiento.', 'danger')
                return redirect(url_for('poblacion.poblacion'))
            fecha_d = None
            try:
                if len(fecha_txt) >= 10 and fecha_txt[4] == "-" and fecha_txt[7] == "-":
                    fecha_d = datetime.strptime(fecha_txt[:10], "%Y-%m-%d").date()
                else:
                    ts = pd.to_datetime(fecha_txt, errors="coerce")
                    if pd.notna(ts):
                        fecha_d = ts.date()
            except Exception:
                fecha_d = None
            if fecha_d is None:
                conn.close()
                flash('❌ Fecha del movimiento inválida.', 'danger')
                return redirect(url_for('poblacion.poblacion'))
            ok_fd, msg_fd = validar_fecha_operativa(fecha_d)
            if not ok_fd:
                conn.close()
                flash(f'❌ Fecha no válida: {msg_fd or "revisá la fecha."}', 'danger')
                return redirect(url_for('poblacion.poblacion'))
            fecha = pd.Timestamp(datetime.combine(fecha_d, datetime.min.time()))
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO poblacion_movimientos (fecha, etapa, tipo, cantidad, observacion, usuario)
                VALUES (%s, %s, %s, %s, %s, %s)
            """, (fecha, etapa, tipo, cantidad, observacion or None, usuario or None))
            conn.commit()
            conn.close()
            flash('✅ Movimiento registrado correctamente.', 'success')
        except Exception as e:
            conn.close()
            flash(f'Error al registrar: {e}', 'danger')
        return redirect(url_for('poblacion.poblacion'))

    cur = conn.cursor()

    # 1) Stock por etapa desde poblacion_movimientos (PostgreSQL)
    animales = _pob_agregar_desde_movimientos(conn)

    # 2) Muertes recientes (poblacion_movimientos; Destete / Recría / Engorde)
    mortalidad = []
    try:
        cur.execute("""
            SELECT fecha, etapa, cantidad
            FROM poblacion_movimientos
            WHERE tipo = 'Muerte'
              AND etapa IN ('Destete', 'Recría', 'Engorde')
            ORDER BY fecha DESC
            LIMIT 50
        """)
        mortalidad = cur.fetchall()
    except Exception:
        mortalidad = []

    ETAPAS_POBLACION = ['Destete', 'Recría', 'Engorde']
    MAP_ETAPA = {
        'destete': 'Destete',
        'recria': 'Recría',
        'recría': 'Recría',
        'engorde': 'Engorde',
        'terminacion': 'Engorde',
        'terminación': 'Engorde',
    }

    corte_str = (request.args.get('corte') or '').strip()
    corte_date = None
    if corte_str:
        try:
            corte_date = datetime.strptime(corte_str[:10], '%Y-%m-%d').date()
        except ValueError:
            corte_date = None

    vista_corte = False
    if corte_date:
        fin_exc = datetime.combine(corte_date + timedelta(days=1), datetime.min.time())
        bal = _pob_balance_netos_hasta(conn, fin_exc)
        tarjetas, total_engorde = _pob_tarjetas_desde_balance(bal)
        vista_corte = True
    else:
        datos_etapa = {e: {'ingresos': 0, 'egresos': 0, 'muertes': 0} for e in ETAPAS_POBLACION}
        for r in animales:
            etapa_raw = str(r.get('etapa') or r.get('Etapa') or '').strip().lower()
            etapa_norm = MAP_ETAPA.get(etapa_raw, etapa_raw.title() if etapa_raw else None)
            if etapa_norm and etapa_norm in datos_etapa:
                ing = int((r.get('ingresos') or r.get('Ingresos') or 0))
                eg = int((r.get('egresos') or r.get('Egresos') or 0))
                mu = int((r.get('muertes') or r.get('Muertes') or 0))
                datos_etapa[etapa_norm]['ingresos'] += ing
                datos_etapa[etapa_norm]['egresos'] += eg
                datos_etapa[etapa_norm]['muertes'] += mu
        tarjetas = []
        total_engorde = 0
        for etapa in ETAPAS_POBLACION:
            d = datos_etapa[etapa]
            stock = max(0, d['ingresos'] - d['egresos'] - d['muertes'])
            total_engorde += stock
            tarjetas.append({
                'etapa': etapa,
                'ingresos': d['ingresos'],
                'egresos': d['egresos'],
                'muertes': d['muertes'],
                'stock': stock,
                'ult_ingreso_cant': None,
                'ult_ingreso_fecha': None,
                'ult_egreso_cant': None,
                'ult_egreso_fecha': None,
            })

    mp_desde = (request.args.get('mp_desde') or '').strip()
    mp_hasta = (request.args.get('mp_hasta') or '').strip()
    hoy_d = date.today()
    if not mp_desde or not mp_hasta:
        mp_d0 = date(hoy_d.year, hoy_d.month, 1)
        mp_d1 = hoy_d
        mp_desde = mp_d0.isoformat()
        mp_hasta = mp_d1.isoformat()
    else:
        try:
            mp_d0 = datetime.strptime(mp_desde[:10], '%Y-%m-%d').date()
            mp_d1 = datetime.strptime(mp_hasta[:10], '%Y-%m-%d').date()
        except ValueError:
            mp_d0 = date(hoy_d.year, hoy_d.month, 1)
            mp_d1 = hoy_d
            mp_desde = mp_d0.isoformat()
            mp_hasta = mp_d1.isoformat()
    if mp_d0 > mp_d1:
        mp_d0, mp_d1 = mp_d1, mp_d0
        mp_desde = mp_d0.isoformat()
        mp_hasta = mp_d1.isoformat()

    mort_periodo = _pob_mortalidad_periodo(conn, mp_d0, mp_d1)

    conn.close()

    _precarga_muerte = {
        "muerte_destete": ("Muerte", "Destete"),
        "muerte_recria": ("Muerte", "Recría"),
        "muerte_engorde": ("Muerte", "Engorde"),
    }
    _pk = (request.args.get("precarga") or "").strip().lower()
    precargar_tipo, precargar_etapa = _precarga_muerte.get(_pk, (None, None))

    return render_template(
        'poblacion.html',
        tarjetas=tarjetas,
        total_engorde=total_engorde,
        opciones_tipo=['Ingreso', 'Egreso', 'Muerte'],
        opciones_etapa=ETAPAS_POBLACION,
        animales=animales,
        mortalidad=mortalidad,
        precargar_tipo=precargar_tipo,
        precargar_etapa=precargar_etapa,
        fecha_mov_default=date.today().isoformat(),
        corte_fecha=corte_date.isoformat() if corte_date else '',
        vista_corte=vista_corte,
        mp_desde=mp_desde,
        mp_hasta=mp_hasta,
        mort_periodo=mort_periodo,
    )

@poblacion_bp.route('/poblacion/editar/<etapa>', methods=['GET', 'POST'])
def editar_poblacion(etapa):
    conn = get_connection()
    _pob_crear_tabla_si_no_existe(conn)
    etapa_norm = norm_etapa(etapa)

    if request.method == 'POST':
        accion = request.form.get('accion')
        try:
            cur = conn.cursor()
            if accion == 'crear':
                cantidad = _pob_to_int(request.form.get('cantidad_nueva'))
                if cantidad <= 0:
                    raise ValueError('La cantidad debe ser mayor que 0.')
                tipo = norm_tipo(request.form.get('tipo_nuevo'))
                fecha_txt = (request.form.get('fecha_nueva') or '').strip()
                fecha = pd.to_datetime(fecha_txt, errors='coerce') if fecha_txt else pd.Timestamp.now()
                observ = (request.form.get('observaciones_nueva') or '').strip()
                cur.execute("""
                    INSERT INTO poblacion_movimientos (fecha, etapa, tipo, cantidad, observacion, usuario)
                    VALUES (%s, %s, %s, %s, %s, NULL)
                """, (fecha, etapa_norm, tipo, cantidad, observ or None))

            elif accion == 'actualizar':
                row_id = int(request.form.get('_id'))
                cantidad = _pob_to_int(request.form.get('cantidad'))
                if cantidad <= 0:
                    raise ValueError('La cantidad debe ser mayor que 0.')
                tipo = norm_tipo(request.form.get('tipo'))
                fecha_txt = (request.form.get('fecha') or '').strip()
                fecha = pd.to_datetime(fecha_txt, errors='coerce') if fecha_txt else pd.Timestamp.now()
                observ = (request.form.get('observaciones') or '').strip()
                cur.execute("""
                    UPDATE poblacion_movimientos
                    SET fecha=%s, tipo=%s, cantidad=%s, observacion=%s
                    WHERE id=%s AND etapa=%s
                """, (fecha, tipo, cantidad, observ or None, row_id, etapa_norm))
                if cur.rowcount == 0:
                    raise ValueError('Registro no encontrado.')

            elif accion == 'eliminar':
                row_id = int(request.form.get('_id'))
                cur.execute("DELETE FROM poblacion_movimientos WHERE id=%s AND etapa=%s", (row_id, etapa_norm))
                if cur.rowcount == 0:
                    raise ValueError('Registro no encontrado.')

            else:
                flash('Acción no reconocida.', 'danger')
            conn.commit()
            flash('Cambios guardados.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'No se pudo completar la operación: {e}', 'danger')
        finally:
            conn.close()
        return redirect(url_for('poblacion.editar_poblacion', etapa=etapa_norm))

    # GET: listar movimientos de esta etapa
    df_etapa = pd.read_sql_query("""
        SELECT id as _id, fecha as Fecha, tipo as Tipo, cantidad as Cantidad, observacion as Observaciones
        FROM poblacion_movimientos
        WHERE etapa = %s
        ORDER BY fecha DESC
    """, conn, params=(etapa_norm,))
    conn.close()

    items = []
    if not df_etapa.empty:
        df_etapa['Fecha'] = pd.to_datetime(df_etapa['Fecha'], errors='coerce')
        for _, row in df_etapa.iterrows():
            d = row.to_dict()
            ts = d.get('Fecha')
            d['FechaFmt'] = ts.strftime('%Y-%m-%dT%H:%M') if pd.notna(ts) and ts else ''
            items.append(d)
    return render_template('editar_poblacion.html', etapa=etapa_norm, items=items)


@poblacion_bp.route("/historial_poblacion/editar", methods=["POST"])
def historial_editar():
    try:
        rid = int(request.form.get("rid", "-1"))
        if rid < 0:
            raise ValueError("RID inválido")
        cantidad = _pob_to_int(request.form.get("cantidad"))
        tipo = norm_tipo(request.form.get("tipo"))
        etapa = norm_etapa(request.form.get("etapa"))
        usuario = (request.form.get("usuario") or "").strip() or None
        observacion = (request.form.get("observacion") or "").strip() or None
        fecha_txt = (request.form.get("fecha") or "").strip()
        fecha = pd.to_datetime(fecha_txt, errors="coerce") if fecha_txt else pd.Timestamp.now()
        if pd.isna(fecha):
            fecha = pd.Timestamp.now()
        conn = get_connection()
        _pob_crear_tabla_si_no_existe(conn)
        cur = conn.cursor()
        cur.execute("""
            UPDATE poblacion_movimientos
            SET fecha=%s, etapa=%s, tipo=%s, cantidad=%s, observacion=%s, usuario=%s
            WHERE id=%s
        """, (fecha, etapa, tipo, cantidad, observacion, usuario, rid))
        if cur.rowcount == 0:
            flash("Registro no encontrado.", "danger")
        else:
            flash("Registro actualizado.", "success")
        conn.commit()
        conn.close()
    except Exception as e:
        flash(f"Error al editar: {e}", "danger")
    return redirect(url_for("poblacion.ver_historial_poblacion"))


@poblacion_bp.route("/historial_poblacion/eliminar", methods=["POST"])
def historial_eliminar():
    try:
        rid = int(request.form.get("rid", "-1"))
        if rid < 0:
            raise ValueError("RID inválido")
        conn = get_connection()
        _pob_crear_tabla_si_no_existe(conn)
        cur = conn.cursor()
        cur.execute("DELETE FROM poblacion_movimientos WHERE id=%s", (rid,))
        if cur.rowcount == 0:
            flash("Registro no encontrado.", "danger")
        else:
            flash("Registro eliminado.", "success")
        conn.commit()
        conn.close()
    except Exception as e:
        flash(f"Error al eliminar: {e}", "danger")
    return redirect(url_for("poblacion.ver_historial_poblacion"))


@poblacion_bp.route('/historial_poblacion', methods=['GET'])
def ver_historial_poblacion():
    try:
        conn = get_connection()
        _pob_crear_tabla_si_no_existe(conn)
        df = pd.read_sql_query("""
            SELECT id, fecha, etapa, tipo, cantidad, observacion, usuario
            FROM poblacion_movimientos
            ORDER BY fecha DESC
        """, conn)
        conn.close()

        etapa_f = (request.args.get('etapa') or '').strip()
        tipo_f  = (request.args.get('tipo')  or '').strip()
        desde = (request.args.get('desde') or '').strip()
        hasta = (request.args.get('hasta') or '').strip()
        q     = (request.args.get('q')     or '').strip()

        if not df.empty:
            df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce')
            if etapa_f:
                df = df[df['etapa'] == norm_etapa(etapa_f)]
            if tipo_f:
                df = df[df['tipo'] == norm_tipo(tipo_f)]
            if desde:
                try:
                    d = datetime.strptime(desde, '%Y-%m-%d')
                    df = df[df['fecha'] >= d]
                except ValueError:
                    pass
            if hasta:
                try:
                    h = datetime.strptime(hasta, '%Y-%m-%d').replace(hour=23, minute=59, second=59)
                    df = df[df['fecha'] <= h]
                except ValueError:
                    pass
            if q:
                obs = df['observacion'].fillna('').astype(str)
                usu = df['usuario'].fillna('').astype(str)
                m = obs.str.contains(q, case=False, na=False) | usu.str.contains(q, case=False, na=False)
                df = df[m]
            df = df.sort_values('fecha', ascending=False)

        if (request.args.get('format') or '').lower() == 'json':
            out = df.copy()
            out = out.rename(columns={'id': 'rid', 'fecha': 'Fecha', 'etapa': 'Etapa', 'tipo': 'Tipo',
                                     'cantidad': 'Cantidad', 'observacion': 'Observacion', 'usuario': 'Usuario'})
            if not out.empty and 'Fecha' in out.columns:
                out['Fecha'] = pd.to_datetime(out['Fecha'], errors='coerce').dt.strftime('%Y-%m-%d %H:%M:%S').fillna('')
            return {'ok': True, 'rows': out.to_dict(orient='records')}, 200

        datos = []
        for _, r in df.iterrows():
            ts = r.get('fecha')
            datos.append({
                'rid': int(r['id']),
                'Fecha': ts.strftime('%Y-%m-%d %H:%M:%S') if pd.notna(ts) else '',
                'Etapa': r.get('etapa', ''),
                'Tipo': r.get('tipo', ''),
                'Cantidad': int(r.get('cantidad', 0)),
                'Observacion': str(r.get('observacion') or ''),
                'Usuario': str(r.get('usuario') or ''),
            })

        filtros = {'etapa': etapa_f, 'tipo': tipo_f, 'desde': desde, 'hasta': hasta, 'q': q}
        params = {k: v for k, v in filtros.items() if v}
        export_json_url = url_for('poblacion.ver_historial_poblacion', **params, format='json')

        return render_template(
            'historial_poblacion.html',
            datos=datos,
            filtros=filtros,
            export_json_url=export_json_url
        )

    except Exception as e:
        flash(f'Error al leer el historial de población: {e}', 'danger')
        try:
            export_url = url_for('poblacion.ver_historial_poblacion', format='json')
        except Exception:
            export_url = '/historial_poblacion?format=json'
        return render_template(
            'historial_poblacion.html',
            datos=[],
            filtros={},
            export_json_url=export_url
        )
