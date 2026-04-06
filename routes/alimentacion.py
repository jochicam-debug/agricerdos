"""
Alimentación: fórmulas, precios, stock, elaboraciones y costos de alimentación.

Blueprint `alimentacion` — endpoints tipo `alimentacion.formulas`, `alimentacion.editar_precios`, etc.

Persistencia
------------
- **Fuente de verdad** para datos duraderos: PostgreSQL (tablas ``precios``, celdas vía
  ``formulas_matrix`` / ``formula_rows``, etc.). Lectura del catálogo ``precios``:
  ``services.precios_insumos.fetch_precios_dataframe``.
- Los endpoints JSON (``/guardar_formulacion``, ``/guardar-formulas``, …) solo transportan
  el payload en el cuerpo HTTP; **no** hay un segundo archivo JSON de respaldo en estos
  flujos. ``guardar-formulas`` es un camino legacy más simple; ``guardar_formulacion``
  es el guardado completo del editor (fila Precio, núcleos, sync a ``precios``).
"""
from __future__ import annotations

import logging
import unicodedata
from datetime import datetime

import pandas as pd
from psycopg2 import sql
from flask import (
    Blueprint,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)
from db.connection import db_conn
from repositories import alimentacion_repository as _alim_repo
from repositories import formulas_matrix as _fmx
from repositories.formulas_legacy import fetch_legacy_formulas_wide_if_allowed
from services.precios_insumos import (
    FORMULAS_DEFAULT_DATA,
    NUCLEOS_PUROS_SLUG_MAP,
    PRECIOS_INSUMOS_CANONICOS_ORDEN,
    PRECIOS_INSUMOS_ETIQUETA_DEFAULT,
    _DEFAULT_PRECIOS_POR_SLUG,
    _PRECIOS_INSUMOS_CANONICAL_SET,
    _asegurar_tabla_precios,
    _df_precios_a_slug_precios,
    _df_precios_a_slug_precios_finales,
    _expandir_precios_slug_a_claves,
    _es_columna_costo_formula,
    _insumo_precio_key,
    _precio_base_desde_final_para_guardar,
    _precio_con_iva_insumo,
    _precios_columna_precio,
    _precios_iva_map_desde_conn,
    ensure_canonical_precios_rows,
    fetch_precios_dataframe,
    sync_precios_table_to_formula_price_row,
    upsert_canonical_base_price,
)

logger = logging.getLogger("agricerdos")

alimentacion_bp = Blueprint("alimentacion", __name__)

