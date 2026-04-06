"""
Seguimiento de lotes (abiertos/cerrados), pesadas, consumo y cierre.

Registradas con register_lotes_routes(app) para conservar url_for y endpoints.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta

import psycopg2.extras
from flask import abort, flash, redirect, render_template, request, url_for

from db.connection import db_conn
from utils.auth import current_farm_id


def _lotes_tables_ready(conn):
    # tablas lotes / lotes_pesadas / lotes_consumo: baseline en db/migrations.py
    pass


def _lotes_effective_farm_id():
    """Granja para filtrar lotes: `session['farm_id']` si hay login; si no, 1 (uso local / monocriadero)."""
    fid = current_farm_id()
    return int(fid) if fid is not None else 1


def _lotes_to_float(x):
    if x is None:
        return 0.0
    if isinstance(x, (int, float)):
        return float(x)
    return float(str(x).replace(",", "."))


def _lotes_to_date(d):
    if d is None:
        return None
    if isinstance(d, datetime):
        return d.date()
    return d


def _lotes_weight_points(lote, pesadas):
    """Serie (fecha, peso_prom) con fecha_entrada + peso_inicial como primer punto."""
    fe = _lotes_to_date(lote["fecha_entrada"])
    fi = _lotes_to_float(lote.get("peso_inicial_kg"))
    pts = [(fe, fi)]
    for p in sorted(pesadas, key=lambda r: r["fecha"]):
        fd = _lotes_to_date(p["fecha"])
        pts.append((fd, _lotes_to_float(p.get("peso_prom_kg"))))
    return pts


def _lotes_compute_kpis(lote, pesadas, consumos, today):
    """KPIs calculados en Python (no persistidos)."""
    fe = _lotes_to_date(lote["fecha_entrada"])
    fi = _lotes_to_float(lote.get("peso_inicial_kg"))
    ci = int(lote.get("cantidad_inicial") or 0)
    cerrado = lote.get("fecha_salida") is not None
    fs = _lotes_to_date(lote.get("fecha_salida")) if cerrado else None
    end = fs if cerrado else today

    peso_act = fi
    cant_act = ci
    if cerrado:
        if lote.get("peso_final_kg") is not None:
            peso_act = _lotes_to_float(lote.get("peso_final_kg"))
        if lote.get("cantidad_salida") is not None:
            cant_act = int(lote["cantidad_salida"])
    if pesadas:
        ult = pesadas[-1]
        if not cerrado or lote.get("peso_final_kg") is None:
            peso_act = _lotes_to_float(ult.get("peso_prom_kg"))
        if not cerrado or lote.get("cantidad_salida") is None:
            for p in reversed(pesadas):
                if p.get("cantidad") is not None:
                    cant_act = int(p["cantidad"])
                    break

    days = max(1, (end - fe).days) if fe and end else 1
    gdp = (peso_act - fi) / days if days else 0.0

    total_alim = sum(_lotes_to_float(c.get("kg_alimento")) for c in consumos)
    cant_act_safe = max(cant_act, 0)
    kg_ganancia_total = (peso_act - fi) * cant_act_safe
    fcr = (total_alim / kg_ganancia_total) if kg_ganancia_total > 0 and total_alim > 0 else None

    cant_prom = ((ci + max(cant_act, 1)) / 2.0) if ci else float(max(cant_act, 1))
    consumo_diario_cabeza = (total_alim / days / cant_prom) if days and cant_prom else None

    mortalidad_pct = ((ci - cant_act) / ci * 100.0) if ci > 0 else 0.0

    pesadas = sorted(pesadas, key=lambda r: r["fecha"])
    points = _lotes_weight_points(lote, pesadas)
    proyeccion_110_fecha = None
    gdp_ultimo_tramo = None
    if len(points) >= 2:
        (d1, w1), (d2, w2) = points[-2], points[-1]
        dd = (d2 - d1).days
        if dd > 0:
            gdp_ultimo_tramo = (w2 - w1) / dd
            if gdp_ultimo_tramo > 0 and w2 < 110:
                proyeccion_110_fecha = d2 + timedelta(days=int((110 - w2) / gdp_ultimo_tramo) + 1)

    gdp_periodos = []
    for i in range(1, len(points)):
        d0, w0 = points[i - 1]
        d1, w1 = points[i]
        dd = (d1 - d0).days
        if dd > 0:
            gdp_periodos.append(
                {"desde": d0, "hasta": d1, "dias": dd, "gdp": (w1 - w0) / dd}
            )

    return {
        "peso_actual": round(peso_act, 2),
        "cantidad_actual": cant_act,
        "dias_en_lote": days,
        "gdp": round(gdp, 4),
        "fcr": round(fcr, 3) if fcr is not None else None,
        "consumo_diario_cabeza": round(consumo_diario_cabeza, 4) if consumo_diario_cabeza is not None else None,
        "mortalidad_pct": round(mortalidad_pct, 2),
        "total_kg_alimento": round(total_alim, 2),
        "kg_ganancia_total": round(kg_ganancia_total, 2),
        "proyeccion_110_fecha": proyeccion_110_fecha,
        "gdp_ultimo_tramo": round(gdp_ultimo_tramo, 4) if gdp_ultimo_tramo is not None else None,
        "gdp_periodos": gdp_periodos,
        "peso_estimado_hoy": round(peso_act, 2),
    }


def lotes_index():

    farm_id = _lotes_effective_farm_id()

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _lotes_tables_ready(conn)
        cur = conn.cursor()
        cur.execute(
            """
            SELECT * FROM lotes
            WHERE farm_id = %s
            ORDER BY fecha_entrada DESC, id DESC
            """,
            (farm_id,),
        )
        rows = cur.fetchall()

    today = date.today()
    abiertos, cerrados = [], []
    for r in rows:
        pesadas, consumos = [], []
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            _lotes_tables_ready(conn)
            cur = conn.cursor()
            cur.execute(
                "SELECT * FROM lotes_pesadas WHERE lote_id = %s ORDER BY fecha ASC, id ASC",
                (r["id"],),
            )
            pesadas = cur.fetchall()
            cur.execute(
                "SELECT * FROM lotes_consumo WHERE lote_id = %s ORDER BY fecha_desde ASC, id ASC",
                (r["id"],),
            )
            consumos = cur.fetchall()
        k = _lotes_compute_kpis(r, pesadas, consumos, today)
        item = dict(r)
        item["kpis"] = k
        if r.get("fecha_salida"):
            cerrados.append(item)
        else:
            abiertos.append(item)

    return render_template("lotes/index.html", abiertos=abiertos, cerrados=cerrados, today=today)


def lotes_nuevo():

    farm_id = _lotes_effective_farm_id()

    if request.method == "POST":
        nombre = (request.form.get("nombre") or "").strip()
        etapa = (request.form.get("etapa") or "").strip().lower()
        fecha_str = (request.form.get("fecha_entrada") or "").strip()
        cant_str = (request.form.get("cantidad_inicial") or "").strip()
        peso_str = (request.form.get("peso_inicial_kg") or "").strip()
        obs = (request.form.get("observaciones") or "").strip() or None

        if not nombre or etapa not in ("recria", "terminacion"):
            flash("Completá nombre y etapa válida (recría o terminación).", "warning")
            return redirect(url_for("lotes_nuevo"))
        try:
            fecha_ent = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Fecha de entrada inválida (AAAA-MM-DD).", "warning")
            return redirect(url_for("lotes_nuevo"))
        try:
            cantidad = int(float(cant_str.replace(",", ".")))
            if cantidad <= 0:
                raise ValueError
        except ValueError:
            flash("Cantidad inicial debe ser un número entero positivo.", "warning")
            return redirect(url_for("lotes_nuevo"))
        try:
            peso_ini = float(peso_str.replace(",", "."))
            if peso_ini <= 0:
                raise ValueError
        except ValueError:
            flash("Peso inicial debe ser un número positivo.", "warning")
            return redirect(url_for("lotes_nuevo"))

        with db_conn() as conn:
            _lotes_tables_ready(conn)
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO lotes (
                    farm_id, nombre, etapa, fecha_entrada, cantidad_inicial,
                    peso_inicial_kg, observaciones
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id
                """,
                (farm_id, nombre, etapa, fecha_ent, cantidad, peso_ini, obs),
            )
            row_ins = cur.fetchone()
            try:
                new_id = row_ins["id"]
            except (KeyError, TypeError):
                new_id = row_ins[0]
        flash("Lote creado correctamente.", "success")
        return redirect(url_for("lotes_detalle", lote_id=new_id))

    return render_template("lotes/nuevo.html")


