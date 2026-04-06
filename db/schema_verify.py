"""
Comprobación de esquema PostgreSQL al arranque (solo lectura).

Política: ``search_path`` de la sesión (``current_schemas(true)``), no solo ``public``.

Variable de entorno ``AGRICERDOS_SKIP_SCHEMA_CHECK=1``: omite la verificación (solo desarrollo).
"""
from __future__ import annotations

import logging
import os
import re
from typing import List

from db.connection import db_conn
from db.migrations import _MIGRATIONS

logger = logging.getLogger("agricerdos")

# Tablas de negocio que deben existir y no están en el bloque baseline (carga histórica / núcleo).
_CORE_TABLES = (
    "madres",
    "nacimientos",
    "destete",
    "recria",
    "ventas",
    "formula_rows",
    "formula_matrix_meta",
)

# Una de las dos tablas de IA debe existir.
_IA_TABLES = ("inseminaciones", "inseminacion")

# (tabla, columna) que deben existir tras aplicar baseline + parches (antes añadidas en rutas).
_REQUIRED_COLUMNS: tuple[tuple[str, str], ...] = (
    ("alertas", "hora_envio"),
    ("alertas", "modo"),
    ("alertas", "tabla_origen"),
    ("alertas", "columna_etiqueta"),
    ("alertas", "fecha_fija"),
    ("alertas", "etiqueta_recordatorio"),
    ("alertas", "observaciones"),
    ("alertas", "numero_whatsapp_alerta"),
    ("ventas", "tipo_venta"),
    ("ventas", "peso_criadero"),
    ("ventas", "peso_matadero"),
    ("ventas", "peso_frigorifico"),
    ("ventas", "peso_res"),
    ("ventas", "rinde"),
    ("ventas", "peso_en_pie"),
    ("ventas", "peso_promedio"),
    ("ventas", "observaciones"),
    ("ventas", "precio"),
    ("ventas", "iva"),
    ("ventas", "numero_factura"),
    ("ventas", "remito"),
    ("precios", "insumo"),
    ("precios", "precio_kg"),
    ("precios", "etiqueta"),
    ("precios", "iva_105"),
    ("precios", "iva_21"),
    ("costos_capon_consumo", "precio_kg"),
    ("costos_capon_consumo", "iva_pct"),
    ("costos_capon_mensual", "reposicion_madres"),
    ("costos_capon_mensual", "reposicion_padrillo"),
    ("costos_capon_mensual", "otros_gastos"),
)


def _tables_from_baseline_migrations() -> list[str]:
    names: list[str] = []
    for _label, sql in _MIGRATIONS:
        u = sql.upper()
        if "CREATE TABLE" not in u or "IF NOT EXISTS" not in u:
            continue
        m = re.search(r"CREATE\s+TABLE\s+IF\s+NOT\s+EXISTS\s+([a-zA-Z0-9_]+)", sql, re.I)
        if m:
            names.append(m.group(1).lower())
    return names


def _table_exists(cur, table: str) -> bool:
    cur.execute(
        """
        SELECT 1 FROM information_schema.tables
        WHERE table_type = 'BASE TABLE'
          AND table_name = %s
          AND table_schema = ANY (current_schemas(true))
        LIMIT 1
        """,
        (table,),
    )
    return cur.fetchone() is not None


def _column_exists(cur, table: str, column: str) -> bool:
    cur.execute(
        """
        SELECT 1 FROM information_schema.columns
        WHERE table_name = %s
          AND column_name = %s
          AND table_schema = ANY (current_schemas(true))
        LIMIT 1
        """,
        (table, column),
    )
    return cur.fetchone() is not None


def collect_schema_errors(conn) -> List[str]:
    errors: list[str] = []
    cur = conn.cursor()
    try:
        for t in sorted(set(_tables_from_baseline_migrations())):
            if not _table_exists(cur, t):
                errors.append(f"Falta tabla base requerida: {t}")

        for t in _CORE_TABLES:
            if not _table_exists(cur, t):
                errors.append(f"Falta tabla núcleo: {t}")

        if not any(_table_exists(cur, t) for t in _IA_TABLES):
            errors.append(
                "Falta tabla de inseminación: debe existir 'inseminaciones' o 'inseminacion'"
            )

        for table, col in _REQUIRED_COLUMNS:
            if not _table_exists(cur, table):
                continue
            if not _column_exists(cur, table, col):
                errors.append(f"Falta columna {table}.{col}")
    finally:
        cur.close()
    return errors


def verify_schema_on_startup(app) -> None:
    if os.environ.get("AGRICERDOS_SKIP_SCHEMA_CHECK", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        logger.warning(
            "AGRICERDOS_SKIP_SCHEMA_CHECK activo: no se validó el esquema PostgreSQL"
        )
        return

    with app.app_context():
        with db_conn() as conn:
            errors = collect_schema_errors(conn)

    if errors:
        msg = (
            "El esquema PostgreSQL no cumple los requisitos mínimos. "
            "Ejecute `python scripts/apply_baseline_schema.py` (y migraciones Alembic si aplica) "
            "antes de levantar la app.\n\n"
            + "\n".join(f"  - {e}" for e in errors)
        )
        raise RuntimeError(msg)

    logger.info("Verificación de esquema PostgreSQL: OK")
