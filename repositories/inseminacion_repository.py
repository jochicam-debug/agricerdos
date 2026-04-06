"""
Acceso SQL para el dominio inseminación / padrillos / extracciones.

Solo I/O de base de datos; sin reglas de negocio ni pandas.
Sin ``commit``/``rollback``: la unidad transaccional la define la capa de casos de uso
(``services.inseminacion.use_cases``) o el context manager HTTP (p. ej. ``db_conn``).

Los nombres de tabla dinámicos deben venir ya resueltos (p. ej. get_inseminacion_table_name).
"""
from __future__ import annotations

from typing import Any, Optional

import psycopg2.extras


def public_table_exists(conn, name: str) -> bool:
    """
    True si existe una tabla base con ese nombre en el search_path de la sesión.

    El nombre del símbolo se conserva por compatibilidad; ya no fuerza solo ``public``.
    """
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
            (name,),
        )
        return cur.fetchone() is not None
    finally:
        cur.close()


def fetch_inseminacion_columns_metadata(conn) -> list[tuple[str, str]]:
    """(column_name, data_type) para la tabla ``inseminacion`` resuelta como en introspección PG."""
    cur = conn.cursor()
    try:
        cur.execute(
            """
            WITH resolved AS (
              SELECT table_schema, table_name
              FROM information_schema.tables
              WHERE table_type = 'BASE TABLE'
                AND table_schema NOT IN ('pg_catalog', 'information_schema')
                AND lower(table_name) = 'inseminacion'
              ORDER BY
                CASE WHEN table_schema = current_schema() THEN 0
                     WHEN table_schema = 'public' THEN 1
                     ELSE 2 END,
                table_schema
              LIMIT 1
            )
            SELECT c.column_name, c.data_type
            FROM information_schema.columns c
            JOIN resolved r
              ON c.table_schema = r.table_schema AND c.table_name = r.table_name
            """
        )
        return [(r[0], r[1]) for r in cur.fetchall()]
    finally:
        cur.close()


def fetch_all_rows_as_dicts(conn, table: str) -> list[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(f'SELECT * FROM "{table}"')
        return list(cur.fetchall())
    finally:
        cur.close()


def fetch_all_inseminacion_singular(conn) -> list[dict[str, Any]]:
    return fetch_all_rows_as_dicts(conn, "inseminacion")


def fetch_all_nacimientos(conn) -> list[dict[str, Any]]:
    return fetch_all_rows_as_dicts(conn, "nacimientos")


def fetch_all_objetivos(conn) -> list[dict[str, Any]]:
    return fetch_all_rows_as_dicts(conn, "objetivos")


def fetch_all_madres(conn) -> list[dict[str, Any]]:
    return fetch_all_rows_as_dicts(conn, "madres")


def executemany_update_madre_inseminacion(conn, id_madre_pairs: list[tuple[Any, int]]) -> None:
    cur = conn.cursor()
    try:
        cur.executemany(
            "UPDATE inseminacion SET madre = %s WHERE id = %s",
            id_madre_pairs,
        )
    finally:
        cur.close()


def alter_inseminacion_observaciones_to_text(conn) -> None:
    """
    DDL: tipifica ``observaciones`` a text. Solo migraciones o scripts operativos,
    no flujo HTTP (el tipo debe estar correcto antes de producción).
    """
    cur = conn.cursor()
    try:
        cur.execute(
            """
            ALTER TABLE inseminacion
            ALTER COLUMN observaciones TYPE text USING observaciones::text
            """
        )
    finally:
        cur.close()


def insert_inseminacion_batch(
    conn,
    col_ia: Optional[str],
    rows: list[tuple[Any, ...]],
) -> None:
    cur = conn.cursor()
    try:
        if col_ia:
            cur.executemany(
                f"""
                INSERT INTO inseminacion
                    (fecha, madre, fecha_parto, padrillo,
                     llego_a_parto, repitio, aborto,
                     dias_caidos, observaciones, {col_ia})
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                rows,
            )
        else:
            cur.executemany(
                """
                INSERT INTO inseminacion
                    (fecha, madre, fecha_parto, padrillo,
                     llego_a_parto, repitio, aborto,
                     dias_caidos, observaciones)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                rows,
            )
    finally:
        cur.close()


def fetch_row_by_pk(conn, table: str, pk_col: str, pk_val: Any) -> Optional[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            f'SELECT * FROM "{table}" WHERE "{pk_col}" = %s',
            (pk_val,),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        cur.close()


def update_inseminacion_event(
    conn,
    table: str,
    pk_col: str,
    pk_val: Any,
    fecha,
    madre,
    fecha_parto,
    padrillo,
    llego_parto,
    repitio,
    aborto,
    observaciones,
) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            f"""
            UPDATE "{table}"
               SET fecha = %s,
                   madre = %s,
                   fecha_parto = %s,
                   padrillo = %s,
                   llego_a_parto = %s,
                   repitio = %s,
                   aborto = %s,
                   observaciones = %s
             WHERE "{pk_col}" = %s
            """,
            (
                fecha,
                madre,
                fecha_parto,
                padrillo,
                llego_parto,
                repitio,
                aborto,
                observaciones,
                pk_val,
            ),
        )
    finally:
        cur.close()


def select_pk_exists(conn, table: str, pk_col: str, pk_val: Any) -> bool:
    cur = conn.cursor()
    try:
        cur.execute(
            f'SELECT "{pk_col}" FROM "{table}" WHERE "{pk_col}" = %s',
            (pk_val,),
        )
        return cur.fetchone() is not None
    finally:
        cur.close()


def delete_by_pk(conn, table: str, pk_col: str, pk_val: Any) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            f'DELETE FROM "{table}" WHERE "{pk_col}" = %s',
            (pk_val,),
        )
    finally:
        cur.close()


