"""Rutas HTTP del módulo Nacimientos (capa delgada: request → use_case → response)."""
from __future__ import annotations

import json
import os
import traceback
from pathlib import Path

from flask import (
    Blueprint,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)

from db.connection import get_connection
from services.nacimientos import build_nacimientos_page_context
from services.nacimientos import use_cases as nac_uc

_PROJECT_ROOT = Path(__file__).resolve().parent.parent

nacimientos_bp = Blueprint("nacimientos", __name__)


def _leer_config_parametros():
    """Lee configuración de parametros_nacimientos.json."""
    path = str(_PROJECT_ROOT / "parametros_nacimientos.json")
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f) or {}
            if "colores" not in data and any(k in data for k in ("vivos", "destetados", "peso")):
                data = {"colores": data}
            return data
        except Exception:
            return {}
    return {}


def _guardar_config_parametros(cfg):
    """Guarda configuración en parametros_nacimientos.json."""
    path = str(_PROJECT_ROOT / "parametros_nacimientos.json")
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"Error guardando parametros: {e}")


@nacimientos_bp.route("/parametros", methods=["GET", "POST"], strict_slashes=False)
@nacimientos_bp.route("/parametros/nacimientos", methods=["GET", "POST"], strict_slashes=False)
def parametros_nacimientos():
    if request.method == "POST":
        def _color(name, default):
            val = (request.form.get(name, default) or "").strip() or default
            return val if val.startswith("#") and len(val) in (4, 7) else default

        def _num(name, default, cast=float):
            v = (request.form.get(name, "") or "").strip().replace(",", ".")
            try:
                return cast(v)
            except Exception:
                return default

        colores = {}
        for metric in ("vivos", "destetados", "peso"):
            colores[metric] = {}
            for nivel in ("verde", "amarillo", "rojo"):
                colores[metric][nivel] = {
                    "bg": _color(f"{metric}_{nivel}_bg", "#ffffff"),
                    "bd": _color(f"{metric}_{nivel}_bd", "#000000"),
                    "tx": _color(f"{metric}_{nivel}_tx", "#000000"),
                }

        umbrales = {
            "vivos": {"verde": _num("u_vivos_verde", 12, int), "amarillo": _num("u_vivos_amarillo", 10, int)},
            "destetados": {
                "verde": _num("u_destetados_verde", 10, int),
                "amarillo": _num("u_destetados_amarillo", 8, int),
            },
            "peso": {
                "verde": _num("u_peso_verde", 1.30, float),
                "amarillo": _num("u_peso_amarillo", 1.00, float),
            },
            "tasa": {
                "verde": _num("u_tasa_verde", 85.0, float),
                "amarillo": _num("u_tasa_amarillo", 78.0, float),
            },
        }

        cfg = _leer_config_parametros()
        cfg["colores"] = colores
        cfg["umbrales"] = umbrales
        _guardar_config_parametros(cfg)

        try:
            flash("Parámetros guardados correctamente.", "success")
        except Exception:
            pass

        return redirect(url_for("nacimientos.parametros_nacimientos"))

    cfg = _leer_config_parametros()
    return render_template(
        "parametros_nacimientos.html",
        colores=cfg.get("colores"),
        umbrales=cfg.get("umbrales"),
    )


@nacimientos_bp.route("/nacimientos", methods=["GET"])
def nacimientos():
    try:
        result = build_nacimientos_page_context(
            get_connection=get_connection,
            request_args=request.args,
            db_path_display=current_app.config.get("PG_DISPLAY", "PostgreSQL"),
            perfil_granja=current_app.config.get("PERFIL_GRANJA"),
            parametros_json_path=str(_PROJECT_ROOT / "parametros_nacimientos.json"),
        )
        if result.error_text:
            return result.error_text, result.error_status
        return render_template("nacimientos.html", **result.context)
    except Exception:
        if current_app.config.get("EXPOSE_INTERNAL_ERRORS"):
            return f"<pre>{traceback.format_exc()}</pre>", 500
        return (
            "<h1>Error interno</h1><p>No se pudo cargar nacimientos. Revisá los logs del servidor.</p>",
            500,
        )


