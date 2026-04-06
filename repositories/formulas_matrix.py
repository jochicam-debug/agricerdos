"""
Persistencia de la matriz de formulación sin columnas dinámicas en SQL.

Modelo: ``formula_rows`` (una fila por etapa / fila de precio) con ``cells`` JSONB
(mapa insumo/columna lógica → número). El orden de columnas para la UI se guarda
en ``formula_matrix_meta.column_keys``.

Normalización y validación: ``formulas_matrix_contract`` (única capa).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Optional

import pandas as pd
from psycopg2.extras import Json

from repositories import formulas_matrix_contract as _contract

logger = logging.getLogger("agricerdos")

META_SINGLETON = 1


def _is_costo_column(name: str) -> bool:
    """Columnas calculadas que no se persisten en JSONB (compat. nombre histórico)."""
    c = _contract.canonical_column_name(str(name))
    if c == "etapa":
        return False
    return _contract.is_blocked_from_cells(c)


def _json_adapter(val: dict[str, Any]) -> Json:
    return Json(val, dumps=lambda x: json.dumps(x, ensure_ascii=False))


def _load_column_order(cur) -> list[str]:
    cur.execute(
        "SELECT column_keys FROM formula_matrix_meta WHERE singleton = %s",
        (META_SINGLETON,),
    )
    row = cur.fetchone()
    if not row or row[0] is None:
        return []
    return [_contract.canonical_column_name(str(k)) for k in row[0]]


def _save_column_order(cur, keys: list[str]) -> None:
    canon = []
    seen: set[str] = set()
    for k in keys:
        ck = _contract.canonical_column_name(str(k))
        if ck == "etapa":
            if "etapa" not in seen:
                canon.append("etapa")
                seen.add("etapa")
        elif ck not in seen:
            canon.append(ck)
            seen.add(ck)
    cur.execute(
        """
        INSERT INTO formula_matrix_meta (singleton, column_keys)
        VALUES (%s, %s)
        ON CONFLICT (singleton) DO UPDATE SET column_keys = EXCLUDED.column_keys
        """,
        (META_SINGLETON, canon),
    )


def _merge_new_keys_into_meta(cur, new_keys: list[str]) -> None:
    """Añade claves al final de ``column_keys`` sin reordenar las existentes."""
    current = list(_load_column_order(cur))
    seen = set(current)
    for k in new_keys:
        ck = _contract.canonical_column_name(str(k))
        if ck == "etapa" or _contract.is_blocked_from_cells(ck):
            continue
        if ck not in seen:
            current.append(ck)
            seen.add(ck)
    if "etapa" not in seen:
        current.insert(0, "etapa")
    _save_column_order(cur, current)


def fetch_rows_raw(conn) -> list[tuple[int, int, str, dict[str, Any]]]:
    """Lista de (id, orden, etapa, cells) con claves en ``cells`` ya canónicas."""
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, orden, etapa, cells
            FROM formula_rows
            ORDER BY orden ASC, id ASC
            """
        )
        out = []
        for rid, orden, etapa, cells in cur.fetchall():
            if cells is None:
                cells = {}
            elif not isinstance(cells, dict):
                cells = dict(cells)
            clean = _contract.normalize_cells_for_read(
                {str(k): v for k, v in cells.items()}
            )
            out.append((int(rid), int(orden), str(etapa), clean))
        return out
    finally:
        cur.close()


def wide_dataframe_from_storage(
    conn,
    default_column_order: Optional[list[str]] = None,
) -> tuple[pd.DataFrame, list[str]]:
    """
    Devuelve (df_wide, columnas) en el formato histórico (columna ``etapa`` + insumos).
    Sin columna ``id`` en el DataFrame (la vista la recalcula).

    Orden: ``column_keys`` primero; claves solo en JSONB al final ordenadas;
    no se pierden claves huérfanas.
    """
    cur = conn.cursor()
    try:
        col_order = _load_column_order(cur)
    finally:
        cur.close()

    rows = fetch_rows_raw(conn)
    if not rows:
        if default_column_order:
            dc = [_contract.canonical_column_name(str(c)) for c in default_column_order]
            # etapa primero
            if "etapa" in dc:
                dc = ["etapa"] + [x for x in dc if x != "etapa"]
            else:
                dc = ["etapa"] + dc
            return pd.DataFrame(columns=dc), list(dc)
        return pd.DataFrame(), []

    all_keys: set[str] = set()
    for _, _, _, cells in rows:
        all_keys.update(cells.keys())

    final_cols = _contract.wide_final_columns(col_order, all_keys)

    records = []
    for _rid, _ord, etapa, cells in rows:
        rec: dict[str, Any] = {}
        for k in final_cols:
            if k == "etapa":
                rec["etapa"] = etapa
            else:
                rec[k] = cells.get(k, 0)
        records.append(rec)

    df = pd.DataFrame(records, columns=final_cols)
    return df, final_cols


