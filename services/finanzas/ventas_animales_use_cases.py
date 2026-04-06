"""Orquestación ventas de animales (pantalla historial + alta + PDF)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Callable, Literal, Mapping

from repositories import finanzas_ventas_queries as vq
from services.finanzas import ventas_animales_domain as vad
from services.finanzas import pdf_service as fin_pdf


@dataclass
class VentasAnimalesPageResult:
    kind: Literal["template", "redirect_flashes", "redirect_query", "pdf", "error"]
    template: str = "ventas_animales.html"
    context: dict[str, Any] = field(default_factory=dict)
    redirect_endpoint: str = "finanzas.ventas_animales"
    redirect_view_kwargs: dict[str, Any] = field(default_factory=dict)
    redirect_query: dict[str, Any] = field(default_factory=dict)
    flashes: list[tuple[str, str]] = field(default_factory=list)
    pdf_bytes: bytes | None = None
    error_text: str | None = None


def _redirect_first_flash(errs: list[tuple[str, str]], endpoint: str, **view_kw: Any) -> VentasAnimalesPageResult:
    return VentasAnimalesPageResult(
        kind="redirect_flashes",
        flashes=[errs[0]] if errs else [],
        redirect_endpoint=endpoint,
        redirect_view_kwargs=dict(view_kw),
    )


def handle_ventas_animales_page(
    conn,
    method: str,
    form: Mapping[str, Any],
    args: Mapping[str, Any],
    *,
    render_template: Callable[..., str],
    calcular_peso_en_pie: Callable[..., Any],
    wkhtmltopdf_candidates: list[str | None],
    shutil_which: Callable[[str], str | None] | None,
) -> VentasAnimalesPageResult:
    vq.apply_ventas_schema_compat_updates(conn)

    if method == "POST":
        p = vad.parse_venta_animal_alta_form(form)
        errs = vad.validate_venta_animal_alta(p)
        if errs:
            return _redirect_first_flash(errs, "finanzas.ventas_animales")

        fecha_db = datetime.strptime(p.fecha, "%Y-%m-%d").date()
        vals = vad.compute_venta_animal_alta_db_values(p, fecha_db, calcular_peso_en_pie)
        precio_total_ie = float(vals.pop("precio_total_ie") or 0)

        venta_id = vq.insert_venta_animal(
            conn,
            fecha_db=vals["fecha_db"],
            tipo_venta=vals["tipo_venta"],
            cliente=vals["cliente"],
            cantidad=vals["cantidad"],
            peso_total=vals["peso_total"],
            peso_promedio=vals["peso_promedio"],
            precio_kg=vals["precio_kg"],
            precio=vals["precio"],
            iva=vals["iva"],
            precio_total=vals["precio_total"],
            numero_factura=vals["numero_factura"],
            remito=vals["remito"],
            observaciones=vals["observaciones"],
            peso_criadero=vals["peso_criadero"],
            peso_frigorifico=vals["peso_frigorifico"],
            peso_res=vals["peso_res"],
            rinde_val=vals["rinde_val"],
            peso_en_pie=vals["peso_en_pie"],
        )

        if precio_total_ie > 0 and venta_id is not None:
            categoria_ie = f"Venta {p.tipo_venta.replace('_', ' ')}"
            descripcion_ie = f"Venta #{venta_id} - Cliente: {p.cliente}"
            if p.cantidad > 0:
                descripcion_ie += f" - {p.cantidad} animales"
            if p.peso_total > 0:
                descripcion_ie += f" - {round(p.peso_total, 2)} kg"
            if p.observaciones:
                descripcion_ie += f" - Obs: {p.observaciones}"
            vq.insert_ingreso_egreso_from_venta(
                conn,
                fecha_db=fecha_db,
                categoria=categoria_ie,
                descripcion=descripcion_ie,
                monto=precio_total_ie,
            )

        return VentasAnimalesPageResult(
            kind="redirect_flashes",
            flashes=[("✅ Venta de animales registrada correctamente.", "success")],
            redirect_endpoint="finanzas.ventas_animales",
        )

    hoy = date.today()
    inicio_mes, inicio_sig = vad.month_bounds(hoy)

    resumen_mes = vq.fetch_kpi_mes_actual(conn, inicio_mes, inicio_sig)
    animales_vendidos_mes = resumen_mes.get("animales_vendidos") or 0
    kg_vendidos_mes = float(resumen_mes.get("kg_vendidos") or 0)
    facturacion_mes = float(resumen_mes.get("facturacion") or 0)
    precio_promedio_kg_mes = round(facturacion_mes / kg_vendidos_mes, 2) if kg_vendidos_mes > 0 else 0.0

    resumen_tipos = vq.fetch_resumen_tipos_mes(conn, inicio_mes, inicio_sig)
    resumen_clientes_raw = vq.fetch_resumen_clientes_capones_mes(conn, inicio_mes, inicio_sig)
    resumen_clientes = vad.normalize_resumen_clientes_rows(list(resumen_clientes_raw))

    where_sql, params, hist_tipo, hist_tiene_filtros, hist_limit = vad.build_historial_where(args)
    ventas_rows = list(vq.fetch_ventas_historial_filtrado(conn, where_sql, params, hist_limit))
    for r in ventas_rows:
        vad.enriquecer_fila_historial_capones(r)

    filas_historial = vad.build_mixed_historial_rows(ventas_rows)
    sumatoria_mensual, total_facturacion_historial = vad.compute_sumatoria_mensual(filas_historial)

    hist_fecha_desde = (args.get("hist_fecha_desde") or "").strip()
    hist_fecha_hasta = (args.get("hist_fecha_hasta") or "").strip()
    hist_cliente = (args.get("hist_cliente") or "").strip()
    hist_factura = (args.get("hist_factura") or "").strip()
    hist_remito = (args.get("hist_remito") or "").strip()

    if (args.get("exportar_pdf") or "") == "1":
        try:
            html_pdf = render_template(
                "ventas_animales_historial_pdf.html",
                filas_historial=filas_historial,
                fecha_export=datetime.now().strftime("%d/%m/%Y %H:%M"),
                historial_etiquetas_tipo=vad.HISTORIAL_ETIQUETAS_TIPO,
            )
            extra = list(wkhtmltopdf_candidates[1:]) if len(wkhtmltopdf_candidates) > 1 else list(wkhtmltopdf_candidates)
            if shutil_which:
                w = shutil_which("wkhtmltopdf")
                if w:
                    extra.append(w)
            wk_path = fin_pdf.resolve_wkhtmltopdf_path(
                wkhtmltopdf_candidates[0] if wkhtmltopdf_candidates else None,
                extra,
            )
            if not wk_path:
                q = {k: v for k, v in args.items() if k != "exportar_pdf"}
                return VentasAnimalesPageResult(
                    kind="redirect_query",
                    flashes=[("⚠️ wkhtmltopdf no encontrado. No se pudo generar el PDF.", "warning")],
                    redirect_endpoint="finanzas.ventas_animales",
                    redirect_query=dict(q),
                )
            pdf_bytes = fin_pdf.pdf_bytes_from_html(html_pdf, wk_path)
            return VentasAnimalesPageResult(kind="pdf", pdf_bytes=pdf_bytes)
        except Exception as pdf_err:
            q = {k: v for k, v in args.items() if k != "exportar_pdf"}
            return VentasAnimalesPageResult(
                kind="redirect_query",
                flashes=[(f"❌ Error al generar PDF: {pdf_err}", "danger")],
                redirect_endpoint="finanzas.ventas_animales",
                redirect_query=dict(q),
            )

    return VentasAnimalesPageResult(
        kind="template",
        context={
            "animales_vendidos_mes": animales_vendidos_mes,
            "kg_vendidos_mes": round(kg_vendidos_mes, 2),
            "precio_promedio_kg_mes": precio_promedio_kg_mes,
            "facturacion_mes": round(facturacion_mes, 2),
            "resumen_tipos": resumen_tipos,
            "resumen_clientes": resumen_clientes,
            "filas_historial": filas_historial,
            "sumatoria_mensual": sumatoria_mensual,
            "total_facturacion_historial": round(total_facturacion_historial, 2),
            "hoy": hoy.isoformat(),
            "hist_fecha_desde": hist_fecha_desde,
            "hist_fecha_hasta": hist_fecha_hasta,
            "hist_cliente": hist_cliente,
            "hist_factura": hist_factura,
            "hist_remito": hist_remito,
            "hist_tipo": hist_tipo,
            "historial_etiquetas_tipo": vad.HISTORIAL_ETIQUETAS_TIPO,
            "hist_tiene_filtros": hist_tiene_filtros,
            "hist_limit": hist_limit,
        },
    )


@dataclass
class EditarVentaAnimalResult:
    kind: Literal["template", "redirect_flashes", "error"]
    template: str = "editar_venta_animal.html"
    context: dict[str, Any] = field(default_factory=dict)
    flashes: list[tuple[str, str]] = field(default_factory=list)
    redirect_endpoint: str = "finanzas.ventas_animales"
    redirect_view_kwargs: dict[str, Any] = field(default_factory=dict)
    error_text: str | None = None
    error_code: int = 500


def handle_editar_venta_animal(
    conn,
    venta_id: int,
    method: str,
    form: Mapping[str, Any],
    *,
    calcular_peso_en_pie: Callable[..., Any],
) -> EditarVentaAnimalResult:
    row = vq.fetch_venta_row_for_edit(conn, venta_id)
    if not row:
        return EditarVentaAnimalResult(kind="error", error_text="Registro no encontrado.", error_code=404)

    if method == "POST":
        errs, vals = vad.validate_and_compute_venta_animal_update(form, venta_id, calcular_peso_en_pie)
        if errs:
            return EditarVentaAnimalResult(
                kind="redirect_flashes",
                flashes=[errs[0]],
                redirect_endpoint="finanzas.editar_venta_animal",
                redirect_view_kwargs={"venta_id": venta_id},
            )

        n = vq.update_venta_animal(
            conn,
            venta_id,
            fecha_db=vals["fecha_db"],
            tipo_venta=vals["tipo_venta"],
            cliente=vals["cliente"],
            cantidad=vals["cantidad"],
            peso_total=vals["peso_total"],
            peso_promedio=vals["peso_promedio"],
            precio_kg=vals["precio_kg"],
            precio=vals["precio"],
            iva=vals["iva"],
            precio_total=vals["precio_total"],
            numero_factura=vals["numero_factura"],
            remito=vals["remito"],
            observaciones=vals["observaciones"],
            peso_criadero=vals["peso_criadero"],
            peso_frigorifico=vals["peso_frigorifico"],
            peso_res=vals["peso_res"],
            rinde_val=vals["rinde_val"],
            peso_en_pie=vals["peso_en_pie"],
        )
        if n == 0:
            return EditarVentaAnimalResult(
                kind="redirect_flashes",
                flashes=[("⚠️ No se pudo actualizar el registro.", "warning")],
                redirect_endpoint="finanzas.ventas_animales",
            )
        return EditarVentaAnimalResult(
            kind="redirect_flashes",
            flashes=[("✅ Venta actualizada correctamente.", "success")],
            redirect_endpoint="finanzas.ventas_animales",
        )

    venta = vad.venta_row_to_edit_template_dict(row)
    return EditarVentaAnimalResult(kind="template", context={"venta": venta})
