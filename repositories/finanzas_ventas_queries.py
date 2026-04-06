"""
SQL explícito para ventas de animales (tabla ``ventas``) e ingresos asociados.

Sin SELECT * salvo donde el contrato ya era amplio; preferir columnas listadas.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Mapping, Sequence

from config.tables import INGRESOS_EGRESOS_TABLE


def apply_ventas_schema_compat_updates(conn) -> None:
    """Migración ligera en caliente (misma semántica que la ruta histórica)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ventas
            SET peso_frigorifico = peso_matadero
            WHERE peso_frigorifico IS NULL
              AND peso_matadero IS NOT NULL
            """
        )
        cur.execute(
            """
            UPDATE ventas
            SET tipo_venta = 'capones'
            WHERE tipo_venta IS NULL OR TRIM(tipo_venta) = ''
            """
        )
    conn.commit()


def fetch_kpi_mes_actual(conn, inicio_mes: date, inicio_mes_siguiente: date) -> Mapping[str, Any]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COALESCE(SUM(cantidad), 0) AS animales_vendidos,
                COALESCE(SUM(peso_total), 0) AS kg_vendidos,
                COALESCE(SUM(precio_total), 0) AS facturacion
            FROM ventas
            WHERE fecha >= %s AND fecha < %s
            """,
            (inicio_mes.isoformat(), inicio_mes_siguiente.isoformat()),
        )
        row = cur.fetchone()
        return row or {}


def fetch_resumen_tipos_mes(conn, inicio_mes: date, inicio_mes_siguiente: date) -> list:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COALESCE(tipo_venta, 'capones') AS tipo_venta,
                COALESCE(SUM(cantidad), 0) AS cantidad,
                COALESCE(SUM(peso_total), 0) AS peso_total,
                COALESCE(SUM(precio_total), 0) AS precio_total
            FROM ventas
            WHERE fecha >= %s AND fecha < %s
            GROUP BY COALESCE(tipo_venta, 'capones')
            ORDER BY tipo_venta
            """,
            (inicio_mes.isoformat(), inicio_mes_siguiente.isoformat()),
        )
        return cur.fetchall()


def fetch_resumen_clientes_capones_mes(conn, inicio_mes: date, inicio_mes_siguiente: date) -> list:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                COALESCE(TRIM(cliente), 'Sin nombre') AS cliente,
                COALESCE(SUM(cantidad), 0)::numeric AS cantidad,
                COALESCE(SUM(COALESCE(peso_criadero, peso_total, 0)), 0)::numeric AS peso_total_criadero,
                COALESCE(SUM(COALESCE(peso_frigorifico, peso_matadero, 0)), 0)::numeric AS peso_total_matadero,
                COALESCE(SUM(precio), 0)::numeric AS precio,
                COALESCE(SUM(precio_total), 0)::numeric AS precio_total
            FROM ventas
            WHERE fecha >= %s AND fecha < %s
              AND (COALESCE(tipo_venta, 'capones') = 'capones')
            GROUP BY COALESCE(TRIM(cliente), 'Sin nombre')
            ORDER BY cliente
            """,
            (inicio_mes.isoformat(), inicio_mes_siguiente.isoformat()),
        )
        return cur.fetchall()


def fetch_ventas_historial_filtrado(conn, where_sql: str, params: Sequence[Any], limit: int) -> list:
    """``where_sql`` debe ser fragmento seguro (solo condiciones AND fijas en dominio)."""
    lim = int(max(1, min(limit, 5000)))
    sql = f"""
        SELECT
            id,
            fecha,
            tipo_venta,
            cliente,
            cantidad,
            peso_total,
            peso_promedio,
            precio_kg,
            precio,
            iva,
            precio_total,
            numero_factura,
            remito,
            observaciones,
            peso_criadero,
            COALESCE(peso_frigorifico, peso_matadero) AS peso_frigorifico,
            peso_res,
            rinde,
            peso_en_pie,
            CASE
                WHEN COALESCE(peso_criadero, peso_total) IS NOT NULL
                     AND COALESCE(peso_frigorifico, peso_matadero) IS NOT NULL
                THEN ROUND(((COALESCE(peso_criadero, peso_total) - COALESCE(peso_frigorifico, peso_matadero)))::numeric, 2)
                ELSE NULL
            END AS diferencia_peso
        FROM ventas
        WHERE ({where_sql})
        ORDER BY fecha DESC, id DESC
        LIMIT {lim}
    """
    with conn.cursor() as cur:
        cur.execute(sql, tuple(params))
        return cur.fetchall()


