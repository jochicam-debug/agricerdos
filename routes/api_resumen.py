"""
Endpoints JSON de resumen para el router IA (`call_routes_first`).
Blueprint `api_resumen_bp`, prefijo `/api`.
"""
from __future__ import annotations

from datetime import date, timedelta

import psycopg2.extras
from flask import Blueprint, jsonify, request

from db.connection import db_conn

api_resumen_bp = Blueprint("api_resumen", __name__, url_prefix="/api")

_FINANZAS_CANDIDATES = ("finanzas", "ingresos_egresos", "ingresosegresos")


def _period_from_request() -> tuple[date, date]:
    """
    Si no hay fechas: desde = hoy - 30 días, hasta = hoy.
    Valida YYYY-MM-DD.
    """
    today = date.today()
    raw_end = (request.args.get("end_date") or "").strip()
    raw_start = (request.args.get("start_date") or "").strip()

    if raw_end:
        try:
            end_d = date.fromisoformat(raw_end)
        except ValueError as e:
            raise ValueError("end_date debe ser YYYY-MM-DD") from e
    else:
        end_d = today

    if raw_start:
        try:
            start_d = date.fromisoformat(raw_start)
        except ValueError as e:
            raise ValueError("start_date debe ser YYYY-MM-DD") from e
    else:
        start_d = end_d - timedelta(days=30)

    if start_d > end_d:
        raise ValueError("start_date no puede ser posterior a end_date")

    return start_d, end_d


def _periodo_dict(start_d: date, end_d: date) -> dict:
    return {"desde": start_d.isoformat(), "hasta": end_d.isoformat()}


def _resolve_finanzas_table(conn) -> str:
    """Elige la primera tabla existente: finanzas → ingresos_egresos → ingresosegresos."""
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT table_name FROM information_schema.tables
            WHERE table_schema = 'public'
              AND table_name IN ('finanzas', 'ingresos_egresos', 'ingresosegresos')
            """
        )
        found = {r[0] for r in cur.fetchall()}
    finally:
        cur.close()
    for name in _FINANZAS_CANDIDATES:
        if name in found:
            return name
    raise RuntimeError("No existe tabla finanzas ni ingresos_egresos/ingresosegresos")


@api_resumen_bp.route("/nacimientos/resumen", methods=["GET"])
def nacimientos_resumen():
    try:
        start_d, end_d = _period_from_request()
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT
                    COALESCE(SUM(nacidos_vivos::numeric), 0)::bigint AS nacidos_vivos,
                    COALESCE(SUM(destetados::numeric), 0)::bigint AS destetados,
                    COUNT(*)::bigint AS partos
                FROM nacimientos
                WHERE fecha IS NOT NULL
                  AND fecha::date BETWEEN %s AND %s
                """,
                (start_d, end_d),
            )
            row = cur.fetchone()
            cur.close()
        nac = int(row["nacidos_vivos"] or 0) if row else 0
        dest = int(row["destetados"] or 0) if row else 0
        partos = int(row["partos"] or 0) if row else 0
        return jsonify(
            {
                "nacidos_vivos": nac,
                "destetados": dest,
                "partos": partos,
                "periodo": _periodo_dict(start_d, end_d),
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_resumen_bp.route("/finanzas/resumen", methods=["GET"])
def finanzas_resumen():
    try:
        start_d, end_d = _period_from_request()
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            table = _resolve_finanzas_table(conn)
            cur = conn.cursor()
            cur.execute(
                f"""
                SELECT
                    COALESCE(
                        SUM(
                            CASE
                                WHEN LOWER(TRIM(COALESCE(tipo, ''))) = 'ingreso'
                                THEN monto_::numeric
                                ELSE 0
                            END
                        ),
                        0
                    ) AS ingresos,
                    COALESCE(
                        SUM(
                            CASE
                                WHEN LOWER(TRIM(COALESCE(tipo, ''))) IN ('egreso', 'gasto')
                                THEN monto_::numeric
                                ELSE 0
                            END
                        ),
                        0
                    ) AS egresos
                FROM {table}
                WHERE fecha >= %s AND fecha <= %s
                """,
                (start_d, end_d),
            )
            row = cur.fetchone()
            cur.close()
        ing = float(row["ingresos"] or 0) if row else 0.0
        egr = float(row["egresos"] or 0) if row else 0.0
        return jsonify(
            {
                "ingresos": ing,
                "egresos": egr,
                "neto": ing - egr,
                "periodo": _periodo_dict(start_d, end_d),
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_resumen_bp.route("/terminacion/resumen", methods=["GET"])
def terminacion_resumen():
    try:
        start_d, end_d = _period_from_request()
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT COALESCE(SUM(cantidad::numeric), 0)::bigint AS cantidad
                FROM terminacion
                WHERE fecha IS NOT NULL
                  AND fecha::date BETWEEN %s AND %s
                """,
                (start_d, end_d),
            )
            row = cur.fetchone()
            cur.close()
        cant = int(row["cantidad"] or 0) if row else 0
        return jsonify(
            {
                "cantidad": cant,
                "periodo": _periodo_dict(start_d, end_d),
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@api_resumen_bp.route("/destete/resumen", methods=["GET"])
def destete_resumen():
    try:
        start_d, end_d = _period_from_request()
        with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as conn:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT COALESCE(SUM(cantidad::numeric), 0)::bigint AS destetados
                FROM destete
                WHERE fecha IS NOT NULL
                  AND fecha::date BETWEEN %s AND %s
                """,
                (start_d, end_d),
            )
            row = cur.fetchone()
            cur.close()
        dest = int(row["destetados"] or 0) if row else 0
        return jsonify(
            {
                "destetados": dest,
                "periodo": _periodo_dict(start_d, end_d),
            }
        )
    except Exception as e:
        return jsonify({"error": str(e)}), 500
