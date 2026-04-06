"""
Contrato canónico para ``formula_rows.cells`` (JSONB) y alineación con ``column_keys``.

Toda normalización / validación de persistencia debe pasar por aquí para evitar
basura en JSONB y divergencia con la UI.

Variables de entorno:
- ``AGRICERDOS_FORMULAS_STRICT_VALIDATE``: ``1`` para rechazar valores no numéricos al
  persistir y fallar si hay claves en ``cells`` ausentes en ``column_keys``; por defecto
  los no numéricos se fuerzan a 0 (con log) y las inconsistencias de meta solo advierten.
"""
from __future__ import annotations

import logging
import os
import re
import unicodedata
from typing import Any, Iterable

import pandas as pd

logger = logging.getLogger("agricerdos")

def _env_truthy(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes")


def strict_validation_enabled() -> bool:
    """``AGRICERDOS_FORMULAS_STRICT_VALIDATE`` — rechaza valores no numéricos y claves fuera de meta."""
    return _env_truthy("AGRICERDOS_FORMULAS_STRICT_VALIDATE")

# Columnas de la fila Precio que deben persistirse como float (resto: int si es entero)
FLOAT_CELL_KEYS = frozenset({"nursery", "transicion", "nucleo_0", "nucleo_00"})

# Prefijos / nombres de columnas calculadas que nunca deben ir a ``cells``
_COSTO_FRAGMENTS = (
    "costo_x_tonelada",
    "costo_x_kg",
)


class FormulaMatrixValidationError(ValueError):
    """Datos de formulación incompatibles con el contrato (guardado bloqueado)."""


def canonical_insumo_key(name: str) -> str:
    """
    Clave canónica para columnas de insumo / núcleo en la matriz.

    Reglas: minúsculas, sin tildes (NFKD sin marcas), espacios y guiones → ``_``,
    colapsa ``_`` repetidos, sin espacios laterales.
    """
    if name is None:
        return ""
    s = str(name).strip()
    if not s:
        return ""
    s = s.lower()
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    s = re.sub(r"[\s\-]+", "_", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def canonical_column_name(col: str) -> str:
    """
    Nombre de columna lógica para DataFrame ancho y claves en ``cells``.
    La columna de etapa siempre se normaliza al literal ``etapa``.
    """
    c = str(col).strip()
    if canonical_insumo_key(c) == "etapa" or c.lower() == "etapa":
        return "etapa"
    return canonical_insumo_key(c)


def is_blocked_from_cells(key: str) -> bool:
    """Claves que no deben persistirse dentro de ``cells`` (solo ``etapa`` va en columna SQL)."""
    k = canonical_insumo_key(key)
    if not k or k == "etapa":
        return True
    if k == "id":
        return True
    n = k.lower()
    if n in _COSTO_FRAGMENTS:
        return True
    if "costo" in n and "tonelada" in n:
        return True
    if n.startswith("costo_x_") and "kg" in n:
        return True
    return False


def should_drop_wide_column(col: str) -> bool:
    """Columnas del DataFrame ancho que no entran al persistir filas (costos, id)."""
    c = canonical_column_name(str(col))
    if c == "etapa":
        return False
    if c == "id":
        return True
    return is_blocked_from_cells(c)


def coerce_cell_value(
    key: str,
    raw: Any,
    *,
    strict: bool | None = None,
    log_invalid: bool = True,
) -> int | float:
    """
    Convierte un valor de celda a número según el contrato.
    ``NaN`` / vacío → 0. Enteros se guardan como ``int`` salvo claves en FLOAT_CELL_KEYS.
    """
    use_strict = strict_validation_enabled() if strict is None else strict
    if raw is None or (isinstance(raw, float) and pd.isna(raw)):
        return 0.0 if key in FLOAT_CELL_KEYS else 0
    s = str(raw).strip()
    if s == "" or s.lower() in ("nan", "none"):
        return 0.0 if key in FLOAT_CELL_KEYS else 0
    try:
        x = float(s.replace(",", "."))
    except (TypeError, ValueError) as e:
        if use_strict:
            raise FormulaMatrixValidationError(
                f"Valor no numérico para clave {key!r}: {raw!r}"
            ) from e
        if log_invalid:
            logger.warning("formulas_matrix: valor no numérico para %r → 0: %r", key, raw)
        return 0.0 if key in FLOAT_CELL_KEYS else 0
    if key in FLOAT_CELL_KEYS:
        return float(x)
    if abs(x - int(x)) < 1e-9:
        return int(round(x))
    return float(x)


def merge_duplicate_cell_keys(cells: dict[str, Any]) -> dict[str, Any]:
    """
    Varias claves que canonicalizan igual en un mismo dict: una sola entrada
    (gana la última en el orden de iteración).
    """
    out: dict[str, Any] = {}
    for k, v in cells.items():
        ck = canonical_column_name(str(k))
        if ck == "etapa" or is_blocked_from_cells(ck):
            continue
        out[ck] = v
    return out


def normalize_cells_for_persist(cells: dict[str, Any]) -> dict[str, int | float]:
    """Limpia claves y valores para un único row.cells antes de JSONB."""
    merged = merge_duplicate_cell_keys(cells)
    out: dict[str, int | float] = {}
    for k, raw in merged.items():
        ck = canonical_column_name(k)
        if is_blocked_from_cells(ck):
            continue
        out[ck] = coerce_cell_value(ck, raw, strict=None, log_invalid=True)
    return out


def normalize_cells_for_read(cells: dict[str, Any]) -> dict[str, int | float]:
    """Misma forma canónica que al persistir, sin logs ruidosos en cada GET."""
    merged = merge_duplicate_cell_keys(cells)
    out: dict[str, int | float] = {}
    for k, raw in merged.items():
        ck = canonical_column_name(k)
        if is_blocked_from_cells(ck):
            continue
        out[ck] = coerce_cell_value(ck, raw, strict=False, log_invalid=False)
    return out


def wide_final_columns(
    column_keys_meta: list[str],
    all_keys_in_cells: Iterable[str],
) -> list[str]:
    """
    Orden de columnas del DataFrame ancho: fuente de verdad de orden = ``column_keys``;
    las claves presentes solo en JSONB se añaden al final (orden estable), sin perder datos.
    """
    all_k = {canonical_column_name(x) for x in all_keys_in_cells if x}
    all_k.discard("etapa")

    final: list[str] = []
    seen: set[str] = set()

    meta = [canonical_column_name(x) for x in column_keys_meta]
    if meta:
        for k in meta:
            if k == "etapa":
                if "etapa" not in seen:
                    final.append("etapa")
                    seen.add("etapa")
            elif k in all_k and k not in seen:
                final.append(k)
                seen.add(k)

    if "etapa" not in seen:
        final.insert(0, "etapa")
        seen.add("etapa")

    for k in sorted(all_k):
        if k not in seen:
            final.append(k)
            seen.add(k)

    return final


def normalize_wide_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    """
    Renombra columnas a nombres canónicos y fusiona columnas duplicadas (última gana).

    Returns:
        (df_norm, col_etapa_name) — ``col_etapa_name`` es siempre ``etapa`` si existe.
    """
    if df is None or df.empty:
        raise FormulaMatrixValidationError("DataFrame de formulación vacío")

    df = df.copy()
    orig_cols = list(df.columns)
    canon_to_orig: list[tuple[str, str]] = []
    for c in orig_cols:
        canon_to_orig.append((canonical_column_name(str(c)), str(c)))

    etapa_sources = [o for ca, o in canon_to_orig if ca == "etapa"]
    if not etapa_sources:
        raise FormulaMatrixValidationError("Falta columna etapa")

    # Un solo bloque de columnas renombradas: última columna gana en duplicados
    arrays: dict[str, Any] = {}
    order: list[str] = []
    for canon, orig in canon_to_orig:
        if canon in arrays:
            logger.warning(
                "formulas_matrix: columnas duplicadas tras canonicalizar → usa última: %r",
                canon,
            )
        arrays[canon] = df[orig].values
        if canon not in order:
            order.append(canon)

    df2 = pd.DataFrame({k: arrays[k] for k in order})
    return df2, "etapa"


def meta_keys_from_wide(df: pd.DataFrame, col_etapa: str = "etapa") -> list[str]:
    """Lista ``column_keys`` para meta: etapa + insumos en orden de columnas del DF."""
    if col_etapa not in df.columns:
        raise FormulaMatrixValidationError("Falta columna etapa")
    keys: list[str] = ["etapa"]
    for c in df.columns:
        if c == col_etapa:
            continue
        if is_blocked_from_cells(c):
            continue
        ck = canonical_column_name(c)
        if ck != "etapa" and ck not in keys:
            keys.append(ck)
    return keys


def cells_dict_from_row(row: pd.Series, keys: Iterable[str], col_etapa: str) -> dict[str, int | float]:
    """Construye cells JSONB desde una fila del DataFrame normalizado."""
    out: dict[str, int | float] = {}
    for k in keys:
        if k == col_etapa or should_drop_wide_column(k):
            continue
        ck = canonical_column_name(k)
        if ck == "etapa":
            continue
        raw = row[k] if k in row.index else row.get(k)
        out[ck] = coerce_cell_value(ck, raw, strict=None, log_invalid=True)
    return out


def validate_meta_vs_cells(meta_keys: list[str], per_row_cells: list[dict[str, int | float]]) -> None:
    """
    Tras normalizar, toda clave en cells debe aparecer en meta (salvo etapa).
    Si hay claves huérfanas, en modo estricto falla; si no, solo log.
    """
    meta_set = {canonical_column_name(k) for k in meta_keys}
    meta_set.discard("etapa")
    for cells in per_row_cells:
        for ck in cells:
            if ck not in meta_set:
                msg = f"Clave en cells no incluida en column_keys: {ck!r}"
                if strict_validation_enabled():
                    raise FormulaMatrixValidationError(msg)
                logger.warning("formulas_matrix: %s (ajuste en próximo guardado completo)", msg)
