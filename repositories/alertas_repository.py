"""
Persistencia PostgreSQL para ``config_alertas`` y ``alertas``.

La ejecución real de envíos (WhatsApp / Selenium) permanece en ``utils.alertas_pg``;
aquí solo filas de configuración y CRUD de definiciones de alerta.
"""
from __future__ import annotations

import psycopg2.extras

_ENSURE_CONFIG_SQL = """
    INSERT INTO config_alertas (id, numero_whatsapp)
    VALUES (1, '')
    ON CONFLICT (id) DO NOTHING
"""

_LIST_ALERTAS_SQL = """
    SELECT id, alerta, descripcion, modo, tabla_origen, columna_fecha, columna_etiqueta,
           dias_antes, hora_envio, mensaje, fecha_fija, hoja, etiqueta_recordatorio,
           observaciones, numero_whatsapp_alerta
      FROM alertas
     ORDER BY id
"""


def ensure_config_alertas_row(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(_ENSURE_CONFIG_SQL)


def update_numero_whatsapp(conn, numero_whatsapp: str) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE config_alertas SET numero_whatsapp = %s WHERE id = 1",
            (numero_whatsapp,),
        )


def fetch_numero_whatsapp(conn):
    """Valor en BD tal cual (puede ser ``None`` si la fila existe y el campo es NULL)."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT numero_whatsapp FROM config_alertas WHERE id = 1")
        row = cur.fetchone()
        if not row:
            return ""
        return row["numero_whatsapp"]


def fetch_alertas_ordered(conn) -> list:
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(_LIST_ALERTAS_SQL)
        return cur.fetchall()


def insert_alerta_fecha_fija(
    conn,
    tipo: str,
    qdesc: str,
    qfecha,
    qhora,
    qmsg: str,
    er: str,
    qobs: str,
    qnum,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO alertas (
                alerta, descripcion, modo, tabla_origen, columna_fecha, columna_etiqueta,
                fecha_fija, dias_antes, hora_envio, mensaje, hoja, etiqueta_recordatorio,
                observaciones, numero_whatsapp_alerta
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                tipo,
                qdesc,
                "fecha_fija",
                "",
                "",
                "",
                qfecha,
                0,
                qhora,
                qmsg,
                "",
                er,
                qobs,
                qnum,
            ),
        )


def delete_alerta_by_id(conn, alerta_id: int) -> None:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM alertas WHERE id = %s", (alerta_id,))


def update_alerta_by_id(conn, params: tuple) -> None:
    """
    ``params``: 13 columnas + ``id`` al final (mismo orden que el UPDATE histórico).
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE alertas SET
                alerta = %s,
                descripcion = %s,
                modo = %s,
                tabla_origen = %s,
                columna_fecha = %s,
                columna_etiqueta = %s,
                fecha_fija = %s,
                dias_antes = %s,
                hora_envio = %s,
                mensaje = %s,
                hoja = %s,
                etiqueta_recordatorio = %s,
                observaciones = %s,
                numero_whatsapp_alerta = %s
            WHERE id = %s
            """,
            params,
        )


def insert_alerta_full(conn, params: tuple) -> None:
    """``params``: 14 valores para INSERT completo (sin id serial)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO alertas (
                alerta, descripcion, modo, tabla_origen, columna_fecha, columna_etiqueta,
                fecha_fija, dias_antes, hora_envio, mensaje, hoja, etiqueta_recordatorio,
                observaciones, numero_whatsapp_alerta
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            params,
        )