# =========================
#  FORMULACIÓN  (/formulas)  – SQL
# =========================
@alimentacion_bp.route('/formulas', methods=['GET', 'POST'])
def formulas():
    import pandas as pd
    from flask import render_template, flash

    def normalizar(s):
        if not isinstance(s, str):
            return ''
        s = s.strip().lower()
        s = ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c))
        return s

    try:
        with db_conn() as conn:
            _asegurar_tabla_precios(conn)
            ensure_canonical_precios_rows(conn, normalizar)

            _def_cols = list(FORMULAS_DEFAULT_DATA[0].keys())
            df_form_raw, _fc = _fmx.wide_dataframe_from_storage(
                conn, default_column_order=_def_cols
            )
            columnas_originales = (
                list(df_form_raw.columns) if not df_form_raw.empty else list(_def_cols)
            )

            # Buscar fila "Precio ($/kg)" por texto en columna 'etapa'
            col_etapa = next((c for c in df_form_raw.columns if normalizar(c) == 'etapa'), 'etapa')
            if col_etapa not in df_form_raw.columns:
                flash("❌ La tabla 'formulas' debe tener columna 'etapa'", "danger")
                return render_template(
                    "formulas.html",
                    tabla=[],
                    columnas=columnas_originales,
                    nucleos_puros={'nursery': 0, 'transicion': 0, '0': 0, '00': 0},
                    resumen_formulas=[],
                )

            mask_precio = df_form_raw[col_etapa].astype(str).str.lower().str.strip().str.startswith('precio')
            idx_precio_list = df_form_raw[mask_precio].index.tolist()

            if idx_precio_list:
                idx_precio = idx_precio_list[0]
                fila_precio_respaldo = df_form_raw.iloc[idx_precio]
                df_datos = df_form_raw.drop(index=idx_precio).copy()
            else:
                fila_precio_respaldo = None
                df_datos = df_form_raw.copy()

            # ---------- PRECIOS FINALES ($/kg con IVA según tabla `precios`; única fuente) ----------
            precios_por_insumo = {}
            precios_finales_por_slug = {}
            try:
                dfp = fetch_precios_dataframe(conn)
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
                if not col_ins or not col_p:
                    raise ValueError("La tabla 'precios' debe tener insumo y columna de precio")
                precios_finales_por_slug = _df_precios_a_slug_precios_finales(
                    dfp, col_ins, col_p, normalizar
                )
            except Exception:
                precios_finales_por_slug = {}

    except Exception as e:
        flash(f"❌ Error al leer fórmulas desde BD: {e}", "danger")
        return render_template(
            "formulas.html",
            tabla=[],
            columnas=[],
            nucleos_puros={'nursery': 0, 'transicion': 0, '0': 0, '00': 0},
            resumen_formulas=[],
        )

    # ---------- Fila "Precio ($/kg)": valores finales desde tabla `precios` (sin IVA local ni fila legacy) ----------
    fila_precio_efectiva = {}
    for col in columnas_originales:
        if normalizar(col) == 'etapa':
            fila_precio_efectiva[col] = 'Precio ($/kg)'
        else:
            pk = _insumo_precio_key(col, normalizar)
            if pk in precios_finales_por_slug:
                fila_precio_efectiva[col] = float(precios_finales_por_slug[pk])
            else:
                fila_precio_efectiva[col] = 0.0
                if precios_finales_por_slug:
                    logger.warning(
                        "Formulas: columna %r sin precio en tabla precios (slug=%r); se usa 0",
                        col,
                        pk,
                    )

    # Si no hay filas de formulación, agregar etapas por defecto (Precio + dietas con cantidades en 0)
    ETAPAS_DEFAULT = [
        'fase 3 - iniciador', 'fase 4 - recria', 'desarrollo', 'desarrollo 2',
        'gestacion', 'lactancia', 'terminacion', 'otro'
    ]
    if df_datos.empty:
        filas_default = []
        for nombre_etapa in ETAPAS_DEFAULT:
            fila = {col: (nombre_etapa if normalizar(col) == 'etapa' else 0.0) for col in columnas_originales}
            filas_default.append(fila)
        df_datos = pd.DataFrame(filas_default)
    else:
        # Si "desarrollo 2" no existe, agregar fila (copia de desarrollo)
        etapas_actuales = df_datos[col_etapa].astype(str).str.strip().str.lower()
        if 'desarrollo 2' not in etapas_actuales.tolist():
            fila_desarrollo = df_datos[etapas_actuales == 'desarrollo']
            if not fila_desarrollo.empty:
                fila_des2 = fila_desarrollo.iloc[0].copy()
                fila_des2[col_etapa] = 'desarrollo 2'
            else:
                fila_des2 = {col: ('desarrollo 2' if normalizar(col) == 'etapa' else 0.0) for col in columnas_originales}
            idx_desarrollo = df_datos[etapas_actuales == 'desarrollo'].index
            insert_idx = idx_desarrollo[0] + 1 if len(idx_desarrollo) else 0
            df_datos = pd.concat([
                df_datos.iloc[:insert_idx],
                pd.DataFrame([fila_des2]),
                df_datos.iloc[insert_idx:]
            ], ignore_index=True)

    df_tabla = pd.concat([pd.DataFrame([fila_precio_efectiva]), df_datos], ignore_index=True)
    df_tabla.fillna(0, inplace=True)

    # Numéricos en cantidades
    for col in df_tabla.columns:
        if normalizar(col) != 'etapa':
            df_tabla[col] = (
                df_tabla[col].apply(
                    lambda x: float(str(x).replace(',', '.'))
                    if str(x).strip() not in ('', 'None', 'nan') else 0.0
                )
            )

    def calcular_costos(row):
        etapa_raw = str(row.get(col_etapa, '')).strip().lower()
        if etapa_raw.startswith('precio') or etapa_raw == '':
            return pd.Series({'costo_x_tonelada': '', 'costo_x_kg': ''})

        total = 0.0
        for col in df_tabla.columns:
            if normalizar(str(col)) == 'etapa':
                continue
            if _es_columna_costo_formula(str(col)):
                continue
            pk = _insumo_precio_key(col, normalizar)
            precio = float(precios_finales_por_slug.get(pk, 0.0))
            try:
                cantidad = float(row.get(col, 0))
                total += cantidad * precio
            except Exception:
                continue

        return pd.Series({
            'costo_x_tonelada': round(total, 2),
            'costo_x_kg': round(total / 1000, 2) if total != 0 else 0
        })

    df_costos = df_tabla.apply(calcular_costos, axis=1)
    df_sin_costo = df_tabla.drop(columns=['costo_x_tonelada', 'costo_x_kg'], errors='ignore')
    df_tabla = pd.concat([df_sin_costo, df_costos], axis=1)

    columnas_finales = list(df_tabla.columns)
    for c in ('costo_x_tonelada', 'costo_x_kg'):
        if c in columnas_finales:
            columnas_finales.remove(c)
    columnas_finales.extend(['costo_x_tonelada', 'costo_x_kg'])

    nucleos_puros = {
        'nursery': round(
            float(precios_finales_por_slug.get(NUCLEOS_PUROS_SLUG_MAP['nursery'], 0.0)), 2
        ),
        'transicion': round(
            float(precios_finales_por_slug.get(NUCLEOS_PUROS_SLUG_MAP['transicion'], 0.0)), 2
        ),
        '0': round(float(precios_finales_por_slug.get(NUCLEOS_PUROS_SLUG_MAP['0'], 0.0)), 2),
        '00': round(float(precios_finales_por_slug.get(NUCLEOS_PUROS_SLUG_MAP['00'], 0.0)), 2),
    }

    # Resumen dinámico: mismos costo_x_kg que la última columna de la tabla (sin recalcular)
    resumen_formulas = []
    for _, row in df_tabla.iterrows():
        etapa_val = str(row.get(col_etapa, "")).strip()
        if not etapa_val:
            continue
        if etapa_val.lower().startswith("precio"):
            continue
        raw_c = row.get("costo_x_kg")
        try:
            if raw_c is None or (
                isinstance(raw_c, str) and raw_c.strip() in ("", "nan", "none")
            ):
                costo = 0.0
            else:
                costo = float(str(raw_c).replace(",", "."))
        except (ValueError, TypeError):
            costo = 0.0
        resumen_formulas.append(
            {"nombre": etapa_val, "costo_x_kg": round(costo, 2)}
        )

    return render_template(
        "formulas.html",
        tabla=df_tabla[columnas_finales].to_dict(orient='records'),
        columnas=columnas_finales,
        nucleos_puros=nucleos_puros,
        resumen_formulas=resumen_formulas,
    )
@alimentacion_bp.route('/formulas/restaurar', methods=['GET', 'POST'])
def formulas_restaurar():
    try:
        with db_conn() as conn:
            df_def = pd.DataFrame(FORMULAS_DEFAULT_DATA)
            _fmx.replace_from_wide_dataframe(conn, df_def)
            flash("✅ Datos de formulación restaurados desde el backup.", "success")
    except Exception as e:
        flash(f"❌ Error al restaurar: {e}", "danger")
    return redirect(url_for('alimentacion.formulas'))