def insert_extraccion_semen(
    conn,
    fecha,
    padrillo: str,
    cantidad_extraida: Optional[float],
    dosis: Optional[int],
) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO extracciones_semen (fecha, padrillo, cantidad_extraida, dosis)
            VALUES (%s, %s, %s, %s)
            """,
            (fecha, padrillo, cantidad_extraida, dosis),
        )
    finally:
        cur.close()


def fetch_extracciones_semen(conn, filtro_ilike: Optional[str]) -> list[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        if filtro_ilike:
            cur.execute(
                """
                SELECT id, fecha, padrillo, cantidad_extraida, dosis, observaciones, creado_en
                FROM extracciones_semen
                WHERE padrillo ILIKE %s
                ORDER BY fecha DESC, id DESC
                """,
                ("%" + filtro_ilike + "%",),
            )
        else:
            cur.execute(
                """
                SELECT id, fecha, padrillo, cantidad_extraida, dosis, observaciones, creado_en
                FROM extracciones_semen
                ORDER BY fecha DESC, id DESC
                """
            )
        return list(cur.fetchall())
    finally:
        cur.close()


def delete_extraccion_semen(conn, eid: int) -> int:
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM extracciones_semen WHERE id = %s", (eid,))
        return cur.rowcount
    finally:
        cur.close()


def insert_catalogo_padrillo(
    conn,
    codigo: str,
    nombre: Optional[str],
    raza: Optional[str],
    observaciones: Optional[str],
    activo: bool,
) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO catalogo_padrillos (codigo, nombre, raza, observaciones, activo)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (codigo, nombre, raza, observaciones, activo),
        )
    finally:
        cur.close()


def fetch_catalogo_padrillos(conn, filtro_q: Optional[str]) -> list[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        if filtro_q:
            like = "%" + filtro_q + "%"
            cur.execute(
                """
                SELECT id, codigo, nombre, raza, observaciones, activo, creado_en
                FROM catalogo_padrillos
                WHERE codigo ILIKE %s
                   OR COALESCE(nombre, '') ILIKE %s
                   OR COALESCE(raza, '') ILIKE %s
                ORDER BY codigo ASC
                """,
                (like, like, like),
            )
        else:
            cur.execute(
                """
                SELECT id, codigo, nombre, raza, observaciones, activo, creado_en
                FROM catalogo_padrillos
                ORDER BY codigo ASC
                """
            )
        return list(cur.fetchall())
    finally:
        cur.close()


def fetch_catalogo_padrillo_by_id(conn, pid: int) -> Optional[dict[str, Any]]:
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        cur.execute(
            """
            SELECT id, codigo, nombre, raza, observaciones, activo
            FROM catalogo_padrillos WHERE id = %s
            """,
            (pid,),
        )
        row = cur.fetchone()
        return dict(row) if row else None
    finally:
        cur.close()


def update_catalogo_padrillo(
    conn,
    pid: int,
    codigo: str,
    nombre: Optional[str],
    raza: Optional[str],
    observaciones: Optional[str],
    activo: bool,
) -> int:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            UPDATE catalogo_padrillos
            SET codigo = %s, nombre = %s, raza = %s, observaciones = %s, activo = %s
            WHERE id = %s
            """,
            (codigo, nombre, raza, observaciones, activo, pid),
        )
        return cur.rowcount
    finally:
        cur.close()


def delete_catalogo_padrillo(conn, pid: int) -> int:
    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM catalogo_padrillos WHERE id = %s", (pid,))
        return cur.rowcount
    finally:
        cur.close()
