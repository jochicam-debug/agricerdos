"""
Rutas HTTP del módulo Inseminación.

Endpoints registrados con `register_inseminacion_routes(app)` para conservar
`url_for('ver_inseminacion')`, etc.

Patrón: leer request → ``with db_conn() as conn:`` (o caso de uso que abre su propio
``db_conn``) → delegar en ``services.inseminacion.use_cases`` → flash / redirect / render.
"""
from __future__ import annotations

import traceback

from flask import abort, flash, redirect, render_template, request, url_for

from db.connection import db_conn
from repositories import inseminacion_repository as ins_repo
from services.inseminacion import (
    crear_tabla_catalogo_padrillos,
    crear_tabla_extracciones_semen,
    use_cases as ins_svc,
)


def normalizar_madres():
    try:
        with db_conn() as conn:
            for msg, cat in ins_svc.run_normalizar_madres(conn):
                flash(msg, cat)
    except Exception as e:
        flash(f"❌ No se pudo conectar a la base de datos: {e}", "danger")
    return redirect(url_for("ver_inseminacion"))


def nueva_inseminacion():
    if request.method == "POST":
        fechas = request.form.getlist("fecha_insem[]")
        madres = request.form.getlist("madre[]")
        padrillos = request.form.getlist("padrillo[]")
        llegos = request.form.getlist("llego_parto[]")
        ias = request.form.getlist("inseminaciones[]")
        observs = request.form.getlist("observaciones[]")
        try:
            with db_conn() as conn:
                out = ins_svc.run_nueva_inseminacion_post(
                    conn, fechas, madres, padrillos, llegos, ias, observs
                )
        except Exception as e:
            flash(f"❌ No se pudo conectar a la base de datos: {e}", "danger")
            return redirect(url_for("nueva_inseminacion"))
        for msg, cat in out.get("flashes", []):
            flash(msg, cat)
        if out["kind"] == "redirect_ver":
            return redirect(url_for("ver_inseminacion"))
        return render_template("nueva_inseminacion.html")
    return render_template("nueva_inseminacion.html")


def auditoria_preniez_semanal():
    ctx = ins_svc.run_auditoria_preniez_semanal_page(request.args)
    return render_template("inseminacion/auditoria_preniez.html", **ctx)


def estadisticas_inseminacion():
    try:
        with db_conn() as conn:
            try:
                ctx = ins_svc.build_estadisticas_context(conn, request.args)
            except Exception as e:
                return render_template(
                    "estadisticas_inseminacion.html",
                    imagen=None,
                    error=f"❌ Error al leer datos desde SQL: {e}",
                    desde=None,
                    hasta=None,
                    tipo=None,
                    frecuencia=None,
                )
    except Exception as e:
        return render_template(
            "estadisticas_inseminacion.html",
            imagen=None,
            error=f"❌ No se pudo conectar a la base de datos: {e}",
            desde=None,
            hasta=None,
            tipo=None,
            frecuencia=None,
        )
    return render_template("estadisticas_inseminacion.html", **ctx)


def editar_inseminacion(inseminacion_id):
    if request.method == "POST":
        form = {
            "fecha": request.form.get("fecha"),
            "madre": request.form.get("madre"),
            "fecha_parto": request.form.get("fecha_parto"),
            "padrillo": request.form.get("padrillo"),
            "llego_parto": request.form.get("llego_parto"),
            "Repitió": request.form.get("Repitió"),
            "Aborto": request.form.get("Aborto"),
            "observaciones": request.form.get("observaciones"),
        }
        try:
            with db_conn() as conn:
                meta = ins_svc.resolve_inseminacion_tabla_y_pk(conn)
                if not meta:
                    return (
                        "❌ No se encontró la tabla de inseminaciones (inseminaciones / inseminacion).",
                        500,
                    )
                tabla_ia, pk_col = meta
                row = ins_repo.fetch_row_by_pk(conn, tabla_ia, pk_col, inseminacion_id)
                if not row:
                    return "❌ Registro de inseminación no encontrado.", 404
                out = ins_svc.run_editar_inseminacion_post(
                    conn, inseminacion_id, tabla_ia, pk_col, form
                )
        except Exception as e:
            return f"❌ Error al leer inseminación desde la base de datos: {e}", 500
        for msg, cat in out.get("flashes", []):
            flash(msg, cat)
        if out["kind"] == "redirect_ver":
            return redirect(
                url_for("ver_inseminacion", resaltar=out.get("resaltar", inseminacion_id))
            )
        return redirect(url_for("editar_inseminacion", inseminacion_id=inseminacion_id))

    try:
        with db_conn() as conn:
            meta = ins_svc.resolve_inseminacion_tabla_y_pk(conn)
            if not meta:
                return (
                    "❌ No se encontró la tabla de inseminaciones (inseminaciones / inseminacion).",
                    500,
                )
            tabla_ia, pk_col = meta
            row = ins_repo.fetch_row_by_pk(conn, tabla_ia, pk_col, inseminacion_id)
            if not row:
                return "❌ Registro de inseminación no encontrado.", 404
            evento = ins_svc.build_editar_evento_dict(row)
    except Exception as e:
        return f"❌ Error al leer inseminación desde la base de datos: {e}", 500
    return render_template("editar_inseminacion.html", evento=evento, id=inseminacion_id)


