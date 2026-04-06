#!/usr/bin/env python3
"""
Migra la tabla ancha legacy ``formulas`` (columnas dinámicas) a ``formula_rows`` + meta.

Idempotente: si ``formula_rows`` ya tiene filas, no hace nada salvo ``--force``.

Ejecución:

    python scripts/migrate_formulas_wide_to_formula_rows.py
    python scripts/migrate_formulas_wide_to_formula_rows.py --force

Requiere el mismo entorno de conexión que la app.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

from flask import Flask  # noqa: E402

from config.settings import init_app_config  # noqa: E402
from db.connection import get_connection, register_db_app  # noqa: E402
from repositories import formulas_matrix as fmx  # noqa: E402


def _es_costo_col(name: str) -> bool:
    n = str(name).lower().strip()
    if n == "etapa":
        return False
    return (
        "costo_x_tonelada" in n
        or n == "costo_x_kg"
        or ("costo" in n and "tonelada" in n)
        or (n.startswith("costo_x_") and "kg" in n)
    )


def _wide_from_legacy_formulas(conn) -> pd.DataFrame | None:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT 1 FROM information_schema.tables
            WHERE table_name = 'formulas'
              AND table_schema = ANY (current_schemas(true))
            """
        )
        if not cur.fetchone():
            return None
    finally:
        cur.close()
    df = pd.read_sql_query("SELECT * FROM formulas", conn)
    if df.empty:
        return None
    df.columns = [str(c).strip() for c in df.columns]
    return df


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--force",
        action="store_true",
        help="Vaciar formula_rows y volver a migrar aunque ya haya datos",
    )
    args = p.parse_args()

    app = Flask(__name__)
    app.config["TESTING"] = True
    init_app_config(app)
    register_db_app(app)

    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM formula_rows")
        n = int(cur.fetchone()[0])
        cur.close()
        if n > 0 and not args.force:
            print("formula_rows ya contiene datos; omitir (use --force para repetir).")
            return 0

        legacy = _wide_from_legacy_formulas(conn)
        if legacy is None or legacy.empty:
            print("No hay tabla formulas o está vacía; insertando datos por defecto.")
            mod = __import__("services.precios_insumos", fromlist=["FORMULAS_DEFAULT_DATA"])
            df = pd.DataFrame(mod.FORMULAS_DEFAULT_DATA)
            fmx.replace_from_wide_dataframe(conn, df)
            print("OK: formula_rows poblada desde FORMULAS_DEFAULT_DATA.")
            return 0

        if args.force:
            cur = conn.cursor()
            cur.execute("DELETE FROM formula_rows")
            cur.execute(
                """
                INSERT INTO formula_matrix_meta (singleton, column_keys)
                VALUES (1, ARRAY[]::TEXT[])
                ON CONFLICT (singleton) DO UPDATE SET column_keys = ARRAY[]::TEXT[]
                """
            )
            conn.commit()
            cur.close()

        drop = {"id"} | {c for c in legacy.columns if _es_costo_col(c)}
        cols = [c for c in legacy.columns if c not in drop]
        if "etapa" not in cols:
            print("ERROR: formulas sin columna etapa")
            return 1
        ordered = ["etapa"] + [c for c in cols if c != "etapa"]
        legacy = legacy[ordered]
        fmx.replace_from_wide_dataframe(conn, legacy, column_order=ordered)
        print(f"OK: migradas {len(legacy)} filas desde formulas → formula_rows.")
    finally:
        try:
            conn.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
