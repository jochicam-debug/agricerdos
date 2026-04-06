"""Helpers SQL para poblacion_movimientos (compartido con mortalidad y costos)."""
from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta

import pandas as pd



def _pob_crear_tabla_si_no_existe(conn):
    # tabla poblacion_movimientos creada en db/migrations.py
    pass

def _strip_accents(s):
    if not isinstance(s, str): return s
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')

def norm_etapa(x):
    x = (_strip_accents((x or '').strip().lower()))
    if x.startswith('destet'): return 'Destete'
    if x.startswith('recri'): return 'Recría'
    if x.startswith('termin') or x.startswith('engord'): return 'Engorde'
    return 'Destete'

def norm_tipo(x):
    x = (_strip_accents((x or '').strip().lower()))
    if 'ingres' in x: return 'Ingreso'
    if 'egres' in x or 'salid' in x: return 'Egreso'
    if 'muert' in x or 'baja' in x: return 'Muerte'
    return 'Ingreso'

def _pob_to_int(x):
    if x is None or str(x).strip() == '': return 0
    s = str(x).strip().replace(',', '.')
    m = re.findall(r'[-+]?\d*\.?\d+', s)
    return int(round(float(m[0]))) if m else 0

def _pob_agregar_desde_movimientos(conn):
    """Devuelve lista de dicts etapa, ingresos, egresos, muertes desde poblacion_movimientos."""
    cur = conn.cursor()
    cur.execute("""
        SELECT etapa,
               COALESCE(SUM(CASE WHEN tipo = 'Ingreso' THEN cantidad ELSE 0 END), 0) as ingresos,
               COALESCE(SUM(CASE WHEN tipo = 'Egreso' THEN cantidad ELSE 0 END), 0) as egresos,
               COALESCE(SUM(CASE WHEN tipo = 'Muerte' THEN cantidad ELSE 0 END), 0) as muertes
        FROM poblacion_movimientos
        GROUP BY etapa
    """)
    return cur.fetchall()

def _pob_stock_dataframe(conn):
    """DataFrame con etapa, ingresos, egresos, muertes desde poblacion_movimientos."""
    return pd.read_sql_query("""
        SELECT etapa,
               COALESCE(SUM(CASE WHEN tipo = 'Ingreso' THEN cantidad ELSE 0 END), 0)::int as ingresos,
               COALESCE(SUM(CASE WHEN tipo = 'Egreso' THEN cantidad ELSE 0 END), 0)::int as egresos,
               COALESCE(SUM(CASE WHEN tipo = 'Muerte' THEN cantidad ELSE 0 END), 0)::int as muertes
        FROM poblacion_movimientos
        GROUP BY etapa
    """, conn)


def _pob_df_muertes_desde_movimientos(conn):
    """
    Muertes por etapa (Destete, Recría, Engorde/terminación) desde poblacion_movimientos.
    """
    _pob_crear_tabla_si_no_existe(conn)
    return pd.read_sql_query(
        """
        SELECT fecha::date AS fecha, etapa, cantidad
        FROM poblacion_movimientos
        WHERE tipo = 'Muerte'
          AND etapa IN ('Destete', 'Recría', 'Engorde')
        """,
        conn,
    )


def _pob_df_muertes_para_reporte(conn):
    """
    DataFrame fecha, etapa, cantidad para /mortalidad y gráfico.
    Prioriza movimientos; si no hay filas, usa tabla legacy `mortalidad` (instalaciones viejas).
    """
    df = _pob_df_muertes_desde_movimientos(conn)
    if not df.empty:
        return df
    try:
        return pd.read_sql_query(
            """
            SELECT fecha::date AS fecha, etapa, cantidad
            FROM mortalidad
            """,
            conn,
        )
    except Exception:
        return pd.DataFrame(columns=["fecha", "etapa", "cantidad"])


ETAPAS_POBLACION_ORDEN = ("Destete", "Recría", "Engorde")


