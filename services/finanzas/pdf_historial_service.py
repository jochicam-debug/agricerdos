"""Artefacto PDF del historial legacy de ingresos/egresos (wkhtmltopdf)."""
from __future__ import annotations

from typing import Any, Mapping, Tuple

from flask import Response

from repositories import finanzas_movimientos_queries as mov_q
from services.finanzas import movimientos_domain as mdom
from services.finanzas import pdf_service as fin_pdf


def build_historial_ie_pdf_response(
    conn,
    query_args: Mapping[str, Any],
    render_template_string_fn,
    wkhtmltopdf_path: str,
) -> Tuple[Response | None, str | None, int]:
    """
    Lee movimientos, aplica filtros legacy, arma HTML y PDF.
    Retorna ``(response, error_message, http_code)``.
    """
    try:
        raw = mov_q.fetch_legacy_pdf_movimientos_raw(conn)
    except Exception as e:
        return None, f"No se pudieron leer datos desde la BD: {e}", 500

    if raw.empty:
        return None, "No hay movimientos para exportar.", 404

    df = mdom.legacy_pdf_dataframe_from_raw(raw)
    df = mdom.filter_legacy_pdf_dataframe(
        df,
        tipo=(query_args.get("tipo") or "").strip(),
        descripcion=(query_args.get("descripcion") or "").strip().lower(),
        desde=(query_args.get("fecha_desde") or ""),
        hasta=(query_args.get("fecha_hasta") or ""),
    )

    total_ingresos, total_egresos, saldo = mdom.legacy_pdf_totals(df)
    df = df.copy()
    df["Fecha"] = df["Fecha"].dt.strftime("%d/%m/%Y")

    html = fin_pdf.render_historial_ie_pdf_html(
        render_template_string_fn, df, total_ingresos, total_egresos, saldo
    )
    pdf = fin_pdf.pdf_bytes_from_html(html, wkhtmltopdf_path)
    return fin_pdf.historial_ie_pdf_response(pdf), None, 200
