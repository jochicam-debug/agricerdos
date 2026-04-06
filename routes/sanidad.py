"""
Rutas y context processor del módulo Sanidad.

Registrado con `register_sanidad_routes(app)` para conservar endpoints
(`url_for('sanidad_index')`, etc.).
"""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime, timedelta

import psycopg2.extras
from flask import flash, has_request_context, redirect, render_template, request, url_for

from db.connection import db_conn
from helpers.alertas import _alertas_analisis, _retiros_activos
from utils.auth import current_farm_id

logger = logging.getLogger("agricerdos")


# ---------------- SANIDAD ----------------
def _sanidad_effective_farm_id():
    """Granja para Sanidad: sesión si hay login; si no, 1 (uso local / monocriadero)."""
    fid = current_farm_id()
    return int(fid) if fid is not None else 1


def _sanidad_crear_tablas(conn):
    # tablas sanidad_* creadas en db/migrations.py
    pass


def _sanidad_seed_analisis_defaults(conn, farm_id):
    cur = conn.cursor()
    cur.execute(
        "SELECT COUNT(*) AS c FROM sanidad_plan_analisis WHERE farm_id = %s",
        (farm_id,),
    )
    row = cur.fetchone()
    n = row["c"] if isinstance(row, dict) else row[0]
    if n and int(n) > 0:
        return
    seeds = [
        ("brucelosis", "madres+padrillos", 365, "Obligatorio SENASA"),
        ("aujeszky", "madres+padrillos", 365, "Obligatorio SENASA"),
        ("prrs", "todos", 180, "Recomendado"),
    ]
    for tipo, etapa, freq, obs in seeds:
        cur.execute(
            """
            INSERT INTO sanidad_plan_analisis (
                farm_id, tipo_analisis, frecuencia_dias, etapa, observaciones
            ) VALUES (%s, %s, %s, %s, %s)
            """,
            (farm_id, tipo, freq, etapa, obs),
        )


def _sanidad_chart_eventos_60d(eventos):
    cut = date.today() - timedelta(days=60)
    by_tipo = defaultdict(int)
    for e in eventos:
        fe = e.get("fecha")
        if isinstance(fe, datetime):
            fe = fe.date()
        if fe is None or fe < cut:
            continue
        by_tipo[e.get("tipo") or "—"] += 1
    labels = sorted(by_tipo.keys(), key=lambda x: x.lower())
    values = [by_tipo[k] for k in labels]
    return labels, values


def _sanidad_dashboard_empty():
    """Valores por defecto si falla la lectura SQL de la tarjeta Sanidad."""
    return {
        "retiros_count": 0,
        "retiros_animales": 0,
        "vencidos_count": 0,
        "proximos_count": 0,
        "vac_plan_count": 0,
        "ultimo": None,
        "ultimo_text": "",
        "brucelosis_venc": [],
        "aujeszky_venc": [],
        "brucelosis_prox": [],
        "aujeszky_prox": [],
        "senasa_venc_str": "",
        "senasa_prox_str": "",
        "border_red": False,
        "border_yellow": False,
        "all_clear": True,
    }


