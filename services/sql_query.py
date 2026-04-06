import re
import unicodedata
from calendar import monthrange
from datetime import date, timedelta
from typing import Any, Dict, Optional, Tuple

import psycopg2.extras

from db.connection import db_conn

# =========================
# SQL fallback IA (PostgreSQL)
# =========================
# MAPA DE TABLAS/CAMPOS
# - group: expresiones TO_CHAR para semana ISO y mes (columna {date} = date_col)
_SQL_GRP_SEM = "TO_CHAR({date}::date, 'IYYY') || '-W' || TO_CHAR({date}::date, 'IW')"
_SQL_GRP_MES = "TO_CHAR({date}::date, 'YYYY-MM')"
SQL_MAP: Dict[str, Dict[str, Any]] = {
    "nacimientos": {
        "table": "nacimientos",
        "date_col": "fecha",
        "metrics": {
            "destetados": "destetados",
            "nacidos_vivos": "nacidos_vivos",
        },
        "group": {
            "semana": _SQL_GRP_SEM,
            "mes": _SQL_GRP_MES,
        },
        "filters": [
            # ejemplo: ("campo_sql", "param_name")
            # ("madre", "madre"),
        ],
    },
    "inseminaciones": {
        "table": "inseminaciones",
        "date_col": "fecha",
        "metrics": {
            "eventos": "1",  # cuenta filas
            "madres": "madre",  # contará distinct
        },
        "group": {
            "semana": _SQL_GRP_SEM,
            "mes": _SQL_GRP_MES,
        },
        "filters": [],
    },
    "terminacion": {
        "table": "terminacion",
        "date_col": "fecha",
        "metrics": {
            "cantidad": "cantidad",
            "peso_total": "peso_total",
        },
        "group": {
            "semana": _SQL_GRP_SEM,
            "mes": _SQL_GRP_MES,
        },
        "filters": [],
    },
    "destete": {
        "table": "destete",
        "date_col": "fecha",
        "metrics": {
            "cantidad": "cantidad",
            "peso_total": "peso_total",
        },
        "group": {
            "semana": _SQL_GRP_SEM,
            "mes": _SQL_GRP_MES,
        },
        "filters": [],
    },
    "recria": {
        "table": "recria",
        "date_col": "fecha",
        "metrics": {
            "cantidad": "cantidad",
            "peso_total": "peso_total",
        },
        "group": {
            "semana": _SQL_GRP_SEM,
            "mes": _SQL_GRP_MES,
        },
        "filters": [],
    },
    "poblacion": {
        "table": "poblacion",
        "date_col": "fecha",
        "metrics": {
            "stock": "stock",
        },
        "group": {
            "semana": _SQL_GRP_SEM,
            "mes": _SQL_GRP_MES,
        },
        "filters": [],
    },
    "mortalidad": {
        "table": "mortalidad",
        "date_col": "fecha",
        "metrics": {
            "cantidad": "cantidad",
        },
        "group": {
            "semana": _SQL_GRP_SEM,
            "mes": _SQL_GRP_MES,
        },
        "filters": [],
    },
    "finanzas": {
        "table": "finanzas",
        "date_col": "fecha",
        "metrics": {
            "monto": "monto",
            "tipo": "tipo",
        },
        "group": {
            "semana": _SQL_GRP_SEM,
            "mes": _SQL_GRP_MES,
        },
        "filters": [],
    },
}


def _strip(s: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", s or "") if unicodedata.category(c) != "Mn"
    ).lower().strip()


