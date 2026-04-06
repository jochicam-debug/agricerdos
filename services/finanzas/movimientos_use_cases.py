"""Casos de uso HTTP: ingresos/egresos, historial, edición y baja de movimientos."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, Mapping

from repositories import finanzas_movimientos_queries as mov_q
from repositories import finanzas_repository as fin_repo
from services.finanzas import movimientos_domain as mdom


@dataclass
class MovimientosViewResult:
    kind: Literal["template", "redirect_flashes", "error_text"]
    template: str = ""
    context: dict[str, Any] = field(default_factory=dict)
    redirect_endpoint: str = ""
    redirect_view_kwargs: dict[str, Any] = field(default_factory=dict)
    flashes: list[tuple[str, str]] = field(default_factory=list)
    error_text: str | None = None


def build_historial_context(conn, args: Mapping[str, Any]) -> dict[str, Any]:
    fecha_desde = (args.get("fecha_desde") or "").strip()
    fecha_hasta = (args.get("fecha_hasta") or "").strip()
    tipo = mdom.normalize_tipo_ie_filter((args.get("tipo") or "").strip().lower())
    buscar = (args.get("buscar") or "").strip().lower()

    df = mov_q.fetch_movimientos_historial(
        conn,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        tipo=tipo,
    )
    df = mdom.historial_aplicar_filtro_buscar(df, buscar)
    total_ingresos, total_egresos, saldo = mdom.resumen_movimientos_desde_df(df)
    registros = df.to_dict(orient="records")
    return mdom.historial_template_context(
        registros=registros,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        tipo=tipo,
        buscar=buscar,
        total_ingresos=total_ingresos,
        total_egresos=total_egresos,
        saldo=saldo,
    )


def build_ingresos_egresos_get_context(conn, args: Mapping[str, Any]) -> dict[str, Any]:
    tipo = mdom.normalize_tipo_ie_filter((args.get("tipo") or "").strip().lower())
    fecha_desde = (args.get("fecha_desde") or "").strip()
    fecha_hasta = (args.get("fecha_hasta") or "").strip()

    df = mov_q.fetch_movimientos_manuales_filtrados(
        conn, tipo=tipo, fecha_desde=fecha_desde, fecha_hasta=fecha_hasta
    )
    if df.empty:
        return mdom.empty_ingresos_egresos_context(tipo, fecha_desde, fecha_hasta)

    total_ingresos, total_egresos, saldo = mdom.resumen_movimientos_desde_df(df)
    registros = df.to_dict(orient="records")
    return mdom.ingresos_egresos_template_context(
        registros=registros,
        tipo=tipo,
        fecha_desde=fecha_desde,
        fecha_hasta=fecha_hasta,
        total_ingresos=total_ingresos,
        total_egresos=total_egresos,
        saldo=saldo,
    )


def handle_ingresos_egresos_post(conn, form: Mapping[str, Any]) -> MovimientosViewResult:
    parsed, err = mdom.parse_movimiento_form_standard(form)
    if err:
        return MovimientosViewResult(
            kind="redirect_flashes",
            redirect_endpoint="finanzas.ingresos_egresos",
            flashes=[(err, "danger")],
        )
    assert parsed is not None
    fin_repo.insert_movimiento(
        conn, parsed.fecha, parsed.tipo, parsed.categoria, parsed.descripcion, parsed.monto
    )
    return MovimientosViewResult(
        kind="redirect_flashes",
        redirect_endpoint="finanzas.ingresos_egresos",
        flashes=[("✅ Movimiento guardado correctamente.", "success")],
    )


def handle_ingresos_egresos_full(
    conn,
    method: str,
    form: Mapping[str, Any],
    args: Mapping[str, Any],
) -> MovimientosViewResult:
    """Incluye flash en GET ante error (misma UX que la ruta original)."""
    try:
        if method == "POST":
            return handle_ingresos_egresos_post(conn, form)
        ctx = build_ingresos_egresos_get_context(conn, args)
        return MovimientosViewResult(kind="template", template="ingresos_egresos.html", context=ctx)
    except Exception as e:
        ctx = mdom.empty_ingresos_egresos_context(
            (args.get("tipo") or ""),
            (args.get("fecha_desde") or ""),
            (args.get("fecha_hasta") or ""),
        )
        return MovimientosViewResult(
            kind="template",
            template="ingresos_egresos.html",
            context=ctx,
            flashes=[(f"❌ Error en ingresos_egresos: {e}", "danger")],
        )


def handle_editar_ingreso_egreso(
    conn,
    registro_id: int,
    method: str,
    form: Mapping[str, Any],
) -> MovimientosViewResult:
    try:
        if method == "POST":
            parsed, err = mdom.parse_movimiento_form_standard(
                form,
                tipo_invalido_msg="❌ El tipo debe ser ingreso o egreso.",
                fecha_invalida_msg="❌ Fecha inválida.",
            )
            if err:
                return MovimientosViewResult(
                    kind="redirect_flashes",
                    redirect_endpoint="finanzas.editar_ingreso_egreso",
                    redirect_view_kwargs={"registro_id": registro_id},
                    flashes=[(err, "danger")],
                )
            assert parsed is not None
            n = fin_repo.update_movimiento(
                conn,
                registro_id,
                parsed.fecha,
                parsed.tipo,
                parsed.categoria,
                parsed.descripcion,
                parsed.monto,
            )
            if n == 0:
                flash_msg = ("❌ No se encontró el movimiento.", "danger")
            else:
                flash_msg = ("✅ Movimiento actualizado correctamente.", "success")
            return MovimientosViewResult(
                kind="redirect_flashes",
                redirect_endpoint="finanzas.historial_ingresos_egresos",
                flashes=[flash_msg],
            )

        row = fin_repo.fetch_movimiento_by_id(conn, registro_id)
        if not row:
            return MovimientosViewResult(
                kind="redirect_flashes",
                redirect_endpoint="finanzas.historial_ingresos_egresos",
                flashes=[("❌ No se encontró el movimiento.", "danger")],
            )
        return MovimientosViewResult(
            kind="template",
            template="editar_ingreso_egreso.html",
            context={"registro": mdom.registro_dict_for_editar_ie_template(row)},
        )
    except Exception as e:
        return MovimientosViewResult(
            kind="redirect_flashes",
            redirect_endpoint="finanzas.historial_ingresos_egresos",
            flashes=[(f"❌ Error al editar movimiento: {e}", "danger")],
        )


def handle_eliminar_ingreso_egreso(conn, registro_id: int) -> MovimientosViewResult:
    try:
        n = fin_repo.delete_movimiento(conn, registro_id)
        if n == 0:
            flash_msg = ("❌ No se encontró el movimiento a eliminar.", "danger")
        else:
            flash_msg = ("✅ Movimiento eliminado correctamente.", "success")
        return MovimientosViewResult(
            kind="redirect_flashes",
            redirect_endpoint="finanzas.historial_ingresos_egresos",
            flashes=[flash_msg],
        )
    except Exception as e:
        return MovimientosViewResult(
            kind="redirect_flashes",
            redirect_endpoint="finanzas.historial_ingresos_egresos",
            flashes=[(f"❌ Error al eliminar movimiento: {e}", "danger")],
        )


def handle_eliminar_movimiento_legacy(conn, mov_id: int) -> MovimientosViewResult:
    try:
        n = fin_repo.delete_movimiento(conn, mov_id)
        if n == 0:
            flash_msg = ("⚠️ Movimiento no encontrado.", "warning")
        else:
            flash_msg = ("✅ Movimiento eliminado correctamente.", "success")
        return MovimientosViewResult(
            kind="redirect_flashes",
            redirect_endpoint="finanzas.ingresos_egresos",
            flashes=[flash_msg],
        )
    except Exception as e:
        return MovimientosViewResult(
            kind="redirect_flashes",
            redirect_endpoint="finanzas.ingresos_egresos",
            flashes=[(f"❌ Error al eliminar: {e}", "danger")],
        )


def handle_editar_movimiento(conn, mov_id: int, method: str, form: Mapping[str, Any]) -> MovimientosViewResult:
    try:
        row = fin_repo.fetch_movimiento_by_id(conn, mov_id)
        if not row:
            return MovimientosViewResult(
                kind="redirect_flashes",
                redirect_endpoint="finanzas.ingresos_egresos",
                flashes=[("⚠️ Movimiento no encontrado.", "warning")],
            )

        if method == "POST":
            parsed, err = mdom.parse_movimiento_form_legacy_tipo(form)
            if err:
                return MovimientosViewResult(
                    kind="redirect_flashes",
                    redirect_endpoint="finanzas.editar_movimiento",
                    redirect_view_kwargs={"id": mov_id},
                    flashes=[(err, "danger")],
                )
            assert parsed is not None
            n = fin_repo.update_movimiento(
                conn,
                mov_id,
                parsed.fecha,
                parsed.tipo,
                parsed.categoria,
                parsed.descripcion,
                parsed.monto,
            )
            if n == 0:
                flash_msg = ("❌ No se encontró el movimiento.", "danger")
            else:
                flash_msg = ("✅ Movimiento editado correctamente.", "success")
            return MovimientosViewResult(
                kind="redirect_flashes",
                redirect_endpoint="finanzas.ingresos_egresos",
                flashes=[flash_msg],
            )

        mov = mdom.legacy_mov_dict_from_ie_row(row)
        return MovimientosViewResult(
            kind="template",
            template="editar_movimiento.html",
            context={"id": mov_id, "mov": mov},
        )
    except Exception as e:
        return MovimientosViewResult(
            kind="redirect_flashes",
            redirect_endpoint="finanzas.ingresos_egresos",
            flashes=[(f"❌ Error al editar: {e}", "danger")],
        )