def _sanidad_dashboard_summary(farm_id):
    """Datos para la tarjeta del dashboard (sin depender de rutas del blueprint)."""
    try:
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            _sanidad_crear_tablas(conn)
            _sanidad_seed_analisis_defaults(conn, farm_id)
            cur = conn.cursor()
            cur.execute(
                """
                SELECT * FROM sanidad_eventos
                WHERE farm_id = %s
                ORDER BY fecha DESC, id DESC
                """,
                (farm_id,),
            )
            eventos = [dict(r) for r in cur.fetchall()]
            cur.execute(
                """
                SELECT p.*, v.nombre_vacuna
                FROM sanidad_plan_vacunacion p
                JOIN sanidad_vacunaciones v ON v.id = p.vacunacion_id
                WHERE p.farm_id = %s AND p.completada = FALSE
                  AND p.fecha_programada <= %s
                ORDER BY p.fecha_programada ASC
                """,
                (farm_id, date.today() + timedelta(days=14)),
            )
            plan_prox = cur.fetchall()
            cur.execute(
                "SELECT * FROM sanidad_analisis WHERE farm_id = %s ORDER BY id DESC",
                (farm_id,),
            )
            analisis = [dict(r) for r in cur.fetchall()]
    except Exception as e:
        logger.warning("Sanidad dashboard summary: %s", e)
        return None

    retiros = _retiros_activos(eventos)
    vencidos, proximos = _alertas_analisis(analisis)
    n_vac_plan = len(plan_prox)
    ultimo = eventos[0] if eventos else None

    def _sum_animales(evts):
        return sum(int(x.get("cantidad_animales") or 0) for x in evts)

    n_retiros_anim = _sum_animales(retiros)
    bruc_v = [a for a in vencidos if str(a.get("tipo_analisis", "")).lower() == "brucelosis"]
    auj_v = [a for a in vencidos if str(a.get("tipo_analisis", "")).lower() == "aujeszky"]
    bruc_p = [a for a in proximos if str(a.get("tipo_analisis", "")).lower() == "brucelosis"]
    auj_p = [a for a in proximos if str(a.get("tipo_analisis", "")).lower() == "aujeszky"]

    red = len(retiros) > 0 or len(vencidos) > 0
    yellow = (not red) and len(proximos) > 0

    _tipo_ev = {
        "vacunacion": "Vacunación",
        "tratamiento": "Tratamiento",
        "diagnostico": "Diagnóstico",
        "muerte": "Muerte",
        "bioseguridad": "Bioseguridad",
    }
    ultimo_text = ""
    if ultimo:
        feu = ultimo.get("fecha")
        if isinstance(feu, datetime):
            feu = feu.date()
        fts = feu.strftime("%d/%m/%Y") if feu else "—"
        ultimo_text = "{} · {} · {}".format(
            fts,
            _tipo_ev.get(ultimo.get("tipo"), ultimo.get("tipo") or "—"),
            ultimo.get("etapa") or "—",
        )

    senasa_venc_parts = []
    if bruc_v:
        senasa_venc_parts.append("Brucelosis")
    if auj_v:
        senasa_venc_parts.append("Aujeszky")
    senasa_venc_str = ", ".join(senasa_venc_parts)

    senasa_prox_parts = []
    if bruc_p:
        senasa_prox_parts.append("Brucelosis")
    if auj_p:
        senasa_prox_parts.append("Aujeszky")
    senasa_prox_str = ", ".join(senasa_prox_parts)

    all_clear = (
        len(retiros) == 0
        and len(vencidos) == 0
        and len(proximos) == 0
        and n_vac_plan == 0
    )

    return {
        "retiros_count": len(retiros),
        "retiros_animales": n_retiros_anim,
        "vencidos_count": len(vencidos),
        "proximos_count": len(proximos),
        "vac_plan_count": n_vac_plan,
        "ultimo": ultimo,
        "ultimo_text": ultimo_text,
        "brucelosis_venc": bruc_v,
        "aujeszky_venc": auj_v,
        "brucelosis_prox": bruc_p,
        "aujeszky_prox": auj_p,
        "senasa_venc_str": senasa_venc_str,
        "senasa_prox_str": senasa_prox_str,
        "border_red": red,
        "border_yellow": yellow,
        "all_clear": all_clear,
    }


def _inject_sanidad_dashboard():
    try:
        if not has_request_context() or request.endpoint != "dash.dashboard":
            return {"sanidad_dash": None}
        fid = _sanidad_effective_farm_id()
        summ = _sanidad_dashboard_summary(fid)
        return {"sanidad_dash": summ if summ is not None else _sanidad_dashboard_empty()}
    except Exception:
        return {"sanidad_dash": _sanidad_dashboard_empty()}