def _pob_balance_netos_hasta(conn, fin_exclusive: datetime) -> dict:
    """
    Acumulado por etapa con fecha < fin_exclusive (inicio del día siguiente al corte = fin_exclusive).
    fin_exclusive = medianoche del día después del corte inclusive.
    """
    cur = conn.cursor()
    cur.execute(
        """
        SELECT etapa,
               COALESCE(SUM(CASE WHEN tipo = 'Ingreso' THEN cantidad ELSE 0 END), 0)::bigint,
               COALESCE(SUM(CASE WHEN tipo = 'Egreso' THEN cantidad ELSE 0 END), 0)::bigint,
               COALESCE(SUM(CASE WHEN tipo = 'Muerte' THEN cantidad ELSE 0 END), 0)::bigint
        FROM poblacion_movimientos
        WHERE fecha < %s
        GROUP BY etapa
        """,
        (fin_exclusive,),
    )
    out: dict = {}
    for et, ing, eg, mu in cur.fetchall():
        ing, eg, mu = int(ing), int(eg), int(mu)
        out[str(et)] = {
            "ingresos": ing,
            "egresos": eg,
            "muertes": mu,
            "stock": max(0, ing - eg - mu),
        }
    return out


def _pob_tarjetas_desde_balance(bal: dict) -> tuple[list, int]:
    """Arma tarjetas como en /poblacion y total de cabezas (suma stocks)."""
    tarjetas = []
    total = 0
    for etapa in ETAPAS_POBLACION_ORDEN:
        b = bal.get(etapa, {"ingresos": 0, "egresos": 0, "muertes": 0, "stock": 0})
        st = int(b.get("stock", 0))
        total += st
        tarjetas.append(
            {
                "etapa": etapa,
                "ingresos": int(b.get("ingresos", 0)),
                "egresos": int(b.get("egresos", 0)),
                "muertes": int(b.get("muertes", 0)),
                "stock": st,
                "ult_ingreso_cant": None,
                "ult_ingreso_fecha": None,
                "ult_egreso_cant": None,
                "ult_egreso_fecha": None,
            }
        )
    return tarjetas, total


def _pob_mortalidad_periodo(conn, desde: date, hasta: date) -> list[dict]:
    """
    Muertes en [desde, hasta] por etapa; stock al inicio del periodo y al final;
    tasa % ≈ muertes / stock medio (evita división por 0).
    """
    if desde > hasta:
        return []
    t_ini = datetime.combine(desde, datetime.min.time())
    t_fin_exc = datetime.combine(hasta + timedelta(days=1), datetime.min.time())
    cur = conn.cursor()
    cur.execute(
        """
        SELECT etapa, COALESCE(SUM(cantidad), 0)::bigint
        FROM poblacion_movimientos
        WHERE tipo = 'Muerte'
          AND etapa IN ('Destete', 'Recría', 'Engorde')
          AND fecha >= %s AND fecha < %s
        GROUP BY etapa
        """,
        (t_ini, t_fin_exc),
    )
    muertes = {str(r[0]): int(r[1]) for r in cur.fetchall()}
    bal_ini = _pob_balance_netos_hasta(conn, t_ini)
    bal_fin = _pob_balance_netos_hasta(conn, t_fin_exc)
    rows = []
    for et in ETAPAS_POBLACION_ORDEN:
        m = int(muertes.get(et, 0))
        si = int(bal_ini.get(et, {}).get("stock", 0))
        sf = int(bal_fin.get(et, {}).get("stock", 0))
        prom = (si + sf) / 2.0
        if prom <= 0 and m == 0:
            tasa = None
        elif prom <= 0:
            tasa = None
        else:
            tasa = round(100.0 * m / prom, 2)
        rows.append(
            {
                "etapa": et,
                "muertes": m,
                "stock_inicio": si,
                "stock_fin": sf,
                "tasa_pct": tasa,
            }
        )
    return rows