@nacimientos_bp.route("/nacimientos/conflicto-intervalo/ignorar", methods=["POST"])
def nacimientos_conflicto_intervalo_ignorar():
    id_a = (request.form.get("id_anterior") or "").strip()
    id_b = (request.form.get("id_siguiente") or "").strip()
    if not id_a or not id_b:
        flash("⚠️ No se pudo ignorar el aviso: faltan identificadores de los eventos.", "warning")
        return redirect(url_for("nacimientos.nacimientos"))
    for msg, cat in nac_uc.run_conflicto_intervalo_ignorar(id_a, id_b):
        flash(msg, cat)
    return redirect(url_for("nacimientos.nacimientos"))


@nacimientos_bp.route("/nacimientos/nuevo", methods=["GET", "POST"])
def nacimientos_nuevo():
    if request.method == "POST":
        conn = None
        try:
            conn = get_connection()
            form_lists = {
                "fecha[]": request.form.getlist("fecha[]"),
                "madre[]": request.form.getlist("madre[]"),
                "padrillo[]": request.form.getlist("padrillo[]"),
                "nacidos_vivos[]": request.form.getlist("nacidos_vivos[]"),
                "destetados[]": request.form.getlist("destetados[]"),
                "peso_camada[]": request.form.getlist("peso_camada[]"),
                "momias[]": request.form.getlist("momias[]"),
                "nacidos_muertos[]": request.form.getlist("nacidos_muertos[]"),
                "observaciones[]": request.form.getlist("observaciones[]"),
                "ced[]": request.form.getlist("ced[]"),
                "rec[]": request.form.getlist("rec[]"),
                "muertos_postparto[]": request.form.getlist("muertos_postparto[]"),
                "ced_post_parto[]": request.form.getlist("ced_post_parto[]"),
            }
            out = nac_uc.run_nacimientos_nuevo_post(
                conn,
                form_lists,
                form_flat=dict(request.form),
            )
        finally:
            if conn:
                try:
                    conn.close()
                except Exception:
                    pass
        for msg, cat in out.get("flashes", []):
            flash(msg, cat)
        if out.get("kind") == "redirect_list":
            return redirect(url_for("nacimientos.nacimientos"))
        if out.get("kind") == "render_nuevo":
            return render_template(
                "nacimientos_nuevo.html",
                ia_pendientes=out.get("ia_pendientes") or [],
                repop_form_lists=out.get("form_lists"),
                ia_modal_abierto=True,
            )
        return redirect(url_for("nacimientos.nacimientos_nuevo"))

    return render_template(
        "nacimientos_nuevo.html",
        ia_pendientes=[],
        repop_form_lists=None,
        ia_modal_abierto=False,
    )


@nacimientos_bp.route("/nacimientos/eliminar/<id>", methods=["POST"])
def nacimientos_eliminar(id):
    conn = None
    try:
        conn = get_connection()
        for msg, cat in nac_uc.run_nacimientos_eliminar(conn, str(id)):
            flash(msg, cat)
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass
    return redirect(url_for("nacimientos.nacimientos"))


@nacimientos_bp.route("/nacimientos/editar/<id>", methods=["GET", "POST"])
def nacimientos_editar(id):
    conn = None
    try:
        conn = get_connection()
        if request.method == "POST":
            form = dict(request.form)
            out = nac_uc.run_nacimientos_editar_post(conn, str(id), form)
            for msg, cat in out.get("flashes", []):
                flash(msg, cat)
            if out.get("kind") == "render_editar":
                return render_template(
                    "nacimientos_editar.html",
                    evento=out.get("evento"),
                    ia_pendientes=out.get("ia_pendientes") or [],
                    ia_modal_abierto=True,
                )
            if out.get("kind") == "redirect_list":
                if out.get("scroll_to"):
                    return redirect(url_for("nacimientos.nacimientos", scroll_to=out["scroll_to"]))
                return redirect(url_for("nacimientos.nacimientos"))
            return redirect(url_for("nacimientos.nacimientos_editar", id=id))

        evento, flashes = nac_uc.run_nacimientos_editar_get(conn, str(id))
        for msg, cat in flashes:
            flash(msg, cat)
        if evento is None:
            return redirect(url_for("nacimientos.nacimientos"))
        return render_template("nacimientos_editar.html", evento=evento)
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


