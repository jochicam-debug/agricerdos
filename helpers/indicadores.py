# ---------------------------------------------------------------------
# Defaults de indicadores para evitar UndefinedError en dashboard
# (se puede usar si algún template espera estas claves)
# ---------------------------------------------------------------------


def _indicadores_defaults():
    """Valores neutros para que Jinja no falle si faltan claves."""
    return dict(
        # tarjetas básicas
        peso_promedio=None,
        mortalidad_lechones=None,
        tasa_destete=None,

        prom_eventos_mes=None,
        prom_eventos_trim=None,
        prom_eventos_sem=None,
        prom_eventos_anio=None,

        prom_ins_sem_total=None,
        prom_ins_sem_mes=None,
        prom_ins_sem_trim=None,
        prom_ins_sem_semestre=None,
        prom_ins_sem_anio=None,

        nacidos_mes=None,
        nacidos_semana=None,
        prom_historico_nacidos_mes=None,
        prom_historico_nacidos_semana=None,

        destetados_mes=None,
        prom_historico_destetados_mes=None,

        prom_nacidos_madre=None,
        prom_nacidos_30d=None,
        prom_nacidos_7d=None,

        prom_destetados_madre=None,
        prom_destetados_30d=None,
        prom_destetados_7d=None,

        # objetivos (pueden no existir)
        objetivo_eventos_mes=None,
        objetivo_inseminaciones_sem=None,
        objetivo_preniez_sem=None,
        objetivo_nacidos_madre=None,
        objetivo_destetados_madre=None,
        objetivo_nacidos_mes=None,
        objetivo_nacidos_semana=None,
        objetivo_destetados_mes=None,

        # anclaje/diagnóstico
        ancla_fecha=None,
        ancla_mes=None,
        tabla_preniez=[],
        debug_preniez=[],

        # KPIs “Lechones por peso” (tarjeta SOLO en indicadores.html)
        lechones_viables_30d=0,
        lechones_no_viables_30d=0,
        lechones_total_30d=0,
        lechones_viables_pct_30d=None,
        lechones_viables_trim=0,
        lechones_no_viables_trim=0,
        lechones_total_trim=0,
        lechones_viables_pct_trim=None,
        lechones_viables_sem=0,
        lechones_no_viables_sem=0,
        lechones_total_sem=0,
        lechones_viables_pct_sem=None,
        lechones_viables_total=0,
        lechones_no_viables_total=0,
        lechones_total_total=0,
        lechones_viables_pct_total=None,
        resumen_tabla=[],
    )
