"""Filtros Jinja registrados en la app."""
from __future__ import annotations

from helpers.fecha_filters import _fmt_fecha_rec, _fmt_hora_rec
from helpers.nutri import nutri_col_label
from utils.formatting import format_num_2dec_html


def register_template_filters(app) -> None:
    app.jinja_env.filters["num_2dec"] = format_num_2dec_html
    app.jinja_env.filters["nutri_label"] = nutri_col_label
    app.jinja_env.filters["fmt_fecha_rec"] = _fmt_fecha_rec
    app.jinja_env.filters["fmt_hora_rec"] = _fmt_hora_rec
