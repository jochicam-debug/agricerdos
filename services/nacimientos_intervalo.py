"""
Intervalo mínimo entre partos de la misma madre (tabla nacimientos).
"""
from __future__ import annotations

from datetime import date
from typing import Any, Optional

import pandas as pd

from utils.repro_normalization import normalizar_madre_key

DIAS_MIN_ENTRE_PARTOS = 131


def _id_str(v: Any) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    s = str(v).strip()
    if not s or s.lower() == "nan":
        return ""
    return s


def _todate(v: Any) -> Optional[date]:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    if isinstance(v, date) and not hasattr(v, "hour"):
        return v
    ts = pd.to_datetime(v, errors="coerce")
    if pd.isna(ts):
        return None
    try:
        return ts.date()
    except Exception:
        return None


def fechas_partos_misma_madre_db(cur, madre_key: str, exclude_id: Optional[str] = None) -> list[date]:
    """Fechas de parto en BD para la clave numérica de madre (misma regla que normalizar_madre_key)."""
    if not madre_key:
        return []
    if exclude_id:
        cur.execute(
            """
            SELECT fecha::date
            FROM nacimientos
            WHERE (regexp_match(COALESCE(trim(madre::text), ''), '[0-9]+'))[1] = %s
              AND id::text <> %s
            """,
            (madre_key, str(exclude_id)),
        )
    else:
        cur.execute(
            """
            SELECT fecha::date
            FROM nacimientos
            WHERE (regexp_match(COALESCE(trim(madre::text), ''), '[0-9]+'))[1] = %s
            """,
            (madre_key,),
        )
    out: list[date] = []
    for row in cur.fetchall():
        fd = row[0] if not isinstance(row, dict) else row.get("fecha")
        d = _todate(fd)
        if d:
            out.append(d)
    return out


def validar_intervalo_nuevo_parto(
    cur,
    madre: str,
    fecha: date,
    *,
    exclude_id: Optional[str] = None,
    otras_fechas_misma_madre: Optional[list[date]] = None,
) -> tuple[bool, Optional[str]]:
    """
    Comprueba que `fecha` diste al menos DIAS_MIN_ENTRE_PARTOS días de cualquier otro
    parto de la misma madre (BD + lista opcional, p. ej. otras filas del mismo envío).
    """
    mk = normalizar_madre_key(madre)
    if not mk:
        return True, None

    fechas = list(fechas_partos_misma_madre_db(cur, mk, exclude_id=exclude_id))
    for x in otras_fechas_misma_madre or []:
        if x and x not in fechas:
            fechas.append(x)

    if not fechas:
        return True, None

    prev_dates = [d for d in fechas if d < fecha]
    next_dates = [d for d in fechas if d > fecha]

    if prev_dates:
        mx = max(prev_dates)
        d_prev = (fecha - mx).days
        if d_prev < DIAS_MIN_ENTRE_PARTOS:
            return (
                False,
                (
                    f"intervalo insuficiente respecto al parto anterior ({mx.isoformat()}): "
                    f"han pasado {d_prev} días; se requieren al menos {DIAS_MIN_ENTRE_PARTOS}."
                ),
            )

    if next_dates:
        mn = min(next_dates)
        d_next = (mn - fecha).days
        if d_next < DIAS_MIN_ENTRE_PARTOS:
            return (
                False,
                (
                    f"intervalo insuficiente respecto al parto posterior ({mn.isoformat()}): "
                    f"hay {d_next} días hasta ese registro; se requieren al menos {DIAS_MIN_ENTRE_PARTOS}."
                ),
            )

    return True, None


def conflictos_intervalo_en_dataframe(df: pd.DataFrame) -> list[dict[str, Any]]:
    """
    Detecta pares consecutivos por madre (clave numérica) con menos de DIAS_MIN_ENTRE_PARTOS días.
    """
    if df is None or df.empty or "madre" not in df.columns or "fecha" not in df.columns:
        return []

    d = df.copy()
    d["madre_key"] = d["madre"].map(normalizar_madre_key)
    d = d[d["madre_key"].notna()].copy()
    d["fecha_d"] = pd.to_datetime(d["fecha"], errors="coerce")
    d = d[d["fecha_d"].notna()].copy()
    if d.empty:
        return []

    conflictos: list[dict[str, Any]] = []
    for _, g in d.groupby("madre_key", sort=False):
        g = g.sort_values("fecha_d")
        prev_fd: Optional[pd.Timestamp] = None
        prev_row: Optional[pd.Series] = None
        for _, row in g.iterrows():
            fd = row["fecha_d"]
            if prev_fd is not None and prev_row is not None:
                dias = int((fd - prev_fd).days)
                if dias < DIAS_MIN_ENTRE_PARTOS:
                    conflictos.append(
                        {
                            "madre": str(row.get("madre") or row.get("madre_key") or ""),
                            "madre_key": str(row.get("madre_key") or ""),
                            "fecha_anterior": prev_fd.date().isoformat(),
                            "fecha_siguiente": fd.date().isoformat(),
                            "dias_entre": dias,
                            "id_anterior": _id_str(prev_row.get("id")),
                            "id_siguiente": _id_str(row.get("id")),
                        }
                    )
            prev_fd = fd
            prev_row = row

    return conflictos