def sanidad_index():
    farm_id = _sanidad_effective_farm_id()
    today = date.today()
    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM sanidad_eventos
            WHERE farm_id = %s
            ORDER BY fecha DESC, id DESC
            """,
            (farm_id,),
        )
        eventos = [dict(r) for r in cur.fetchall()]
        cur.execute(
            """
            SELECT p.*, v.nombre_vacuna, v.dosis_ml AS vac_dosis_ml, v.via AS vac_via
            FROM sanidad_plan_vacunacion p
            JOIN sanidad_vacunaciones v ON v.id = p.vacunacion_id
            WHERE p.farm_id = %s AND p.completada = FALSE
              AND p.fecha_programada <= %s
            ORDER BY p.fecha_programada ASC, p.id ASC
            """,
            (farm_id, today + timedelta(days=14)),
        )
        plan_rows = [dict(r) for r in cur.fetchall()]
        cur.execute(
            "SELECT * FROM sanidad_analisis WHERE farm_id = %s ORDER BY fecha_programada DESC, id DESC",
            (farm_id,),
        )
        analisis = [dict(r) for r in cur.fetchall()]

    retiros = _retiros_activos(eventos)
    vencidos, proximos = _alertas_analisis(analisis)
    vacunaciones_proximas = plan_rows
    eventos_mes = []
    for e in eventos:
        fe = e.get("fecha")
        if isinstance(fe, datetime):
            fe = fe.date()
        if fe and fe.month == today.month and fe.year == today.year:
            eventos_mes.append(e)
    ultimos_10 = []
    for e in eventos[:10]:
        ed = dict(e)
        fe = ed.get("fecha")
        if isinstance(fe, datetime):
            fe = fe.date()
        dr = int(ed.get("dias_retiro") or 0)
        ed["retiro_hasta"] = (fe + timedelta(days=dr)) if fe is not None and dr > 0 else None
        ultimos_10.append(ed)
    chart_labels, chart_values = _sanidad_chart_eventos_60d(eventos)
    venc_y_prox = sorted(vencidos + proximos, key=lambda x: x.get("dias_restantes", 999))

    return render_template(
        "sanidad/index.html",
        today=today,
        eventos=eventos,
        retiros=retiros,
        vencidos=vencidos,
        proximos=proximos,
        vacunaciones_proximas=vacunaciones_proximas,
        eventos_mes=eventos_mes,
        ultimos_10=ultimos_10,
        analisis=analisis,
        venc_y_prox=venc_y_prox,
        chart_labels=chart_labels,
        chart_values=chart_values,
    )


def sanidad_evento_nuevo():
    farm_id = _sanidad_effective_farm_id()
    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT DISTINCT producto FROM sanidad_eventos
            WHERE farm_id = %s AND producto IS NOT NULL AND TRIM(producto) <> ''
            ORDER BY producto
            LIMIT 200
            """,
            (farm_id,),
        )
        productos_sugeridos = [r["producto"] for r in cur.fetchall()]

    if request.method == "POST":
        fecha_str = (request.form.get("fecha") or "").strip()
        tipo = (request.form.get("tipo") or "").strip()
        etapa = (request.form.get("etapa") or "").strip()
        cant_str = (request.form.get("cantidad_animales") or "").strip()
        producto = (request.form.get("producto") or "").strip() or None
        dosis_str = (request.form.get("dosis_ml") or "").strip()
        via = (request.form.get("via") or "").strip() or None
        dias_ret_str = (request.form.get("dias_retiro") or "0").strip()
        diagnostico = (request.form.get("diagnostico") or "").strip() or None
        veterinario = (request.form.get("veterinario") or "").strip() or None
        costo_str = (request.form.get("costo") or "").strip()
        observaciones = (request.form.get("observaciones") or "").strip() or None

        if not fecha_str or not tipo or not etapa:
            flash("Completá fecha, tipo y etapa.", "warning")
            return redirect(url_for("sanidad_evento_nuevo"))
        try:
            fecha_ev = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Fecha inválida.", "warning")
            return redirect(url_for("sanidad_evento_nuevo"))

        cantidad_animales = None
        if cant_str:
            try:
                cantidad_animales = int(float(cant_str.replace(",", ".")))
            except ValueError:
                flash("Cantidad de animales inválida.", "warning")
                return redirect(url_for("sanidad_evento_nuevo"))

        dosis_ml = None
        if dosis_str:
            try:
                dosis_ml = float(dosis_str.replace(",", "."))
            except ValueError:
                flash("Dosis inválida.", "warning")
                return redirect(url_for("sanidad_evento_nuevo"))

        try:
            dias_retiro = int(float(dias_ret_str.replace(",", ".")))
        except ValueError:
            dias_retiro = 0

        costo = None
        if costo_str:
            try:
                costo = float(costo_str.replace(",", "."))
            except ValueError:
                flash("Costo inválido.", "warning")
                return redirect(url_for("sanidad_evento_nuevo"))

        if tipo not in ("vacunacion", "tratamiento", "diagnostico", "muerte", "bioseguridad"):
            flash("Tipo de evento no válido.", "warning")
            return redirect(url_for("sanidad_evento_nuevo"))

        if tipo not in ("vacunacion", "tratamiento"):
            dias_retiro = 0
        if tipo not in ("diagnostico", "tratamiento"):
            diagnostico = None

        with db_conn() as conn:
            _sanidad_crear_tablas(conn)
            _sanidad_seed_analisis_defaults(conn, farm_id)
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO sanidad_eventos (
                    farm_id, fecha, tipo, etapa, cantidad_animales, producto,
                    dosis_ml, via, dias_retiro, diagnostico, veterinario, costo, observaciones
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    farm_id,
                    fecha_ev,
                    tipo,
                    etapa,
                    cantidad_animales,
                    producto,
                    dosis_ml,
                    via,
                    dias_retiro,
                    diagnostico,
                    veterinario,
                    costo,
                    observaciones,
                ),
            )
        flash("Evento sanitario registrado.", "success")
        return redirect(url_for("sanidad_index"))

    return render_template(
        "sanidad/eventos/nuevo.html",
        productos_sugeridos=productos_sugeridos,
        today=date.today(),
    )


