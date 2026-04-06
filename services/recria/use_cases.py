"""
Casos de uso operativos de Recría (altas, edición, bajas).

Transacción: la conexión debe gestionarse con ``db_conn()`` en la ruta; este módulo
no hace ``commit``/``rollback`` (los aplica el context manager al salir).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime as dt
from enum import Enum
from typing import Any, Mapping

import pandas as pd

from repositories import recria as repo
from utils.repro_validation import validar_fecha_operativa


class RecriaEditOutcome(str, Enum):
    SUCCESS = "success"
    NOT_FOUND = "not_found"
    VALIDATION_ERROR = "validation_error"
    NO_ROW_UPDATED = "no_row_updated"


@dataclass(frozen=True)
class RecriaEditPostResult:
    outcome: RecriaEditOutcome
    message: str | None = None


@dataclass(frozen=True)
class RecriaAddPostResult:
    success: bool
    flash_messages: list[tuple[str, str]]


@dataclass(frozen=True)
class RecriaDeleteResult:
    flash_category: str
    flash_message: str


def _row_to_edit_template(row: dict[str, Any]) -> dict[str, Any]:
    fe = row.get("fecha")
    if fe is not None:
        try:
            fecha_str = fe.strftime("%Y-%m-%d")
        except Exception:
            fecha_str = str(fe)[:10]
    else:
        fecha_str = ""
    return {
        "id": row["id"],
        "fecha": fecha_str,
        "sector": row.get("sector") or "",
        "cantidad": row.get("cantidad") if row.get("cantidad") is not None else 0,
        "peso_total": row.get("peso_total") if row.get("peso_total") is not None else 0.0,
        "peso_promedio": row.get("peso_promedio") if row.get("peso_promedio") is not None else 0.0,
    }


def get_recria_edit_page_context(conn, event_id: int) -> dict[str, Any] | None:
    """Contexto para ``edit_recria.html`` o ``None`` si no existe el id."""
    row = repo.fetch_recria_by_id(conn, event_id)
    if row is None:
        return None
    evento = _row_to_edit_template(row)
    return {
        "event": evento,
        "evento": evento,
        "event_id": event_id,
        "id": event_id,
    }


def parse_fecha_iso_edit(fecha_raw: str) -> str:
    fecha_raw = (fecha_raw or "").strip()
    if not fecha_raw:
        raise ValueError("La fecha es obligatoria.")
    try:
        return dt.strptime(fecha_raw, "%Y-%m-%d").strftime("%Y-%m-%d")
    except ValueError:
        for fmt in ("%d/%m/%Y", "%d-%m-%Y"):
            try:
                return dt.strptime(fecha_raw, fmt).strftime("%Y-%m-%d")
            except ValueError:
                pass
    raise ValueError("Fecha inválida. Usá el selector (YYYY-MM-DD).")


def safe_int_recria(value, field: str = "cantidad") -> int:
    s = str(value or "").strip()
    if s == "":
        return 0
    try:
        return int(float(s.replace(",", ".")))
    except Exception as exc:
        raise ValueError(f"{field} inválida.") from exc


def safe_float_recria(value, field: str = "peso_total") -> float:
    s = str(value or "").strip()
    if s == "":
        return 0.0
    try:
        return float(s.replace(",", "."))
    except Exception as exc:
        raise ValueError(f"{field} inválido.") from exc


def pick_sector_from_form(form: Mapping[str, Any]) -> str | None:
    for k in ("sector", "Sector", "sector_select", "sector_recria", "sector_edit"):
        if k in form:
            v = str(form.get(k, "")).strip()
            if v != "":
                return v
    return None


def run_edit_recria_post(conn, event_id: int, form: Mapping[str, Any]) -> RecriaEditPostResult:
    row = repo.fetch_recria_by_id(conn, event_id)
    if row is None:
        return RecriaEditPostResult(outcome=RecriaEditOutcome.NOT_FOUND)

    try:
        fecha_iso = parse_fecha_iso_edit(str(form.get("fecha", "")))
        ok_fd, msg_fd = validar_fecha_operativa(dt.strptime(fecha_iso, "%Y-%m-%d").date())
        if not ok_fd:
            raise ValueError(msg_fd or "fecha no admisible.")

        sector_nuevo = pick_sector_from_form(form)
        sector_final = sector_nuevo if sector_nuevo is not None else (row.get("sector") or "")

        cantidad = safe_int_recria(form.get("cantidad", ""), "cantidad")
        peso_total = safe_float_recria(form.get("peso_total", ""), "peso_total")

        if cantidad <= 0:
            raise ValueError("La cantidad debe ser mayor a 0.")
        if peso_total <= 0:
            raise ValueError("El peso total debe ser mayor a 0.")

        peso_promedio = round(peso_total / cantidad, 2)

        n = repo.update_recria_row(
            conn,
            event_id,
            fecha_iso=fecha_iso,
            sector=sector_final,
            cantidad=cantidad,
            peso_total=peso_total,
            peso_promedio=peso_promedio,
        )
        if n == 0:
            return RecriaEditPostResult(
                outcome=RecriaEditOutcome.NO_ROW_UPDATED,
                message="No se actualizó ninguna fila. Verificá si el ID existe realmente en PostgreSQL.",
            )
    except ValueError as e:
        return RecriaEditPostResult(outcome=RecriaEditOutcome.VALIDATION_ERROR, message=str(e))

    return RecriaEditPostResult(outcome=RecriaEditOutcome.SUCCESS)


def _safe_get(lst: list[str], idx: int, default: str = "") -> str:
    try:
        return lst[idx] if idx < len(lst) else default
    except Exception:
        return default


def run_add_recria_post(
    conn,
    *,
    fechas: list[str],
    sectores: list[str],
    cantidades: list[str],
    pesos_totales: list[str],
    observaciones: list[str],
) -> RecriaAddPostResult:
    flashes: list[tuple[str, str]] = []

    n = max(len(fechas), len(sectores), len(cantidades), len(pesos_totales), len(observaciones), 10)
    n = min(n, 10)

    has_obs = repo.recria_column_exists_observaciones(conn)

    inserts: list[tuple[Any, ...]] = []
    errores: list[str] = []
    omitidas_vacias = 0

    for i in range(n):
        fecha_raw = _safe_get(fechas, i, "").strip()
        sector = _safe_get(sectores, i, "").strip()
        cantidad_raw = _safe_get(cantidades, i, "").strip()
        peso_total_raw = _safe_get(pesos_totales, i, "").strip()
        obs = _safe_get(observaciones, i, "").strip()

        if not fecha_raw and not sector and not cantidad_raw and not peso_total_raw and not obs:
            omitidas_vacias += 1
            continue

        if not fecha_raw or not sector or not cantidad_raw or not peso_total_raw:
            faltan = []
            if not fecha_raw:
                faltan.append("fecha")
            if not sector:
                faltan.append("sector")
            if not cantidad_raw:
                faltan.append("cantidad")
            if not peso_total_raw:
                faltan.append("peso total")
            errores.append(f"Fila {i + 1}: faltan {', '.join(faltan)}.")
            continue

        fecha_dt = pd.to_datetime(fecha_raw, format="%Y-%m-%d", errors="coerce")
        if pd.isna(fecha_dt):
            errores.append(f"Fila {i + 1}: fecha inválida (formato esperado YYYY-MM-DD).")
            continue
        fecha_str = fecha_dt.strftime("%Y-%m-%d")

        ok_fd, msg_fd = validar_fecha_operativa(fecha_dt.date())
        if not ok_fd:
            errores.append(f"Fila {i + 1}: {msg_fd or 'fecha no admisible.'}")
            continue

        try:
            cantidad = int(str(cantidad_raw))
            if cantidad <= 0:
                raise ValueError
        except Exception:
            errores.append(f"Fila {i + 1}: cantidad inválida (debe ser entero mayor a 0).")
            continue

        try:
            peso_total = float(str(peso_total_raw).replace(",", "."))
            if peso_total < 0:
                raise ValueError
        except Exception:
            errores.append(f"Fila {i + 1}: peso total inválido (número >= 0).")
            continue

        peso_promedio = round(peso_total / cantidad, 2) if cantidad else 0.0

        if has_obs:
            inserts.append((fecha_str, sector, cantidad, peso_total, peso_promedio, obs))
        else:
            inserts.append((fecha_str, sector, cantidad, peso_total, peso_promedio))

    if errores:
        for e in errores[:10]:
            flashes.append(("danger", f"❌ {e}"))
        if len(errores) > 10:
            flashes.append(
                ("warning", f"⚠️ Se omitieron {len(errores) - 10} errores para no saturar la pantalla."),
            )
        return RecriaAddPostResult(success=False, flash_messages=flashes)

    if not inserts:
        flashes.append(("warning", "⚠️ No se detectaron filas completas para guardar."))
        return RecriaAddPostResult(success=False, flash_messages=flashes)

    repo.insert_recria_rows(conn, inserts, include_observaciones=has_obs)

    flashes.append(("success", f"✅ Se agregaron {len(inserts)} eventos de recría correctamente."))
    if omitidas_vacias:
        flashes.append(("info", f"ℹ️ Se ignoraron {omitidas_vacias} filas completamente vacías."))
    return RecriaAddPostResult(success=True, flash_messages=flashes)


def run_delete_recria(conn, event_id: int) -> RecriaDeleteResult:
    """Si el driver lanza (p. ej. error de BD), propagar para que ``db_conn`` haga rollback."""
    filas = repo.delete_recria_by_id(conn, event_id)
    if filas == 0:
        return RecriaDeleteResult(
            "warning",
            f"⚠️ No se encontró el evento con ID {event_id}. No se eliminó nada.",
        )
    return RecriaDeleteResult(
        "success",
        f"🗑 Evento de recría ID {event_id} eliminado correctamente.",
    )
