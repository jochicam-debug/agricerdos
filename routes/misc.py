"""
Rutas varias: IA, utilidades locales.

``/abrir_calculadora``: diagnóstico de escritorio (subprocess); ver ``utils.diagnostics``.
``/actualizar_padrillos``: batch de negocio (servicio repro); tabla IA vía ``read_inseminacion_dataframe``.
"""
import logging

from flask import Blueprint, flash, redirect, render_template, request, url_for

from db.connection import db_conn
from routes.ia import call_routes_first, classify
from services.repro.padrillos_batch import actualizar_padrillos_desde_inseminacion
from utils.diagnostics import abort_diagnostics_if_disabled

logger = logging.getLogger(__name__)

misc_bp = Blueprint("misc", __name__)


@misc_bp.route("/abrir_calculadora")
def abrir_calculadora():
    """
    Ruta diagnóstica / estación de trabajo local.

    Abre la calculadora del SO mediante subprocess; deshabilitada salvo
    ``ENABLE_DIAGNOSTIC_ROUTES=1`` (404 en producción típica).
    """
    abort_diagnostics_if_disabled()
    import subprocess
    import sys

    plat = sys.platform
    msg_fail = "No se pudo abrir la calculadora en este sistema operativo."
    try:
        if plat == "win32":
            subprocess.Popen(["calc.exe"])
        elif plat == "darwin":
            subprocess.Popen(["open", "-a", "Calculator"])
        elif plat.startswith("linux"):
            last_err = None
            launched = False
            for cmd in (["gnome-calculator"], ["kcalc"]):
                try:
                    subprocess.Popen(cmd)
                    launched = True
                    break
                except OSError as e:
                    last_err = e
            if not launched:
                raise last_err if last_err else OSError("gnome-calculator ni kcalc")
        else:
            flash(msg_fail, "warning")
            return redirect(url_for("dash.index"))
    except Exception as e:
        logger.warning("Error al abrir calculadora (%s): %s", plat, e)
        flash(msg_fail, "warning")
    return redirect(url_for("dash.index"))


@misc_bp.route("/actualizar_padrillos")
def actualizar_padrillos():
    try:
        with db_conn() as conn:
            actualizados = actualizar_padrillos_desde_inseminacion(conn)
        flash(
            "✅ Padrillos actualizados correctamente desde inseminación. Registros modificados: %s."
            % actualizados,
            "success",
        )
        return redirect(url_for("nacimientos.nacimientos"))

    except Exception as e:
        try:
            flash("❌ Error al actualizar padrillos: %s" % str(e), "danger")
        except Exception:
            pass
        return redirect(url_for("nacimientos.nacimientos"))


@misc_bp.route("/ia", methods=["GET", "POST"])
def ia_view():
    pregunta = ""
    respuesta = None

    if request.method == "POST":
        pregunta = (request.form.get("pregunta") or "").strip()
        if not pregunta:
            flash("Escribí una pregunta.", "warning")
            return render_template("ia.html", pregunta="", respuesta=None)

        parsed = classify(pregunta)
        if parsed.get("stage") == "help":
            respuesta = parsed.get("respuesta") or ""
        else:
            resultado = call_routes_first(parsed.get("stage") or "nacimientos", parsed)
            if resultado is not None:
                respuesta = str(resultado)
            else:
                respuesta = (
                    "No encontré datos para esa consulta. Probá ser más específico."
                )

    return render_template("ia.html", pregunta=pregunta, respuesta=respuesta)