def sanidad_eventos_lista():
    farm_id = _sanidad_effective_farm_id()
    tipo_f = (request.args.get("tipo") or "").strip()
    etapa_f = (request.args.get("etapa") or "").strip()
    fd = (request.args.get("fecha_desde") or "").strip()
    fh = (request.args.get("fecha_hasta") or "").strip()

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        q = "SELECT * FROM sanidad_eventos WHERE farm_id = %s"
        params = [farm_id]
        if tipo_f:
            q += " AND tipo = %s"
            params.append(tipo_f)
        if etapa_f:
            q += " AND etapa = %s"
            params.append(etapa_f)
        if fd:
            try:
                d0 = datetime.strptime(fd, "%Y-%m-%d").date()
                q += " AND fecha >= %s"
                params.append(d0)
            except ValueError:
                pass
        if fh:
            try:
                d1 = datetime.strptime(fh, "%Y-%m-%d").date()
                q += " AND fecha <= %s"
                params.append(d1)
            except ValueError:
                pass
        q += " ORDER BY fecha DESC, id DESC"
        cur.execute(q, tuple(params))
        rows = [dict(r) for r in cur.fetchall()]

    return render_template(
        "sanidad/eventos/lista.html",
        eventos=rows,
        filtros={"tipo": tipo_f, "etapa": etapa_f, "fecha_desde": fd, "fecha_hasta": fh},
    )


def sanidad_vacunas():
    farm_id = _sanidad_effective_farm_id()
    if request.method == "POST":
        nombre = (request.form.get("nombre_vacuna") or "").strip()
        etapa = (request.form.get("etapa") or "").strip()
        lab = (request.form.get("laboratorio") or "").strip() or None
        dosis_str = (request.form.get("dosis_ml") or "").strip()
        via = (request.form.get("via") or "").strip() or None
        freq_str = (request.form.get("frecuencia_dias") or "").strip()
        obs = (request.form.get("observaciones") or "").strip() or None
        if not nombre or not etapa:
            flash("Nombre de vacuna y etapa son obligatorios.", "warning")
            return redirect(url_for("sanidad_vacunas"))
        dosis_ml = None
        if dosis_str:
            try:
                dosis_ml = float(dosis_str.replace(",", "."))
            except ValueError:
                flash("Dosis inválida.", "warning")
                return redirect(url_for("sanidad_vacunas"))
        freq = None
        if freq_str:
            try:
                freq = int(float(freq_str.replace(",", ".")))
            except ValueError:
                flash("Frecuencia inválida.", "warning")
                return redirect(url_for("sanidad_vacunas"))
        with db_conn() as conn:
            _sanidad_crear_tablas(conn)
            _sanidad_seed_analisis_defaults(conn, farm_id)
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO sanidad_vacunaciones (
                    farm_id, nombre_vacuna, laboratorio, etapa, dosis_ml, via, frecuencia_dias, observaciones
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (farm_id, nombre, lab, etapa, dosis_ml, via, freq, obs),
            )
        flash("Vacuna agregada al catálogo.", "success")
        return redirect(url_for("sanidad_vacunas"))

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM sanidad_vacunaciones
            WHERE farm_id = %s
            ORDER BY activa DESC, nombre_vacuna ASC
            """,
            (farm_id,),
        )
        vacunas = [dict(r) for r in cur.fetchall()]

    return render_template("sanidad/vacunas/index.html", vacunas=vacunas)


def sanidad_vacuna_eliminar(vac_id):
    farm_id = _sanidad_effective_farm_id()
    with db_conn() as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM sanidad_vacunaciones WHERE id = %s AND farm_id = %s",
            (vac_id, farm_id),
        )
        if cur.rowcount == 0:
            flash("No se encontró la vacuna.", "warning")
        else:
            flash("Vacuna eliminada del catálogo.", "info")
    return redirect(url_for("sanidad_vacunas"))


def sanidad_plan():
    farm_id = _sanidad_effective_farm_id()
    if request.method == "POST":
        vac_id_str = (request.form.get("vacunacion_id") or "").strip()
        fecha_str = (request.form.get("fecha_programada") or "").strip()
        etapa = (request.form.get("etapa") or "").strip()
        obs = (request.form.get("observaciones") or "").strip() or None
        if not vac_id_str or not fecha_str or not etapa:
            flash("Completá vacuna, fecha programada y etapa.", "warning")
            return redirect(url_for("sanidad_plan"))
        try:
            vac_id = int(vac_id_str)
            fprog = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Datos inválidos.", "warning")
            return redirect(url_for("sanidad_plan"))
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            _sanidad_crear_tablas(conn)
            _sanidad_seed_analisis_defaults(conn, farm_id)
            cur = conn.cursor()
            cur.execute(
                "SELECT id FROM sanidad_vacunaciones WHERE id = %s AND farm_id = %s",
                (vac_id, farm_id),
            )
            if not cur.fetchone():
                flash("Vacuna no válida para esta granja.", "warning")
                return redirect(url_for("sanidad_plan"))
            cur.execute(
                """
                INSERT INTO sanidad_plan_vacunacion (
                    farm_id, vacunacion_id, fecha_programada, etapa, observaciones
                ) VALUES (%s,%s,%s,%s,%s)
                """,
                (farm_id, vac_id, fprog, etapa, obs),
            )
        flash("Vacunación programada.", "success")
        return redirect(url_for("sanidad_plan"))

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT p.*, v.nombre_vacuna
            FROM sanidad_plan_vacunacion p
            JOIN sanidad_vacunaciones v ON v.id = p.vacunacion_id
            WHERE p.farm_id = %s
            ORDER BY p.fecha_programada ASC, p.id ASC
            """,
            (farm_id,),
        )
        planes = [dict(r) for r in cur.fetchall()]
        cur.execute(
            """
            SELECT * FROM sanidad_vacunaciones
            WHERE farm_id = %s AND (activa IS NULL OR activa = TRUE)
            ORDER BY nombre_vacuna
            """,
            (farm_id,),
        )
        vacunas_cat = [dict(r) for r in cur.fetchall()]

    by_week = defaultdict(list)
    for p in planes:
        fp = p.get("fecha_programada")
        if isinstance(fp, datetime):
            fp = fp.date()
        if fp:
            y, w, _ = fp.isocalendar()
            by_week[(y, w)].append(p)
    weeks_sorted = sorted(by_week.keys())

    return render_template(
        "sanidad/plan/index.html",
        by_week=by_week,
        weeks_sorted=weeks_sorted,
        vacunas_cat=vacunas_cat,
    )


