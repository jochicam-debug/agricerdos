"""
Rutas de indicadores KPI: /indicadores, backup/evolución CSV,
seguimiento destete–recría y evolución de promedios DRT.

Registradas con `register_indicadores_routes(app)` para conservar
endpoints y `url_for('indicadores')`, etc.
"""
from __future__ import annotations

import os

import pandas as pd
from flask import jsonify, render_template

from db.connection import db_conn
from helpers.evolucion import (
    _evolucion_promedios_netos_triple,
    _evolucion_seguimiento_dr_rt,
)
from helpers.indicadores import _indicadores_defaults
from helpers.terminacion import (
    _cantidad_ventana_iso_mes_generico,
)
from repositories.indicadores_drt_historial import (
    fetch_historial_promedios_destete_recria,
    insert_historial_promedios_destete_recria,
)
from services.destete import destete_series_cantidad_como_estadisticas
from services.indicadores_context import obtener_contexto_indicadores
from services.indicadores_drt import load_and_normalize_drt
from services.recria import recria_series_cantidad_como_estadisticas


def _chart_pack_netos_evolucion(filas):
    """Orden cronológico (más antiguo → más reciente) para el eje X del gráfico."""

    def _nv(x):
        return float(x) if x is not None else None

    rows = list(reversed(filas))
    return {
        "labels": [r["periodo"] for r in rows],
        "destete": [_nv(r.get("prom_dest")) for r in rows],
        "recria": [_nv(r.get("prom_rec")) for r in rows],
        "terminacion": [_nv(r.get("prom_term")) for r in rows],
    }


