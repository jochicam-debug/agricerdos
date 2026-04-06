"""Rutas de inicio: /, /index, /dashboard."""
from flask import Blueprint, current_app, redirect, render_template, request, url_for

from db.connection import get_connection
from services.dashboard_service import (
    MAX_DIAS_TERMINACION,
    get_capones_listos,
    get_kpis,
    get_madres_inactivas,
    get_ventas_mes,
)

dash_bp = Blueprint("dash", __name__)


@dash_bp.route("/")
def root():
    return redirect(url_for("dash.dashboard"))


@dash_bp.route("/index")
def index():
    return redirect(url_for("dash.dashboard"))


@dash_bp.route("/dashboard")
def dashboard():
    endpoints = set(current_app.view_functions.keys())
    rango = request.args.get("rango", default=20, type=int)
    rango = max(1, min(rango, MAX_DIAS_TERMINACION))

    alertas_sanitarias = []
    alertas_alimentacion = []
    alertas_rendimiento = []
    alertas_gestion = []

    conn = get_connection()
    try:
        kpis = get_kpis(conn)
        ventas = get_ventas_mes(conn)
        alertas_venta = get_capones_listos(conn, rango)
        alertas_madres = get_madres_inactivas(conn)
    finally:
        conn.close()

    total_alertas = (
        len(alertas_sanitarias)
        + len(alertas_alimentacion)
        + len(alertas_rendimiento)
        + len(alertas_gestion)
        + len(alertas_madres)
    )

    return render_template(
        "dashboard.html",
        endpoints=endpoints,
        alertas_venta=alertas_venta,
        alertas_madres=alertas_madres,
        alertas_sanitarias=alertas_sanitarias,
        alertas_alimentacion=alertas_alimentacion,
        alertas_rendimiento=alertas_rendimiento,
        alertas_gestion=alertas_gestion,
        rango=rango,
        ventas_animales_mes=ventas["ventas_animales_mes"],
        kg_vendidos_mes=round(ventas["kg_vendidos_mes"], 2),
        precio_promedio_kg_mes=round(ventas["precio_promedio_kg_mes"], 2),
        facturacion_mes=round(ventas["facturacion_mes"], 2),
        kpi_madres=kpis["kpi_madres"],
        kpi_capones_engorde=kpis["kpi_capones_engorde"],
        kpi_destetados_mes=kpis["kpi_destetados_mes"],
        kpi_inseminaciones_mes=kpis["kpi_inseminaciones_mes"],
        total_alertas=total_alertas,
    )
