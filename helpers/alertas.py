from datetime import date, datetime, timedelta


def _retiros_activos(eventos):
    hoy = date.today()
    out = []
    for e in eventos:
        dr = e.get("dias_retiro")
        dr = int(dr) if dr is not None else 0
        if dr <= 0:
            continue
        fd = e.get("fecha")
        if isinstance(fd, datetime):
            fd = fd.date()
        if fd is None:
            continue
        if fd + timedelta(days=dr) >= hoy:
            out.append(e)
    return out


def _alertas_analisis(analisis_list):
    hoy = date.today()
    vencidos, proximos = [], []
    for a in analisis_list:
        venc = a.get("fecha_vencimiento")
        if not venc:
            venc = a.get("fecha_programada")
        if not venc:
            continue
        if isinstance(venc, datetime):
            venc = venc.date()
        dias = (venc - hoy).days
        entry = {**a, "dias_restantes": dias}
        if dias < 0:
            vencidos.append(entry)
        elif dias <= 20:
            proximos.append(entry)
    return vencidos, proximos
