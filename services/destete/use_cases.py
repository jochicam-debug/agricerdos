"""
Casos de uso destete: transacciones y orquestación consumida por ``routes/destete``.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from io import BytesIO
from typing import Any, Optional

import pandas as pd
from flask import flash, redirect, url_for

from db.connection import db_conn
from repositories import destete as repo
from . import domain as dom
from . import domain_charts_estaticas as charts
from utils.repro_validation import validar_fecha_operativa


def _dup_count() -> int:
    try:
        with db_conn() as c:
            return repo.count_destete_redundant_duplicate_rows(c)
    except Exception:
        return 0


def run_ver_destete(request_args: Mapping[str, Any]) -> dict[str, Any]:
    try:
        with db_conn() as conn:
            repo.execute_destete_fix_null_ids(conn)
            conn.commit()
            df_raw = repo.fetch_destete_list_rows(conn)
    except Exception as e:
        print(f"[destete] ERROR leyendo DB: {e}")
        return dom.empty_destete_ver_context(diag={"error": str(e)})

    dup = _dup_count()
    return dom.build_destete_ver_list_context(df_raw, request_args, dup)


def run_destete_depurar_duplicados() -> None:
    try:
        with db_conn() as conn:
            repo.execute_destete_fix_null_ids(conn)
            eliminados = repo.delete_destete_duplicate_rows_excess(conn)
            conn.commit()
        flash(f"Depuracion: {eliminados} duplicado(s) eliminado(s).", "success")
    except Exception as e:
        flash(f"Error al depurar: {e}", "danger")


def run_delete_destete(event_id: int) -> None:
    try:
        with db_conn() as conn:
            deleted = repo.delete_destete_by_id(conn, event_id)
            conn.commit()
        if deleted == 0:
            flash(f"❌ No existe registro con id = {event_id}.", "danger")
        else:
            flash("🗑️ Registro eliminado.", "success")
    except Exception as e:
        flash(f"❌ Error al eliminar registro de destete: {e}", "danger")


def run_add_destete_post(form_lists: dict[str, list]) -> Any:
    fechas = form_lists.get("fecha[]") or []
    sectores = form_lists.get("sector[]") or []
    cantidades = form_lists.get("cantidad[]") or []
    pesos_totales = form_lists.get("peso_total[]") or []

    n = min(5, max(len(fechas), len(sectores), len(cantidades), len(pesos_totales)))

    def pad(lst, size):
        lst = list(lst)
        while len(lst) < size:
            lst.append("")
        return lst

    fechas = pad(fechas, n)
    sectores = pad(sectores, n)
    cantidades = pad(cantidades, n)
    pesos_totales = pad(pesos_totales, n)

    guardados = 0
    errores = []

    try:
        with db_conn() as conn:
            next_id = repo.fetch_destete_max_id(conn) + 1

            for i in range(n):
                fecha_raw = (fechas[i] or "").strip()
                sector = (sectores[i] or "").strip()
                cantidad_raw = (cantidades[i] or "").strip()
                peso_raw = (pesos_totales[i] or "").strip()

                if not any([fecha_raw, sector, cantidad_raw, peso_raw]):
                    continue

                if not (fecha_raw and sector and cantidad_raw and peso_raw):
                    errores.append(f"Fila {i+1}: faltan campos obligatorios.")
                    continue

                try:
                    cantidad = int(str(cantidad_raw).replace(",", "."))
                    if cantidad <= 0:
                        raise ValueError
                except Exception:
                    errores.append(f"Fila {i+1}: cantidad inválida.")
                    continue

                try:
                    peso_total = float(str(peso_raw).replace(",", "."))
                    if peso_total <= 0:
                        raise ValueError
                except Exception:
                    errores.append(f"Fila {i+1}: peso total inválido.")
                    continue

                fecha_d = None
                for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
                    try:
                        fecha_d = datetime.strptime(fecha_raw, fmt).date()
                        break
                    except ValueError:
                        pass
                if fecha_d is None:
                    errores.append(f"Fila {i+1}: fecha inválida (YYYY-MM-DD o DD/MM/YYYY).")
                    continue
                ok_fd, msg_fd = validar_fecha_operativa(fecha_d)
                if not ok_fd:
                    errores.append(f"Fila {i+1}: {msg_fd or 'fecha no admisible.'}")
                    continue
                fecha_sql = fecha_d.strftime("%Y-%m-%d")

                peso_promedio = round(peso_total / cantidad, 2) if cantidad else 0.0

                repo.insert_destete_event(conn, next_id, fecha_sql, sector, cantidad, peso_total, peso_promedio)
                next_id += 1
                guardados += 1

            conn.commit()

    except Exception as e:
        flash(f"❌ Error al agregar destete: {e}", "danger")
        return redirect(url_for("add_destete"))

    if guardados > 0:
        flash(f"✅ Destete: {guardados} registro(s) agregado(s).", "success")
    else:
        flash("⚠️ No se guardó ningún registro (filas vacías o con errores).", "warning")

    if errores:
        preview = " | ".join(errores[:4])
        extra = "" if len(errores) <= 4 else f" ... (+{len(errores)-4} más)"
        flash(f"⚠️ Se omitieron filas por errores: {preview}{extra}", "warning")

    return redirect(url_for("ver_destete"))


def run_export_destete_dataframe() -> pd.DataFrame:
    try:
        with db_conn() as conn:
            return repo.fetch_destete_dataframe(conn)
    except Exception:
        return pd.DataFrame(columns=["id", "fecha", "sector", "cantidad", "peso_total", "peso_promedio"])


def run_estadisticas_destete_context() -> dict[str, Any]:
    try:
        with db_conn() as conn:
            raw = repo.fetch_destete_dataframe(conn)
    except Exception:
        return charts.empty_estadisticas_destete_charts_context()
    return charts.build_estadisticas_destete_charts_context(raw)


def run_edit_destete_get(event_id: int) -> Optional[dict[str, Any]]:
    with db_conn() as conn:
        row = repo.fetch_destete_row_by_id(conn, int(event_id))
    if row is None:
        return None
    return {
        "Fecha": row["fecha"],
        "Sector": row["sector"],
        "Cantidad": row["cantidad"],
        "Peso Total": row["peso_total"],
        "Peso Promedio": row["peso_promedio"],
    }


def run_edit_destete_post(event_id: int, form: Mapping[str, Any]) -> tuple[bool, Optional[str]]:
    """
    Retorna (ok_redirect, None) o (False, error_message) si hubo error de validación.
    En error de validación deja flash en la función... mejor return and route flashes.
    """
    try:
        fecha_raw = (form.get("fecha") or "").strip()
        fecha = None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                fecha = datetime.strptime(fecha_raw, fmt).strftime("%Y-%m-%d")
                break
            except ValueError:
                pass
        if fecha is None:
            raise ValueError("Fecha inválida (usa YYYY-MM-DD o DD/MM/YYYY).")

        ok_fd, msg_fd = validar_fecha_operativa(datetime.strptime(fecha, "%Y-%m-%d").date())
        if not ok_fd:
            raise ValueError(msg_fd or "fecha no admisible.")
        sector = (form.get("sector") or "").strip()
        if not sector:
            raise ValueError("Sector es obligatorio.")

        cant_raw = (form.get("cantidad") or "").strip().replace(",", ".")
        cantidad = int(float(cant_raw))
        if cantidad <= 0:
            raise ValueError("Cantidad debe ser > 0.")

        peso_raw = (form.get("peso_total") or "").strip().replace(",", ".")
        peso_total = float(peso_raw)
        if peso_total <= 0:
            raise ValueError("Peso total debe ser > 0.")

        peso_promedio = round(peso_total / cantidad, 2)

        with db_conn() as conn:
            updated = repo.update_destete_event(conn, fecha, sector, cantidad, peso_total, peso_promedio, int(event_id))
            if updated == 0:
                raise RuntimeError("No se actualizó ningún registro (ID no encontrado).")
            conn.commit()

        flash("✅ Evento de destete actualizado correctamente.", "success")
        return True, None
    except Exception as e:
        flash(f"❌ Error al guardar: {e}", "danger")
        return False, str(e)