def sanidad_plan_completar(plan_id):
    farm_id = _sanidad_effective_farm_id()
    today = date.today()
    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT p.*, v.nombre_vacuna, v.dosis_ml, v.via, v.etapa AS vac_etapa
            FROM sanidad_plan_vacunacion p
            JOIN sanidad_vacunaciones v ON v.id = p.vacunacion_id
            WHERE p.id = %s AND p.farm_id = %s
            """,
            (plan_id, farm_id),
        )
        row = cur.fetchone()
        if not row or row.get("completada"):
            flash("Plan no encontrado o ya completado.", "warning")
            return redirect(url_for("sanidad_plan"))
        plan = dict(row)
        cur.execute(
            """
            UPDATE sanidad_plan_vacunacion
            SET completada = TRUE, fecha_completada = %s
            WHERE id = %s AND farm_id = %s
            """,
            (today, plan_id, farm_id),
        )
        cur.execute(
            """
            INSERT INTO sanidad_eventos (
                farm_id, fecha, tipo, etapa, vacunacion_id, producto,
                dosis_ml, via, dias_retiro, observaciones
            ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (
                farm_id,
                today,
                "vacunacion",
                plan.get("etapa") or plan.get("vac_etapa"),
                plan.get("vacunacion_id"),
                plan.get("nombre_vacuna"),
                plan.get("dosis_ml"),
                plan.get("via"),
                0,
                plan.get("observaciones"),
            ),
        )
    flash("Vacunación marcada como realizada y evento registrado.", "success")
    return redirect(url_for("sanidad_plan"))


def sanidad_evento_eliminar(evento_id):
    farm_id = _sanidad_effective_farm_id()
    with db_conn() as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM sanidad_eventos WHERE id = %s AND farm_id = %s",
            (evento_id, farm_id),
        )
        if cur.rowcount == 0:
            flash("Evento no encontrado.", "warning")
        else:
            flash("Evento eliminado.", "info")
    return redirect(request.referrer or url_for("sanidad_eventos_lista"))