def seguimiento_destete_recria():
    """
    KPI: media de las barras de la ventana (como cada estadística).
    Tablas: evolución de promedios netos (3 etapas); comparativas DR y RT; mismas reglas de ventana.
    """
    LAST_WEEKS = 54
    LAST_MONTHS = 12
    err = None
    prom_dest_ventana_sem = prom_rec_ventana_sem = prom_term_ventana_sem = None
    prom_dest_ventana_mes = prom_rec_ventana_mes = prom_term_ventana_mes = None
    diff_global_sem = pct_global_sem = n_semanas_sem = None
    diff_global_mes = pct_global_mes = n_meses_mes = None
    n_sem_dest = n_sem_rec = n_sem_term = n_mes_dest = n_mes_rec = n_mes_term = 0
    historial_filas = []
    evolucion_sem_dr = []
    evolucion_sem_rt = []
    evolucion_mes_dr = []
    evolucion_mes_rt = []

    try:
        with db_conn() as conn:
            df_d, df_r, df_t = load_and_normalize_drt(conn)

            sem_d, mes_d = destete_series_cantidad_como_estadisticas(df_d)
            sem_r, mes_r = recria_series_cantidad_como_estadisticas(df_r)
            sem_t, mes_t = _cantidad_ventana_iso_mes_generico(df_t, LAST_WEEKS, LAST_MONTHS)

            n_sem_dest = int(len(sem_d)) if not sem_d.empty else 0
            n_sem_rec = int(len(sem_r)) if not sem_r.empty else 0
            n_sem_term = int(len(sem_t)) if not sem_t.empty else 0
            n_mes_dest = int(len(mes_d)) if not mes_d.empty else 0
            n_mes_rec = int(len(mes_r)) if not mes_r.empty else 0
            n_mes_term = int(len(mes_t)) if not mes_t.empty else 0

            if not sem_d.empty:
                prom_dest_ventana_sem = float(sem_d["Cantidad"].mean())
            if not sem_r.empty:
                prom_rec_ventana_sem = float(sem_r["Cantidad"].mean())
            if not sem_t.empty:
                prom_term_ventana_sem = float(sem_t["Cantidad"].mean())
            if prom_dest_ventana_sem is not None and prom_rec_ventana_sem is not None:
                diff_global_sem = prom_dest_ventana_sem - prom_rec_ventana_sem
                pct_global_sem = (
                    (diff_global_sem / prom_dest_ventana_sem) * 100.0
                    if prom_dest_ventana_sem > 0
                    else None
                )
                n_semanas_sem = max(n_sem_dest, n_sem_rec)
            else:
                diff_global_sem = pct_global_sem = n_semanas_sem = None

            if not mes_d.empty:
                prom_dest_ventana_mes = float(mes_d["Cantidad"].mean())
            if not mes_r.empty:
                prom_rec_ventana_mes = float(mes_r["Cantidad"].mean())
            if not mes_t.empty:
                prom_term_ventana_mes = float(mes_t["Cantidad"].mean())
            if prom_dest_ventana_mes is not None and prom_rec_ventana_mes is not None:
                diff_global_mes = prom_dest_ventana_mes - prom_rec_ventana_mes
                pct_global_mes = (
                    (diff_global_mes / prom_dest_ventana_mes) * 100.0
                    if prom_dest_ventana_mes > 0
                    else None
                )
                n_meses_mes = max(n_mes_dest, n_mes_rec)
            else:
                diff_global_mes = pct_global_mes = n_meses_mes = None

            hay_algo = (
                prom_dest_ventana_sem is not None
                or prom_rec_ventana_sem is not None
                or prom_dest_ventana_mes is not None
                or prom_rec_ventana_mes is not None
            )
            if hay_algo:
                payload = {
                    "n_sem_dest": n_sem_dest,
                    "n_sem_rec": n_sem_rec,
                    "n_mes_dest": n_mes_dest,
                    "n_mes_rec": n_mes_rec,
                    "prom_dest_sem": prom_dest_ventana_sem,
                    "prom_rec_sem": prom_rec_ventana_sem,
                    "diff_sem": diff_global_sem,
                    "pct_sem": pct_global_sem,
                    "prom_dest_mes": prom_dest_ventana_mes,
                    "prom_rec_mes": prom_rec_ventana_mes,
                    "diff_mes": diff_global_mes,
                    "pct_mes": pct_global_mes,
                }
                insert_historial_promedios_destete_recria(conn, payload)
            historial_filas = fetch_historial_promedios_destete_recria(conn, 60)

            evolucion_sem_dr, evolucion_sem_rt, evolucion_mes_dr, evolucion_mes_rt = (
                _evolucion_seguimiento_dr_rt(df_d, df_r, df_t, LAST_WEEKS, LAST_MONTHS)
            )

    except Exception as e:
        err = str(e)
        prom_dest_ventana_sem = prom_rec_ventana_sem = prom_term_ventana_sem = None
        prom_dest_ventana_mes = prom_rec_ventana_mes = prom_term_ventana_mes = None
        diff_global_sem = pct_global_sem = n_semanas_sem = None
        diff_global_mes = pct_global_mes = n_meses_mes = None
        n_sem_dest = n_sem_rec = n_sem_term = n_mes_dest = n_mes_rec = n_mes_term = 0
        historial_filas = []
        evolucion_sem_dr = []
        evolucion_sem_rt = []
        evolucion_mes_dr = []
        evolucion_mes_rt = []

    return render_template(
        "seguimiento_destete_recria.html",
        error=err,
        prom_dest_ventana_sem=prom_dest_ventana_sem,
        prom_rec_ventana_sem=prom_rec_ventana_sem,
        prom_term_ventana_sem=prom_term_ventana_sem,
        prom_dest_ventana_mes=prom_dest_ventana_mes,
        prom_rec_ventana_mes=prom_rec_ventana_mes,
        prom_term_ventana_mes=prom_term_ventana_mes,
        diff_global_sem=diff_global_sem,
        pct_global_sem=pct_global_sem,
        diff_global_mes=diff_global_mes,
        pct_global_mes=pct_global_mes,
        n_semanas_sem=n_semanas_sem,
        n_meses_mes=n_meses_mes,
        n_sem_dest=n_sem_dest,
        n_sem_rec=n_sem_rec,
        n_sem_term=n_sem_term,
        n_mes_dest=n_mes_dest,
        n_mes_rec=n_mes_rec,
        n_mes_term=n_mes_term,
        last_weeks=LAST_WEEKS,
        last_months=LAST_MONTHS,
        historial_filas=historial_filas,
        evolucion_sem_dr=evolucion_sem_dr,
        evolucion_sem_rt=evolucion_sem_rt,
        evolucion_mes_dr=evolucion_mes_dr,
        evolucion_mes_rt=evolucion_mes_rt,
    )


