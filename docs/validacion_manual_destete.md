# Validación manual — dominio Destete (post-refactor)

Usar en un entorno de **desarrollo o staging** con PostgreSQL y datos representativos. Marcar cada ítem OK / KO y anotar desviaciones.

## 1. Ver listado (`/destete`, `ver_destete`)

1. Abrir **Destete** desde el menú.
2. Confirmar que la tabla carga sin error 500.
3. Expandir **diagnóstico** (details): totales en BD, rango de fechas texto, muestra de fechas (si aplica).
4. Confirmar que existen filas de **evento** con botones editar / eliminar y filas de **resumen** (semana / mes / año / general) sin acciones.
5. **Side-effect:** recargar la página dos veces; si había filas con `id` NULL, debieron asignarse IDs (comportamiento heredado). Verificar en BD o por posibilidad de editar/borrar esas filas.

## 2. Filtros (query string)

Con datos suficientes en pantalla:

1. **Desde / Hasta** (`fecha_desde`, `fecha_hasta`): aplicar y comprobar que solo quedan eventos en el rango; resúmenes deben recalcularse sobre el subconjunto filtrado.
2. **Peso mín / máx** (`peso_min`, `peso_max`): filas con peso promedio NaN deben seguir mostrándose si el código actual lo hace (OR con NaN).
3. **Cant mín / máx** (`cant_min`, `cant_max`): coherencia con cantidades mostradas.
4. Limpiar filtros (vaciar campos y enviar) y verificar lista completa otra vez.

## 3. Banner de duplicados

1. Si `count_destete_redundant_duplicate_rows` > 0, debe mostrarse el aviso amarillo con el número de filas “de más”.
2. Con tabla sin duplicados lógicos, el banner no debe mostrarse (o el contador en 0).

## 4. Depurar duplicados (`POST` `/destete/depurar_duplicados`)

1. **Solo con backup / copia de BD** si hay duda: confirmar el diálogo del navegador y ejecutar.
2. Verificar flash de éxito con cantidad eliminada.
3. Recargar listado: duplicados según definición (día + sector + cantidad + peso a 2 dec.) deben haberse reducido; banner debe actualizarse.

## 5. Alta (`/add_destete`)

1. GET: formulario de hasta 5 filas.
2. POST: una fila válida (fecha operativa válida según `validar_fecha_operativa`, sector, cantidad > 0, peso > 0).
3. Verificar flash de éxito y redirección al listado con el nuevo registro.
4. Fila vacía: no debe guardarse; combinación incompleta debe acumular advertencias en flash.
5. Fecha inválida o no operativa: mensaje de error por fila.

## 6. Edición (`/edit_destete/<id>`)

1. GET con `id` existente: formulario con `Fecha`, `Sector`, `Cantidad`, `Peso Total` coherentes.
2. GET con `id` inexistente: respuesta 404 con texto plano (como antes).
3. POST con datos válidos: flash éxito y redirección a listado; cambios visibles en tabla.
4. POST con validación fallida: flash danger y mismo formulario (datos desde BD, no repoblado desde form).

## 7. Borrado (`POST` `/delete_destete/<id>`)

1. Borrar un evento existente: flash éxito y desaparición de la fila.
2. Borrar id inexistente (manipular POST): flash de no encontrado.
3. Redirección respeta `Referer` si viene; si no, vuelve a `ver_destete`.

## 8. Estadísticas (`/estadisticas_destete`)

1. Con datos: se muestran 4–6 gráficos (barras semanal/mensual, boxplots si hay dispersión).
2. Sin datos o error de lectura: página sin error 500 (imágenes pueden quedar rotas si `grafico_*` es `None` — ver riesgos en documentación de cierre).
3. Cifras agregadas coherentes con listado (misma lógica de deduplicación que `destete_df_eventos_comparativa`).

## 9. Exportación (`/exportar_destete`)

1. Descarga Excel con hoja `Destete` y columnas esperadas.
2. Con error de BD: archivo vacío o solo encabezados (comportamiento heredado).

---

## Contexto de plantillas (comprobación rápida)

| Plantilla | Variables críticas |
|-----------|-------------------|
| `destete.html` | `data`, `columns`, `fechas`, `cantidades`, `pesos`, `promedio_cant`, `promedio_peso`, `diag`, `destete_duplicados_extra`, `request` (filtros) |
| `add_destete.html` | Solo enlaces `url_for`; form estático |
| `edit_destete.html` | `event['Fecha']`, `Sector`, `Cantidad`, `Peso Total` (claves con espacio) |
| `estadisticas_destete.html` | `grafico_semanal`, `grafico_peso_semanal`, `grafico_mensual`, `grafico_peso_mensual`, `grafico_box_peso_semanal`, `grafico_box_peso_mensual` |

---

## Puntos críticos antes / después (comparar si hay capturas previas)

1. Conteo de filas en listado con mismos filtros.
2. IDs mostrados en enlaces editar/borrar vs columna `id` en BD.
3. **Fecha venta** solo en filas de resumen semanal (+150 días desde última fecha de esa semana en pantalla).
4. Totales semanales en listado (solo último día de la semana en el grupo) vs suma mental.
5. Gráficos de estadísticas: últimas 54 semanas ISO y 12 meses calendario con ceros.
6. Indicadores / seguimiento destete–recría: mismas series que antes del pipeline unificado (o documentar diferencia en fechas raras).

---

## Tests automáticos (pytest)

Ubicación: `tests/test_destete.py`

- `test_run_delete_destete_*` — delete + commit + flashes.
- `test_run_add_destete_post_one_row` — insert + id siguiente + commit.
- `test_run_edit_destete_get_maps_template_keys` — claves con espacio para `edit_destete.html`.
- `test_run_edit_destete_post_success` — update + commit.
- `test_build_destete_ver_list_context_*` — resúmenes, `Fecha Venta` semanal (+150 d).
- `test_run_estadisticas_destete_context_*` — claves de plantilla y gráfico no vacío con dataset mínimo.

Ejecutar: `python -m pytest tests/test_destete.py -v`
