# Indicadores — subbloque D/R/T (ETAPA 1)

Las rutas **seguimiento destete–recría** y **evolución promedios D/R/T** cargan y normalizan Destete, Recría y Terminación mediante una única función: ``services.indicadores_drt.load_and_normalize_drt``.

El dashboard principal **/indicadores** (``services.indicadores_context.obtener_contexto_indicadores``) **no** forma parte de esta etapa; sigue con sus propias lecturas SQL hasta un refactor dedicado.

El historial de promedios destete–recría vive en ``repositories/indicadores_drt_historial.py`` (mismo SQL y contrato que el código previo en la ruta).