@nacimientos_bp.route("/estadisticas_nacimientos")
def estadisticas_nacimientos():
    conn = None
    try:
        conn = get_connection()
        ctx, err = nac_uc.build_estadisticas_nacimientos_context(conn)
        if err is not None:
            return err[0], err[1]
        return render_template("estadisticas_nacimientos.html", **ctx)
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


@nacimientos_bp.route("/estadisticas_nacimientos_dinamicas")
def estadisticas_nacimientos_dinamicas():
    conn = None
    try:
        conn = get_connection()
        out = nac_uc.build_estadisticas_nacimientos_dinamicas_context(conn, request.args)
        if isinstance(out, tuple):
            return out[0], out[1]
        return render_template("estadisticas_dinamicas.html", **out)
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass


@nacimientos_bp.route("/nacimientos/informe_pdf", methods=["GET"])
def nacimientos_informe_pdf():
    import os
    from shutil import which

    import pdfkit
    from datetime import datetime

    def _pdfkit_config():
        forced = current_app.config.get("WKHTMLTOPDF_PATH")
        candidates = [
            forced,
            r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe",
            r"C:\Program Files (x86)\wkhtmltopdf\bin\wkhtmltopdf.exe",
            which("wkhtmltopdf"),
        ]
        for c in candidates:
            if c and os.path.exists(str(c)):
                return pdfkit.configuration(wkhtmltopdf=str(c))
        raise RuntimeError("wkhtmltopdf no encontrado. Define app.config['WKHTMLTOPDF_PATH'].")

    semana = request.args.get("semana", type=int)
    anio = request.args.get("anio", type=int) or datetime.now().year
    dl = request.args.get("dl")

    conn = None
    err_t: tuple[str, int] | None = None
    data: dict = {}
    try:
        conn = get_connection()
        err_t, data = nac_uc.build_informe_pdf_template_context(conn, semana, anio)
    except Exception as e:
        return f"❌ Error leyendo tabla 'nacimientos': {e}", 500
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass

    if err_t is not None:
        return err_t[0], err_t[1]

    if semana and dl:
        html = render_template(
            "nacimientos_informe_pdf.html",
            pdf=True,
            mostrar_form=False,
            **data,
        )
        static_prefix = url_for("static", filename="")
        static_dir = current_app.static_folder
        static_dir_url = "file:///" + static_dir.replace("\\", "/")
        html = (
            html.replace('href="' + static_prefix, 'href="' + static_dir_url + "/")
            .replace("href='" + static_prefix, "href='" + static_dir_url + "/")
            .replace('src="' + static_prefix, 'src="' + static_dir_url + "/")
            .replace("src='" + static_prefix, "src='" + static_dir_url + "/")
        )
        options = {
            "page-size": "A4",
            "orientation": "Landscape",
            "margin-top": "8mm",
            "margin-right": "8mm",
            "margin-bottom": "8mm",
            "margin-left": "8mm",
            "encoding": "UTF-8",
            "enable-local-file-access": None,
            "disable-smart-shrinking": "",
            "print-media-type": "",
            "zoom": "1.00",
        }
        cfg = _pdfkit_config()
        pdf_bytes = pdfkit.from_string(html, False, options=options, configuration=cfg)
        fname = f"Informe_Nacimientos_Semana_{semana}_{anio}.pdf"
        resp = make_response(pdf_bytes)
        resp.headers["Content-Type"] = "application/pdf"
        resp.headers["Content-Disposition"] = f"attachment; filename={fname}"
        return resp

    return render_template(
        "nacimientos_informe_pdf.html",
        pdf=False,
        mostrar_form=True,
        **data,
    )