def sanidad_analisis_lista():
    farm_id = _sanidad_effective_farm_id()
    today = date.today()
    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM sanidad_analisis WHERE farm_id = %s ORDER BY fecha_programada DESC, id DESC",
            (farm_id,),
        )
        analisis = [dict(r) for r in cur.fetchall()]

    def _dias_hasta_vencimiento(a, hoy):
        v = a.get("fecha_vencimiento") or a.get("fecha_programada")
        if isinstance(v, datetime):
            v = v.date()
        if not v:
            return None
        return (v - hoy).days

    for a in analisis:
        a["dias_hasta_venc"] = _dias_hasta_vencimiento(a, today)

    def _venc_ref(a):
        v = a.get("fecha_vencimiento") or a.get("fecha_programada")
        if isinstance(v, datetime):
            v = v.date()
        return v

    def _latest_for(pred):
        cand = [x for x in analisis if pred(x)]
        if not cand:
            return None
        return max(
            cand,
            key=lambda x: (
                _venc_ref(x) or date.min,
                x.get("fecha_realizada") or date.min,
                x.get("id") or 0,
            ),
        )

    card_bruc = _latest_for(lambda x: str(x.get("tipo_analisis", "")).lower() == "brucelosis")
    card_auj = _latest_for(lambda x: str(x.get("tipo_analisis", "")).lower() == "aujeszky")
    card_prrs = _latest_for(lambda x: str(x.get("tipo_analisis", "")).lower() == "prrs")
    card_otros = _latest_for(
        lambda x: str(x.get("tipo_analisis", "")).lower() not in ("brucelosis", "aujeszky", "prrs")
    )

    def _card_enrich(c):
        if not c:
            return None
        d = dict(c)
        d["dias_hasta_venc"] = _dias_hasta_vencimiento(d, today)
        return d

    card_bruc = _card_enrich(card_bruc)
    card_auj = _card_enrich(card_auj)
    card_prrs = _card_enrich(card_prrs)
    card_otros = _card_enrich(card_otros)

    vencidos, proximos = _alertas_analisis(analisis)

    return render_template(
        "sanidad/analisis/lista.html",
        analisis=analisis,
        today=today,
        card_bruc=card_bruc,
        card_auj=card_auj,
        card_prrs=card_prrs,
        card_otros=card_otros,
        vencidos=vencidos,
        proximos=proximos,
    )


