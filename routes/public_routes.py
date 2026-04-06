# -*- coding: utf-8 -*-
"""
Blueprint público de AgriCerdos - SOLO LECTURA
Acceso mediante token en URL. Sin formularios ni escritura.
Compatible con Cloudflare Tunnel para compartir por WhatsApp.
"""
from flask import Blueprint, request, render_template, abort, current_app
import pandas as pd

from db.connection import db_conn

public_bp = Blueprint("public", __name__, url_prefix="/publico")


def _get_chart_data_nacimientos():
    """Datos semanales de nacidos y destetados (últimas 12 semanas)."""
    try:
        with db_conn() as conn:
            df = pd.read_sql_query(
                "SELECT fecha, nacidos_vivos, destetados FROM nacimientos WHERE fecha IS NOT NULL",
                conn,
            )
    except Exception:
        return {"nacidos_semana": [], "destetados_semana": [], "nacidos_7d": 0}

    if df.empty:
        return {"nacidos_semana": [], "destetados_semana": [], "nacidos_7d": 0}

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df = df.dropna(subset=["fecha"])
    df["nacidos_vivos"] = pd.to_numeric(df.get("nacidos_vivos", 0), errors="coerce").fillna(0)
    df["destetados"] = pd.to_numeric(df.get("destetados", 0), errors="coerce").fillna(0)

    df["semana"] = df["fecha"].dt.to_period("W").apply(lambda r: r.start_time)
    nac = df.groupby("semana")["nacidos_vivos"].sum().sort_index().tail(12)
    dest = df[df["destetados"] > 0].groupby("semana")["destetados"].sum().sort_index().tail(12)

    nacidos_semana = [{"label": t.strftime("%d/%m"), "valor": int(v)} for t, v in nac.items()]
    destetados_semana = [{"label": t.strftime("%d/%m"), "valor": int(v)} for t, v in dest.items()]

    fmax = df["fecha"].max()
    nacidos_7d = int(df[(df["fecha"] >= fmax - pd.Timedelta(days=7)) & (df["fecha"] <= fmax)]["nacidos_vivos"].sum())

    return {
        "nacidos_semana": nacidos_semana,
        "destetados_semana": destetados_semana,
        "nacidos_7d": nacidos_7d,
    }


def validate_public_token():
    """
    Valida el token de acceso público.
    Debe pasarse como ?token=XXX en la URL.
    Si no coincide con la configuración → abort(403).
    """
    if request.method != "GET":
        abort(405)
    token = request.args.get("token", "").strip()
    expected = current_app.config.get("PUBLIC_TOKEN", "")
    if not expected or token != expected:
        abort(403)


def _build_ctx():
    try:
        get_indicadores = current_app.config.get("GET_INDICADORES")
        return get_indicadores() if get_indicadores else {}
    except Exception as e:
        return {"error_indicadores": str(e)}


@public_bp.route("/", methods=["GET"])
@public_bp.route("/dashboard", methods=["GET"])
def dashboard():
    """Dashboard público con indicadores principales."""
    validate_public_token()
    ctx = _build_ctx()
    ctx.update(_get_chart_data_nacimientos())
    token = request.args.get("token", "")
    return render_template(
        "public/dashboard_public.html",
        **ctx,
        _token=token,
    )


@public_bp.route("/nacimientos", methods=["GET"])
def nacimientos():
    """Vista pública de nacimientos - solo lectura."""
    validate_public_token()
    ctx = _build_ctx()
    token = request.args.get("token", "")
    return render_template(
        "public/nacimientos_public.html",
        **ctx,
        _token=token,
    )


@public_bp.route("/inseminaciones", methods=["GET"])
def inseminaciones():
    """Vista pública de inseminaciones - solo lectura."""
    validate_public_token()
    ctx = _build_ctx()
    token = request.args.get("token", "")
    return render_template(
        "public/inseminaciones_public.html",
        **ctx,
        _token=token,
    )


@public_bp.route("/terminacion", methods=["GET"])
def terminacion():
    """Vista pública de terminación - solo lectura."""
    validate_public_token()
    ctx = _build_ctx()
    token = request.args.get("token", "")
    return render_template(
        "public/terminacion_public.html",
        **ctx,
        _token=token,
    )


@public_bp.errorhandler(403)
def forbidden(e):
    """Página limpia para token inválido."""
    return (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Acceso denegado</title>'
        '<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">'
        '</head><body class="bg-dark text-light d-flex align-items-center justify-content-center min-vh-100">'
        '<div class="text-center p-4">'
        '<h1 class="display-6 mb-3">Acceso denegado</h1>'
        '<p class="text-muted">El enlace no es válido o ha expirado.</p>'
        '</div></body></html>',
        403,
    )


@public_bp.errorhandler(405)
def method_not_allowed(e):
    """Solo GET permitido."""
    return (
        '<!DOCTYPE html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Método no permitido</title>'
        '<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">'
        '</head><body class="bg-dark text-light d-flex align-items-center justify-content-center min-vh-100">'
        '<div class="text-center p-4">'
        '<h1 class="display-6 mb-3">Método no permitido</h1>'
        '<p class="text-muted">Esta ruta solo acepta GET.</p>'
        '</div></body></html>',
        405,
    )