def eliminar_inseminacion(inseminacion_id):
    try:
        with db_conn() as conn:
            meta = ins_svc.resolve_inseminacion_tabla_y_pk(conn)
            if not meta:
                flash("❌ No se encontró la tabla de inseminaciones.", "danger")
                return redirect(url_for("ver_inseminacion"))
            tabla_ia, pk_col = meta
            for msg, cat in ins_svc.run_eliminar_inseminacion(conn, inseminacion_id, tabla_ia, pk_col):
                flash(msg, cat)
    except Exception as e:
        flash(f"❌ Error al eliminar evento: {e}", "danger")
    return redirect(url_for("ver_inseminacion"))


def buscar_madre_inseminacion():
    madre = request.args.get("madre", "").strip()
    return redirect(url_for("ver_madre", nombre=madre))


def ver_inseminacion():
    from utils.repro_normalization import get_inseminacion_pk_column

    try:
        with db_conn() as conn:
            tabla_insem = ins_svc.resolve_tabla_insem_para_listado(conn)
            pk_ia_raw = get_inseminacion_pk_column(conn, tabla_insem)
            out = ins_svc.run_ver_inseminacion(conn, tabla_insem, pk_ia_raw, request.args)
    except Exception as e:
        return f"❌ Error leyendo tablas: {e}", 500

    if out.get("error_tuple"):
        return out["error_tuple"]

    if out.get("empty"):
        return render_template("inseminacion.html", **out["template_ctx"])

    try:
        return render_template("inseminacion.html", **out["template_ctx"])
    except Exception:
        print("\n" + "=" * 80)
        print("⚠️ ERROR EN render_template(/inseminaciones)")
        traceback.print_exc()
        print("=" * 80 + "\n")
        raise


def padrillos_extracciones():
    with db_conn() as conn:
        crear_tabla_extracciones_semen(conn)

        if request.method == "POST":
            flashes, _ = ins_svc.process_extracciones_post(
                conn,
                request.form.getlist("fecha[]"),
                request.form.getlist("padrillo[]"),
                request.form.getlist("cantidad_extraida[]"),
                request.form.getlist("dosis[]"),
            )
            for msg, cat in flashes:
                flash(msg, cat)
            return redirect(url_for("padrillos_extracciones"))

        filtro_q = (request.args.get("q") or "").strip()
        filas, vista_resumenes = ins_svc.build_extracciones_list_rows(conn, filtro_q)

    return render_template(
        "padrillos_extracciones_semen.html",
        filas=filas,
        vista_resumenes=vista_resumenes,
    )


def padrillos_extraccion_eliminar(eid):
    try:
        with db_conn() as conn:
            crear_tabla_extracciones_semen(conn)
            ins_repo.delete_extraccion_semen(conn, eid)
    except Exception:
        flash("No se pudo eliminar la extracción.", "danger")
        return redirect(url_for("padrillos_extracciones"))
    flash("Extracción eliminada.", "info")
    return redirect(url_for("padrillos_extracciones"))


def listado_padrillos():
    with db_conn() as conn:
        crear_tabla_catalogo_padrillos(conn)

        if request.method == "POST":
            ok, flashes = ins_svc.run_listado_padrillos_post(
                conn,
                (request.form.get("codigo") or "").strip(),
                (request.form.get("nombre") or "").strip() or None,
                (request.form.get("raza") or "").strip() or None,
                (request.form.get("observaciones") or "").strip() or None,
                request.form.get("activo") == "1",
            )
            for msg, cat in flashes:
                flash(msg, cat)
            q = (request.args.get("q") or "").strip()
            return redirect(url_for("listado_padrillos", q=q) if q else url_for("listado_padrillos"))

        filtro_q = (request.args.get("q") or "").strip()
        lista = ins_repo.fetch_catalogo_padrillos(conn, filtro_q if filtro_q else None)

    return render_template("listado_padrillos.html", filas=lista)


