"""
Alertas por WhatsApp leyendo fechas desde PostgreSQL (lista blanca de tablas/columnas).
"""
from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any, Optional

from psycopg2 import sql

# Tablas permitidas: clave lógica -> cómo resolver el nombre físico en BD
TABLAS_ALERTAS_DEF: dict[str, dict[str, Any]] = {
    "inseminacion": {
        "label": "Inseminación",
        "resolver": "inseminacion",
        "etiqueta_sugerida": "madre",
        "fecha_sugerida": "fecha",
    },
    "ventas": {
        "label": "Ventas (animales)",
        "resolver": "ventas",
        "etiqueta_sugerida": "cliente",
        "fecha_sugerida": "fecha",
    },
    "recordatorios": {
        "label": "Recordatorios",
        "resolver": "recordatorios",
        "etiqueta_sugerida": "dato",
        "fecha_sugerida": "fecha",
    },
    "terminacion": {
        "label": "Terminación",
        "resolver": "terminacion",
        "etiqueta_sugerida": "pistas",
        "fecha_sugerida": "fecha",
    },
    "destete": {
        "label": "Destete",
        "resolver": "destete",
        "etiqueta_sugerida": "sector",
        "fecha_sugerida": "fecha",
    },
    "nacimientos": {
        "label": "Nacimientos",
        "resolver": "nacimientos",
        "etiqueta_sugerida": "madre",
        "fecha_sugerida": "fecha",
    },
    "poblacion_movimientos": {
        "label": "Población / movimientos",
        "resolver": "poblacion_movimientos",
        "etiqueta_sugerida": "observacion",
        "fecha_sugerida": "fecha",
    },
}

_DATE_TYPES = frozenset(
    {
        "date",
        "timestamp without time zone",
        "timestamp with time zone",
        "timestamp",
    }
)


def _ident_ok(name: str) -> bool:
    return bool(name and re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", name))


def resolve_physical_table(conn, key: str) -> Optional[str]:
    if key not in TABLAS_ALERTAS_DEF:
        return None
    meta = TABLAS_ALERTAS_DEF[key]
    if meta.get("resolver") == "inseminacion":
        from utils.repro_normalization import get_inseminacion_table_name

        return get_inseminacion_table_name(conn)
    return meta.get("resolver")


def table_exists(conn, table_name: str) -> bool:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT 1 FROM information_schema.tables
            WHERE table_type = 'BASE TABLE'
              AND table_name = %s
              AND table_schema = ANY (current_schemas(true))
            LIMIT 1
            """,
            (table_name,),
        )
        return cur.fetchone() is not None
    finally:
        cur.close()


def list_columns(conn, table_name: str) -> list[dict[str, Any]]:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT column_name, data_type
            FROM information_schema.columns
            WHERE table_name = %s
              AND table_schema = ANY (current_schemas(true))
            ORDER BY ordinal_position
            """,
            (table_name,),
        )
        rows = cur.fetchall()
        out = []
        for r in rows:
            cn = r[0] if not isinstance(r, dict) else r.get("column_name")
            dt = (r[1] if not isinstance(r, dict) else r.get("data_type")) or ""
            out.append({"name": cn, "data_type": str(dt).lower()})
        return out
    finally:
        cur.close()


def list_date_column_names(conn, table_name: str) -> list[str]:
    return [c["name"] for c in list_columns(conn, table_name) if c["data_type"] in _DATE_TYPES]


def list_label_column_names(conn, table_name: str) -> list[str]:
    """Columnas usables como etiqueta ({madre}): casi todas salvo binarias."""
    bad = frozenset({"bytea"})
    return [c["name"] for c in list_columns(conn, table_name) if c["data_type"] not in bad]


def validate_alert_columns(
    conn, table_key: str, col_fecha: str, col_etiqueta: str
) -> tuple[Optional[str], Optional[str]]:
    """Devuelve (physical_table, error_msg)."""
    phys = resolve_physical_table(conn, table_key)
    if not phys or not table_exists(conn, phys):
        return None, f"La tabla para «{table_key}» no existe en la base."
    if not _ident_ok(col_fecha) or not _ident_ok(col_etiqueta):
        return None, "Nombre de columna no válido."
    dcols = set(list_date_column_names(conn, phys))
    if col_fecha not in dcols:
        return None, f"La columna de fecha «{col_fecha}» no es fecha en esa tabla."
    all_cols = {c["name"] for c in list_columns(conn, phys)}
    if col_etiqueta not in all_cols:
        return None, f"La columna «{col_etiqueta}» no existe en la tabla."
    return phys, None


def fetch_event_rows(conn, physical_table: str, col_fecha: str, col_etiqueta: str):
    q = sql.SQL(
        "SELECT COALESCE(CAST({cf} AS TEXT), '') AS etiqueta, ({cf})::date AS fev FROM {tbl} WHERE {cf} IS NOT NULL"
    ).format(
        cf=sql.Identifier(col_fecha),
        tbl=sql.Identifier(physical_table),
    )
    cur = conn.cursor()
    try:
        cur.execute(q)
        return cur.fetchall()
    finally:
        cur.close()