def _shift_months(d: date, months: int) -> date:
    """
    Resta/suma meses manteniendo el día lo más posible.
    Ej: 31/03 - 1 mes -> 28/02 (o 29 si bisiesto).
    """
    y = d.year + ((d.month - 1 + months) // 12)
    m = (d.month - 1 + months) % 12 + 1
    last = monthrange(y, m)[1]
    day = min(d.day, last)
    return date(y, m, day)


def _infer_period_from_text(q: str, today: Optional[date] = None) -> Optional[Tuple[str, str]]:
    """
    Interpreta:
      - "últimos 30 días", "últimas 7 semanas", "últimos 5 meses"
      - "ultimo mes", "última semana" (sin número)
    Devuelve (start_iso, end_iso) rolling hasta hoy (inclusive).
    IMPORTANTE: "meses" se interpreta como meses reales (no 30*días).
    """
    p = _strip(q)
    end = today or date.today()

    # meses/semanas/días con número
    m = re.search(r"ultim[oa]s?\s+(\d{1,3})\s*dias?", p)
    if m:
        n = int(m.group(1))
        start = end - timedelta(days=n)
        return start.isoformat(), end.isoformat()

    m = re.search(r"ultim[oa]s?\s+(\d{1,2})\s*semanas?", p)
    if m:
        n = int(m.group(1))
        start = end - timedelta(days=n * 7)
        return start.isoformat(), end.isoformat()

    m = re.search(r"ultim[oa]s?\s+(\d{1,2})\s*meses?", p)
    if m:
        n = int(m.group(1))
        start = _shift_months(end, -n)
        return start.isoformat(), end.isoformat()

    # sin número: "último mes / última semana / último día"
    if re.search(r"\bultim[oa]\s+mes\b", p):
        start = _shift_months(end, -1)
        return start.isoformat(), end.isoformat()

    if re.search(r"\bultim[oa]\s+semana\b", p):
        start = end - timedelta(days=7)
        return start.isoformat(), end.isoformat()

    if re.search(r"\bultim[oa]\s+dia\b", p) or re.search(r"\bayer\b", p):
        start = end - timedelta(days=1)
        return start.isoformat(), end.isoformat()

    return None


def _sql_range(parsed: Dict, q: str) -> Tuple[str, str]:
    """
    Decide el rango final. Prioridad:
    1) parsed start/end (ya viene corregido porque rolling/mes explícito pisan LLM)
    2) inferencia rolling desde texto (backup)
    3) default: últimos 120 días (~4 meses)
    """
    i, f = parsed.get("start_date"), parsed.get("end_date")
    if i and f:
        return i, f

    rolling = _infer_period_from_text(q)
    if rolling:
        return rolling

    end = date.today()
    start = end - timedelta(days=120)
    return start.isoformat(), end.isoformat()


def _sql_guess_group(q: str) -> str:
    s = _strip(q)
    if "semana" in s or "semanal" in s:
        return "semana"
    if "mes" in s or "mensual" in s:
        return "mes"
    return "total"


def _sql_handle_stage(stage: str, q: str, parsed: Dict) -> Dict:
    cfg = SQL_MAP.get(stage)
    if not cfg:
        return {"stage": stage, "source": "sql", "error": f"SQL_MAP no definido para stage={stage}"}

    table = cfg["table"]
    date_col = cfg["date_col"]
    metrics = cfg.get("metrics", {})
    group_map = cfg.get("group", {})
    group = _sql_guess_group(q)

    start_date, end_date = _sql_range(parsed, q)

    metric = (parsed.get("metric") or "").strip().lower() if parsed.get("metric") else None

    # si no pidió métrica, elegimos una razonable
    if not metric:
        if stage == "nacimientos":
            metric = "destetados" if ("destet" in _strip(q)) else "nacidos_vivos"
        elif stage == "finanzas":
            metric = "monto"
        else:
            metric = next(iter(metrics.keys()), None)

    if metric not in metrics:
        return {
            "stage": stage,
            "source": "sql",
            "error": f"Métrica '{metric}' no existe en SQL_MAP[{stage}].metrics",
            "metric": metric,
        }

    expr = metrics[metric]
    date_where = f"{date_col}::date BETWEEN %s::date AND %s::date"

    with db_conn(cursor_factory=psycopg2.extras.RealDictCursor) as con:
        cur = con.cursor()
        # =========================
        # TOTAL (sin agrupación)
        # =========================
        if group == "total":
            # COUNT filas
            if expr == "1":
                query = f"""
                    SELECT COUNT(*)::bigint AS value
                    FROM {table}
                    WHERE {date_where}
                """
                cur.execute(query, (start_date, end_date))
                row = cur.fetchone()
                return {
                    "stage": stage,
                    "source": "sql",
                    "group": "total",
                    "metric": metric,
                    "start_date": start_date,
                    "end_date": end_date,
                    "value": int((row["value"] if row else 0) or 0),
                }

            # COUNT DISTINCT (caso típico inseminaciones -> madres)
            if stage == "inseminaciones" and metric == "madres":
                query = f"""
                    SELECT COUNT(DISTINCT {expr})::bigint AS value
                    FROM {table}
                    WHERE {date_where}
                """
                cur.execute(query, (start_date, end_date))
                row = cur.fetchone()
                return {
                    "stage": stage,
                    "source": "sql",
                    "group": "total",
                    "metric": metric,
                    "start_date": start_date,
                    "end_date": end_date,
                    "value": int((row["value"] if row else 0) or 0),
                }

            # SUM numérica
            query = f"""
                SELECT COALESCE(SUM({expr}), 0)::float AS value
                FROM {table}
                WHERE {date_where}
            """
            cur.execute(query, (start_date, end_date))
            row = cur.fetchone()
            return {
                "stage": stage,
                "source": "sql",
                "group": "total",
                "metric": metric,
                "start_date": start_date,
                "end_date": end_date,
                "value": float((row["value"] if row else 0) or 0),
            }

        # =========================
        # AGRUPADO (semana / mes)
        # =========================
        key_tpl = group_map.get(group)
        if not key_tpl:
            return {
                "stage": stage,
                "source": "sql",
                "error": f"No hay group_map para '{group}' en SQL_MAP[{stage}].group",
                "group": group,
            }

        key_expr = key_tpl.format(date=date_col)

        # COUNT filas por grupo
        if expr == "1":
            query = f"""
                SELECT {key_expr} AS k, COUNT(*)::bigint AS value
                FROM {table}
                WHERE {date_where}
                GROUP BY 1
                ORDER BY 1
            """
            cur.execute(query, (start_date, end_date))
            rows = cur.fetchall()
            return {
                "stage": stage,
                "source": "sql",
                "group": group,
                "metric": metric,
                "start_date": start_date,
                "end_date": end_date,
                "series": [{"k": r["k"], "value": int(r["value"] or 0)} for r in rows],
            }

        # COUNT DISTINCT por grupo (inseminaciones -> madres)
        if stage == "inseminaciones" and metric == "madres":
            query = f"""
                SELECT {key_expr} AS k, COUNT(DISTINCT {expr})::bigint AS value
                FROM {table}
                WHERE {date_where}
                GROUP BY 1
                ORDER BY 1
            """
            cur.execute(query, (start_date, end_date))
            rows = cur.fetchall()
            return {
                "stage": stage,
                "source": "sql",
                "group": group,
                "metric": metric,
                "start_date": start_date,
                "end_date": end_date,
                "series": [{"k": r["k"], "value": int(r["value"] or 0)} for r in rows],
            }

        # SUM numérica por grupo
        query = f"""
            SELECT {key_expr} AS k, COALESCE(SUM({expr}), 0)::float AS value
            FROM {table}
            WHERE {date_where}
            GROUP BY 1
            ORDER BY 1
        """
        cur.execute(query, (start_date, end_date))
        rows = cur.fetchall()
        return {
            "stage": stage,
            "source": "sql",
            "group": group,
            "metric": metric,
            "start_date": start_date,
            "end_date": end_date,
            "series": [{"k": r["k"], "value": float(r["value"] or 0)} for r in rows],
        }