@alimentacion_bp.route('/guardar_formulacion', methods=['POST'])
def guardar_formulacion():
    """
    Guarda la grilla de formulación desde el cliente (JSON) y sincroniza precios canónicos
    a la tabla ``precios``. Una sola transacción ``db_conn`` (commit al salir; sin commits
    intermedios). Si falla un bloque SQL, ``rollback`` deja la conexión usable para el
    siguiente bloque (mismo comportamiento que antes, sin commits redundantes).
    """
    import pandas as pd
    from flask import request, jsonify

    def normalizar(s):
        if not isinstance(s, str):
            return ''
        s = s.strip().lower()
        s = ''.join(c for c in unicodedata.normalize('NFKD', s) if not unicodedata.combining(c))
        return s

    try:
        payload = request.get_json() or {}
        tabla = payload.get('tabla', [])
        if not tabla:
            return jsonify({'error': 'No se recibió la tabla'}), 400

        df_vista = pd.DataFrame(tabla)

        with db_conn() as conn:
            _asegurar_tabla_precios(conn)
            iva_map = _precios_iva_map_desde_conn(conn)
            df_form_raw, _ = _fmx.wide_dataframe_from_storage(
                conn, default_column_order=list(FORMULAS_DEFAULT_DATA[0].keys())
            )
            df_form_raw.columns = [c.strip() for c in df_form_raw.columns]
            
            # localizar fila precios
            col_etapa = next((c for c in df_form_raw.columns if normalizar(c) == 'etapa'), 'etapa')
            if col_etapa not in df_form_raw.columns:
                return jsonify({'error': "La tabla 'formulas' debe tener columna 'etapa'"}), 500
            
            mask_precio = df_form_raw[col_etapa].astype(str).str.lower().str.strip().str.startswith('precio')
            idx_precio_list = df_form_raw[mask_precio].index.tolist()
            idx_precio = idx_precio_list[0] if idx_precio_list else None
            fila_precio_original = df_form_raw.iloc[idx_precio] if idx_precio is not None else None
            
            # Separar fila de precios (editada por el usuario) del resto
            col_etapa_v = next((c for c in df_vista.columns if normalizar(c) == 'etapa'), 'etapa')
            if col_etapa_v not in df_vista.columns:
                df_vista[col_etapa_v] = ''

            mask_precio_v = df_vista[col_etapa_v].astype(str).str.lower().str.strip().str.startswith('precio')
            fila_precio_usuario = df_vista[mask_precio_v]
            df_vista_sin_precio = df_vista[~mask_precio_v].copy()

            for c in ['costo_x_tonelada', 'costo_x_kg']:
                if c in df_vista_sin_precio.columns:
                    df_vista_sin_precio.drop(columns=[c], inplace=True)
                if c in fila_precio_usuario.columns and not fila_precio_usuario.empty:
                    fila_precio_usuario = fila_precio_usuario.drop(columns=[c], errors='ignore')

            cols_objetivo = list(df_form_raw.columns)
            for c in cols_objetivo:
                if c not in df_vista_sin_precio.columns:
                    df_vista_sin_precio[c] = None
            df_vista_sin_precio = df_vista_sin_precio[cols_objetivo]

            # Usar la fila de precios editada por el usuario, no la original de la BD
            nucleos_puros_payload = payload.get('nucleos_puros') or {}
            COLS_NUCLEOS = ['nursery', 'transicion', 'nucleo_0', 'nucleo_00']
            fila_precio_final = None
            if not fila_precio_usuario.empty:
                fila_precio_final = (
                    fila_precio_usuario[cols_objetivo].copy()
                    if all(c in fila_precio_usuario.columns for c in cols_objetivo)
                    else fila_precio_usuario.copy()
                )
                for c in cols_objetivo:
                    if c not in fila_precio_final.columns:
                        fila_precio_final[c] = (
                            fila_precio_original.get(c, 0)
                            if fila_precio_original is not None
                            else 0
                        )
                # La vista muestra precios finales (con IVA desde `precios`); en BD formulas/precios se guarda base
                ri = fila_precio_final.index[0]
                for col in cols_objetivo:
                    if normalizar(str(col)) == 'etapa':
                        continue
                    if col in COLS_NUCLEOS:
                        continue
                    if _es_columna_costo_formula(str(col)):
                        continue
                    insumo_norm = _insumo_precio_key(str(col), normalizar)
                    if insumo_norm not in _PRECIOS_INSUMOS_CANONICAL_SET:
                        continue
                    try:
                        raw = fila_precio_final.at[ri, col]
                        if pd.isna(raw) or str(raw).strip() in ('', 'nan'):
                            continue
                        pfin = float(str(raw).replace(',', '.'))
                    except (ValueError, TypeError):
                        continue
                    i105, i21 = iva_map.get(insumo_norm, (False, False))
                    if i105 and i21:
                        i105 = False
                    pbase = _precio_base_desde_final_para_guardar(pfin, i105, i21)
                    fila_precio_final.at[ri, col] = round(pbase, 4)
                df_final = pd.concat(
                    [fila_precio_final, df_vista_sin_precio],
                    ignore_index=True
                )
            elif fila_precio_original is not None:
                df_final = pd.concat(
                    [pd.DataFrame([fila_precio_original]), df_vista_sin_precio],
                    ignore_index=True
                )
            else:
                df_final = df_vista_sin_precio.copy()

            # Añadir núcleos puros a la fila Precio (JSONB en formula_rows; sin DDL)
            for col_np, key in [
                ('nursery', 'nursery'),
                ('transicion', 'transicion'),
                ('nucleo_0', '0'),
                ('nucleo_00', '00'),
            ]:
                val = nucleos_puros_payload.get(key, 0)
                try:
                    val = (
                        float(str(val).replace(',', '.'))
                        if val not in (None, '', 'nan')
                        else 0.0
                    )
                except (ValueError, TypeError):
                    val = 0.0
                slug_np = NUCLEOS_PUROS_SLUG_MAP[key]
                i105, i21 = iva_map.get(slug_np, (False, False))
                if i105 and i21:
                    i105 = False
                val = _precio_base_desde_final_para_guardar(val, i105, i21)
                val = round(val, 4)
                df_final[col_np] = 0
                mask_p = df_final[col_etapa].astype(str).str.lower().str.strip().str.startswith('precio')
                if mask_p.any():
                    df_final.loc[mask_p, col_np] = val

            # Excluir id (auto-generado) y convertir numéricos
            cols_ins = [c for c in df_final.columns if c != 'id']
            df_ins = df_final[cols_ins].copy()
            col_etapa_ins = next((c for c in cols_ins if normalizar(c) == 'etapa'), 'etapa')
            COLS_NUCLEOS_NUM = ['nursery', 'transicion', 'nucleo_0', 'nucleo_00']
            for c in cols_ins:
                if c == col_etapa_ins:
                    continue
                if c in COLS_NUCLEOS_NUM:
                    df_ins[c] = pd.to_numeric(df_ins[c], errors='coerce').fillna(0).astype(float)
                else:
                    df_ins[c] = pd.to_numeric(df_ins[c], errors='coerce').fillna(0).astype(int)

            _fmx.replace_from_wide_dataframe(conn, df_ins)

            # Sincronizar precios de la fila "Precio ($/kg)" a la tabla precios (UPSERT por insumo)
            col_precio = _precios_columna_precio(conn)
            col_precio_q = f'"{col_precio}"' if ' ' in col_precio or '(' in col_precio else col_precio
            if fila_precio_final is not None and len(fila_precio_final) > 0:
                fila_precio = fila_precio_final.iloc[0]
                try:
                    for col in fila_precio.index:
                        if normalizar(str(col)) == 'etapa' or str(col).strip() == '':
                            continue
                        if _es_columna_costo_formula(str(col)):
                            continue
                        try:
                            val = fila_precio[col]
                            if pd.isna(val) or str(val).strip() in ('', 'nan'):
                                continue
                            precio_kg = round(float(str(val).replace(',', '.')), 4)
                        except (ValueError, TypeError):
                            continue
                        insumo_norm = _insumo_precio_key(str(col), normalizar)
                        if insumo_norm not in _PRECIOS_INSUMOS_CANONICAL_SET:
                            continue
                        upsert_canonical_base_price(
                            conn,
                            col_precio_q,
                            insumo_norm,
                            precio_kg,
                            etiqueta_si_insert=PRECIOS_INSUMOS_ETIQUETA_DEFAULT.get(
                                insumo_norm, insumo_norm
                            ),
                        )
                except Exception as sync_err:
                    conn.rollback()
                    logger.warning("No se pudo sincronizar precios: %s", sync_err)

            nucleos_puros = payload.get('nucleos_puros') or {}
            if isinstance(nucleos_puros, dict):
                try:
                    for clave in ('nursery', 'transicion', '0', '00'):
                        slug = NUCLEOS_PUROS_SLUG_MAP[clave]
                        try:
                            val = nucleos_puros.get(clave, 0)
                            pfin = (
                                float(str(val).replace(',', '.'))
                                if val not in (None, '', 'nan')
                                else 0.0
                            )
                        except (ValueError, TypeError):
                            pfin = 0.0
                        i105, i21 = iva_map.get(slug, (False, False))
                        if i105 and i21:
                            i105 = False
                        precio_kg = round(
                            _precio_base_desde_final_para_guardar(pfin, i105, i21), 4
                        )
                        upsert_canonical_base_price(
                            conn,
                            col_precio_q,
                            slug,
                            precio_kg,
                            etiqueta_si_insert=PRECIOS_INSUMOS_ETIQUETA_DEFAULT.get(slug, slug),
                        )
                except Exception as np_err:
                    conn.rollback()
                    logger.warning("No se pudo guardar núcleos puros: %s", np_err)

        return jsonify({'mensaje': 'Guardado exitoso'}), 200

    except Exception as e:
        logger.error("Error al guardar formulación: %s", e, exc_info=True)
        return jsonify({'error': str(e)}), 500

