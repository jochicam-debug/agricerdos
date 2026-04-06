"""
Rutas HTTP del módulo Destete (capa delgada: request → use_case → response).

Endpoints registrados con `register_destete_routes(app)` para conservar
`url_for('ver_destete')`, etc.
"""
from __future__ import annotations

from io import BytesIO

import pandas as pd
from flask import flash, redirect, render_template, request, send_file, url_for

from services.destete import use_cases as destete_uc


def estadisticas_destete():
    ctx = destete_uc.run_estadisticas_destete_context()
    return render_template("estadisticas_destete.html", **ctx)


def destete_depurar_duplicados():
    destete_uc.run_destete_depurar_duplicados()
    return redirect(url_for("ver_destete"))


def delete_destete(event_id):
    destete_uc.run_delete_destete(event_id)
    return redirect(request.referrer or url_for("ver_destete"))


def add_destete():
    if request.method == "POST":
        return destete_uc.run_add_destete_post(
            {
                "fecha[]": request.form.getlist("fecha[]"),
                "sector[]": request.form.getlist("sector[]"),
                "cantidad[]": request.form.getlist("cantidad[]"),
                "peso_total[]": request.form.getlist("peso_total[]"),
            }
        )
    return render_template("add_destete.html")


def ver_destete():
    ctx = destete_uc.run_ver_destete(request.args)
    return render_template("destete.html", **ctx)


def exportar_destete():
    df = destete_uc.run_export_destete_dataframe()
    output = BytesIO()
    with pd.ExcelWriter(output, engine="xlsxwriter") as writer:
        df.to_excel(writer, sheet_name="Destete", index=False)
    output.seek(0)
    return send_file(
        output,
        download_name="destete_exportado.xlsx",
        as_attachment=True,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


def edit_destete(event_id):
    event = destete_uc.run_edit_destete_get(event_id)
    if event is None:
        return f"ID de destete inválido: {event_id}", 404
    if request.method == "POST":
        ok, _ = destete_uc.run_edit_destete_post(event_id, dict(request.form))
        if ok:
            return redirect(url_for("ver_destete"))
    return render_template("edit_destete.html", event=event)


def register_destete_routes(app):
    app.add_url_rule("/estadisticas_destete", "estadisticas_destete", estadisticas_destete, methods=["GET"])
    app.add_url_rule(
        "/destete/depurar_duplicados",
        "destete_depurar_duplicados",
        destete_depurar_duplicados,
        methods=["POST"],
    )
    app.add_url_rule(
        "/delete_destete/<int:event_id>",
        "delete_destete",
        delete_destete,
        methods=["POST"],
    )
    app.add_url_rule("/add_destete", "add_destete", add_destete, methods=["GET", "POST"])
    app.add_url_rule("/destete", "ver_destete", ver_destete, methods=["GET"])
    app.add_url_rule("/exportar_destete", "exportar_destete", exportar_destete, methods=["GET"])
    app.add_url_rule(
        "/edit_destete/<int:event_id>",
        "edit_destete",
        edit_destete,
        methods=["GET", "POST"],
    )
