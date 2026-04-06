"""
Rutas de terminación (tabla `terminacion`).

Registrado con `register_terminacion_routes(app)` para conservar endpoints.
"""
from __future__ import annotations

import pandas as pd
from flask import (
    current_app,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from services.terminacion import use_cases as terminacion_uc
from utils.repro_validation import validar_fecha_operativa


# ======================= VER TERMINACIÓN (SQL) =======================
def ver_terminacion():
    pg_display = current_app.config.get("PG_DISPLAY", "PostgreSQL")
    ctx = terminacion_uc.run_ver_terminacion_context(pg_display)
    mode = ctx["mode"]
    if mode == "error_read" or mode == "error_process":
        return ctx["body"], ctx["status"]
    if mode == "empty":
        return render_template(
            "terminacion.html",
            datos=[],
            grafico_cantidad="",
            grafico_peso="",
        )
    return render_template(
        "terminacion.html",
        datos=ctx["datos"],
        grafico_cantidad=ctx["grafico_cantidad"],
        grafico_peso=ctx["grafico_peso"],
    )


# ======================= AGREGAR TERMINACIÓN (POSTGRESQL) =======================
def agregar_terminacion():
    from flask import render_template

    if request.method == 'POST':
        outcome = terminacion_uc.run_agregar_terminacion_post(
            {
                "fecha_ingreso[]": request.form.getlist("fecha_ingreso[]"),
                "cantidad[]": request.form.getlist("cantidad[]"),
                "peso[]": request.form.getlist("peso[]"),
                "pistas[]": request.form.getlist("pistas[]"),
                "observaciones[]": request.form.getlist("observaciones[]"),
            }
        )
        for msg, cat in outcome["flashes"]:
            flash(msg, cat)
        if outcome["next"] == "agregar":
            return redirect(url_for("agregar_terminacion"))
        return redirect(url_for("ver_terminacion"))

    return render_template('agregar_terminacion.html')


# ======================= EDITAR TERMINACIÓN (SQL) =======================
def editar_terminacion(terminacion_id):
    from flask import render_template, current_app

    pg_display = current_app.config.get("PG_DISPLAY", "PostgreSQL")

    def safe_float(v, default=None):
        try:
            if v is None:
                return default
            s = str(v).strip().replace(",", ".")
            if s == "":
                return default
            return float(s)
        except Exception:
            return default

    def safe_int(v, default=None):
        try:
            x = safe_float(v, default=None)
            if x is None:
                return default
            return int(x)
        except Exception:
            return default

    def safe_str(v, default=""):
        if v is None:
            return default
        return str(v)

    load = terminacion_uc.run_editar_terminacion_load(terminacion_id, pg_display)
    if load["mode"] == "not_found":
        return load["body"], load["status"]
    if load["mode"] == "error_read":
        return load["body"], load["status"]
    df = load["df"]

    # --------------------------
    # POST: actualizar
    # --------------------------
    if request.method == 'POST':

        def fget(name, alt=None):
            v = request.form.get(name)
            if (v is None or str(v).strip() == "") and alt:
                v = request.form.get(alt)
            return v

        fecha_txt = fget('fecha', 'Fecha ingreso')
        cantidad_txt = fget('cantidad', 'Cantidad')
        peso_txt = fget('peso_tropa', 'Peso tropa')
        pistas_txt = fget('pistas', 'Pista')
        obs_txt = fget('observaciones', 'Observaciones')

        fila = df.iloc[0].copy()

        # Actualizar campos
        if fecha_txt and str(fecha_txt).strip():
            fdt = pd.to_datetime(fecha_txt, dayfirst=True, errors='coerce')
            if pd.isna(fdt):
                flash("❌ Fecha de ingreso inválida.", "danger")
                return redirect(url_for('editar_terminacion', terminacion_id=terminacion_id))

            ok_fd, msg_fd = validar_fecha_operativa(fdt.date())
            if not ok_fd:
                flash(f"❌ {msg_fd}", "danger")
                return redirect(url_for('editar_terminacion', terminacion_id=terminacion_id))
            fila['fecha'] = str(fecha_txt).strip()
            fila['fecha_estimada_de_salida'] = (fdt + pd.Timedelta(days=65)).strftime('%Y-%m-%d')

        if cantidad_txt not in (None, ''):
            val = safe_int(cantidad_txt, default=None)
            if val is not None:
                fila['cantidad'] = val

        if peso_txt not in (None, ''):
            val = safe_float(peso_txt, default=None)
            if val is not None:
                fila['peso_tropa'] = val

        if pistas_txt is not None:
            fila['pistas'] = safe_str(pistas_txt).strip()

        if obs_txt is not None:
            fila['observaciones'] = safe_str(obs_txt).strip()

        # Recalcular peso_promedio si existe
        if 'peso_promedio' in fila.index:
            try:
                cant = safe_float(fila.get('cantidad'), default=None)
                peso = safe_float(fila.get('peso_tropa'), default=None)
                fila['peso_promedio'] = round(peso / cant, 2) if (peso is not None and cant is not None and cant > 0) else None
            except Exception:
                fila['peso_promedio'] = None

        cols_update = []
        params = []

        for col in [
            'fecha',
            'cantidad',
            'peso_tropa',
            'fecha_estimada_de_salida',
            'observaciones',
            'pistas',
            'peso_promedio'
        ]:
            if col in fila.index:
                cols_update.append(f"{col} = %s")
                params.append(fila[col])

        if not cols_update:
            flash("⚠️ No hubo cambios para guardar.", "warning")
            return redirect(url_for('ver_terminacion'))

        try:
            terminacion_uc.run_update_terminacion_post(
                terminacion_id, cols_update, tuple(params)
            )

            flash("✅ Terminación actualizada.", "success")
            return redirect(url_for('ver_terminacion'))

        except Exception as e:
            return f"❌ Error al guardar terminación: {e}", 500

    # --------------------------
    # GET: datos para el formulario
    # --------------------------
    return render_template(
        "editar_terminacion.html",
        evento=load["evento"],
        base_idx=terminacion_id,
    )

# ======================= ESTADÍSTICAS TERMINACIÓN (SQL) =======================
def estadisticas_terminacion():
    ctx = terminacion_uc.run_estadisticas_terminacion_context()
    if ctx["mode"] == "error":
        return ctx["body"], ctx["status"]
    return render_template(
        "estadisticas_terminacion.html",
        img_cant_sem=ctx["img_cant_sem"],
        img_cant_mes=ctx["img_cant_mes"],
        img_peso_sem=ctx["img_peso_sem"],
        img_peso_mes=ctx["img_peso_mes"],
    )


# ======================= ELIMINAR TERMINACIÓN (SQL) =======================
def eliminar_terminacion(terminacion_id):
    from flask import current_app

    pg_display = current_app.config.get("PG_DISPLAY", "PostgreSQL")

    try:
        out = terminacion_uc.run_eliminar_terminacion(terminacion_id)
    except Exception as e:
        flash(
            f"❌ Error al eliminar evento de terminación: {str(e)} | {pg_display}",
            "danger",
        )
        return redirect(url_for('ver_terminacion'))

    if out["result"] == "not_found":
        flash(f"❌ Registro de terminación no encontrado (id={terminacion_id}).", "danger")
        return redirect(url_for('ver_terminacion'))
    if out["result"] == "deleted":
        flash("🗑️ Evento de terminación eliminado.", "success")
        return redirect(url_for('ver_terminacion'))
    flash(
        f"❌ Error al eliminar evento de terminación: {out.get('error', '')} | {pg_display}",
        "danger",
    )
    return redirect(url_for('ver_terminacion'))

            
# Alias de compatibilidad (si algún template viejo llama con 'id' en lugar de 'terminacion_id')
def eliminar_terminacion_by_id(id):
    return eliminar_terminacion(id)

def cerrar_semana_terminacion():
    try:
        return redirect(url_for('ver_terminacion'))
    except Exception as e:
        return f"❌ Error al cerrar semana de terminación: {e}"




def register_terminacion_routes(app):
    app.add_url_rule("/ver_terminacion", "ver_terminacion", ver_terminacion, methods=["GET"])
    app.add_url_rule(
        "/agregar_terminacion", "agregar_terminacion", agregar_terminacion, methods=["GET", "POST"]
    )
    app.add_url_rule(
        "/editar_terminacion/<int:terminacion_id>",
        "editar_terminacion",
        editar_terminacion,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/estadisticas_terminacion",
        "estadisticas_terminacion",
        estadisticas_terminacion,
        methods=["GET"],
    )
    app.add_url_rule(
        "/eliminar_terminacion/<int:terminacion_id>",
        "eliminar_terminacion",
        eliminar_terminacion,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/eliminar_terminacion_compat/<int:id>",
        "eliminar_terminacion_by_id",
        eliminar_terminacion_by_id,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/cerrar_semana_terminacion",
        "cerrar_semana_terminacion",
        cerrar_semana_terminacion,
        methods=["GET"],
    )