@alimentacion_bp.route('/guardar_nucleos_puros', methods=['POST'])
def guardar_nucleos_puros():
    """Guarda precios de núcleos puros en precios Y en la fila Precio de formulas (para Costo Capón)."""
    try:
        payload = request.get_json() or {}
        nucleos_puros = payload.get('nucleos_puros') or {}
        if not isinstance(nucleos_puros, dict):
            return jsonify({'error': 'Datos inválidos'}), 400
        with db_conn() as conn:
            _asegurar_tabla_precios(conn)
            iva_map = _precios_iva_map_desde_conn(conn)
            col_precio = _precios_columna_precio(conn)
            col_precio_quoted = f'"{col_precio}"' if ' ' in col_precio or '(' in col_precio else col_precio
            for clave in ('nursery', 'transicion', '0', '00'):
                slug = NUCLEOS_PUROS_SLUG_MAP[clave]
                try:
                    val = nucleos_puros.get(clave, 0)
                    pfin = (
                        float(str(val).replace(',', '.'))
                        if val not in (None, '', 'nan')
                        else 0.0
                    )
                except (ValueError, TypeError):
                    pfin = 0.0
                i105, i21 = iva_map.get(slug, (False, False))
                if i105 and i21:
                    i105 = False
                precio_kg = round(
                    _precio_base_desde_final_para_guardar(pfin, i105, i21), 4
                )
                upsert_canonical_base_price(
                    conn,
                    col_precio_quoted,
                    slug,
                    precio_kg,
                    etiqueta_si_insert=PRECIOS_INSUMOS_ETIQUETA_DEFAULT.get(slug, slug),
                )

            # Fila Precio en formula_rows (misma fuente que el formulador)
            MAP_COL = {'nursery': 'nursery', 'transicion': 'transicion', '0': 'nucleo_0', '00': 'nucleo_00'}
            cells_updates = {}
            for clave in ('nursery', 'transicion', '0', '00'):
                slug = NUCLEOS_PUROS_SLUG_MAP[clave]
                try:
                    val = nucleos_puros.get(clave, 0)
                    pfin = (
                        float(str(val).replace(',', '.'))
                        if val not in (None, '', 'nan')
                        else 0.0
                    )
                except (ValueError, TypeError):
                    pfin = 0.0
                i105, i21 = iva_map.get(slug, (False, False))
                if i105 and i21:
                    i105 = False
                precio_kg = round(
                    _precio_base_desde_final_para_guardar(pfin, i105, i21), 4
                )
                cells_updates[MAP_COL[clave]] = precio_kg
            _fmx.update_precio_row_cells(conn, cells_updates)

            def _norm_np(s):
                if not isinstance(s, str):
                    return ""
                s = s.strip().lower()
                return "".join(
                    c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)
                )

            sync_precios_table_to_formula_price_row(conn, _norm_np)
            return jsonify({'mensaje': 'Precios de núcleos puros guardados. Costo Capón los tomará de Formulación.'}), 200
    except Exception as e:
        return jsonify({'error': str(e)}), 500
