"""
Rutas HTTP de finanzas: ingresos/egresos, historial, movimientos legacy,
pantalla /finanzas, registro de ventas (tabla `ventas`), ventas de animales
y estadísticas. Blueprint `finanzas` → `url_for('finanzas.ingresos_egresos')`, etc.
"""
from __future__ import annotations

import logging

import psycopg2.extras
from flask import (
    Blueprint,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    render_template_string,
    request,
    url_for,
)

from db.connection import db_conn
from repositories import finanzas_repository as fin_repo
from services.finanzas import pdf_service as fin_pdf
from services.finanzas import ventas_tabla_use_cases as vtu
from services.finanzas.movimientos_use_cases import (
    MovimientosViewResult,
    build_historial_context,
    handle_editar_ingreso_egreso,
    handle_editar_movimiento,
    handle_eliminar_ingreso_egreso,
    handle_eliminar_movimiento_legacy,
    handle_ingresos_egresos_full,
)
from services.finanzas.pdf_historial_service import build_historial_ie_pdf_response
from utils.ventas_animales import calcular_peso_en_pie

logger = logging.getLogger("agricerdos")

finanzas_bp = Blueprint("finanzas", __name__)


def _apply_movimientos_result(result: MovimientosViewResult):
    if result.kind == "error_text":
        return result.error_text
    if result.kind == "redirect_flashes":
        for msg, cat in result.flashes:
            flash(msg, cat)
        return redirect(url_for(result.redirect_endpoint, **result.redirect_view_kwargs))
    if result.kind == "template":
        for msg, cat in result.flashes:
            flash(msg, cat)
        return render_template(result.template, **result.context)
    return result.error_text or "Error", 500


@finanzas_bp.route("/historial-ingresos-egresos", methods=["GET"])
def historial_ingresos_egresos():
    try:
        with db_conn() as conn:
            ctx = build_historial_context(conn, request.args)
        return render_template("historial_ingresos_egresos.html", **ctx)
    except Exception as e:
        return f"❌ Error en historial_ingresos_egresos: {e}"


@finanzas_bp.route("/exportar-pdf-historial-ingresos-egresos", methods=["GET"])
def exportar_pdf_historial_ingresos_egresos():
    wk_hist = fin_pdf.resolve_wkhtmltopdf_path(None) or r"C:\Archivos de programa\wkhtmltopdf\bin\wkhtmltopdf.exe"
    with db_conn() as conn:
        resp, err, code = build_historial_ie_pdf_response(
            conn, request.args, render_template_string, wk_hist
        )
    if err is not None:
        return err, code
    return resp


@finanzas_bp.route("/ingresos-egresos", methods=["GET", "POST"])
def ingresos_egresos():
    with db_conn() as conn:
        result = handle_ingresos_egresos_full(conn, request.method, request.form, request.args)
    return _apply_movimientos_result(result)


@finanzas_bp.route("/ingresos-egresos/editar/<int:registro_id>", methods=["GET", "POST"])
def editar_ingreso_egreso(registro_id):
    with db_conn() as conn:
        result = handle_editar_ingreso_egreso(conn, registro_id, request.method, request.form)
    return _apply_movimientos_result(result)


@finanzas_bp.route("/ingresos-egresos/eliminar/<int:registro_id>", methods=["POST"])
def eliminar_ingreso_egreso(registro_id):
    with db_conn() as conn:
        result = handle_eliminar_ingreso_egreso(conn, registro_id)
    return _apply_movimientos_result(result)


@finanzas_bp.route("/finanzas", methods=["GET"])
def ver_finanzas():
    return render_template("finanzas.html")


@finanzas_bp.route("/ventas", methods=["GET", "POST"])
def ventas():
    if request.method == "POST":
        with db_conn() as conn:
            vtu.process_ventas_post(conn, request.form)
        return redirect(url_for("finanzas.ventas"))
    with db_conn() as conn:
        ctx = vtu.build_ventas_index_context(conn)
    return render_template(
        "ventas.html",
        df=ctx["df"],
        kpi=ctx["kpi"],
        resumen_mensual=ctx["resumen_mensual"],
        resumen_anual=ctx["resumen_anual"],
    )


@finanzas_bp.route("/ventas/delete/<int:row_id>", methods=["POST"])
def delete_venta(row_id):
    with db_conn() as conn:
        vtu.handle_delete_venta(conn, row_id)
    return redirect(url_for("finanzas.ventas"))


@finanzas_bp.route("/ventas/edit/<int:row_id>", methods=["GET", "POST"])
def edit_venta(row_id):
    if request.method == "POST":
        with db_conn() as conn:
            vtu.handle_edit_venta_post(conn, row_id, request.form)
        return redirect(url_for("finanzas.ventas"))

    with db_conn() as conn:
        row, _pk = vtu.handle_edit_venta_get_context(conn, row_id)
    if row is None:
        return redirect(url_for("finanzas.ventas"))
    return render_template("editar_venta.html", venta=row, row_id=row_id)