def evolucion_promedios_drt():
    """
    Apartado dedicado: tablas y gráficos lineales del progreso de promedios (ventana 54 sem / 12 meses)
    para destete, recría y terminación.
    """
    LAST_WEEKS = 54
    LAST_MONTHS = 12
    err = None
    evolucion_prom_sem_net = []
    evolucion_prom_mes_net = []
    chart_sem = {"labels": [], "destete": [], "recria": [], "terminacion": []}
    chart_mes = {"labels": [], "destete": [], "recria": [], "terminacion": []}

    try:
        with db_conn() as conn:
            df_d, df_r, df_t = load_and_normalize_drt(conn)

            evolucion_prom_sem_net, evolucion_prom_mes_net = _evolucion_promedios_netos_triple(
                df_d, df_r, df_t, LAST_WEEKS, LAST_MONTHS
            )
            chart_sem = _chart_pack_netos_evolucion(evolucion_prom_sem_net)
            chart_mes = _chart_pack_netos_evolucion(evolucion_prom_mes_net)

    except Exception as e:
        err = str(e)
        evolucion_prom_sem_net = []
        evolucion_prom_mes_net = []

    return render_template(
        "evolucion_promedios_drt.html",
        error=err,
        evolucion_prom_sem_net=evolucion_prom_sem_net,
        evolucion_prom_mes_net=evolucion_prom_mes_net,
        chart_sem=chart_sem,
        chart_mes=chart_mes,
        last_weeks=LAST_WEEKS,
        last_months=LAST_MONTHS,
    )


def indicadores():
    try:
        try:
            ctx = obtener_contexto_indicadores()
        except Exception as e:
            import traceback

            traceback.print_exc()
            err_msg = str(e).replace("<", "&lt;").replace(">", "&gt;")
            try:
                ctx = _indicadores_defaults()
                ctx["error_indicadores"] = str(e)
                ctx["pdf"] = False
                return render_template("indicadores.html", **ctx)
            except Exception:
                pass
            return _pagina_error_indicadores(err_msg)
        ctx["pdf"] = False
        return render_template("indicadores.html", **ctx)
    except Exception as e:
        import traceback

        traceback.print_exc()
        return _pagina_error_indicadores(str(e))


def _pagina_error_indicadores(err_msg):
    """Pagina de error para /indicadores - siempre retorna 200 para evitar 500 de Waitress."""
    safe = str(err_msg).replace("<", "&lt;").replace(">", "&gt;")[:800]
    return (
        '<!DOCTYPE html><html><head><meta charset="utf-8"><title>Error - Indicadores</title>'
        "</head><body style=\"font-family:sans-serif;padding:2rem;max-width:700px;margin:2rem auto;font-size:1.1rem\">"
        '<h1 style="color:#b91c1c">Error al cargar indicadores</h1>'
        f"<p><strong>{safe}</strong></p>"
        '<p>Probá <a href="/db_check">/db_check</a> para verificar la conexión.</p>'
        "<p>Usá <strong>Iniciar Agricerdos.bat</strong> (con Docker abierto).</p>"
        '<p><a href="/">Volver al inicio</a></p></body></html>'
    )


