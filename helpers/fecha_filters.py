def _fmt_fecha_rec(v):
    """Recordatorios / modal: fecha como date o string sin romper Jinja."""
    if v is None:
        return ""
    if hasattr(v, "strftime"):
        try:
            return v.strftime("%d/%m/%Y")
        except Exception:
            return str(v)
    return str(v)


def _fmt_hora_rec(v):
    if v is None:
        return ""
    if hasattr(v, "strftime"):
        try:
            return v.strftime("%H:%M")
        except Exception:
            return str(v)
    return str(v)
