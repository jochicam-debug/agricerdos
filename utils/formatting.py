"""Formateo para templates Jinja2."""
from __future__ import annotations

from markupsafe import Markup


def format_num_2dec_html(val):
    """Número a 2 decimales: parte entera destacada (HTML)."""
    if val is None or val == "":
        return ""
    try:
        n = float(val)
        s = f"{n:.2f}"
        if "." in s:
            int_p, dec_p = s.rsplit(".", 1)
        else:
            int_p, dec_p = s, "00"
        return Markup(
            f'<span class="num-entero">{int_p}</span>'
            f'<span class="num-decimal">.{dec_p}</span>'
        )
    except (ValueError, TypeError):
        return str(val)