@alimentacion_bp.route('/elaboraciones', methods=['GET', 'POST'])
def elaboraciones():
    import pandas as pd
    from flask import render_template, request, redirect, url_for, flash

    def normalizar(texto):
        if not isinstance(texto, str):
            return ''
        texto = texto.strip().lower()
        texto = ''.join(c for c in unicodedata.normalize('NFKD', texto) if not unicodedata.combining(c))
        return texto

    def buscar_precio_aproximado(insumo, precios_dict):
        clave = normalizar(insumo)
        pk = _insumo_precio_key(str(insumo), normalizar)
        if pk in precios_dict:
            return precios_dict[pk]
        if clave in precios_dict:
            return precios_dict[clave]
        for key in precios_dict:
            if clave in key or key in clave:
                return precios_dict[key]
        return 0

    # Cargar fórmulas y precios desde BD
    try:
        with db_conn() as conn:
            df_formulas, _ = _fmx.wide_dataframe_from_storage(
                conn, default_column_order=list(FORMULAS_DEFAULT_DATA[0].keys())
            )
            df_formulas.columns = df_formulas.columns.str.strip()
            df_formulas['etapa_normalizada'] = df_formulas['etapa'].astype(str).apply(normalizar)
            etapas_disponibles = df_formulas['etapa'].dropna().unique().tolist()

            try:
                df_precios = fetch_precios_dataframe(conn)
                dcols = {str(c).strip().lower(): c for c in df_precios.columns}
                col_ins = (
                    dcols.get("insumo")
                    or dcols.get("ingrediente")
                    or dcols.get("nombre")
                    or dcols.get("producto")
                )
                col_precio_n = _precios_columna_precio(conn)
                col_p = dcols.get(str(col_precio_n).strip().lower())
                if not col_p:
                    for c in df_precios.columns:
                        lc = str(c).strip().lower()
                        if col_ins and lc == str(col_ins).strip().lower():
                            continue
                        if "precio" in lc:
                            col_p = c
                            break
                if col_ins and col_p:
                    slug_p = _df_precios_a_slug_precios(df_precios, col_ins, col_p, normalizar)
                    precios = _expandir_precios_slug_a_claves(slug_p, normalizar)
                else:
                    precios = {}
            except Exception:
                precios = {}

            if request.method == 'POST':
                etapa = (request.form.get('etapa') or '').strip()
                try:
                    kilos = float(request.form.get('kilos', 0) or 0)
                except ValueError:
                    kilos = 0

                if not etapa or kilos <= 0:
                    flash("⚠️ Debe completar etapa y kilos correctamente", "warning")
                    return redirect(url_for('alimentacion.elaboraciones'))

                etapa_norm = normalizar(etapa)
                fila = df_formulas[df_formulas['etapa_normalizada'] == etapa_norm]

                if fila.empty:
                    flash("❌ No se encontró la fórmula para la etapa seleccionada", "danger")
                    return redirect(url_for('alimentacion.elaboraciones'))

                fila = fila.drop(columns=['etapa', 'etapa_normalizada'], errors='ignore').fillna(0).iloc[0]

                columnas_excluidas = [
                    'costo_x_tonelada',
                    'costo fijo',
                    'costo fijo ($)',
                    'costo fijo ($/kg)'
                ]
                cols_excl_norm = [normalizar(c) for c in columnas_excluidas]

                insumos_usados = {
                    insumo.strip(): round(float(cantidad) * kilos / 1000, 2)
                    for insumo, cantidad in fila.items()
                    if float(cantidad) > 0 and normalizar(insumo) not in cols_excl_norm
                }

                # STOCK / historial / costos: escrituras puntuales (sin DELETE total + to_sql)
                try:
                    ahora = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
                    fila_historial = {
                        'Fecha': ahora,
                        'Etapa': etapa,
                        'Kilos elaborados': kilos,
                        **insumos_usados,
                    }

                    fila_costo = {'Fecha': ahora, 'Etapa': etapa, 'Kilos': kilos}
                    costo_total = 0.0
                    insumos_sin_precio = []

                    for insumo, cantidad in insumos_usados.items():
                        insumo_limpio = insumo.strip()
                        precio_unitario = buscar_precio_aproximado(insumo_limpio, precios)
                        if precio_unitario == 0:
                            insumos_sin_precio.append(insumo_limpio)
                        costo_insumo = round(cantidad * precio_unitario, 2)
                        fila_costo[insumo_limpio] = costo_insumo
                        costo_total += costo_insumo

                    fila_costo['Costo Total'] = round(costo_total, 2)

                    for insumo, cant_usada in insumos_usados.items():
                        _alim_repo.stock_add_utilizado(conn, insumo, cant_usada)
                    _alim_repo.insert_wide_row(conn, 'historial_elaboraciones', fila_historial)
                    # costos_alimentacion: fila snapshot (no se recalcula si cambian precios después)
                    _alim_repo.insert_wide_row(conn, 'costos_alimentacion', fila_costo)

                    if insumos_sin_precio:
                        flash(
                            f"⚠️ Costo total: ${costo_total:.2f}. "
                            f"No se encontraron precios para: {', '.join(insumos_sin_precio)}",
                            "warning"
                        )
                    else:
                        flash(f"✅ Elaboración registrada correctamente. Costo total: ${costo_total:.2f}", "success")

                except Exception as e:
                    try:
                        conn.rollback()
                    except Exception:
                        pass
                    flash(f"❌ Error al registrar elaboración: {e}", "danger")

                return redirect(url_for('alimentacion.elaboraciones'))

            # GET
            return render_template('elaboraciones.html', etapas=etapas_disponibles, formulas={}, precios=precios)
    except Exception as e:
        flash(f"❌ No se pudo leer fórmulas/precios desde BD: {e}", "danger")
        return render_template('elaboraciones.html', etapas=[], formulas={}, precios={})
@alimentacion_bp.route('/historial-elaboraciones', methods=['GET'])
def historial_elaboraciones():
    import pandas as pd
    from flask import request, render_template, flash

    def normalizar(texto):
        if not isinstance(texto, str):
            return ''
        texto = texto.lower()
        texto = ''.join(c for c in unicodedata.normalize('NFD', texto) if not unicodedata.combining(c))
        return texto.replace('nucleo', '').strip()

    try:
        with db_conn() as conn:
            df = pd.read_sql_query("SELECT * FROM historial_elaboraciones", conn)
    except Exception as e:
        flash(f"❌ Error al leer historial de elaboraciones desde BD: {e}", "danger")
        return render_template('historial_elaboraciones.html', datos=[], columnas=[])

    if df.empty:
        return render_template('historial_elaboraciones.html', datos=[], columnas=[])

    df.columns = df.columns.str.strip()
    df = df.fillna('')

    # Intentar convertir columna 'Fecha'
    if 'Fecha' in df.columns:
        df['Fecha'] = pd.to_datetime(df['Fecha'], errors='coerce')
    else:
        flash("⚠️ La tabla 'historial_elaboraciones' no contiene columna 'Fecha'.", "warning")
        return render_template('historial_elaboraciones.html', datos=[], columnas=[])

    # Separar filas válidas e inválidas
    df_validas = df.dropna(subset=['Fecha'])
    df_invalidas = df[df['Fecha'].isna()]

    # Filtros desde la interfaz
    fecha_desde = request.args.get('fecha_desde')
    fecha_hasta = request.args.get('fecha_hasta')
    etapa_filtro = (request.args.get('etapa') or '').strip().lower()
    insumo_filtro = (request.args.get('insumo') or '').strip()

    # Filtros de fecha
    if fecha_desde:
        fecha_desde_dt = pd.to_datetime(fecha_desde, errors='coerce')
        df_validas = df_validas[df_validas['Fecha'] >= fecha_desde_dt]
    if fecha_hasta:
        fecha_hasta_dt = pd.to_datetime(fecha_hasta, errors='coerce')
        df_validas = df_validas[df_validas['Fecha'] <= fecha_hasta_dt]

    # Etapa
    if etapa_filtro and 'Etapa' in df_validas.columns:
        df_validas['Etapa'] = df_validas['Etapa'].astype(str).str.strip().str.lower()
        df_validas = df_validas[df_validas['Etapa'] == etapa_filtro]

    # Insumo (por nombre de columna)
    if insumo_filtro:
        columnas_originales = df_validas.columns.tolist()
        columnas_normalizadas = [normalizar(c) for c in columnas_originales]

        for col_orig, col_norm in zip(columnas_originales, columnas_normalizadas):
            if normalizar(insumo_filtro) == col_norm:
                df_validas = df_validas[df_validas[col_orig].astype(str) != '0']
                break

    # Organizar columnas
    columnas = df.columns.tolist()
    col_fecha = [col for col in columnas if normalizar(col) == 'fecha']
    col_kilos = [col for col in columnas if 'kilo' in normalizar(col)]
    col_etapa = [col for col in columnas if normalizar(col) == 'etapa']
    col_nucleos = [col for col in columnas if 'nucleo' in normalizar(col)]
    col_otros = [col for col in columnas if col not in (col_fecha + col_kilos + col_etapa + col_nucleos)]

    nuevo_orden = col_fecha + col_kilos + sorted(col_nucleos) + sorted(col_otros) + col_etapa
    df_validas = df_validas[nuevo_orden]
    df_invalidas = df_invalidas[nuevo_orden]

    # Fila total Σ
    suma_dict = {'Fecha': '', 'Etapa': 'Σ Total'}
    for col in df_validas.columns:
        if col in col_fecha + col_etapa:
            continue
        try:
            suma = pd.to_numeric(df_validas[col], errors='coerce').sum()
            suma_dict[col] = round(suma, 3)
        except Exception:
            suma_dict[col] = ''

    df_validas = df_validas.sort_values('Fecha', ascending=False)
    df_final = pd.concat([pd.DataFrame([suma_dict]), df_validas, df_invalidas], ignore_index=True)

    columnas = df_final.columns.tolist()
    datos = df_final.to_dict(orient='records')

    return render_template("historial_elaboraciones.html", datos=datos, columnas=columnas)
