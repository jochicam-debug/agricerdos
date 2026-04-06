import pandas as pd

from helpers.terminacion import _prom_term_mes_hasta_fecha, _prom_term_sem_hasta_fecha
from services.destete import prom_destete_mes_hasta_fecha, prom_destete_sem_hasta_fecha
from services.recria import prom_recria_mes_hasta_fecha, prom_recria_sem_hasta_fecha


def _clave_iso_desde_ts(ts):
    t = pd.Timestamp(ts).normalize()
    iy, iw, _ = t.isocalendar()
    return f"{int(iy)}-S{int(iw):02d}", t.to_period("M").strftime("%Y-%m")


def _evolucion_seguimiento_dr_rt(df_d, df_r, df_t, last_weeks, last_months):
    """
    Promedios «igual que las tarjetas» en cada fecha de corte: no se usan semanas ISO consecutivas con ceros,
    sino la media de las últimas N barras de cada estadística con datos hasta esa fecha.
    Devuelve cuatro listas: semanal (DR, RT), mensual (DR, RT).
    """
    hoy = pd.Timestamp.today().normalize()
    sem_dr = []
    sem_rt = []
    for k in range(int(last_weeks)):
        as_of = hoy - pd.Timedelta(weeks=k)
        periodo, mes_cal = _clave_iso_desde_ts(as_of)
        p_dest = prom_destete_sem_hasta_fecha(df_d, as_of, last_weeks)
        p_rec = prom_recria_sem_hasta_fecha(df_r, as_of, last_weeks)
        p_term = _prom_term_sem_hasta_fecha(df_t, as_of, last_weeks)
        if p_dest is not None and p_rec is not None:
            diff = p_dest - p_rec
            pct = (diff / p_dest * 100.0) if p_dest > 0 else None
            sem_dr.append(
                {
                    "orden": k + 1,
                    "periodo": periodo,
                    "mes_cal": mes_cal,
                    "prom_a": p_dest,
                    "prom_b": p_rec,
                    "diff": diff,
                    "pct": pct,
                }
            )
        if p_rec is not None and p_term is not None:
            diff = p_rec - p_term
            pct = (diff / p_rec * 100.0) if p_rec > 0 else None
            sem_rt.append(
                {
                    "orden": k + 1,
                    "periodo": periodo,
                    "mes_cal": mes_cal,
                    "prom_a": p_rec,
                    "prom_b": p_term,
                    "diff": diff,
                    "pct": pct,
                }
            )

    mes_dr = []
    mes_rt = []
    fin_m = hoy.to_period("M")
    for k in range(int(last_months)):
        if k == 0:
            as_of = hoy
            periodo = fin_m.strftime("%Y-%m")
        else:
            pm = fin_m - k
            as_of = pd.Timestamp(pm.year, pm.month, 1) + pd.offsets.MonthEnd(0)
            as_of = as_of.normalize()
            periodo = pm.strftime("%Y-%m")
        p_dest = prom_destete_mes_hasta_fecha(df_d, as_of, last_months)
        p_rec = prom_recria_mes_hasta_fecha(df_r, as_of, last_months)
        p_term = _prom_term_mes_hasta_fecha(df_t, as_of, last_months)
        if p_dest is not None and p_rec is not None:
            diff = p_dest - p_rec
            pct = (diff / p_dest * 100.0) if p_dest > 0 else None
            mes_dr.append(
                {
                    "orden": k + 1,
                    "periodo": periodo,
                    "prom_a": p_dest,
                    "prom_b": p_rec,
                    "diff": diff,
                    "pct": pct,
                }
            )
        if p_rec is not None and p_term is not None:
            diff = p_rec - p_term
            pct = (diff / p_rec * 100.0) if p_rec > 0 else None
            mes_rt.append(
                {
                    "orden": k + 1,
                    "periodo": periodo,
                    "prom_a": p_rec,
                    "prom_b": p_term,
                    "diff": diff,
                    "pct": pct,
                }
            )

    return sem_dr, sem_rt, mes_dr, mes_rt


def _evolucion_promedios_netos_triple(df_d, df_r, df_t, last_weeks, last_months):
    """
    Por cada fecha de corte: promedio neto de ventana semanal (últimas N barras según cada estadística)
    y mensual (últimos M meses), sin comparativas — solo destete, recría y terminación.
    """
    hoy = pd.Timestamp.today().normalize()
    filas_sem = []
    for k in range(int(last_weeks)):
        as_of = hoy - pd.Timedelta(weeks=k)
        periodo, mes_cal = _clave_iso_desde_ts(as_of)
        filas_sem.append(
            {
                "orden": k + 1,
                "periodo": periodo,
                "mes_cal": mes_cal,
                "prom_dest": prom_destete_sem_hasta_fecha(df_d, as_of, last_weeks),
                "prom_rec": prom_recria_sem_hasta_fecha(df_r, as_of, last_weeks),
                "prom_term": _prom_term_sem_hasta_fecha(df_t, as_of, last_weeks),
            }
        )

    filas_mes = []
    fin_m = hoy.to_period("M")
    for k in range(int(last_months)):
        if k == 0:
            as_of = hoy
            periodo = fin_m.strftime("%Y-%m")
        else:
            pm = fin_m - k
            as_of = pd.Timestamp(pm.year, pm.month, 1) + pd.offsets.MonthEnd(0)
            as_of = as_of.normalize()
            periodo = pm.strftime("%Y-%m")
        filas_mes.append(
            {
                "orden": k + 1,
                "periodo": periodo,
                "prom_dest": prom_destete_mes_hasta_fecha(df_d, as_of, last_months),
                "prom_rec": prom_recria_mes_hasta_fecha(df_r, as_of, last_months),
                "prom_term": _prom_term_mes_hasta_fecha(df_t, as_of, last_months),
            }
        )

    return filas_sem, filas_mes
