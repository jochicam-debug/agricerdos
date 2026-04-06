"""
Rutas HTTP del módulo Recría.

Los endpoints se registran con `register_recria_routes(app)` para conservar
nombres como `ver_recria` y no romper `url_for` en plantillas.
"""
from __future__ import annotations

from flask import flash, redirect, render_template, request, url_for

from db.connection import db_conn
from repositories.recria import fetch_recria_dataframe
from services.recria import RecriaMissingColumnsError, build_recria_chart_payload
from services.recria.domain_listado import build_recria_listado_from_dataframe
from services.recria.use_cases import (
    RecriaEditOutcome,
    get_recria_edit_page_context,
    run_add_recria_post,
    run_delete_recria,
    run_edit_recria_post,
)


def ver_recria():
    try:
        with db_conn() as conn:
            df = fetch_recria_dataframe(conn)
        registros, columnas = build_recria_listado_from_dataframe(df)
        return render_template("recria.html", data=registros, columns=columnas)
    except Exception as e:
        return f"Error al cargar datos de Recría desde la base: {e}", 500


def estadisticas_recria():
    with db_conn() as conn:
        df = fetch_recria_dataframe(conn)

    try:
        payload = build_recria_chart_payload(df)
    except RecriaMissingColumnsError:
        return "❌ La tabla 'recria' debe tener columnas de fecha, cantidad y peso_total.", 500

    return render_template(
        "estadisticas_recria.html",
        resumen_semanal=payload["resumen_semanal"],
        resumen_mensual=payload["resumen_mensual"],
        resumen_anual=payload["resumen_anual"],
        evolucion_peso=payload["evolucion_peso"],
    )


def edit_recria(event_id):
    if request.method == "POST":
        with db_conn() as conn:
            result = run_edit_recria_post(conn, event_id, request.form)

        if result.outcome == RecriaEditOutcome.SUCCESS:
            flash("✅ Cambios guardados correctamente", "success")
            return redirect(url_for("ver_recria"))

        if result.outcome == RecriaEditOutcome.NOT_FOUND:
            return f"ID de recría inválido: {event_id}", 404

        if result.message:
            flash(f"❌ Error al guardar la edición: {result.message}", "danger")

        with db_conn() as conn:
            ctx = get_recria_edit_page_context(conn, event_id)
        if ctx is None:
            return f"ID de recría inválido: {event_id}", 404
        return render_template("edit_recria.html", **ctx)

    with db_conn() as conn:
        ctx = get_recria_edit_page_context(conn, event_id)
    if ctx is None:
        return f"ID de recría inválido: {event_id}", 404
    return render_template("edit_recria.html", **ctx)


def add_recria():
    if request.method == "POST":
        try:
            with db_conn() as conn:
                result = run_add_recria_post(
                    conn,
                    fechas=request.form.getlist("fecha[]"),
                    sectores=request.form.getlist("sector[]"),
                    cantidades=request.form.getlist("cantidad[]"),
                    pesos_totales=request.form.getlist("peso_total[]"),
                    observaciones=request.form.getlist("observaciones[]"),
                )
            for category, msg in result.flash_messages:
                flash(msg, category)
            if result.success:
                return redirect(url_for("ver_recria"))
        except Exception as e:
            flash(f"❌ Error al guardar los eventos de recría: {e}", "danger")
        return render_template("add_recria.html")

    return render_template("add_recria.html")


def delete_recria(event_id):
    try:
        with db_conn() as conn:
            r = run_delete_recria(conn, event_id)
        flash(r.flash_message, r.flash_category)
    except Exception as e:
        flash(f"❌ Error al eliminar el evento: {str(e)}", "danger")
    return redirect(url_for("ver_recria"))


def cerrar_semana_recria():
    flash(
        "ℹ️ En la versión con base de datos, los resúmenes de recría se calculan automáticamente.",
        "info",
    )
    return redirect(url_for("ver_recria"))


def register_recria_routes(app):
    app.add_url_rule("/recria", "ver_recria", ver_recria, methods=["GET"])
    app.add_url_rule("/estadisticas_recria", "estadisticas_recria", estadisticas_recria, methods=["GET"])
    app.add_url_rule(
        "/edit_recria/<int:event_id>",
        "edit_recria",
        edit_recria,
        methods=["GET", "POST"],
    )
    app.add_url_rule("/add_recria", "add_recria", add_recria, methods=["GET", "POST"])
    app.add_url_rule(
        "/delete_recria/<int:event_id>",
        "delete_recria",
        delete_recria,
        methods=["POST"],
    )
    app.add_url_rule("/cerrar_semana_recria", cerrar_semana_recria, methods=["GET"])