def sanidad_analisis_nuevo():
    farm_id = _sanidad_effective_farm_id()
    if request.method == "POST":
        tipo_analisis = (request.form.get("tipo_analisis") or "").strip().lower()
        nombre_pers = (request.form.get("nombre_personalizado") or "").strip() or None
        fecha_prog_str = (request.form.get("fecha_programada") or "").strip()
        etapa = (request.form.get("etapa") or "").strip()
        n_muestras_str = (request.form.get("n_muestras") or "").strip()
        lab = (request.form.get("laboratorio") or "").strip() or None
        vet = (request.form.get("veterinario") or "").strip() or None
        costo_str = (request.form.get("costo") or "").strip()
        reg_str = (request.form.get("regulacion_dias") or "").strip()
        obs = (request.form.get("observaciones") or "").strip() or None

        if tipo_analisis == "otro" and not nombre_pers:
            flash("Indicá un nombre para el análisis personalizado.", "warning")
            return redirect(url_for("sanidad_analisis_nuevo"))
        if not fecha_prog_str or not etapa:
            flash("Fecha programada y etapa son obligatorias.", "warning")
            return redirect(url_for("sanidad_analisis_nuevo"))
        if tipo_analisis not in ("brucelosis", "aujeszky", "prrs", "app", "otro"):
            flash("Tipo de análisis no válido.", "warning")
            return redirect(url_for("sanidad_analisis_nuevo"))
        try:
            fecha_programada = datetime.strptime(fecha_prog_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Fecha programada inválida.", "warning")
            return redirect(url_for("sanidad_analisis_nuevo"))

        n_muestras = None
        if n_muestras_str:
            try:
                n_muestras = int(float(n_muestras_str.replace(",", ".")))
            except ValueError:
                flash("Nº muestras inválido.", "warning")
                return redirect(url_for("sanidad_analisis_nuevo"))

        costo = None
        if costo_str:
            try:
                costo = float(costo_str.replace(",", "."))
            except ValueError:
                flash("Costo inválido.", "warning")
                return redirect(url_for("sanidad_analisis_nuevo"))

        regulacion_dias = None
        if reg_str:
            try:
                regulacion_dias = int(float(reg_str.replace(",", ".")))
            except ValueError:
                flash("Días de regulación inválidos.", "warning")
                return redirect(url_for("sanidad_analisis_nuevo"))

        fecha_carga = date.today()
        with db_conn() as conn:
            _sanidad_crear_tablas(conn)
            _sanidad_seed_analisis_defaults(conn, farm_id)
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO sanidad_analisis (
                    farm_id, tipo_analisis, nombre_personalizado, fecha_carga, fecha_programada,
                    etapa, n_muestras, laboratorio, veterinario, costo, regulacion_dias, observaciones
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (
                    farm_id,
                    tipo_analisis,
                    nombre_pers,
                    fecha_carga,
                    fecha_programada,
                    etapa,
                    n_muestras,
                    lab,
                    vet,
                    costo,
                    regulacion_dias,
                    obs,
                ),
            )
        flash("Análisis programado.", "success")
        return redirect(url_for("sanidad_analisis_lista"))

    return render_template("sanidad/analisis/nuevo.html", today=date.today())


def sanidad_analisis_resultado(analisis_id):
    farm_id = _sanidad_effective_farm_id()
    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM sanidad_analisis WHERE id = %s AND farm_id = %s",
            (analisis_id, farm_id),
        )
        row = cur.fetchone()
        if not row:
            flash("Análisis no encontrado.", "warning")
            return redirect(url_for("sanidad_analisis_lista"))
        an = dict(row)

    if request.method == "POST":
        fecha_r_str = (request.form.get("fecha_realizada") or "").strip()
        resultado = (request.form.get("resultado") or "").strip().lower()
        n_pos_str = (request.form.get("n_positivos") or "").strip()
        nro_prot = (request.form.get("nro_protocolo") or "").strip() or None
        fv_str = (request.form.get("fecha_vencimiento") or "").strip()
        req_rep = request.form.get("requiere_repeticion") == "1"
        obs = (request.form.get("observaciones") or "").strip() or None

        if not fecha_r_str or not resultado or not fv_str:
            flash("Completá fecha realizada, resultado y fecha de vencimiento.", "warning")
            return redirect(url_for("sanidad_analisis_resultado", analisis_id=analisis_id))
        try:
            fecha_realizada = datetime.strptime(fecha_r_str, "%Y-%m-%d").date()
            fecha_vencimiento = datetime.strptime(fv_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Fechas inválidas.", "warning")
            return redirect(url_for("sanidad_analisis_resultado", analisis_id=analisis_id))

        if resultado not in ("negativo", "positivo", "pendiente", "no_concluyente"):
            flash("Resultado no válido.", "warning")
            return redirect(url_for("sanidad_analisis_resultado", analisis_id=analisis_id))

        n_positivos = 0
        if resultado == "positivo" and n_pos_str:
            try:
                n_positivos = int(float(n_pos_str.replace(",", ".")))
            except ValueError:
                n_positivos = 0

        with db_conn() as conn:
            _sanidad_crear_tablas(conn)
            _sanidad_seed_analisis_defaults(conn, farm_id)
            cur = conn.cursor()
            cur.execute(
                """
                UPDATE sanidad_analisis SET
                    fecha_realizada = %s,
                    resultado = %s,
                    n_positivos = %s,
                    nro_protocolo = %s,
                    fecha_vencimiento = %s,
                    requiere_repeticion = %s,
                    observaciones = %s
                WHERE id = %s AND farm_id = %s
                """,
                (
                    fecha_realizada,
                    resultado,
                    n_positivos,
                    nro_prot,
                    fecha_vencimiento,
                    req_rep,
                    obs,
                    analisis_id,
                    farm_id,
                ),
            )

        hoy = date.today()
        if (fecha_vencimiento - hoy).days <= 20:
            flash(
                "⚠️ Atención: la fecha de vencimiento de este análisis cae dentro de los próximos 20 días.",
                "warning",
            )
        flash("Resultado guardado.", "success")
        return redirect(url_for("sanidad_analisis_lista"))

    return render_template("sanidad/analisis/resultado.html", a=an, today=date.today())


def sanidad_analisis_eliminar(analisis_id):
    farm_id = _sanidad_effective_farm_id()
    with db_conn() as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM sanidad_analisis WHERE id = %s AND farm_id = %s",
            (analisis_id, farm_id),
        )
        if cur.rowcount == 0:
            flash("Registro no encontrado.", "warning")
        else:
            flash("Análisis eliminado.", "info")
    return redirect(url_for("sanidad_analisis_lista"))


