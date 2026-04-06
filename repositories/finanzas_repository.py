"""Acceso SQL puntual para finanzas (ventas, ingresos/egresos). Sin pandas."""
from __future__ import annotations

from typing import Any, Mapping, Sequence

import psycopg2.extras

from config.tables import INGRESOS_EGRESOS_TABLE

VENTAS_TABLE = "ventas"


def _quote_ident(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _norm_val(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, float) and v != v:
        return None
    return v


def delete_venta_by_id(conn, venta_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute(f"DELETE FROM {VENTAS_TABLE} WHERE id = %s", (venta_id,))
        return int(cur.rowcount)


def update_venta_row(conn, venta_id: int, data: Mapping[str, Any]) -> int:
    """
    Actualiza columnas presentes en ``data`` (excluye clave ``id``).
    Nombres de columna se citan para soportar identificadores con espacios.
    """
    items = [(k, _norm_val(v)) for k, v in data.items() if k != "id"]
    if not items:
        return 0
    set_parts = [f"{_quote_ident(k)} = %s" for k, _ in items]
    vals = [v for _, v in items]
    vals.append(venta_id)
    sql = f"UPDATE {VENTAS_TABLE} SET {', '.join(set_parts)} WHERE id = %s"
    with conn.cursor() as cur:
        cur.execute(sql, vals)
        return int(cur.rowcount)


def insert_movimiento(
    conn,
    fecha,
    tipo: str,
    categoria: str,
    descripcion: str,
    monto: float,
) -> None:
    """Alias explícito: alta de fila en ingresos/egresos."""
    insert_ingreso_egreso(conn, fecha, tipo, categoria, descripcion, monto)


def insert_ingreso_egreso(
    conn,
    fecha,
    tipo: str,
    categoria: str,
    descripcion: str,
    monto: float,
) -> None:
    with conn.cursor() as cur:
        cur.execute(
            f"""
            INSERT INTO {INGRESOS_EGRESOS_TABLE}
            (fecha, tipo, categoria, descripcion, monto_)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (fecha, tipo, categoria, descripcion, monto),
        )


def fetch_movimiento_by_id(conn, registro_id: int) -> dict[str, Any] | None:
    """Alias explícito de lectura por PK."""
    return fetch_ingreso_egreso_by_id(conn, registro_id)


def fetch_ingreso_egreso_by_id(conn, registro_id: int) -> dict[str, Any] | None:
    """Fila tal cual en BD (tipos del driver)."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(
            f"""
            SELECT id, fecha, tipo, categoria, descripcion, monto_, resultado
            FROM {INGRESOS_EGRESOS_TABLE}
            WHERE id = %s
            """,
            (registro_id,),
        )
        r = cur.fetchone()
        return dict(r) if r else None


def delete_movimiento(conn, registro_id: int) -> int:
    """Alias explícito de baja por PK."""
    return delete_ingreso_egreso_by_id(conn, registro_id)


def delete_ingreso_egreso_by_id(conn, registro_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute(f"DELETE FROM {INGRESOS_EGRESOS_TABLE} WHERE id = %s", (registro_id,))
        return int(cur.rowcount)


def update_movimiento(
    conn,
    registro_id: int,
    fecha,
    tipo: str,
    categoria: str,
    descripcion: str,
    monto: float,
) -> int:
    """Alias explícito de actualización por PK."""
    return update_ingreso_egreso_by_id(conn, registro_id, fecha, tipo, categoria, descripcion, monto)


def update_ingreso_egreso_by_id(
    conn,
    registro_id: int,
    fecha,
    tipo: str,
    categoria: str,
    descripcion: str,
    monto: float,
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            f"""
            UPDATE {INGRESOS_EGRESOS_TABLE}
            SET fecha = %s,
                tipo = %s,
                categoria = %s,
                descripcion = %s,
                monto_ = %s
            WHERE id = %s
            """,
            (fecha, tipo, categoria, descripcion, monto, registro_id),
        )
        return int(cur.rowcount)


def insert_venta_row(conn, row: Mapping[str, Any], columns: Sequence[str]) -> None:
    """
    INSERT explícito en ``ventas``; ``columns`` define orden y nombres (p. ej. espacios).
    """
    items = [(c, _norm_val(row.get(c))) for c in columns]
    cols_q = ", ".join(_quote_ident(c) for c, _ in items)
    ph = ", ".join(["%s"] * len(items))
    vals = [v for _, v in items]
    sql = f"INSERT INTO {VENTAS_TABLE} ({cols_q}) VALUES ({ph})"
    with conn.cursor() as cur:
        cur.execute(sql, vals)
