"""
Escrituras puntuales para tablas de alimentación (stock, historial, costos, precios).

Evita DELETE total + to_sql. Los nombres de columna con espacios se citan en SQL.

**Snapshots (sin recálculo automático)**  
Las filas insertadas en ``costos_alimentacion`` (y el historial de elaboraciones) son
**valores congelados** al momento del registro de la elaboración: reflejan precios y
cantidades vigentes entonces. Si más tarde cambia la tabla ``precios`` o la
formulación, **no** se actualizan filas ya guardadas. Eso es intencional (trazabilidad
del costo registrado), no un bug.

Precios (tabla ``precios``): ``insumo`` es la clave estable (slug canónico); las
actualizaciones son UPSERT lógico (UPDATE + INSERT si no existe fila). Contrato de
dominio y sync con ``formula_rows``: ``services.precios_insumos``.
"""
from __future__ import annotations

import math
from decimal import Decimal
from typing import Any, Mapping


def _qi(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


def _py_val(v: Any) -> Any:
    if hasattr(v, "item"):
        try:
            return v.item()
        except Exception:
            pass
    if isinstance(v, Decimal):
        return float(v)
    return v


def insert_wide_row(conn, table: str, row: Mapping[str, Any]) -> None:
    """
    INSERT dinámico según claves del dict (valores ya listos para el driver).

    Para ``costos_alimentacion`` / ``historial_elaboraciones``, cada llamada añade una
    fila de **snapshot**; ver docstring del módulo.
    """
    row = {k: _py_val(v) for k, v in row.items()}
    keys = list(row.keys())
    if not keys:
        return
    cols = ", ".join(_qi(k) for k in keys)
    ph = ", ".join(["%s"] * len(keys))
    vals = [row[k] for k in keys]
    sql = f"INSERT INTO {table} ({cols}) VALUES ({ph})"
    with conn.cursor() as cur:
        cur.execute(sql, vals)


def stock_ensure_insumo(conn, insumo: str) -> None:
    with conn.cursor() as cur:
        cur.execute('SELECT 1 FROM stock_insumos WHERE "Insumo" = %s', (insumo,))
        if cur.fetchone() is None:
            cur.execute(
                'INSERT INTO stock_insumos ("Insumo", "Ingreso (kg)", "Utilizado (kg)") VALUES (%s, 0, 0)',
                (insumo,),
            )


def stock_add_utilizado(conn, insumo: str, delta_kg: float) -> None:
    """Suma a ``Utilizado (kg)`` (delta puede ser negativo al revertir elaboración)."""
    insumo = (insumo or "").strip()
    if not insumo:
        return
    stock_ensure_insumo(conn, insumo)
    with conn.cursor() as cur:
        cur.execute(
            'UPDATE stock_insumos SET "Utilizado (kg)" = COALESCE("Utilizado (kg)", 0) + %s WHERE "Insumo" = %s',
            (float(delta_kg), insumo),
        )


def stock_set_ingreso(conn, insumo: str, ingreso_kg: float) -> int:
    with conn.cursor() as cur:
        cur.execute(
            'UPDATE stock_insumos SET "Ingreso (kg)" = %s WHERE "Insumo" = %s',
            (float(ingreso_kg), insumo.strip()),
        )
        return int(cur.rowcount)


def stock_delete_insumo(conn, insumo: str) -> int:
    with conn.cursor() as cur:
        cur.execute('DELETE FROM stock_insumos WHERE "Insumo" = %s', (insumo.strip(),))
        return int(cur.rowcount)


def stock_add_ingreso_nuevo(conn, insumo: str, ingreso_kg: float) -> None:
    """Alta de ingreso: suma a fila existente o inserta."""
    insumo = insumo.strip()
    if not insumo:
        return
    with conn.cursor() as cur:
        cur.execute('SELECT 1 FROM stock_insumos WHERE "Insumo" = %s', (insumo,))
        if cur.fetchone() is None:
            cur.execute(
                'INSERT INTO stock_insumos ("Insumo", "Ingreso (kg)", "Utilizado (kg)") VALUES (%s, %s, 0)',
                (insumo, float(ingreso_kg)),
            )
        else:
            cur.execute(
                'UPDATE stock_insumos SET "Ingreso (kg)" = COALESCE("Ingreso (kg)", 0) + %s WHERE "Insumo" = %s',
                (float(ingreso_kg), insumo),
            )


def _floatish(v: Any) -> float | None:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (int, float)):
        if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
            return None
        return float(v)
    try:
        return float(str(v).strip().replace(",", "."))
    except (ValueError, TypeError):
        return None