def sanidad_plan_analisis_config():
    farm_id = _sanidad_effective_farm_id()
    if request.method == "POST":
        elim = (request.form.get("eliminar_id") or "").strip()
        if elim:
            try:
                eid = int(elim)
            except ValueError:
                return redirect(url_for("sanidad_plan_analisis_config"))
            with db_conn() as conn:
                _sanidad_crear_tablas(conn)
                _sanidad_seed_analisis_defaults(conn, farm_id)
                cur = conn.cursor()
                cur.execute(
                    "DELETE FROM sanidad_plan_analisis WHERE id = %s AND farm_id = %s",
                    (eid, farm_id),
                )
            flash("Ítem del plan eliminado.", "info")
            return redirect(url_for("sanidad_plan_analisis_config"))

        tipo_analisis = (request.form.get("tipo_analisis") or "").strip().lower()
        freq_str = (request.form.get("frecuencia_dias") or "").strip()
        mes_str = (request.form.get("mes_preferido") or "").strip()
        etapa = (request.form.get("etapa") or "").strip()
        obs = (request.form.get("observaciones") or "").strip() or None
        activo = request.form.get("activo") != "0"

        if not tipo_analisis or not freq_str or not etapa:
            flash("Tipo, frecuencia y etapa son obligatorios.", "warning")
            return redirect(url_for("sanidad_plan_analisis_config"))
        try:
            frecuencia_dias = int(float(freq_str.replace(",", ".")))
            mes_pref = int(mes_str) if mes_str else None
            if mes_pref is not None and (mes_pref < 1 or mes_pref > 12):
                mes_pref = None
        except ValueError:
            flash("Frecuencia o mes inválidos.", "warning")
            return redirect(url_for("sanidad_plan_analisis_config"))

        with db_conn() as conn:
            _sanidad_crear_tablas(conn)
            _sanidad_seed_analisis_defaults(conn, farm_id)
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO sanidad_plan_analisis (
                    farm_id, tipo_analisis, frecuencia_dias, mes_preferido, etapa, activo, observaciones
                ) VALUES (%s,%s,%s,%s,%s,%s,%s)
                """,
                (farm_id, tipo_analisis, frecuencia_dias, mes_pref, etapa, activo, obs),
            )
        flash("Plan de análisis actualizado.", "success")
        return redirect(url_for("sanidad_plan_analisis_config"))

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _sanidad_crear_tablas(conn)
        _sanidad_seed_analisis_defaults(conn, farm_id)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM sanidad_plan_analisis
            WHERE farm_id = %s
            ORDER BY tipo_analisis ASC, id ASC
            """,
            (farm_id,),
        )
        planes = [dict(r) for r in cur.fetchall()]

    return render_template("sanidad/plan_analisis.html", planes=planes)


def register_sanidad_routes(app):
    app.context_processor(_inject_sanidad_dashboard)
    app.add_url_rule("/sanidad", "sanidad_index", sanidad_index, methods=["GET"])
    app.add_url_rule(
        "/sanidad/eventos/nuevo", "sanidad_evento_nuevo", sanidad_evento_nuevo, methods=["GET", "POST"]
    )
    app.add_url_rule("/sanidad/eventos", "sanidad_eventos_lista", sanidad_eventos_lista, methods=["GET"])
    app.add_url_rule("/sanidad/vacunas", "sanidad_vacunas", sanidad_vacunas, methods=["GET", "POST"])
    app.add_url_rule(
        "/sanidad/vacunas/<int:vac_id>/eliminar",
        "sanidad_vacuna_eliminar",
        sanidad_vacuna_eliminar,
        methods=["POST"],
    )
    app.add_url_rule("/sanidad/plan", "sanidad_plan", sanidad_plan, methods=["GET", "POST"])
    app.add_url_rule(
        "/sanidad/plan/<int:plan_id>/completar",
        "sanidad_plan_completar",
        sanidad_plan_completar,
        methods=["POST"],
    )
    app.add_url_rule(
        "/sanidad/eventos/<int:evento_id>/eliminar",
        "sanidad_evento_eliminar",
        sanidad_evento_eliminar,
        methods=["POST"],
    )
    app.add_url_rule("/sanidad/analisis", "sanidad_analisis_lista", sanidad_analisis_lista, methods=["GET"])
    app.add_url_rule(
        "/sanidad/analisis/nuevo", "sanidad_analisis_nuevo", sanidad_analisis_nuevo, methods=["GET", "POST"]
    )
    app.add_url_rule(
        "/sanidad/analisis/<int:analisis_id>/resultado",
        "sanidad_analisis_resultado",
        sanidad_analisis_resultado,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/sanidad/analisis/<int:analisis_id>/eliminar",
        "sanidad_analisis_eliminar",
        sanidad_analisis_eliminar,
        methods=["POST"],
    )
    app.add_url_rule(
        "/sanidad/plan_analisis",
        "sanidad_plan_analisis_config",
        sanidad_plan_analisis_config,
        methods=["GET", "POST"],
    )