@alimentacion_bp.route('/eliminar-elaboraciones-multiples', methods=['POST'])
def eliminar_elaboraciones_multiples():
    from flask import request, redirect, url_for, flash

    seleccionados = request.form.getlist('seleccionados')
    if not seleccionados:
        flash("⚠️ No seleccionaste ninguna elaboración para eliminar.", "warning")
        return redirect(url_for('alimentacion.historial_elaboraciones'))

    try:
        with db_conn() as conn:
            for entrada in seleccionados:
                try:
                    fecha, etapa, kilos_str = entrada.split('|')
                    kilos = float(kilos_str)
                except (ValueError, AttributeError) as e:
                    logger.error("Error procesando entrada %s: %s", entrada, e, exc_info=True)
                    continue
                rows = _alim_repo.fetch_historial_rows_matching(conn, fecha, etapa, kilos)
                if not rows:
                    continue
                insumos_usados = _alim_repo.aggregate_insumos_from_historial_rows(rows)
                for insumo, cantidad in insumos_usados.items():
                    _alim_repo.stock_add_utilizado(conn, insumo, -cantidad)
                _alim_repo.delete_historial_elaboracion(conn, fecha, etapa, kilos)
                _alim_repo.delete_costo_alimentacion_by_kilos_numeric(conn, fecha, etapa, kilos)

            flash(f"✅ Se eliminaron {len(seleccionados)} elaboraciones seleccionadas.", "success")
            return redirect(url_for('alimentacion.historial_elaboraciones'))

    except Exception as e:
        flash(f"❌ Error al eliminar múltiples elaboraciones: {e}", "danger")
        return redirect(url_for('alimentacion.historial_elaboraciones'))
@alimentacion_bp.route('/eliminar-costo', methods=['POST'])
def eliminar_costo():
    fecha = (request.form.get('fecha') or '').strip()
    etapa = (request.form.get('etapa') or '').strip()
    kilos = (request.form.get('kilos') or '').strip()

    if not fecha or not etapa or not kilos:
        flash("❌ Datos incompletos para eliminar el registro.", "danger")
        return redirect(url_for('alimentacion.costos_alimentacion'))

    try:
        with db_conn() as conn:
            n = _alim_repo.delete_costo_alimentacion(conn, fecha, etapa, kilos)
            if n == 0:
                flash("⚠️ No se encontró el registro a eliminar.", "warning")
            else:
                flash("✅ Registro eliminado correctamente.", "success")
    except Exception as e:
        flash(f"❌ Error al eliminar el registro: {e}", "danger")

    return redirect(url_for('alimentacion.costos_alimentacion'))
@alimentacion_bp.route('/costos-alimentacion')
def costos_alimentacion():
    """
    Listado de costos registrados por elaboración.

    Los valores mostrados son **snapshots** guardados al registrar cada elaboración; no
    se recalculan automáticamente cuando cambian ``precios`` o fórmulas.
    """
    import pandas as pd
    from flask import render_template

    HOJA_COSTOS = 'costos_alimentacion'

    try:
        with db_conn() as conn:
            df = pd.read_sql_query("SELECT * FROM costos_alimentacion", conn)
    except Exception as e:
        return render_template(
            'costos_alimentacion.html',
            data=[],
            inicio=None,
            fin=None,
            etapa_filtro=None,
            insumo_filtro=None,
            etapas_disponibles=[],
            total_filtrado=0,
            total_general=0
        )

    if df.empty:
        return render_template(
            'costos_alimentacion.html',
            data=[],
            inicio=None,
            fin=None,
            etapa_filtro=None,
            insumo_filtro=None,
            etapas_disponibles=[],
            total_filtrado=0,
            total_general=0
        )

    # Normalizar columnas
    df.columns = df.columns.str.strip().str.lower().str.replace(" ", "_").str.replace("-", "_")

    # Renombrar costo_total si viene con guión bajo extra
    if 'costo_total' not in df.columns and 'costo_total_' in df.columns:
        df.rename(columns={'costo_total_': 'costo_total'}, inplace=True)
    if 'costo_total' not in df.columns:
        df['costo_total'] = 0

    # Fecha
    if 'fecha' in df.columns:
        df['fecha'] = pd.to_datetime(df['fecha'], errors='coerce').dt.normalize()

    # Asegurar numeric
    df['costo_total'] = pd.to_numeric(df['costo_total'], errors='coerce').fillna(0)

    # Filtros GET
    inicio = request.args.get("inicio")
    fin = request.args.get("fin")
    etapa_filtro = request.args.get("etapa")
    insumo_filtro = request.args.get("insumo")

    df_filtrado = df.copy()

    if inicio:
        inicio_dt = pd.to_datetime(inicio, errors='coerce').normalize()
        df_filtrado = df_filtrado[df_filtrado['fecha'] >= inicio_dt]
    if fin:
        fin_dt = pd.to_datetime(fin, errors='coerce').normalize()
        df_filtrado = df_filtrado[df_filtrado['fecha'] <= fin_dt]
    if etapa_filtro:
        df_filtrado = df_filtrado[df_filtrado['etapa'].astype(str).str.lower() == etapa_filtro.lower()]

    # Nota: aquí se conserva la lógica original que usa columna 'insumo' si existe.
    if insumo_filtro and insumo_filtro != 'none' and 'insumo' in df_filtrado.columns:
        insumo_filtro_lower = insumo_filtro.lower()
        df_filtrado = df_filtrado[
            df_filtrado['insumo'].astype(str).str.lower().str.contains(insumo_filtro_lower)
        ]

    # Totales
    total_filtrado = df_filtrado['costo_total'].sum() if not df_filtrado.empty else 0
    total_general = df['costo_total'].sum() if not df.empty else 0

    etapas_disponibles = df['etapa'].dropna().unique() if 'etapa' in df.columns else []

    df_filtrado['costo_total'] = df_filtrado['costo_total'].round(2)

    data_dict = df_filtrado.to_dict(orient='records')

    return render_template(
        'costos_alimentacion.html',
        data=data_dict,
        inicio=inicio,
        fin=fin,
        etapa_filtro=etapa_filtro,
        insumo_filtro=insumo_filtro,
        etapas_disponibles=etapas_disponibles,
        total_filtrado=total_filtrado,
        total_general=total_general
    )