def lotes_detalle(lote_id):

    farm_id = _lotes_effective_farm_id()

    target_kg = 110.0
    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _lotes_tables_ready(conn)
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM lotes WHERE id = %s AND farm_id = %s",
            (lote_id, farm_id),
        )
        lote = cur.fetchone()
        if not lote:
            abort(404)
        cur.execute(
            "SELECT * FROM lotes_pesadas WHERE lote_id = %s ORDER BY fecha ASC, id ASC",
            (lote_id,),
        )
        pesadas = cur.fetchall()
        cur.execute(
            "SELECT * FROM lotes_consumo WHERE lote_id = %s ORDER BY fecha_desde ASC, id ASC",
            (lote_id,),
        )
        consumos = cur.fetchall()

    today = date.today()
    kpis = _lotes_compute_kpis(lote, pesadas, consumos, today)
    points = _lotes_weight_points(lote, pesadas)

    labels = [p[0].isoformat() for p in points]
    weights = [p[1] for p in points]

    proj_labels = []
    proj_weights = []
    if len(points) >= 2:
        d1, w1 = points[-2]
        d2, w2 = points[-1]
        dd = (d2 - d1).days
        if dd > 0:
            slope = (w2 - w1) / dd
            if slope > 0:
                proj_labels = [d2.isoformat()]
                proj_weights = [w2]
                end_d = d2
                w = w2
                while w < target_kg and (end_d - d2).days < 365:
                    end_d = end_d + timedelta(days=1)
                    w = w2 + slope * (end_d - d2).days
                    proj_labels.append(end_d.isoformat())
                    proj_weights.append(round(min(w, target_kg), 2))
                    if w >= target_kg:
                        break

    all_labels = sorted(set(labels + proj_labels))
    w_map = dict(zip(labels, weights))
    p_map = dict(zip(proj_labels, proj_weights)) if proj_labels else {}
    series_act = [w_map.get(x) for x in all_labels]
    series_proj = [p_map.get(x) for x in all_labels]

    chart_payload = {
        "labels": all_labels,
        "weights": series_act,
        "proj_weights": series_proj,
        "target_kg": target_kg,
    }

    return render_template(
        "lotes/detalle.html",
        lote=lote,
        pesadas=pesadas,
        consumos=consumos,
        kpis=kpis,
        chart_payload=chart_payload,
        today=today,
        target_kg=target_kg,
    )