def prepare_whatsapp_log_context(cur) -> None:
    """Sin DDL; tabla ``alertas_whatsapp_log`` debe existir (baseline)."""
    pass


def ya_enviado(cur, alerta_id: int, dedupe_key: str, fecha_evento: date) -> bool:
    cur.execute(
        """
        SELECT 1 FROM alertas_whatsapp_log
        WHERE alerta_fila_id = %s AND dedupe_key = %s AND fecha_evento = %s
        LIMIT 1
        """,
        (alerta_id, dedupe_key, fecha_evento),
    )
    return cur.fetchone() is not None


def registrar_envio(cur, alerta_id: int, dedupe_key: str, fecha_evento: date) -> None:
    cur.execute(
        """
        INSERT INTO alertas_whatsapp_log (alerta_fila_id, dedupe_key, fecha_evento)
        VALUES (%s, %s, %s)
        ON CONFLICT (alerta_fila_id, dedupe_key, fecha_evento) DO NOTHING
        """,
        (alerta_id, dedupe_key, fecha_evento),
    )


def _texto_mensaje_alerta(msg: str, etiqueta: str, fev: date, observaciones: str) -> str:
    obs = (observaciones or "").strip()
    t = (
        msg.replace("{madre}", str(etiqueta))
        .replace("{etiqueta}", str(etiqueta))
        .replace("{fecha}", fev.strftime("%d/%m/%Y"))
        .replace("{observaciones}", obs)
    )
    if obs and "{observaciones}" not in msg:
        t = (t.rstrip() + "\n\n" + obs) if t.rstrip() else obs
    return t


def _hora_limite(row_hora) -> time:
    if row_hora is None:
        return time(9, 0)
    if hasattr(row_hora, "hour"):
        return row_hora
    s = str(row_hora)
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(s[:8] if len(s) >= 8 else s, fmt).time()
        except ValueError:
            continue
    return time(9, 0)


def ejecutar_alertas_desde_db(conn, enviar_fn, numero_default: str) -> dict[str, int]:
    """
    Lee config_alertas + alertas, envía WhatsApp según reglas.
    enviar_fn(numero: str, mensaje: str) -> bool
    """
    sent = 0
    skipped = 0
    errors = 0
    hoy = date.today()
    ahora = datetime.now().time()

    cur = conn.cursor()
    try:
        prepare_whatsapp_log_context(cur)
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    cur = conn.cursor()
    cur.execute("SELECT numero_whatsapp FROM config_alertas WHERE id = 1")
    r = cur.fetchone()
    num_cfg = (r[0] if r and not isinstance(r, dict) else (r or {}).get("numero_whatsapp")) or ""
    numero_global = (num_cfg or numero_default or "").strip()

    cur.execute(
        """
        SELECT id, alerta, descripcion, modo, tabla_origen, columna_fecha, columna_etiqueta,
               dias_antes, hora_envio, mensaje, fecha_fija, hoja, etiqueta_recordatorio,
               observaciones, numero_whatsapp_alerta
        FROM alertas
        ORDER BY id
        """
    )
    colnames = [d[0] for d in (cur.description or [])]
    raw_filas = cur.fetchall()
    filas = [dict(zip(colnames, row)) for row in raw_filas]

    for row in filas:
        try:
            aid = row["id"]
            modo = (row.get("modo") or "tabla").strip().lower()
            tabla_key = (row.get("tabla_origen") or row.get("hoja") or "").strip()
            cf = (row.get("columna_fecha") or "").strip()
            ce = (row.get("columna_etiqueta") or "").strip()
            dias = int(row.get("dias_antes") or 0)
            hora_lim = _hora_limite(row.get("hora_envio"))
            msg = (row.get("mensaje") or "").strip()
            tipo = (row.get("alerta") or "alerta").strip()
            fecha_fija = row.get("fecha_fija")
            etiq_rec = (row.get("etiqueta_recordatorio") or "").strip()
            observaciones = (row.get("observaciones") or "").strip()
            num_fila = (row.get("numero_whatsapp_alerta") or "").strip()
            numero = num_fila or numero_global

            if not msg:
                skipped += 1
                continue
            if ahora < hora_lim:
                skipped += 1
                continue
            if not numero:
                errors += 1
                continue

            if modo == "fecha_fija":
                if fecha_fija is None:
                    skipped += 1
                    continue
                if isinstance(fecha_fija, datetime):
                    fev = fecha_fija.date()
                elif isinstance(fecha_fija, date):
                    fev = fecha_fija
                elif isinstance(fecha_fija, str):
                    fev = datetime.strptime(fecha_fija[:10], "%Y-%m-%d").date()
                else:
                    skipped += 1
                    continue
                fecha_alerta = fev - timedelta(days=dias)
                if fecha_alerta != hoy:
                    skipped += 1
                    continue
                etiqueta = etiq_rec or ce or tipo
                dedupe = f"fija|{aid}|{fev.isoformat()}"
                if ya_enviado(cur, aid, dedupe, fev):
                    skipped += 1
                    continue
                texto = _texto_mensaje_alerta(msg, str(etiqueta), fev, observaciones)
                if enviar_fn(numero, texto):
                    registrar_envio(cur, aid, dedupe, fev)
                    sent += 1
                    conn.commit()
                else:
                    errors += 1
                continue

            # modo tabla
            if not tabla_key or tabla_key not in TABLAS_ALERTAS_DEF:
                skipped += 1
                continue
            phys, err = validate_alert_columns(conn, tabla_key, cf, ce)
            if err or not phys:
                errors += 1
                continue
            for r2 in fetch_event_rows(conn, phys, cf, ce):
                if isinstance(r2, dict):
                    etiqueta = r2.get("etiqueta") or ""
                    fev = r2.get("fev")
                else:
                    etiqueta = r2[0] or ""
                    fev = r2[1]
                if fev is None:
                    continue
                if hasattr(fev, "date"):
                    fev = fev.date()
                fecha_alerta = fev - timedelta(days=dias)
                if fecha_alerta != hoy:
                    continue
                dedupe = f"{etiqueta}|{fev.isoformat()}"
                if ya_enviado(cur, aid, dedupe, fev):
                    continue
                texto = _texto_mensaje_alerta(msg, str(etiqueta), fev, observaciones)
                if enviar_fn(numero, texto):
                    registrar_envio(cur, aid, dedupe, fev)
                    sent += 1
                    conn.commit()
        except Exception as e:
            print(f"[alertas_pg] Error fila alerta: {e}")
            errors += 1
            try:
                conn.rollback()
            except Exception:
                pass

    return {"enviados": sent, "omitidos": skipped, "errores": errors}