@alimentacion_bp.route('/alimento-consumido')
def alimento_consumido():
    return render_template(
        'alimento_consumido.html',
        data_destete=None,
        data_recria=None,
        data_terminacion=None,
        data_gestacion=None,
        data_lactancia=None
    )
@alimentacion_bp.route('/stock', methods=['GET', 'POST'])
def stock():
    import pandas as pd
    from flask import render_template

    HOJA_STOCK = 'stock_insumos'
    HOJA_FORMULAS = 'formulas'

    try:
        with db_conn() as conn:
            try:
                df_stock = pd.read_sql_query("SELECT * FROM stock_insumos", conn)
                df_stock.columns = df_stock.columns.str.strip()
            except Exception:
                df_stock = pd.DataFrame(columns=['Insumo', 'Ingreso (kg)', 'Utilizado (kg)'])
            df_stock.fillna(0, inplace=True)

            # Leer insumos desde fórmulas (formula_rows + meta)
            try:
                df_formulas, _ = _fmx.wide_dataframe_from_storage(
                    conn, default_column_order=list(FORMULAS_DEFAULT_DATA[0].keys())
                )
                df_formulas.columns = df_formulas.columns.str.strip()
                columnas_insumos = [
                    col for col in df_formulas.columns
                    if col.lower() not in ['etapa', 'costo_x_tonelada', 'costo_x_kg', 'etapa_normalizada']
                    and not _es_columna_costo_formula(col)
                ]
            except Exception:
                columnas_insumos = []

            # POST
            if request.method == 'POST':
                accion = (request.form.get('accion') or '').strip()

                if accion == 'guardar':
                    insumo = (request.form.get('insumo') or '').strip()
                    nuevo_valor = float(request.form.get('nuevo_ingreso', 0) or 0)
                    n = _alim_repo.stock_set_ingreso(conn, insumo, nuevo_valor)
                    if n:
                        flash(f"💾 Ingreso de '{insumo}' actualizado a {nuevo_valor} kg", "success")
                    else:
                        flash(f"⚠️ No se encontró el insumo '{insumo}'", "warning")

                elif accion == 'eliminar':
                    insumo = (request.form.get('insumo') or '').strip()
                    n = _alim_repo.stock_delete_insumo(conn, insumo)
                    if n:
                        flash(f"🗑 Insumo '{insumo}' eliminado del stock", "success")
                    else:
                        flash(f"⚠️ No se encontró el insumo '{insumo}'", "warning")

                else:
                    ingreso = float(request.form.get('ingreso', 0) or 0)
                    insumo = (request.form.get('insumo') or '').strip()
                    otro_insumo = (request.form.get('otro_insumo') or '').strip()
                    nombre_final = otro_insumo if insumo == 'otro' and otro_insumo else insumo

                    if not nombre_final:
                        flash("⚠️ Debe seleccionar o ingresar un insumo válido", "warning")
                        return redirect(url_for('alimentacion.stock'))

                    _alim_repo.stock_add_ingreso_nuevo(conn, nombre_final, ingreso)
                    flash(f"✅ Se registraron {ingreso} kg de '{nombre_final}'", "success")

                return redirect(url_for('alimentacion.stock'))

            # GET
            df_stock['Stock Disponible'] = df_stock['Ingreso (kg)'] - df_stock['Utilizado (kg)']
            datos = df_stock.to_dict(orient='records')
            lista_insumos = sorted(set(columnas_insumos))

            return render_template('stock.html', datos=datos, insumos=lista_insumos)
    except Exception as e:
        flash(f"❌ No se pudo leer stock/fórmulas desde BD: {e}", "danger")
        return render_template('stock.html', datos=[], insumos=[])
@alimentacion_bp.route('/alimentos', methods=['GET', 'POST'])
def alimentos():
    return render_template('alimentos.html')
@alimentacion_bp.route('/guardar-formulas', methods=['POST'])
def guardar_formulas():
    """
    Camino legacy: grilla en JSON → ``replace_from_wide_dataframe`` sin conversión IVA ni
    sync explícita a ``precios``. El editor principal debe usar ``guardar_formulacion``.
    """
    import pandas as pd

    try:
        datos = (request.get_json() or {}).get('datos', [])
        if not datos:
            return jsonify({"mensaje": "❌ No se recibieron datos para guardar."}), 400

        df = pd.DataFrame(datos)
        df.columns = [col.strip().lower() for col in df.columns]

        if 'etapa' not in df.columns:
            return jsonify({"mensaje": "❌ Falta la columna 'etapa' en los datos recibidos."}), 400

        # Reordenar: fila de precio al final
        mask_precio = df['etapa'].str.lower().str.strip() == 'precio ($/kg)'
        fila_precio = df[mask_precio]
        df_datos = df[~mask_precio]
        df_final = pd.concat([df_datos, fila_precio], ignore_index=True)

        with db_conn() as conn:
            _fmx.replace_from_wide_dataframe(conn, df_final)

        logger.warning(
            "guardar-formulas (legacy): solo formula_rows vía replace_from_wide; "
            "no se ejecutó sync a tabla precios (usar guardar_formulacion para "
            "mecanismo oficial formulación→precios)."
        )
        return jsonify({"mensaje": "✅ Cambios guardados correctamente."})

    except Exception as e:
        return jsonify({"mensaje": f"❌ Error al guardar: {str(e)}"}), 500
