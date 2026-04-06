"""Casos de uso: pantalla tabla ``ventas`` (listado, alta, edición, baja)."""
from __future__ import annotations

import logging
from typing import Any, Mapping

from repositories import finanzas_repository as fin_repo
from services.finanzas import use_cases as fin_uc
from services.finanzas import ventas_page as ventas_pg
from services.finanzas import ventas_tabla_domain as vtd

logger = logging.getLogger("agricerdos")


def process_ventas_post(conn, form: Mapping[str, Any]) -> None:
    p = vtd.parse_venta_alta_form(form)
    if vtd.venta_alta_valida(p):
        row = vtd.compute_venta_alta_row(p)
        ventas_pg.append_venta_row(conn, row)


def build_ventas_index_context(conn) -> dict[str, Any]:
    df = ventas_pg.read_ventas_dataframe(conn)
    return ventas_pg.ventas_index_context(df)


def handle_delete_venta(conn, row_id: int) -> None:
    df = ventas_pg.read_ventas_dataframe(conn).reset_index(drop=True)
    pk = fin_uc.resolve_venta_pk_from_display_index(df, row_id)
    if pk is not None:
        try:
            fin_repo.delete_venta_by_id(conn, pk)
        except Exception as e:
            logger.error("Error al eliminar venta: %s", e, exc_info=True)


def handle_edit_venta_get_context(conn, row_id: int) -> tuple[dict[str, Any] | None, int | None]:
    df = ventas_pg.read_ventas_dataframe(conn).reset_index(drop=True)
    if not (0 <= row_id < len(df)):
        return None, None
    pk = fin_uc.resolve_venta_pk_from_display_index(df, row_id)
    if pk is None:
        return None, None
    df = vtd.ensure_ventas_edit_columns(df)
    row = df.iloc[row_id].to_dict()
    return row, pk


def handle_edit_venta_post(conn, row_id: int, form: Mapping[str, Any]) -> bool:
    """
    Persiste edición. Retorna True si hubo intento sobre fila válida (aunque falle DB).
    False si índice inválido.
    """
    df = ventas_pg.read_ventas_dataframe(conn).reset_index(drop=True)
    if not (0 <= row_id < len(df)):
        return False
    pk = fin_uc.resolve_venta_pk_from_display_index(df, row_id)
    if pk is None:
        return False

    df = vtd.ensure_ventas_edit_columns(df)
    default_iva = vtd.default_iva_from_row(df, row_id)
    p = vtd.parse_venta_edit_form(form, default_iva)
    vtd.apply_venta_edit_to_row(df, row_id, p)

    try:
        payload = fin_uc.venta_row_to_update_dict(df.iloc[row_id])
        fin_repo.update_venta_row(conn, pk, payload)
    except Exception as e:
        logger.error("Error al editar venta: %s", e, exc_info=True)
    return True
