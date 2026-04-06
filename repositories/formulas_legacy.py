"""
Lectura opcional de la tabla SQL legacy ``formulas`` (modelo ancho con DDL histórico).

Solo debe usarse durante transición cuando ``formula_rows`` aún no existe o no está poblada.
Desactivado por defecto para evitar dependencia implícita del legado.

Variable de entorno:

* ``AGRICERDOS_LEGACY_FORMULAS_TABLE_READ`` — ``1`` / ``true`` / ``yes`` para permitir
  ``SELECT * FROM formulas`` desde código de aplicación (p. ej. migración canónica de ``precios``).

Política por entorno y checklist: ``docs/operacion_formulas_matrix.md``.
Antes de desplegar en producción consolidada: ejecutar
``scripts/migrate_formulas_wide_to_formula_rows.py``, verificar con
``scripts/check_formulas_readiness.py``, respaldo (``pg_dump``) y retirar la tabla
``formulas`` cuando ya no sea necesaria.
"""
from __future__ import annotations

import os

import pandas as pd


def legacy_formulas_sql_read_enabled() -> bool:
    return os.environ.get("AGRICERDOS_LEGACY_FORMULAS_TABLE_READ", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def fetch_legacy_formulas_wide_if_allowed(conn) -> pd.DataFrame | None:
    """
    Si el flag está activo y existe la tabla ``formulas``, devuelve un DataFrame ancho.
    Si no, ``None`` (el llamador debe usar solo ``formula_rows``).
    """
    if not legacy_formulas_sql_read_enabled():
        return None
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT 1 FROM information_schema.tables
            WHERE table_name = 'formulas'
              AND table_schema = ANY (current_schemas(true))
            LIMIT 1
            """
        )
        if cur.fetchone() is None:
            return None
    finally:
        cur.close()
    df = pd.read_sql_query("SELECT * FROM formulas", conn)
    if df.empty:
        return None
    df.columns = [str(c).strip() for c in df.columns]
    return df