# ================== EDITAR PRECIOS (SQL) ==================
@alimentacion_bp.route('/precios', methods=['GET', 'POST'], endpoint='editar_precios')
def precios_view():
    """
    GET: lista precios canónicos. POST: UPSERT por ``insumo`` (slug); no vacía la tabla
    ``precios`` — filas de insumos no canónicos, si existen, se conservan.
    """
    import pandas as pd
    from flask import render_template, request, redirect, url_for, flash

    def normalizar(s):
        if not isinstance(s, str):
            return ""
        s = s.strip().lower()
        s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
        return s

    try:
        with db_conn() as conn:
            _asegurar_tabla_precios(conn)
            ensure_canonical_precios_rows(conn, normalizar)

            df = fetch_precios_dataframe(conn)
            dcols = {str(c).strip().lower(): c for c in df.columns}
            col_ins = (
                dcols.get("insumo")
                or dcols.get("ingrediente")
                or dcols.get("nombre")
                or dcols.get("producto")
            )
            if not col_ins:
                flash(
                    "❌ La tabla 'precios' debe tener columnas 'insumo' y 'precio ($/kg)' o 'precio_kg'.",
                    "danger",
                )
                return render_template("editar_precios.html", filas_precios=[])
            ins_lc = str(col_ins).strip().lower()
            col_precio_db = _precios_columna_precio(conn)
            col_precio = dcols.get(str(col_precio_db).strip().lower())
            if not col_precio:
                for c in df.columns:
                    lc = str(c).strip().lower()
                    if lc != ins_lc and "precio" in lc:
                        col_precio = c
                        break
            if not col_precio:
                flash(
                    "❌ La tabla 'precios' debe tener columnas 'insumo' y 'precio ($/kg)' o 'precio_kg'.",
                    "danger",
                )
                return render_template("editar_precios.html", filas_precios=[])

            col_et = dcols.get("etiqueta")

            if request.method == "POST":
                col_precio_db = _precios_columna_precio(conn)
                col_q = (
                    f'"{col_precio_db}"'
                    if " " in col_precio_db or "(" in col_precio_db
                    else col_precio_db
                )
                filas_guardar = []
                for slug in PRECIOS_INSUMOS_CANONICOS_ORDEN:
                    raw_p = (request.form.get(f"precio_{slug}") or "").strip()
                    try:
                        pr = float(str(raw_p).replace(",", ".")) if raw_p != "" else 0.0
                    except ValueError:
                        flash(f"❌ Precio inválido para «{slug}».", "danger")
                        return redirect(url_for("alimentacion.editar_precios"))
                    et = (request.form.get(f"etiqueta_{slug}") or "").strip()
                    if not et:
                        et = PRECIOS_INSUMOS_ETIQUETA_DEFAULT.get(slug, slug)
                    iva_105 = request.form.get(f"iva_105_{slug}") == "on"
                    iva_21 = request.form.get(f"iva_21_{slug}") == "on"
                    if iva_105 and iva_21:
                        iva_105 = False
                    filas_guardar.append(
                        (slug, et, round(float(pr), 4), iva_105, iva_21)
                    )

                for slug, et, pr, iva_105, iva_21 in filas_guardar:
                    _alim_repo.upsert_precio_insumo_completo(
                        conn, col_q, slug, et, pr, iva_105, iva_21
                    )

                try:
                    sync_precios_table_to_formula_price_row(conn, normalizar)
                except Exception as exc:
                    logger.warning("No se pudo copiar precios a formulas: %s", exc)

                flash("✅ Precios guardados. Formulación y costo capón usan estos valores.", "success")
                return redirect(url_for("alimentacion.editar_precios"))

            por_slug = {}
            for _, r in df.iterrows():
                slug = str(r[col_ins]).strip()
                if slug not in _PRECIOS_INSUMOS_CANONICAL_SET:
                    continue
                try:
                    pv = r[col_precio]
                    pr = round(float(str(pv).replace(",", ".")) if pd.notna(pv) else 0.0, 4)
                except (ValueError, TypeError):
                    pr = 0.0
                et = ""
                if col_et and col_et in r.index and pd.notna(r[col_et]):
                    et = str(r[col_et]).strip()
                if not et:
                    et = PRECIOS_INSUMOS_ETIQUETA_DEFAULT.get(slug, slug)
                iv105 = False
                iv21 = False
                if "iva_105" in df.columns:
                    try:
                        v = r["iva_105"]
                        iv105 = bool(v) if pd.notna(v) else False
                    except (KeyError, TypeError, ValueError):
                        iv105 = False
                if "iva_21" in df.columns:
                    try:
                        v = r["iva_21"]
                        iv21 = bool(v) if pd.notna(v) else False
                    except (KeyError, TypeError, ValueError):
                        iv21 = False
                if iv105 and iv21:
                    iv105 = False
                por_slug[slug] = {
                    "slug": slug,
                    "etiqueta": et,
                    "precio": pr,
                    "iva_105": iv105,
                    "iva_21": iv21,
                    "precio_final": _precio_con_iva_insumo(pr, iv105, iv21),
                }

            filas_precios = []
            for slug in PRECIOS_INSUMOS_CANONICOS_ORDEN:
                if slug in por_slug:
                    filas_precios.append(por_slug[slug])
                else:
                    pr = round(float(_DEFAULT_PRECIOS_POR_SLUG.get(slug, 0.0)), 4)
                    filas_precios.append(
                        {
                            "slug": slug,
                            "etiqueta": PRECIOS_INSUMOS_ETIQUETA_DEFAULT.get(slug, slug),
                            "precio": pr,
                            "iva_105": False,
                            "iva_21": False,
                            "precio_final": _precio_con_iva_insumo(pr, False, False),
                        }
                    )
            return render_template("editar_precios.html", filas_precios=filas_precios)
    except Exception as e:
        flash(f"❌ Error al leer tabla 'precios': {e}", "danger")
        return render_template("editar_precios.html", filas_precios=[])
