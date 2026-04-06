"""
Contrato y persistencia lógica de la matriz de formulación (sin depender de PostgreSQL).

Integración real: opcional con ``TEST_DATABASE_URL`` / ``DATABASE_URL``.
"""
from __future__ import annotations

import os

import pandas as pd
import pytest

from repositories import formulas_matrix_contract as C
from repositories import formulas_matrix as FMX

needs_pg_mutation = pytest.mark.skipif(
    not (
        os.getenv("AGRICERDOS_RUN_FORMULAS_PG_TESTS")
        and (os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL"))
    ),
    reason="Mutación en formula_rows: AGRICERDOS_RUN_FORMULAS_PG_TESTS=1 y URL de BD.",
)


def test_canonical_insumo_key_unifies_variants():
    assert C.canonical_insumo_key("Maíz") == "maiz"
    assert C.canonical_insumo_key("  maiz ") == "maiz"
    assert C.canonical_insumo_key("Expeller-Soja") == "expeller_soja"
    assert C.canonical_column_name("Etapa") == "etapa"


def test_normalize_cells_merges_duplicate_semantic_keys():
    raw = {"Maiz": 10, " maíz ": 20, "nursery": "1,5"}
    out = C.normalize_cells_for_persist(raw)
    assert "maiz" in out
    assert out["maiz"] == 20
    assert out["nursery"] == 1.5


def test_blocked_cost_columns_not_in_cells():
    raw = {"maiz": 1, "costo_x_tonelada": 999, "costo_x_kg": 8}
    out = C.normalize_cells_for_persist(raw)
    assert out == {"maiz": 1}


def test_wide_final_columns_meta_first_orphans_sorted():
    meta = ["etapa", "b", "a"]
    all_k = {"b", "a", "zeta"}
    cols = C.wide_final_columns(meta, all_k)
    assert cols[0] == "etapa"
    assert cols[1:3] == ["b", "a"]
    assert cols[3] == "zeta"


def test_normalize_wide_dataframe_duplicate_columns_last_wins():
    df = pd.DataFrame([[1, 2, "p"]], columns=["Maiz", " maiz ", "etapa"])
    dn, ce = C.normalize_wide_dataframe(df)
    assert ce == "etapa"
    assert list(dn.columns) == ["maiz", "etapa"]
    assert int(dn.loc[0, "maiz"]) == 2


def test_in_memory_roundtrip_matches_numeric_values():
    df = pd.DataFrame(
        [
            {"etapa": "Precio ($/kg)", "maiz": 100, "costo_x_tonelada": 0},
            {"etapa": "gestacion", "maiz": 50, "costo_x_tonelada": 999},
        ]
    )
    dn, ce = C.normalize_wide_dataframe(df)
    cols_keep = [c for c in dn.columns if not C.should_drop_wide_column(c)]
    dw = dn[cols_keep]
    meta = C.meta_keys_from_wide(dw, ce)
    row_cells = [C.cells_dict_from_row(r, list(dw.columns), ce) for _, r in dw.iterrows()]
    all_k = set().union(*(x.keys() for x in row_cells))
    final_cols = C.wide_final_columns(meta, all_k)
    recs = []
    for i, (_, r) in enumerate(dw.iterrows()):
        cells = row_cells[i]
        rec = {k: cells.get(k, 0) for k in final_cols if k != "etapa"}
        rec["etapa"] = r[ce]
        recs.append(rec)
    back = pd.DataFrame(recs)[final_cols]
    assert back.loc[0, "maiz"] == 100
    assert back.loc[1, "maiz"] == 50
    assert "costo_x_tonelada" not in back.columns


def test_coerce_invalid_string_strict(monkeypatch):
    monkeypatch.setenv("AGRICERDOS_FORMULAS_STRICT_VALIDATE", "1")
    with pytest.raises(C.FormulaMatrixValidationError):
        C.coerce_cell_value("maiz", "no_es_numero", strict=None, log_invalid=False)


def test_coerce_invalid_string_permissive(monkeypatch):
    monkeypatch.delenv("AGRICERDOS_FORMULAS_STRICT_VALIDATE", raising=False)
    assert C.coerce_cell_value("maiz", "x", strict=False, log_invalid=False) == 0


@pytest.fixture
def pg_conn():
    from urllib.parse import unquote, urlparse

    from app import app as flask_app
    from db.connection import get_connection, register_db_app

    register_db_app(flask_app)
    raw = os.getenv("TEST_DATABASE_URL") or os.getenv("DATABASE_URL")
    u = urlparse(raw.strip())
    flask_app.config["PGHOST"] = u.hostname or "localhost"
    flask_app.config["PGPORT"] = str(u.port or 5432)
    path = (u.path or "").lstrip("/")
    flask_app.config["PGDATABASE"] = path.split("?")[0].split("/")[0] if path else "postgres"
    if u.username:
        flask_app.config["PGUSER"] = unquote(u.username)
    if u.password is not None:
        flask_app.config["PGPASSWORD"] = unquote(u.password)
    conn = get_connection()
    yield conn
    conn.close()


@needs_pg_mutation
def test_pg_roundtrip_replace_and_wide(pg_conn):
    if not FMX.table_formula_rows_exists(pg_conn):
        pytest.skip("formula_rows no existe en esta BD de prueba")

    cur = pg_conn.cursor()
    cur.execute("SELECT COUNT(*) FROM formula_rows")
    n_before = cur.fetchone()[0]
    cur.close()

    df = pd.DataFrame(
        [
            {"etapa": "Precio ($/kg)", "maiz": 1.5, "alfalfa": 2},
            {"etapa": "gestacion", "maiz": 100, "alfalfa": 0},
        ]
    )
    try:
        FMX.replace_from_wide_dataframe(pg_conn, df)
        wide, cols = FMX.wide_dataframe_from_storage(pg_conn)
        assert "etapa" in cols and "maiz" in cols
        g = wide[wide["etapa"].astype(str).str.contains("gestacion", case=False)]
        assert not g.empty
        assert float(g.iloc[0]["maiz"]) == 100.0
    finally:
        pg_conn.rollback()


@needs_pg_mutation
def test_pg_precio_row_partial_update_merges_meta(pg_conn):
    if not FMX.table_formula_rows_exists(pg_conn):
        pytest.skip("formula_rows no existe en esta BD de prueba")

    df = pd.DataFrame(
        [
            {"etapa": "Precio ($/kg)", "maiz": 1.0},
            {"etapa": "gestacion", "maiz": 10},
        ]
    )
    try:
        FMX.replace_from_wide_dataframe(pg_conn, df)
        FMX.update_precio_row_cells(pg_conn, {"nursery": 3.25})
        wide, cols = FMX.wide_dataframe_from_storage(pg_conn)
        p = wide[wide["etapa"].astype(str).str.lower().str.startswith("precio")]
        assert not p.empty
        assert "nursery" in cols
        assert float(p.iloc[0]["nursery"]) == pytest.approx(3.25)
    finally:
        pg_conn.rollback()