def padrillo_editar(pid):
    with db_conn() as conn:
        crear_tabla_catalogo_padrillos(conn)

        if request.method == "POST":
            status, flashes = ins_svc.run_padrillo_editar_post(
                conn,
                pid,
                (request.form.get("codigo") or "").strip(),
                (request.form.get("nombre") or "").strip() or None,
                (request.form.get("raza") or "").strip() or None,
                (request.form.get("observaciones") or "").strip() or None,
                request.form.get("activo") == "1",
            )
            for msg, cat in flashes:
                flash(msg, cat)
            if status == "missing_row":
                abort(404)
            if status in ("validation", "integrity"):
                return redirect(url_for("padrillo_editar", pid=pid))
            return redirect(url_for("listado_padrillos"))

        row = ins_repo.fetch_catalogo_padrillo_by_id(conn, pid)

    if not row:
        abort(404)

    return render_template("padrillo_editar.html", row=row)


def padrillo_eliminar(pid):
    try:
        with db_conn() as conn:
            crear_tabla_catalogo_padrillos(conn)
            n = ins_repo.delete_catalogo_padrillo(conn, pid)
            if n == 0:
                flash("No se encontró el padrillo.", "warning")
                return redirect(url_for("listado_padrillos"))
    except Exception:
        flash("No se pudo eliminar el padrillo.", "danger")
        return redirect(url_for("listado_padrillos"))

    flash("Padrillo eliminado.", "info")
    return redirect(url_for("listado_padrillos"))


def informe_madres_inseminadas():
    try:
        with db_conn() as conn:
            out = ins_svc.run_informe_madres_inseminadas(conn)
    except Exception as e:
        return f"❌ Error al leer tablas para informe: {e}", 500

    if out.get("status") == 400:
        return out.get("error", ""), 400
    if out.get("empty"):
        return render_template("informe_madres_inseminadas.html", **out["template_ctx"])
    return render_template("informe_madres_inseminadas.html", **out["template_ctx"])


def register_inseminacion_routes(app):
    app.add_url_rule("/normalizar_madres", "normalizar_madres", normalizar_madres, methods=["POST"])
    app.add_url_rule("/inseminaciones/nuevo", "nueva_inseminacion", nueva_inseminacion, methods=["GET", "POST"])
    app.add_url_rule(
        "/inseminacion/auditoria-preniez",
        "auditoria_preniez_semanal",
        auditoria_preniez_semanal,
        methods=["GET"],
    )
    app.add_url_rule(
        "/estadisticas_inseminacion",
        "estadisticas_inseminacion",
        estadisticas_inseminacion,
        methods=["GET"],
    )
    app.add_url_rule(
        "/editar_inseminacion/<int:inseminacion_id>",
        "editar_inseminacion",
        editar_inseminacion,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/inseminaciones/eliminar/<int:inseminacion_id>",
        "eliminar_inseminacion",
        eliminar_inseminacion,
        methods=["POST"],
    )
    app.add_url_rule(
        "/buscar_madre_inseminacion",
        "buscar_madre_inseminacion",
        buscar_madre_inseminacion,
        methods=["GET"],
    )
    app.add_url_rule("/inseminaciones", "ver_inseminacion", ver_inseminacion, methods=["GET"])
    app.add_url_rule(
        "/inseminaciones/padrillos",
        "padrillos_extracciones",
        padrillos_extracciones,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/inseminaciones/padrillos/<int:eid>/eliminar",
        "padrillos_extraccion_eliminar",
        padrillos_extraccion_eliminar,
        methods=["POST"],
    )
    app.add_url_rule(
        "/inseminaciones/padrillos/listado",
        "listado_padrillos",
        listado_padrillos,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/inseminaciones/padrillos/listado/<int:pid>/editar",
        "padrillo_editar",
        padrillo_editar,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/inseminaciones/padrillos/listado/<int:pid>/eliminar",
        "padrillo_eliminar",
        padrillo_eliminar,
        methods=["POST"],
    )
    app.add_url_rule(
        "/informe_madres_inseminadas",
        "informe_madres_inseminadas",
        informe_madres_inseminadas,
        methods=["GET"],
    )
