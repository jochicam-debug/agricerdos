# Dominio estadístico unificado — Recría

Fuente de verdad: `services/recria/domain_estadisticas.py`. La ruta `estadisticas_recria` y los indicadores consumen el mismo normalizado y las mismas series vía `build_recria_chart_payload` y los wrappers públicos del paquete `services.recria`.

## Reglas de filtrado

Tras parsear fechas y numéricos se **excluyen** filas con:

- `Cantidad` nula, no finita o **≤ 0** (no aportan animales válidos al stock ponderado).
- `Fecha` inválida o ausente.
- `Peso Total` no finito.

Así el agregado por periodo refleja solo eventos con carga analítica consistente.

## Peso por evento

`Peso Promedio` **siempre** es `Peso Total / Cantidad`. Una columna `peso_promedio` en BD, si existe, **no** se usa para la capa analítica unificada.

## Peso agregado por semana / mes / año

Se usa la media **ponderada por cantidad**:

`sum(Peso Total) / sum(Cantidad)` en el bucket.

No se usa la media aritmética de los promedios por evento (evita sesgo cuando cambia el tamaño de lote).

## Semana

Una sola definición en todo el dominio: **calendario ISO**, etiqueta `Año_Semana`, y clave de ancla **`fecha_semana`** = lunes de esa semana (`Fecha` menos `weekday` días). No se usa `pd.Grouper(freq="W")` para mezclar otra ancla en gráficos de recría.

## Fachada y legado

- Imports estables: `recria_df_como_estadisticas`, `recria_series_cantidad_como_estadisticas`, `prom_recria_sem_hasta_fecha`, `prom_recria_mes_hasta_fecha` desde `services.recria`.
- `cargar_datos_recria` en `services/recria/legacy.py` queda **deprecado** para analítica; no construir nuevos KPIs encima.

Ver convención general en `docs/arquitectura_dominios.md`.