def indicadores_backup():
    """
    Toma un “snapshot” de nacidos y destetados desde la tabla nacimientos
    y lo guarda en data/indicadores_hist.csv para ver evolución.
    """
    from datetime import datetime, timedelta

    HIST_PATH = "data/indicadores_hist.csv"
    os.makedirs("data", exist_ok=True)

    try:
        with db_conn() as conn:
            df = pd.read_sql_query(
                "SELECT fecha, nacidos_vivos, destetados FROM nacimientos",
                conn,
            )
    except Exception as e:
        return jsonify(
            {
                "status": "error",
                "mensaje": f"No se pudo leer la tabla 'nacimientos' desde SQL: {e}",
            }
        )

    df["fecha"] = pd.to_datetime(df["fecha"], errors="coerce")
    df = df.dropna(subset=["fecha"]).sort_values("fecha")

    if df.empty:
        return jsonify(
            {
                "status": "error",
                "mensaje": "No hay registros válidos en la tabla nacimientos.",
            }
        )

    def suma_segura(s):
        s = pd.to_numeric(s, errors="coerce")
        return float(s.fillna(0).sum()) if len(s) else 0.0

    fecha_ancla = df["fecha"].max()
    if pd.isna(fecha_ancla):
        return jsonify(
            {
                "status": "error",
                "mensaje": "No hay fechas válidas en la tabla nacimientos.",
            }
        )

    ini_7 = fecha_ancla - timedelta(days=6)
    ini_30 = fecha_ancla - timedelta(days=29)

    win7 = df[(df["fecha"] >= ini_7) & (df["fecha"] <= fecha_ancla)].copy()
    win30 = df[(df["fecha"] >= ini_30) & (df["fecha"] <= fecha_ancla)].copy()

    nac_semana = suma_segura(win7["nacidos_vivos"]) if "nacidos_vivos" in df.columns else None
    nac_mes = suma_segura(win30["nacidos_vivos"]) if "nacidos_vivos" in df.columns else None

    dest_semana = None
    dest_mes = None
    if "destetados" in df.columns:
        dest_semana = suma_segura(win7.loc[win7["destetados"] > 0, "destetados"])
        dest_mes = suma_segura(win30.loc[win30["destetados"] > 0, "destetados"])

    prom_hist_nac = None
    if "nacidos_vivos" in df.columns:
        v = pd.to_numeric(df["nacidos_vivos"], errors="coerce").dropna()
        prom_hist_nac = float(v.mean()) if not v.empty else None

    prom_hist_dest = None
    if "destetados" in df.columns:
        v = pd.to_numeric(df.loc[df["destetados"] > 0, "destetados"], errors="coerce").dropna()
        prom_hist_dest = float(v.mean()) if not v.empty else None

    iso_year, iso_week, _ = fecha_ancla.isocalendar()
    yyyymm = int(fecha_ancla.strftime("%Y%m"))

    fila = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "fecha_corte": fecha_ancla.strftime("%Y-%m-%d"),
        "anio_semana": f"{iso_year}-W{int(iso_week):02d}",
        "anio_mes": yyyymm,
        "nacidos_total_semana": nac_semana,
        "nacidos_total_mes": nac_mes,
        "destetados_total_semana": dest_semana,
        "destetados_total_mes": dest_mes,
        "prom_hist_nacidos": prom_hist_nac,
        "prom_hist_destetados": prom_hist_dest,
    }

    try:
        if os.path.exists(HIST_PATH):
            hist = pd.read_csv(HIST_PATH)
            hist = pd.concat([hist, pd.DataFrame([fila])], ignore_index=True)
        else:
            hist = pd.DataFrame([fila])
        hist.to_csv(HIST_PATH, index=False)
    except Exception as e:
        return jsonify(
            {
                "status": "error",
                "mensaje": f"No se pudo escribir el histórico {HIST_PATH}: {e}",
            }
        )

    return jsonify(
        {
            "status": "ok",
            "mensaje": "Snapshot de indicadores guardado.",
            "registro": fila,
        }
    )


def indicadores_evolucion():
    HIST_PATH = "data/indicadores_hist.csv"
    if not os.path.exists(HIST_PATH):
        return jsonify(
            {
                "status": "vacio",
                "mensaje": "Aún no hay snapshots guardados. Ejecutá /indicadores_backup.",
            }
        )

    try:
        hist = pd.read_csv(HIST_PATH)
        if "fecha_corte" in hist.columns:
            hist["fecha_corte"] = pd.to_datetime(hist["fecha_corte"], errors="coerce")
            hist = hist.sort_values(["fecha_corte", "timestamp"])
        else:
            hist = hist.sort_values("timestamp")
        return jsonify(
            {
                "status": "ok",
                "registros": hist.fillna("").to_dict(orient="records"),
            }
        )
    except Exception as e:
        return jsonify(
            {
                "status": "error",
                "mensaje": f"No se pudo leer {HIST_PATH}: {e}",
            }
        )


def register_indicadores_routes(app):
    app.add_url_rule(
        "/seguimiento-destete-recria",
        "seguimiento_destete_recria",
        seguimiento_destete_recria,
        methods=["GET"],
    )
    app.add_url_rule(
        "/evolucion-promedios-drt",
        "evolucion_promedios_drt",
        evolucion_promedios_drt,
        methods=["GET"],
    )
    app.add_url_rule("/indicadores", "indicadores", indicadores, methods=["GET"])
    app.add_url_rule(
        "/indicadores_backup",
        "indicadores_backup",
        indicadores_backup,
        methods=["GET"],
    )
    app.add_url_rule(
        "/indicadores_evolucion",
        "indicadores_evolucion",
        indicadores_evolucion,
        methods=["GET"],
    )
    app.config["GET_INDICADORES"] = obtener_contexto_indicadores
