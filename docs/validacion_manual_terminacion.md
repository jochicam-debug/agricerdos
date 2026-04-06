# Validación manual — dominio Terminación

Checklist tras refactor (ETAPA 5). No sustituye pruebas automáticas; conviene ejecutar en entorno con PostgreSQL real y datos representativos.

## 1. Listado (`GET /ver_terminacion`)

- [ ] Carga sin error con tabla vacía (listado vacío, sin traza).
- [ ] Con datos: filas de eventos y filas de resumen (semana / mes / año / general) con estilos distintos.
- [ ] Fechas en formato `DD/MM/YYYY`; fecha estimada de salida coherente (+65 días cuando aplica).
- [ ] Enlaces Editar / Eliminar solo en filas con `id` real (no en resúmenes).
- [ ] Botones: Nuevo evento, estadísticas (nueva pestaña), cerrar semana, enlace a población.

**Contexto esperado (`terminacion.html`):**

| Variable            | Uso principal                          |
|---------------------|----------------------------------------|
| `datos`             | Lista de dicts por fila (evento/resumen) |
| `grafico_cantidad`  | Base64 PNG (si la plantilla lo muestra) |
| `grafico_peso`      | Base64 PNG (si la plantilla lo muestra) |

Claves por fila en `datos` (entre otras): `id`, `fecha`, `cantidad`, `peso_promedio`, `peso_tropa`, `fecha_estimada_de_salida`, `pistas`, `observaciones`, `es_resumen`.

## 2. Alta (`GET|POST /agregar_terminacion`)

- [ ] GET: formulario multilinea carga correctamente.
- [ ] POST: una fila válida guarda y redirige a listado con flash de éxito.
- [ ] POST: fila incompleta u obligatorios faltantes → warnings sin romper transacción de las válidas.
- [ ] POST: error de BD → flash danger y permanece/redirige a agregar según caso histórico.

**Contexto (`agregar_terminacion.html`):** sin variables de contexto obligatorias además de layout global.

## 3. Edición (`GET|POST /editar_terminacion/<id>`)

- [ ] GET: formulario con valores; campos con nombres legacy `Fecha ingreso`, `Cantidad`, `Peso tropa`, `Pista`, `Observaciones`.
- [ ] GET: id inexistente → 404 con mensaje histórico.
- [ ] POST: fecha inválida o fecha no operativa → flash y vuelta al formulario.
- [ ] POST: guardado OK → flash éxito y redirección al listado.
- [ ] POST: error de persistencia → respuesta 500 con texto histórico.

**Contexto (`editar_terminacion.html`):**

| Variable   | Uso                          |
|------------|------------------------------|
| `evento`   | Dict con claves legacy anteriores + snake_case desde BD |
| `base_idx` | Id numérico del registro     |

## 4. Borrado (`GET|POST /eliminar_terminacion/<id>`)

- [ ] Id existente → flash éxito y listado.
- [ ] Id inexistente → flash danger y listado.
- [ ] Error de BD → flash danger con detalle.

## 5. Estadísticas (`GET /estadisticas_terminacion`)

- [ ] Sin datos / sin columnas requeridas / sin filas válidas: mensajes y códigos HTTP como antes (200 texto plano o 400 según caso).
- [ ] Error de lectura BD: 500 con prefijo histórico.
- [ ] Con datos: cuatro imágenes base64 visibles (cantidad sem/mes, peso sem/mes).

**Contexto (`estadisticas_terminacion.html`):**

| Variable       | Uso        |
|----------------|------------|
| `img_cant_sem` | Base64 PNG |
| `img_cant_mes` | Base64 PNG |
| `img_peso_sem` | Base64 PNG |
| `img_peso_mes` | Base64 PNG |

## 6. Regresión indirecta (sin tocar código en esta etapa)

- [ ] `/indicadores` y flujos que usan `helpers.terminacion` cargan sin import error (mismas firmas reexportadas).

---

**Nota:** Mantener esta lista alineada si cambian plantillas o códigos de respuesta HTTP.
