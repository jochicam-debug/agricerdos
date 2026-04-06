# Validación manual — Recría (operativo)

Checklist tras cambios en rutas, repositorio o casos de uso. Sin automatizar: ejecutar en un entorno con PostgreSQL y app Flask levantada.

## Listado (`/recria`, `ver_recria`)

- [ ] Con tabla vacía: se muestra la grilla sin filas y columnas esperadas.
- [ ] Con al menos un evento válido: filas de detalle, resúmenes por semana / mes / año (según datos) y fila **Resumen General**.
- [ ] Con fecha inválida en un registro: aparece al final con **(fecha inválida)** y sin romper el resto.
- [ ] Enlace o botón a estadísticas sigue funcionando si existe en la plantilla.

## Alta (`/add_recria`, GET y POST)

- [ ] GET: formulario de hasta 10 filas visible.
- [ ] POST: una fila completa (fecha YYYY-MM-DD, sector, cantidad > 0, peso total ≥ 0) guarda y redirige a listado con mensaje de éxito.
- [ ] POST: fila incompleta muestra error por fila sin guardar el lote.
- [ ] POST: varias filas válidas en una sola petición incrementa el contador de insertadas.
- [ ] Si existe columna `observaciones`: se guarda el texto; si no existe, el alta sigue sin observaciones (sin error 500).

## Edición (`/edit_recria/<id>`)

- [ ] GET con id existente: formulario con datos actuales (`event` / `evento` / `event_id` / `id`).
- [ ] GET con id inexistente: respuesta 404 coherente con el mensaje actual.
- [ ] POST: cambio válido actualiza BD, flash de éxito y redirección a listado.
- [ ] POST: cantidad ≤ 0 o peso total ≤ 0 muestra error y vuelve a mostrar el formulario.
- [ ] POST: fecha inválida o fecha no operativa (según `validar_fecha_operativa`) muestra error.

## Baja (`POST /delete_recria/<id>`)

- [ ] Id existente: elimina, mensaje de éxito, listado sin esa fila.
- [ ] Id inexistente: mensaje de advertencia, sin traceback.

## Estadísticas (`/estadisticas_recria`)

- [ ] No regresión: página carga (mismas variables de plantilla que antes del refactor operativo).
- [ ] Sin columnas obligatorias en tabla: error 500 con texto esperado (comportamiento previo).

## Regresión cruzada

- [ ] Indicadores / evolución que usan `services.recria` (estadísticos) siguen importando sin error (smoke de arranque de app).

---

**Nota:** `cerrar_semana_recria` solo muestra flash informativo y redirige; comprobar que no rompe navegación.