def vista_previa_filas(
    conn,
    table_key: str,
    col_fecha: str,
    col_etiqueta: str,
    fecha_desde: Optional[date] = None,
    fecha_hasta: Optional[date] = None,
    limit: int = 40,
) -> tuple[Optional[list[dict[str, Any]]], Optional[str]]:
    phys, err = validate_alert_columns(conn, table_key, col_fecha, col_etiqueta)
    if err or not phys:
        return None, err or "Error de validación"
    lim = max(1, min(int(limit), 100))
    parts: list[Any] = [
        sql.SQL(
            "SELECT COALESCE(CAST({e} AS TEXT), '') AS etiqueta, ({f})::date AS fecha FROM {t} WHERE {f} IS NOT NULL"
        ).format(
            e=sql.Identifier(col_etiqueta),
            f=sql.Identifier(col_fecha),
            t=sql.Identifier(phys),
        )
    ]
    params: list[Any] = []
    if fecha_desde is not None:
        parts.append(sql.SQL(" AND ("))
        parts.append(sql.Identifier(col_fecha))
        parts.append(sql.SQL(")::date >= %s"))
        params.append(fecha_desde)
    if fecha_hasta is not None:
        parts.append(sql.SQL(" AND ("))
        parts.append(sql.Identifier(col_fecha))
        parts.append(sql.SQL(")::date <= %s"))
        params.append(fecha_hasta)
    parts.append(sql.SQL(" ORDER BY "))
    parts.append(sql.Identifier(col_fecha))
    parts.append(sql.SQL(" DESC NULLS LAST LIMIT "))
    parts.append(sql.Literal(lim))
    cur = conn.cursor()
    try:
        cur.execute(sql.Composed(parts), params)
        cols = [d[0] for d in (cur.description or [])]
        out = []
        for row in cur.fetchall():
            d = dict(zip(cols, row))
            fv = d.get("fecha")
            if hasattr(fv, "isoformat"):
                d["fecha"] = fv.isoformat()
            out.append(d)
        return out, None
    finally:
        cur.close()


def meta_tablas_para_ui(conn) -> list[dict[str, Any]]:
    """Lista tablas con columnas fecha y texto para selects en el formulario."""
    out = []
    for key, meta in TABLAS_ALERTAS_DEF.items():
        phys = resolve_physical_table(conn, key)
        if not phys or not table_exists(conn, phys):
            continue
        fecha_cols = list_date_column_names(conn, phys)
        if not fecha_cols:
            continue
        out.append(
            {
                "key": key,
                "label": meta["label"],
                "fecha_cols": fecha_cols,
                "etiqueta_cols": list_label_column_names(conn, phys) or fecha_cols,
                "fecha_default": meta.get("fecha_sugerida")
                if meta.get("fecha_sugerida") in fecha_cols
                else fecha_cols[0],
                "etiqueta_default": meta.get("etiqueta_sugerida"),
            }
        )
    return out
