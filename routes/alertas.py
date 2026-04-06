"""
Programación y ejecución de alertas (WhatsApp).

Rutas registradas sobre ``gestion_bp`` para conservar endpoints y ``url_for('gestion.*')``.
Persistencia en ``repositories.alertas_repository``; envío vía ``utils.alertas_pg`` + WhatsApp.
"""
from __future__ import annotations

from datetime import datetime as dt_hora

from flask import flash, jsonify, redirect, render_template, request, url_for

from db.connection import db_conn
from repositories import alertas_repository as alertas_repo
from routes.gestion_blueprint import gestion_bp


def _parse_hora_envio(s):
    v = (s or "").strip()
    if not v:
        return None
    for fmt in ("%H:%M", "%H:%M:%S"):
        try:
            return dt_hora.strptime(v[:8], fmt).time()
        except ValueError:
            continue
    return None


def _parse_fecha_fija(s):
    if not (s or "").strip():
        return None
    try:
        return dt_hora.strptime(s.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _dias_int(s):
    try:
        return int(float(str(s or "0").replace(",", ".").strip()))
    except ValueError:
        return 0


def _fila_valida(modo, a, m, tabla_o, cf, ce, ff):
    if not a or not m:
        return False
    if (modo or "tabla") == "fecha_fija":
        return ff is not None
    return bool(tabla_o and cf and ce)


@gestion_bp.route("/alertas", methods=["GET", "POST"])
@gestion_bp.route("/programar_alertas", methods=["GET", "POST"])
def configurar_alertas():
    """
    Pantalla para configurar:
      - Número de WhatsApp
      - Lista de alertas (alta / baja / modificación)

    Tablas usadas (PostgreSQL):
      - config_alertas(id INTEGER PK CHECK (id = 1), numero_whatsapp TEXT)
      - alertas(id SERIAL PK, alerta TEXT, descripcion TEXT, ...)
    """
    with db_conn() as conn:
        alertas_repo.ensure_config_alertas_row(conn)

    if request.method == "POST":
        numero_whatsapp = (request.form.get("numero_whatsapp") or "").strip()

        with db_conn() as conn:
            if (request.form.get("agregar_alerta_rapida") or "").strip() == "1":
                tipo = (request.form.get("qr_tipo") or "").strip()
                qdesc = (request.form.get("qr_descripcion") or "").strip()
                qfecha = _parse_fecha_fija(request.form.get("qr_fecha") or "")
                qhora = _parse_hora_envio(request.form.get("qr_hora") or "")
                qobs = (request.form.get("qr_observaciones") or "").strip()
                qmsg = (request.form.get("qr_mensaje") or "").strip()
                qnum = (request.form.get("qr_numero") or "").strip()
                if not tipo:
                    flash("Indicá el tipo de alerta (nombre corto).", "warning")
                    return redirect(url_for("gestion.configurar_alertas"))
                if qfecha is None:
                    flash("Elegí una fecha válida para la nueva alerta.", "warning")
                    return redirect(url_for("gestion.configurar_alertas"))
                if not qmsg:
                    qmsg = "Recordatorio {fecha}: " + (qdesc or tipo)
                er = qdesc or tipo
                alertas_repo.insert_alerta_fecha_fija(
                    conn, tipo, qdesc, qfecha, qhora, qmsg, er, qobs, qnum or None
                )
                flash(
                    "Alerta nueva guardada (modo fecha fija). Podés editarla en la tabla si hace falta.",
                    "success",
                )
                return redirect(url_for("gestion.configurar_alertas"))

            alertas_repo.update_numero_whatsapp(conn, numero_whatsapp)

            existentes = alertas_repo.fetch_alertas_ordered(conn)
            n_existentes = len(existentes)

            lista_alerta = request.form.getlist("alerta")
            lista_descripcion = request.form.getlist("descripcion")
            lista_modo = request.form.getlist("modo")
            lista_tabla = request.form.getlist("tabla_origen")
            lista_col_fecha = request.form.getlist("columna_fecha")
            lista_col_etiq = request.form.getlist("columna_etiqueta")
            lista_etiq_rec = request.form.getlist("etiqueta_recordatorio")
            lista_fecha_fija = request.form.getlist("fecha_fija")
            lista_dias_antes = request.form.getlist("dias_antes")
            lista_hora_envio = request.form.getlist("hora_envio")
            lista_mensaje = request.form.getlist("mensaje")
            lista_observaciones = request.form.getlist("observaciones")
            lista_wa_fila = request.form.getlist("numero_whatsapp_alerta")

            total_filas = min(
                len(lista_alerta),
                len(lista_descripcion),
                len(lista_modo),
                len(lista_tabla),
                len(lista_col_fecha),
                len(lista_col_etiq),
                len(lista_etiq_rec),
                len(lista_fecha_fija),
                len(lista_dias_antes),
                len(lista_hora_envio),
                len(lista_mensaje),
                len(lista_observaciones),
                len(lista_wa_fila),
            )

            for i in range(min(n_existentes, total_filas)):
                a = (lista_alerta[i] or "").strip()
                d = (lista_descripcion[i] or "").strip()
                modo = (lista_modo[i] or "tabla").strip().lower()
                if modo not in ("tabla", "fecha_fija"):
                    modo = "tabla"
                t_orig = (lista_tabla[i] or "").strip()
                cf = (lista_col_fecha[i] or "").strip()
                ce = (lista_col_etiq[i] or "").strip()
                er = (
                    (lista_etiq_rec[i] or "").strip()
                    if i < len(lista_etiq_rec)
                    else ""
                )
                ff = _parse_fecha_fija(
                    lista_fecha_fija[i] if i < len(lista_fecha_fija) else ""
                )
                da = lista_dias_antes[i] if i < len(lista_dias_antes) else "0"
                he = (lista_hora_envio[i] or "").strip() if i < len(lista_hora_envio) else ""
                m = (lista_mensaje[i] or "").strip()
                obs = (
                    (lista_observaciones[i] or "").strip()
                    if i < len(lista_observaciones)
                    else ""
                )
                nwa = (lista_wa_fila[i] or "").strip() if i < len(lista_wa_fila) else ""
                eliminar = f"eliminar_{i}" in request.form
                alerta_id = existentes[i]["id"]

                if eliminar or not _fila_valida(modo, a, m, t_orig, cf, ce, ff):
                    alertas_repo.delete_alerta_by_id(conn, alerta_id)
                else:
                    dias_int = _dias_int(da)
                    hora_t = _parse_hora_envio(he)
                    hoja_legacy = t_orig if modo == "tabla" else ""
                    alertas_repo.update_alerta_by_id(
                        conn,
                        (
                            a,
                            d,
                            modo,
                            t_orig if modo == "tabla" else "",
                            cf if modo == "tabla" else "",
                            ce if modo == "tabla" else "",
                            ff if modo == "fecha_fija" else None,
                            dias_int,
                            hora_t,
                            m,
                            hoja_legacy,
                            er if modo == "fecha_fija" else "",
                            obs,
                            nwa or None,
                            alerta_id,
                        ),
                    )

            if total_filas > n_existentes:
                idx = n_existentes
                a = (lista_alerta[idx] or "").strip()
                d = (lista_descripcion[idx] or "").strip()
                modo = (lista_modo[idx] or "tabla").strip().lower()
                if modo not in ("tabla", "fecha_fija"):
                    modo = "tabla"
                t_orig = (lista_tabla[idx] or "").strip()
                cf = (lista_col_fecha[idx] or "").strip()
                ce = (lista_col_etiq[idx] or "").strip()
                er = (
                    (lista_etiq_rec[idx] or "").strip()
                    if idx < len(lista_etiq_rec)
                    else ""
                )
                ff = _parse_fecha_fija(
                    lista_fecha_fija[idx] if idx < len(lista_fecha_fija) else ""
                )
                da = lista_dias_antes[idx] if idx < len(lista_dias_antes) else "0"
                he = (
                    (lista_hora_envio[idx] or "").strip()
                    if idx < len(lista_hora_envio)
                    else ""
                )
                m = (lista_mensaje[idx] or "").strip()
                obs = (
                    (lista_observaciones[idx] or "").strip()
                    if idx < len(lista_observaciones)
                    else ""
                )
                nwa = (
                    (lista_wa_fila[idx] or "").strip()
                    if idx < len(lista_wa_fila)
                    else ""
                )
                if _fila_valida(modo, a, m, t_orig, cf, ce, ff):
                    dias_int = _dias_int(da)
                    hora_t = _parse_hora_envio(he)
                    hoja_legacy = t_orig if modo == "tabla" else ""
                    alertas_repo.insert_alerta_full(
                        conn,
                        (
                            a,
                            d,
                            modo,
                            t_orig if modo == "tabla" else "",
                            cf if modo == "tabla" else "",
                            ce if modo == "tabla" else "",
                            ff if modo == "fecha_fija" else None,
                            dias_int,
                            hora_t,
                            m,
                            hoja_legacy,
                            er if modo == "fecha_fija" else "",
                            obs,
                            nwa or None,
                        ),
                    )

        flash("Alertas guardadas correctamente.", "success")
        return redirect(url_for("gestion.configurar_alertas"))

    from utils.alertas_pg import meta_tablas_para_ui

    with db_conn() as conn:
        numero_actual = alertas_repo.fetch_numero_whatsapp(conn)
        alertas = alertas_repo.fetch_alertas_ordered(conn)
        tablas_meta = meta_tablas_para_ui(conn)

    return render_template(
        "alertas.html",
        numero_actual=numero_actual,
        alertas=alertas,
        tablas_meta=tablas_meta,
    )


@gestion_bp.route("/alertas/ejecutar", methods=["POST"])
def alertas_whatsapp_ejecutar():
    from utils.alertas_pg import ejecutar_alertas_desde_db
    from utils.whatsapp_selenium_envio import enviar_whatsapp_selenium

    with db_conn() as conn:
        stats = ejecutar_alertas_desde_db(conn, enviar_whatsapp_selenium, "")
    flash(
        (
            f"Alertas WhatsApp: enviados {stats['enviados']}, "
            f"omitidos {stats['omitidos']}, errores {stats['errores']}."
        ),
        "success" if stats["errores"] == 0 else "warning",
    )
    return redirect(url_for("gestion.configurar_alertas"))


@gestion_bp.route("/alertas/vista_previa")
def alertas_vista_previa():
    from datetime import datetime as dt_parse

    from utils.alertas_pg import vista_previa_filas

    tk = (request.args.get("tabla_origen") or "").strip()
    cf = (request.args.get("columna_fecha") or "").strip()
    ce = (request.args.get("columna_etiqueta") or "").strip()
    fd_raw = (request.args.get("fecha_desde") or "").strip()
    fh_raw = (request.args.get("fecha_hasta") or "").strip()
    dfd = dfh = None
    try:
        if fd_raw:
            dfd = dt_parse.strptime(fd_raw[:10], "%Y-%m-%d").date()
        if fh_raw:
            dfh = dt_parse.strptime(fh_raw[:10], "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"ok": False, "error": "Fechas inválidas (usar AAAA-MM-DD)."}), 400

    with db_conn() as conn:
        rows, err = vista_previa_filas(conn, tk, cf, ce, dfd, dfh, limit=60)
    if err:
        return jsonify({"ok": False, "error": err}), 400
    return jsonify({"ok": True, "filas": rows})