@finanzas_bp.route("/eliminar-movimiento/<int:id>", methods=["GET"])
def eliminar_movimiento(id):  # noqa: A002
    """
    Compatibilidad: el parámetro de URL es la PK ``id`` de ``ingresosegresos`` (antes era
    índice de fila + reescritura de tabla; ya no).
    """
    with db_conn() as conn:
        result = handle_eliminar_movimiento_legacy(conn, id)
    return _apply_movimientos_result(result)


@finanzas_bp.route("/editar-movimiento/<int:id>", methods=["GET", "POST"])
def editar_movimiento(id):  # noqa: A002
    """
    Misma tabla y PK que ``editar_ingreso_egreso``; conserva plantilla legacy
    ``editar_movimiento.html``. El ``id`` de la URL es la PK real.
    """
    with db_conn() as conn:
        result = handle_editar_movimiento(conn, id, request.method, request.form)
    return _apply_movimientos_result(result)


@finanzas_bp.route("/ventas_animales", methods=["GET", "POST"])
def ventas_animales():
    from shutil import which

    from services.finanzas.ventas_animales_use_cases import handle_ventas_animales_page

    wk_candidates = [
        current_app.config.get("WKHTMLTOPDF_PATH"),
        r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe",
        r"C:\Program Files (x86)\wkhtmltopdf\bin\wkhtmltopdf.exe",
        r"C:\Archivos de programa\wkhtmltopdf\bin\wkhtmltopdf.exe",
    ]
    try:
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            result = handle_ventas_animales_page(
                conn,
                request.method,
                request.form,
                request.args,
                render_template=render_template,
                calcular_peso_en_pie=calcular_peso_en_pie,
                wkhtmltopdf_candidates=wk_candidates,
                shutil_which=which,
            )
    except Exception as e:
        return f"❌ Error en ventas_animales: {e}"

    if result.kind == "template":
        return render_template(result.template, **result.context)
    if result.kind == "redirect_query":
        for msg, cat in result.flashes:
            flash(msg, cat)
        return redirect(url_for(result.redirect_endpoint, **result.redirect_query))
    if result.kind == "redirect_flashes":
        for msg, cat in result.flashes:
            flash(msg, cat)
        return redirect(url_for(result.redirect_endpoint, **result.redirect_view_kwargs))
    if result.kind == "pdf":
        resp = make_response(result.pdf_bytes)
        resp.headers["Content-Type"] = "application/pdf"
        resp.headers["Content-Disposition"] = "attachment; filename=historial_ventas_capones.pdf"
        return resp
    return result.error_text or "Error", 500


@finanzas_bp.route("/ventas_animales/editar/<int:venta_id>", methods=["GET", "POST"])
def editar_venta_animal(venta_id):
    from services.finanzas.ventas_animales_use_cases import handle_editar_venta_animal

    try:
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            result = handle_editar_venta_animal(
                conn,
                venta_id,
                request.method,
                request.form,
                calcular_peso_en_pie=calcular_peso_en_pie,
            )
    except Exception as e:
        return f"❌ Error: {e}", 500

    if result.kind == "template":
        return render_template(result.template, **result.context)
    if result.kind == "redirect_flashes":
        for m, c in result.flashes:
            flash(m, c)
        return redirect(url_for(result.redirect_endpoint, **result.redirect_view_kwargs))
    return result.error_text or "Error", result.error_code


@finanzas_bp.route("/ventas_animales/eliminar/<int:venta_id>", methods=["POST"])
def eliminar_venta_animal(venta_id):
    try:
        with db_conn() as conn:
            n = fin_repo.delete_venta_by_id(conn, venta_id)
        if n:
            flash("✅ Venta eliminada.", "success")
        else:
            flash("⚠️ Registro no encontrado.", "warning")
    except Exception as e:
        flash(f"❌ Error al eliminar: {e}", "danger")
    return redirect(url_for("finanzas.ventas_animales"))


@finanzas_bp.route("/estadisticas_ventas_animales", methods=["GET"])
def estadisticas_ventas_animales():
    from repositories import finanzas_ventas_queries as vq
    from services.finanzas.ventas_estadisticas import build_estadisticas_ventas_animales_context

    try:
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            rows = vq.fetch_ventas_rows_estadisticas(conn)
    except Exception as e:
        return f"No se pudo leer la tabla 'ventas': {str(e)}", 500

    out = build_estadisticas_ventas_animales_context(rows, request.args)
    if isinstance(out, tuple):
        return out[0], out[1]
    return render_template("estadisticas_ventas_animales.html", **out)