def insert_venta_animal(
    conn,
    *,
    fecha_db: date,
    tipo_venta: str,
    cliente: str,
    cantidad: int | None,
    peso_total: float | None,
    peso_promedio: float | None,
    precio_kg: float | None,
    precio: float | None,
    iva: float | None,
    precio_total: float | None,
    numero_factura: str | None,
    remito: str | None,
    observaciones: str | None,
    peso_criadero: float | None,
    peso_frigorifico: float | None,
    peso_res: float | None,
    rinde_val: float | None,
    peso_en_pie: float | None,
) -> int | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ventas (
                fecha, tipo_venta, cliente, cantidad, peso_total, peso_promedio,
                precio_kg, precio, iva, precio_total, numero_factura, remito,
                observaciones,
                peso_criadero, peso_matadero, peso_frigorifico, peso_res, rinde, peso_en_pie
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
            """,
            (
                fecha_db,
                tipo_venta,
                cliente,
                cantidad,
                peso_total,
                peso_promedio,
                precio_kg,
                precio,
                iva,
                precio_total,
                numero_factura,
                remito,
                observaciones,
                peso_criadero,
                None,
                peso_frigorifico,
                peso_res,
                rinde_val,
                peso_en_pie,
            ),
        )
        row = cur.fetchone()
        if not row:
            return None
        return row.get("id") if isinstance(row, dict) else row[0]


def insert_ingreso_egreso_from_venta(
    conn,
    *,
    fecha_db: date,
    categoria: str,
    descripcion: str,
    monto: float,
) -> None:
    sql = f"""
        INSERT INTO {INGRESOS_EGRESOS_TABLE}
        (fecha, tipo, categoria, descripcion, monto_)
        VALUES (%s, %s, %s, %s, %s)
    """
    with conn.cursor() as cur:
        cur.execute(sql, (fecha_db, "Ingreso", categoria, descripcion, monto))


def fetch_venta_row_for_edit(conn, venta_id: int) -> Mapping[str, Any] | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, fecha, tipo_venta, cliente, cantidad, peso_total, peso_promedio,
                   precio_kg, precio, iva, precio_total, numero_factura, remito,
                   observaciones, peso_criadero, peso_frigorifico, peso_matadero, peso_res, rinde, peso_en_pie
            FROM ventas WHERE id = %s
            """,
            (venta_id,),
        )
        row = cur.fetchone()
        return row


def update_venta_animal(
    conn,
    venta_id: int,
    *,
    fecha_db: date,
    tipo_venta: str,
    cliente: str,
    cantidad: int | None,
    peso_total: float | None,
    peso_promedio: float | None,
    precio_kg: float | None,
    precio: float | None,
    iva: float | None,
    precio_total: float | None,
    numero_factura: str | None,
    remito: str | None,
    observaciones: str | None,
    peso_criadero: float | None,
    peso_frigorifico: float | None,
    peso_res: float | None,
    rinde_val: float | None,
    peso_en_pie: float | None,
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ventas SET
                fecha = %s, tipo_venta = %s, cliente = %s, cantidad = %s,
                peso_total = %s, peso_promedio = %s, precio_kg = %s,
                precio = %s, iva = %s, precio_total = %s,
                numero_factura = %s, remito = %s,
                observaciones = %s, peso_criadero = %s, peso_frigorifico = %s,
                peso_res = %s, rinde = %s, peso_en_pie = %s
            WHERE id = %s
            """,
            (
                fecha_db,
                tipo_venta,
                cliente,
                cantidad,
                peso_total,
                peso_promedio,
                precio_kg,
                precio,
                iva,
                precio_total,
                numero_factura,
                remito,
                observaciones,
                peso_criadero,
                peso_frigorifico,
                peso_res,
                rinde_val,
                peso_en_pie,
                venta_id,
            ),
        )
        return int(cur.rowcount)


def fetch_ventas_rows_estadisticas(conn) -> list:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                id,
                fecha,
                COALESCE(tipo_venta, 'capones') AS tipo_venta,
                COALESCE(cliente, '') AS cliente,
                COALESCE(cantidad, 0) AS cantidad,
                COALESCE(peso_total, 0) AS peso_total,
                COALESCE(peso_promedio, 0) AS peso_promedio,
                COALESCE(precio_kg, 0) AS precio_kg,
                COALESCE(precio_total, 0) AS precio_total,
                COALESCE(peso_res, 0) AS peso_res,
                COALESCE(rinde, 0) AS rinde
            FROM ventas
            ORDER BY fecha ASC, id ASC
            """
        )
        return cur.fetchall()


def delete_venta_by_pk(conn, venta_id: int) -> int:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM ventas WHERE id = %s", (venta_id,))
        return int(cur.rowcount)
