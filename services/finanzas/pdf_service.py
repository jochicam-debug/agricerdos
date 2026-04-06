"""Generación de PDF (wkhtmltopdf) para finanzas."""
from __future__ import annotations

from shutil import which
from typing import Any

import pdfkit
from flask import Response, make_response


HISTORIAL_IE_PDF_TEMPLATE = """
    <html>
    <head>
      <meta charset="utf-8">
      <style>
        table { width: 100%; border-collapse: collapse; }
        th, td { border: 1px solid #444; padding: 6px; font-size: 13px; text-align: center; }
        th { background-color: #f0f0f0; }
        .ingreso { color: green; font-weight: bold; }
        .egreso { color: red; font-weight: bold; }
        h2 { text-align: center; margin-bottom: 20px; }
      </style>
    </head>
    <body>
      <h2>Historial de Ingresos y Egresos</h2>
      <table>
        <thead>
          <tr>
            <th>Fecha</th>
            <th>Tipo</th>
            <th>Categoría</th>
            <th>Descripción</th>
            <th class="ingreso">Ingreso ($)</th>
            <th class="egreso">Egreso ($)</th>
          </tr>
        </thead>
        <tbody>
        {% for i, row in df.iterrows() %}
          <tr>
            <td>{{ row['Fecha'] }}</td>
            <td>{{ row['Tipo'] }}</td>
            <td>{{ row['Categoría'] }}</td>
            <td>{{ row['Descripción'] }}</td>
            <td class="ingreso">{% if row['Tipo'] == 'Ingreso' %}${{ '%.2f' % row['Monto ($)'] }}{% endif %}</td>
            <td class="egreso">{% if row['Tipo'] in ['Egreso', 'Gasto'] %}${{ '%.2f' % row['Monto ($)'] }}{% endif %}</td>
          </tr>
        {% endfor %}
        </tbody>
      </table>

      <br><br>
      <table style="width: 100%;">
        <tr>
          <td style="text-align: center; font-size: 15px;" class="ingreso">💵 Total Ingresos: ${{ '%.2f' % total_ingresos }}</td>
          <td style="text-align: center; font-size: 15px;" class="egreso">💸 Total Egresos: ${{ '%.2f' % total_egresos }}</td>
          <td style="text-align: center; font-size: 16px; font-weight: bold; color: {{ 'green' if saldo >= 0 else 'red' }}">🧮 Saldo: ${{ '%.2f' % saldo }}</td>
        </tr>
      </table>
    </body>
    </html>
    """


def render_historial_ie_pdf_html(
    render_fn,
    df: Any,
    total_ingresos: float,
    total_egresos: float,
    saldo: float,
) -> str:
    """``render_fn`` = ``flask.render_template_string`` (inyectado para evitar import circular)."""
    return render_fn(
        HISTORIAL_IE_PDF_TEMPLATE,
        df=df,
        total_ingresos=total_ingresos,
        total_egresos=total_egresos,
        saldo=saldo,
    )


def pdf_bytes_from_html(html: str, wkhtmltopdf_path: str) -> bytes:
    config = pdfkit.configuration(wkhtmltopdf=wkhtmltopdf_path)
    return pdfkit.from_string(html, False, configuration=config)


def historial_ie_pdf_response(pdf_bytes: bytes) -> Response:
    response = make_response(pdf_bytes)
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = "inline; filename=historial_ingresos_egresos.pdf"
    return response


def resolve_wkhtmltopdf_path(explicit: str | None, extra_candidates: list[str | None] | None = None) -> str | None:
    candidates = [
        explicit,
        r"C:\Program Files\wkhtmltopdf\bin\wkhtmltopdf.exe",
        r"C:\Program Files (x86)\wkhtmltopdf\bin\wkhtmltopdf.exe",
        r"C:\Archivos de programa\wkhtmltopdf\bin\wkhtmltopdf.exe",
    ]
    if extra_candidates:
        candidates.extend(extra_candidates)
    for c in candidates:
        if c:
            import os

            if os.path.isfile(c):
                return c
    w = which("wkhtmltopdf") if which else None
    return w