def lotes_agregar_pesada(lote_id):

    farm_id = _lotes_effective_farm_id()

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _lotes_tables_ready(conn)
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM lotes WHERE id = %s AND farm_id = %s",
            (lote_id, farm_id),
        )
        lote = cur.fetchone()
    if not lote:
        abort(404)
    if lote.get("fecha_salida"):
        flash("El lote está cerrado; no se pueden agregar pesadas.", "warning")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))

    if request.method == "POST":
        fecha_str = (request.form.get("fecha") or "").strip()
        peso_str = (request.form.get("peso_prom_kg") or "").strip()
        cant_str = (request.form.get("cantidad") or "").strip()
        obs = (request.form.get("observaciones") or "").strip() or None
        try:
            fpe = datetime.strptime(fecha_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Fecha de pesada inválida.", "warning")
            return redirect(url_for("lotes_agregar_pesada", lote_id=lote_id))
        try:
            peso = float(peso_str.replace(",", "."))
            if peso <= 0:
                raise ValueError
        except ValueError:
            flash("Peso promedio debe ser un número positivo.", "warning")
            return redirect(url_for("lotes_agregar_pesada", lote_id=lote_id))
        cantidad = None
        if cant_str:
            try:
                cantidad = int(float(cant_str.replace(",", ".")))
                if cantidad < 0:
                    raise ValueError
            except ValueError:
                flash("Cantidad inválida.", "warning")
                return redirect(url_for("lotes_agregar_pesada", lote_id=lote_id))

        with db_conn() as conn:
            _lotes_tables_ready(conn)
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO lotes_pesadas (lote_id, fecha, peso_prom_kg, cantidad, observaciones)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (lote_id, fpe, peso, cantidad, obs),
            )
        flash("Pesada registrada.", "success")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))

    return render_template("lotes/pesada_form.html", lote=lote)


