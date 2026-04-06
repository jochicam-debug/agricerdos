"""Planificación, objetivos, mortalidad y páginas auxiliares (alertas: ``routes.alertas``)."""
from __future__ import annotations

import logging
import os
import signal

from flask import (
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

from db.connection import db_conn
from routes.gestion_blueprint import gestion_bp
from services.charts import produccion_por_genetica_charts_and_resumen
from services.gestion import use_cases as gestion_uc
from utils.diagnostics import abort_diagnostics_if_disabled

logger = logging.getLogger("agricerdos")


@gestion_bp.route("/alertas_enviadas")
def alertas_enviadas():
    return render_template("alertas_enviadas.html")


@gestion_bp.route("/mapa-diagnostico")
def mapa_diagnostico():
    return render_template("mapa_diagnostico.html")


@gestion_bp.route("/manual-usuario")
def manual_usuario():
    """Manual de usuario integrado (lectura en navegador; imprimir para PDF)."""
    return render_template("manual_usuario.html")


@gestion_bp.route("/cerrar_semana")
def cerrar_semana():
    # Placeholder: antes dependía de Excel; sin cierre semanal SQL todavía.
    flash("Función 'cerrar_semana' aún no implementada en la versión SQL.", "info")
    return redirect(url_for("nacimientos.nacimientos"))


@gestion_bp.route("/reposicion", methods=["GET", "POST"])
def reposicion():
    # Mismo contrato que antes: solo ``request.form`` (en GET los defaults del servicio aplican).
    plantel_obj = request.form.get("plantel_obj", type=int)
    objetivo_nuevas_madres = request.form.get("objetivo_nuevas_madres", type=int)
    tasa_anual = request.form.get("tasa_anual", type=float)
    bajas_imprevistas = request.form.get("bajas_imprevistas", type=int)
    descartes_programados = request.form.get("descartes_programados", type=int)
    ingresos_planificados = request.form.get("ingresos_planificados", type=int)
    accion = request.form.get("accion", default="calcular")

    with db_conn() as conn:
        ctx = gestion_uc.load_reposicion_inputs(
            conn,
            plantel_obj=plantel_obj,
            objetivo_nuevas_madres=objetivo_nuevas_madres,
            tasa_anual=tasa_anual,
            bajas_imprevistas=bajas_imprevistas,
            descartes_programados=descartes_programados,
            ingresos_planificados=ingresos_planificados,
        )

        if request.method == "POST" and accion == "guardar":
            try:
                gestion_uc.save_plan_reposicion_from_computed(conn, ctx["plan_payload"])
                flash("✅ Plan de reposición guardado correctamente en la base de datos.", "success")
            except Exception as e:
                flash(f"❌ Error al guardar plan de reposición: {e}", "danger")

    return render_template(
        "reposicion.html",
        plantel_obj=ctx["plantel_obj"],
        objetivo_nuevas_madres=ctx["objetivo_nuevas_madres"],
        tasa_anual=ctx["tasa_anual"],
        bajas_imprevistas=ctx["bajas_imprevistas"],
        descartes_programados=ctx["descartes_programados"],
        ingresos_planificados=ctx["ingresos_planificados"],
        activos_excel=ctx["activos_excel"],
        bajas_mes_excel=ctx["bajas_mes_excel"],
        anio=ctx["anio"],
        mes=ctx["mes"],
        resumen=ctx["resumen"],
        referencia=ctx["referencia"],
        rep_total_mes=ctx["rep_total_mes"],
        sugerencia=ctx["sugerencia"],
    )


@gestion_bp.route("/produccion_por_genetica")
def produccion_por_genetica():
    try:
        with db_conn() as conn:
            from repositories.madres_repository import fetch_madres_dataframe, fetch_nacimientos_dataframe

            df_madres = fetch_madres_dataframe(conn)
            df_nacimientos = fetch_nacimientos_dataframe(conn)
    except Exception as e:
        return f"❌ Error al leer datos para producción por genética: {e}", 500

    grafico1, grafico2, resumen = produccion_por_genetica_charts_and_resumen(df_madres, df_nacimientos)
    return render_template(
        "produccion_genetica.html",
        grafico1=grafico1,
        grafico2=grafico2,
        resumen=resumen,
    )


@gestion_bp.route("/ver_objetivos")
def ver_objetivos():
    with db_conn() as conn:
        objetivos = gestion_uc.list_objetivos_ver(conn)
    if objetivos is None:
        objetivos = []
    return render_template("ver_objetivos.html", objetivos=objetivos)


@gestion_bp.route("/editar_objetivos", methods=["GET", "POST"])
def editar_objetivos():
    if request.method == "POST":
        try:
            filas = int(request.form.get("filas_totales", 0))
        except ValueError:
            filas = 0

        nuevos_objetivos = []
        for i in range(filas):
            fila = {
                "seccion": (request.form.get(f"seccion_{i}", "") or "").strip(),
                "indicador": (request.form.get(f"indicador_{i}", "") or "").strip(),
                "valor": (request.form.get(f"valor_{i}", "") or "").strip(),
                "unidad": (request.form.get(f"unidad_{i}", "") or "").strip(),
                "periodicidad": (request.form.get(f"periodicidad_{i}", "") or "").strip(),
            }
            if not any(fila.values()):
                continue
            nuevos_objetivos.append(fila)

        if nuevos_objetivos:
            try:
                with db_conn() as conn:
                    gestion_uc.replace_objetivos_from_form_rows(conn, nuevos_objetivos)
            except Exception as e:
                return f"❌ Error al guardar objetivos en BD: {e}", 500

        return redirect(url_for("gestion.ver_objetivos"))

    with db_conn() as conn:
        objetivos = gestion_uc.list_objetivos_edit_form(conn)
    return render_template("editar_objetivos.html", objetivos=objetivos)


@gestion_bp.route("/objetivos_produccion")
def objetivos_produccion():
    with db_conn() as conn:
        out = gestion_uc.objetivos_produccion_indicadores(conn)
    if isinstance(out, Exception):
        return f"❌ Error al leer datos desde la base: {out}", 500
    return render_template("objetivos_produccion.html", indicadores=out)


@gestion_bp.route("/mortalidad")
def ver_mortalidad():
    with db_conn() as conn:
        out = gestion_uc.mortalidad_render_context(conn)
    if isinstance(out, Exception):
        return f"❌ Error leyendo mortalidad: {out}", 500
    return render_template("mortalidad.html", **out)


@gestion_bp.route("/publico/formula/<etapa>")
def ver_formula_publica(etapa):
    return render_template("formula_publica.html", etapa=etapa)


@gestion_bp.route("/cerrar", methods=["POST"])
def cerrar_servidor():
    """
    Solo uso local / depuración: envía SIGINT al proceso actual.
    Requiere ENABLE_DIAGNOSTIC_ROUTES=1; en producción normal debe responder 404.
    """
    abort_diagnostics_if_disabled()
    pid = os.getpid()
    os.kill(pid, signal.SIGINT)
    return "⛔ AgriCerdos cerrado correctamente."
