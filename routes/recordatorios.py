"""
Recordatorios simples (tabla `recordatorios`) y alerta en plantillas de vencidos.

Registradas con register_recordatorios_routes(app) para conservar url_for y endpoints.
"""
from __future__ import annotations

from datetime import datetime

import psycopg2.extras
from flask import flash, redirect, render_template, request, url_for

from db.connection import db_conn


def _obtener_recordatorios_vencidos():
    """Recordatorios cuya fecha (y hora si existe) ya pasó."""
    try:
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            cur = conn.cursor()
            cur.execute("""
                SELECT id, dato, fecha, hora
                FROM recordatorios
                WHERE fecha < CURRENT_DATE
                   OR (fecha = CURRENT_DATE AND (hora IS NULL OR hora <= CURRENT_TIME))
                ORDER BY fecha DESC, hora DESC NULLS LAST
            """)
            return cur.fetchall()
    except Exception:
        return []  # Tabla quizá no existe aún


def inyectar_recordatorios_vencidos():
    """Inyecta recordatorios cuya fecha/hora ya pasó (para alerta al abrir AgriCerdos)."""
    try:
        vencidos = _obtener_recordatorios_vencidos()
        return {"recordatorios_vencidos": vencidos}
    except Exception:
        return {"recordatorios_vencidos": []}


def recordatorios():
    """Card Recordatorio: dato a recordar, fecha, hora (opcional)."""
    # tabla creada en db/migrations.py

    if request.method == "POST":
        dato = (request.form.get("dato") or "").strip()
        fecha_str = (request.form.get("fecha") or "").strip()
        hora_str = (request.form.get("hora") or "").strip() or None

        if not dato or not fecha_str:
            flash("El dato a recordar y la fecha son obligatorios.", "warning")
            return redirect(url_for("recordatorios"))

        try:
            fecha_dt = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Fecha inválida. Use formato AAAA-MM-DD.", "warning")
            return redirect(url_for("recordatorios"))

        hora_dt = None
        if hora_str:
            try:
                hora_dt = datetime.strptime(hora_str, "%H:%M").time()
            except ValueError:
                flash("Hora inválida. Use formato HH:MM.", "warning")
                return redirect(url_for("recordatorios"))

        with db_conn() as conn:
            cur = conn.cursor()
            cur.execute(
                "INSERT INTO recordatorios (dato, fecha, hora) VALUES (%s, %s, %s)",
                (dato, fecha_dt, hora_dt),
            )
        flash("Recordatorio guardado.", "success")
        return redirect(url_for("recordatorios"))

    with db_conn() as conn:
        cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
        cur.execute("""
            SELECT id, dato, fecha, hora, creado_en
            FROM recordatorios
            ORDER BY fecha DESC, hora DESC NULLS LAST
        """)
        lista = cur.fetchall()

    return render_template("recordatorios.html", recordatorios=lista)


def recordatorio_eliminar(rid):
    try:
        with db_conn() as conn:
            cur = conn.cursor()
            cur.execute("DELETE FROM recordatorios WHERE id = %s", (rid,))
    except Exception:
        pass
    flash("Recordatorio eliminado.", "info")
    return redirect(url_for("recordatorios"))


def register_recordatorios_routes(app):
    app.add_url_rule("/recordatorios", "recordatorios", recordatorios, methods=["GET", "POST"])
    app.add_url_rule(
        "/recordatorios/<int:rid>/eliminar",
        "recordatorio_eliminar",
        recordatorio_eliminar,
        methods=["POST"],
    )
    app.context_processor(inyectar_recordatorios_vencidos)