def fetch_historial_rows_matching(
    conn,
    fecha: str,
    etapa: str,
    kilos: float,
) -> list[dict[str, Any]]:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT * FROM historial_elaboraciones
            WHERE TRIM(CAST("Fecha" AS TEXT)) = TRIM(%s)
              AND "Etapa" = %s
              AND ABS(CAST("Kilos elaborados" AS DOUBLE PRECISION) - %s) < 0.0001
            """,
            (fecha.strip(), etapa.strip(), float(kilos)),
        )
        desc = cur.description
        colnames = [d[0] for d in desc] if desc else []
        return [dict(zip(colnames, row)) for row in cur.fetchall()]


def aggregate_insumos_from_historial_rows(rows: list[dict[str, Any]]) -> dict[str, float]:
    """Suma cantidades por insumo (columnas dinámicas) de una o más filas de historial."""
    skip = {"Fecha", "Etapa", "Kilos elaborados", "Costo fijo ($)"}
    acc: dict[str, float] = {}
    for row in rows:
        for k, v in row.items():
            if k in skip:
                continue
            fv = _floatish(v)
            if fv is None or fv == 0:
                continue
            acc[k] = acc.get(k, 0.0) + fv
    return acc


def delete_historial_elaboracion(
    conn,
    fecha: str,
    etapa: str,
    kilos: float,
) -> int:
    """Borra filas que coinciden con la clave lógica (fecha/etapa/kilos elaborados)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM historial_elaboraciones
            WHERE TRIM(CAST("Fecha" AS TEXT)) = TRIM(%s)
              AND "Etapa" = %s
              AND ABS(CAST("Kilos elaborados" AS DOUBLE PRECISION) - %s) < 0.0001
            """,
            (fecha.strip(), etapa.strip(), float(kilos)),
        )
        return int(cur.rowcount)


def delete_costo_alimentacion(
    conn,
    fecha: str,
    etapa: str,
    kilos_str: str,
) -> int:
    """``kilos_str`` es el valor como lo envía el formulario (string)."""
    with conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM costos_alimentacion
            WHERE TRIM(CAST("Fecha" AS TEXT)) = TRIM(%s)
              AND TRIM(CAST("Etapa" AS TEXT)) = TRIM(%s)
              AND TRIM(CAST("Kilos" AS TEXT)) = TRIM(%s)
            """,
            (fecha.strip(), etapa.strip(), str(kilos_str).strip()),
        )
        return int(cur.rowcount)


def delete_costo_alimentacion_by_kilos_numeric(
    conn,
    fecha: str,
    etapa: str,
    kilos: float,
) -> int:
    with conn.cursor() as cur:
        cur.execute(
            """
            DELETE FROM costos_alimentacion
            WHERE TRIM(CAST("Fecha" AS TEXT)) = TRIM(%s)
              AND TRIM(CAST("Etapa" AS TEXT)) = TRIM(%s)
              AND ABS(CAST("Kilos" AS DOUBLE PRECISION) - %s) < 0.0001
            """,
            (fecha.strip(), etapa.strip(), float(kilos)),
        )
        return int(cur.rowcount)


def upsert_precio_insumo_parcial(
    conn,
    col_precio_quoted: str,
    insumo: str,
    precio: float,
    *,
    etiqueta_si_insert: str,
) -> None:
    """
    Actualiza solo la columna de precio; en INSERT incluye ``etiqueta_si_insert``.
    Usado al sincronizar desde la fila Precio de formulación (sin tocar IVA en UPDATE).
    """
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE precios SET {col_precio_quoted} = %s WHERE insumo = %s",
            (float(precio), insumo),
        )
        if cur.rowcount == 0:
            cur.execute(
                f"INSERT INTO precios (insumo, etiqueta, {col_precio_quoted}) VALUES (%s, %s, %s)",
                (insumo, etiqueta_si_insert, float(precio)),
            )


def upsert_precio_insumo_completo(
    conn,
    col_precio_quoted: str,
    insumo: str,
    etiqueta: str,
    precio: float,
    iva_105: bool,
    iva_21: bool,
) -> None:
    """Pantalla editar precios: etiqueta, precio base, flags IVA por fila canónica."""
    with conn.cursor() as cur:
        cur.execute(
            f"UPDATE precios SET etiqueta = %s, {col_precio_quoted} = %s, "
            f"iva_105 = %s, iva_21 = %s WHERE insumo = %s",
            (etiqueta, float(precio), bool(iva_105), bool(iva_21), insumo),
        )
        if cur.rowcount == 0:
            cur.execute(
                f"INSERT INTO precios (insumo, etiqueta, {col_precio_quoted}, iva_105, iva_21) "
                f"VALUES (%s, %s, %s, %s, %s)",
                (insumo, etiqueta, float(precio), bool(iva_105), bool(iva_21)),
            )
