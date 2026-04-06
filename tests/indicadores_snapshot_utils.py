"""
Serialización determinística del contexto de indicadores para snapshots JSON.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd


def normalize_for_snapshot(obj: Any, *, float_decimals: int = 4) -> Any:
    """Convierte a estructura JSON-serializable con orden y redondeo estables."""
    if obj is None:
        return None
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, str):
        # Misma semántica visual; evita diff por codificación del guión en rangos (U+2013).
        return obj.replace("\u2013", "-").replace("\u2014", "-")
    if isinstance(obj, (int, np.integer)) and not isinstance(obj, bool):
        return int(obj)
    if isinstance(obj, float):
        if math.isnan(obj) or math.isinf(obj):
            return None
        return round(float(obj), float_decimals)
    if isinstance(obj, (np.floating,)):
        return normalize_for_snapshot(float(obj), float_decimals=float_decimals)
    if isinstance(obj, Decimal):
        return round(float(obj), float_decimals)
    if isinstance(obj, (pd.Timestamp, datetime)):
        return pd.Timestamp(obj).isoformat()
    if isinstance(obj, date) and not isinstance(obj, datetime):
        return obj.isoformat()
    if isinstance(obj, pd.Period):
        return str(obj)
    if isinstance(obj, dict):
        return {str(k): normalize_for_snapshot(v, float_decimals=float_decimals) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))}
    if isinstance(obj, (list, tuple)):
        return [normalize_for_snapshot(x, float_decimals=float_decimals) for x in obj]
    if isinstance(obj, np.ndarray):
        return normalize_for_snapshot(obj.tolist(), float_decimals=float_decimals)
    if pd.isna(obj):
        return None
    return str(obj)


def snapshot_to_json(ctx: dict[str, Any], *, float_decimals: int = 4) -> str:
    normalized = normalize_for_snapshot(ctx, float_decimals=float_decimals)
    return json.dumps(normalized, ensure_ascii=False, indent=2, sort_keys=True)


def load_snapshot_json(path: str) -> dict[str, Any]:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def diff_snapshot_json(current: str, expected: str) -> str:
    """Diff legible entre dos JSON multilínea."""
    import difflib

    a = current.splitlines(keepends=True)
    b = expected.splitlines(keepends=True)
    return "".join(difflib.unified_diff(b, a, fromfile="snapshot", tofile="actual", lineterm=""))