def lotes_agregar_consumo(lote_id):

    farm_id = _lotes_effective_farm_id()

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _lotes_tables_ready(conn)
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM lotes WHERE id = %s AND farm_id = %s",
            (lote_id, farm_id),
        )
        lote = cur.fetchone()
    if not lote:
        abort(404)
    if lote.get("fecha_salida"):
        flash("El lote está cerrado; no se puede registrar consumo.", "warning")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))

    if request.method == "POST":
        fd_str = (request.form.get("fecha_desde") or "").strip()
        fh_str = (request.form.get("fecha_hasta") or "").strip()
        kg_str = (request.form.get("kg_alimento") or "").strip()
        obs = (request.form.get("observaciones") or "").strip() or None
        try:
            fd = datetime.strptime(fd_str, "%Y-%m-%d").date()
            fh = datetime.strptime(fh_str, "%Y-%m-%d").date()
        except ValueError:
            flash("Fechas inválidas (AAAA-MM-DD).", "warning")
            return redirect(url_for("lotes_agregar_consumo", lote_id=lote_id))
        if fh < fd:
            flash("La fecha hasta no puede ser anterior a la fecha desde.", "warning")
            return redirect(url_for("lotes_agregar_consumo", lote_id=lote_id))
        try:
            kg = float(kg_str.replace(",", "."))
            if kg <= 0:
                raise ValueError
        except ValueError:
            flash("Kg de alimento debe ser un número positivo.", "warning")
            return redirect(url_for("lotes_agregar_consumo", lote_id=lote_id))

        with db_conn() as conn:
            _lotes_tables_ready(conn)
            cur = conn.cursor()
            cur.execute(
                """
                INSERT INTO lotes_consumo (lote_id, fecha_desde, fecha_hasta, kg_alimento, observaciones)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (lote_id, fd, fh, kg, obs),
            )
        flash("Consumo registrado.", "success")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))

    return render_template("lotes/consumo_form.html", lote=lote)


def lotes_cerrar(lote_id):

    farm_id = _lotes_effective_farm_id()

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
        _lotes_tables_ready(conn)
        cur = conn.cursor()
        cur.execute(
            "SELECT * FROM lotes WHERE id = %s AND farm_id = %s",
            (lote_id, farm_id),
        )
        lote = cur.fetchone()
    if not lote:
        abort(404)
    if lote.get("fecha_salida"):
        flash("El lote ya estaba cerrado.", "warning")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))

    fs_str = (request.form.get("fecha_salida") or "").strip()
    cs_str = (request.form.get("cantidad_salida") or "").strip()
    pf_str = (request.form.get("peso_final_kg") or "").strip()
    try:
        fs = datetime.strptime(fs_str, "%Y-%m-%d").date()
    except ValueError:
        flash("Fecha de salida inválida.", "warning")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))
    try:
        cant_s = int(float(cs_str.replace(",", ".")))
        if cant_s < 0:
            raise ValueError
    except ValueError:
        flash("Cantidad de salida inválida.", "warning")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))
    try:
        pf = float(pf_str.replace(",", "."))
        if pf <= 0:
            raise ValueError
    except ValueError:
        flash("Peso final debe ser un número positivo.", "warning")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))

    fe = _lotes_to_date(lote["fecha_entrada"])
    if fs < fe:
        flash("La fecha de salida no puede ser anterior a la entrada.", "warning")
        return redirect(url_for("lotes_detalle", lote_id=lote_id))

    with db_conn() as conn:
        _lotes_tables_ready(conn)
        cur = conn.cursor()
        cur.execute(
            """
            UPDATE lotes SET
                fecha_salida = %s,
                cantidad_salida = %s,
                peso_final_kg = %s
            WHERE id = %s AND farm_id = %s
            """,
            (fs, cant_s, pf, lote_id, farm_id),
        )
    flash("Lote cerrado correctamente.", "success")
    return redirect(url_for("lotes_detalle", lote_id=lote_id))


def lotes_eliminar(lote_id):

    farm_id = _lotes_effective_farm_id()

    with db_conn() as conn:
        _lotes_tables_ready(conn)
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM lotes WHERE id = %s AND farm_id = %s",
            (lote_id, farm_id),
        )
        if cur.rowcount == 0:
            abort(404)
    flash("Lote eliminado.", "info")
    return redirect(url_for("lotes_index"))


def register_lotes_routes(app):
    app.add_url_rule("/lotes", "lotes_index", lotes_index, methods=["GET"])
    app.add_url_rule("/lotes/nuevo", "lotes_nuevo", lotes_nuevo, methods=["GET", "POST"])
    app.add_url_rule("/lotes/<int:lote_id>", "lotes_detalle", lotes_detalle, methods=["GET"])
    app.add_url_rule(
        "/lotes/<int:lote_id>/pesada",
        "lotes_agregar_pesada",
        lotes_agregar_pesada,
        methods=["GET", "POST"],
    )
    app.add_url_rule(
        "/lotes/<int:lote_id>/consumo",
        "lotes_agregar_consumo",
        lotes_agregar_consumo,
        methods=["GET", "POST"],
    )
    app.add_url_rule("/lotes/<int:lote_id>/cerrar", "lotes_cerrar", lotes_cerrar, methods=["POST"])
    app.add_url_rule("/lotes/<int:lote_id>/eliminar", "lotes_eliminar", lotes_eliminar, methods=["POST"])
