def nutri_col_label(col):
    """Etiqueta legible para columnas de valor_nutricional (reemplaza guiones bajos)."""
    if col is None:
        return ""
    c = str(col).strip()
    low = c.lower()
    if low == "etapa":
        return "Etapa"
    if low == "kcal/kg":
        return "Kcal/kg"
    if low in ("proteina %", "proteína %"):
        return "Proteína %"
    s = c.replace("_", " ")
    parts = []
    for p in s.split():
        if not p:
            continue
        if p.isdigit():
            parts.append(p)
        else:
            parts.append(p[:1].upper() + p[1:].lower() if len(p) > 1 else p.upper())
    return " ".join(parts)