def replace_from_wide_dataframe(
    conn,
    df: pd.DataFrame,
    column_order: Optional[list[str]] = None,
) -> None:
    """
    Reemplaza todas las filas a partir de un DataFrame ancho (sin DDL).
    Ignora columnas de costo calculado y ``id``. Normalización obligatoria vía contrato.
    """
    if df is None or df.empty:
        raise ValueError("DataFrame de formulación vacío")

    df_norm, col_etapa = _contract.normalize_wide_dataframe(df)
    cols_keep = [c for c in df_norm.columns if not _contract.should_drop_wide_column(c)]
    df_work = df_norm[cols_keep].copy()

    if column_order is not None:
        co = [_contract.canonical_column_name(str(c)) for c in column_order]
        front = [c for c in co if c in df_work.columns]
        tail = [c for c in df_work.columns if c not in front]
        df_work = df_work[front + tail]

    meta_keys = _contract.meta_keys_from_wide(df_work, col_etapa)
    per_row_cells: list[dict[str, int | float]] = []
    for _, row in df_work.iterrows():
        cells = _contract.cells_dict_from_row(row, list(df_work.columns), col_etapa)
        per_row_cells.append(cells)

    _contract.validate_meta_vs_cells(meta_keys, per_row_cells)

    cur = conn.cursor()
    try:
        cur.execute("DELETE FROM formula_rows")
        for i, (_, row) in enumerate(df_work.iterrows()):
            etapa_val = row[col_etapa]
            cells = per_row_cells[i]
            cur.execute(
                """
                INSERT INTO formula_rows (orden, etapa, cells)
                VALUES (%s, %s, %s)
                """,
                (i, str(etapa_val), _json_adapter(cells)),
            )
        _save_column_order(cur, meta_keys)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def update_precio_row_cells(conn, updates: dict[str, float]) -> None:
    """Actualiza claves en la fila cuya etapa empieza por 'precio' (sin DDL)."""
    if not updates:
        return
    canon_updates: dict[str, float] = {}
    for k, v in updates.items():
        ck = _contract.canonical_column_name(str(k))
        if ck == "etapa" or _contract.is_blocked_from_cells(ck):
            continue
        try:
            canon_updates[ck] = float(
                _contract.coerce_cell_value(ck, v)
                if ck in _contract.FLOAT_CELL_KEYS
                else float(v)
            )
        except (TypeError, ValueError):
            canon_updates[ck] = 0.0

    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, cells FROM formula_rows
            WHERE lower(trim(etapa)) LIKE 'precio%'
            ORDER BY orden ASC
            LIMIT 1
            """
        )
        row = cur.fetchone()
        if not row:
            return
        rid, cells = row[0], row[1] or {}
        if not isinstance(cells, dict):
            cells = dict(cells)
        merged = {str(k): v for k, v in cells.items()}
        merged.update(canon_updates)
        clean = _contract.normalize_cells_for_persist(merged)
        cur.execute(
            "UPDATE formula_rows SET cells = %s WHERE id = %s",
            (_json_adapter(clean), rid),
        )
        _merge_new_keys_into_meta(cur, list(canon_updates.keys()))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        cur.close()


def table_formula_rows_exists(conn) -> bool:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT 1 FROM information_schema.tables
            WHERE table_name = 'formula_rows'
              AND table_schema = ANY (current_schemas(true))
            LIMIT 1
            """
        )
        return cur.fetchone() is not None
    finally:
        cur.close()
