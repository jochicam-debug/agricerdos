# Operación: matriz de formulación (`formula_rows` + JSONB)

Este documento cierra la transición desde la tabla ancha legacy `formulas` y define **política por entorno**, **flags** y **checklist de despliegue**. No describe el modelo de datos (ver código en `repositories/formulas_matrix*.py`).

## Tier de entorno (`AGRICERDOS_ENV`)

| Variable | Default | Efecto |
|----------|---------|--------|
| `AGRICERDOS_ENV` | (inferido) | Valores canónicos: **`development`**, **`staging`**, **`production`** (acepta `dev`, `local`, `prod`). Si no está definida, se usa el primer match entre `FLASK_ENV`, `APP_ENV` y `AGRICERDOS_ENV` para detectar `staging` o `production`; si no hay match → `development`. |

**Recomendación:** en staging y producción definir `AGRICERDOS_ENV` explícitamente para no depender solo de `FLASK_ENV`.

Implementación: `config.config.get_agricerdos_deployment_tier()`.

## Flags

| Variable | Default si no está definida | Efecto |
|----------|----------------------------|--------|
| `AGRICERDOS_FORMULAS_STRICT_VALIDATE` | **Off** (vacío / 0) | **Off:** valores no numéricos → 0 con log; claves fuera de meta → solo advertencia en guardado completo. **On (1/true/yes):** falla el guardado ante datos inválidos o desalineación cells/meta. |
| `AGRICERDOS_LEGACY_FORMULAS_TABLE_READ` | **Off** | **Off:** la aplicación **no** lee la tabla SQL `formulas`. **On:** permite lectura puntual (p. ej. migración canónica de `precios` cuando aún no hay `formula_rows`). |
| `AGRICERDOS_FAIL_ON_FORMULAS_CONFIG` | **Off** | **On:** al arranque, `RuntimeError` si hay **cualquier** fatal de datos (`evaluate_formulas_ops`) **o** fatal de política (`evaluate_formulas_config_policy`). |
| `AGRICERDOS_SKIP_SCHEMA_CHECK` | Off | Si está activo, **no** se ejecuta la verificación de esquema ni la de formulación al arranque. |

### Dónde se usan (código)

- `AGRICERDOS_ENV` / tier — `config.config.get_agricerdos_deployment_tier()`; política en `db/formulas_readiness.py`.
- `AGRICERDOS_FORMULAS_STRICT_VALIDATE` — `repositories/formulas_matrix_contract.py` (`strict_validation_enabled`).
- `AGRICERDOS_LEGACY_FORMULAS_TABLE_READ` — `repositories/formulas_legacy.py` (`legacy_formulas_sql_read_enabled`); consumo en `routes/alimentacion.py` (migración canónica de precios).
- `AGRICERDOS_FAIL_ON_FORMULAS_CONFIG` — `db/formulas_readiness.py` al arranque (`verify_formulas_operational_on_startup`).

## Comportamiento al arranque (endurecido)

1. **Línea de estado (siempre, nivel INFO):**  
   `[formulas/config] ENV=<tier> | strict=0|1 | legacy=0|1 | fail_on=0|1 | mode=strict|permissive`

2. **Política por tier** (`evaluate_formulas_config_policy`):
   - **staging** y `STRICT_VALIDATE` apagado → log **`ERROR`** con prefijo `[formulas/config]`. Si `FAIL_ON=1` → **fatal** (no arranca).
   - **production** y `LEGACY_FORMULAS_TABLE_READ=1` → log **`ERROR`**. Fatal con `FAIL_ON=1` **salvo** ventana de migración: `formula_rows` vacío **y** tabla `formulas` con filas.
   - **production** y `STRICT_VALIDATE` apagado → log **`WARN`** (no fatal por sí solo).

3. **Datos** (`evaluate_formulas_ops`): sin cambio de criterio; mensajes con `[formulas/ops]`. Sus fatals se suman a los de política si `FAIL_ON=1`.

### Errores de arranque posibles (`RuntimeError`)

Texto incluye `docs/operacion_formulas_matrix.md` y el detalle unido por ` | `. Ejemplos de causa:

- `FAIL_ON=1` y staging sin strict.
- `FAIL_ON=1` y producción con legacy=1 sin estar en migración (`formula_rows` ya poblada o sin datos legacy).
- `FAIL_ON=1` y datos solo en `formulas` sin flag legacy (como antes).

## Política recomendada por entorno

| Entorno | `AGRICERDOS_ENV` | `FORMULAS_STRICT` | `LEGACY_READ` | `FAIL_ON` | Observaciones |
|---------|------------------|-------------------|---------------|-----------|---------------|
| **Desarrollo local** | `development` u omitida | Off (o On) | Off salvo migrar dump | Off | Sin reglas endurecidas de tier. |
| **Pytest** | `development` (conftest) | Off | Off | Opcional On con BD real | `AGRICERDOS_SKIP_SCHEMA_CHECK=1` omite todo el bloque. |
| **Staging** | **`staging`** | **On obligatorio** | Off salvo transición | **On recomendado** | Sin strict → ERROR en log; con FAIL_ON no arranca. |
| **Producción** | **`production`** | **On recomendado** | **Off** (salvo migración) | **On recomendado** | Legacy=1 → ERROR; strict=0 → WARN. |

### Ejemplos `.env` correctos

**Staging:**

```env
AGRICERDOS_ENV=staging
AGRICERDOS_FORMULAS_STRICT_VALIDATE=1
AGRICERDOS_LEGACY_FORMULAS_TABLE_READ=0
AGRICERDOS_FAIL_ON_FORMULAS_CONFIG=1
```

**Producción consolidada:**

```env
AGRICERDOS_ENV=production
FLASK_ENV=production
AGRICERDOS_FORMULAS_STRICT_VALIDATE=1
AGRICERDOS_LEGACY_FORMULAS_TABLE_READ=0
AGRICERDOS_FAIL_ON_FORMULAS_CONFIG=1
```

**Producción en ventana de migración (solo mientras `formula_rows` vacío y hay filas en `formulas`):**

```env
AGRICERDOS_ENV=production
AGRICERDOS_LEGACY_FORMULAS_TABLE_READ=1
AGRICERDOS_FORMULAS_STRICT_VALIDATE=0
# Tras migrar: legacy=0, strict=1, fail_on=1
```

### Cuándo encender strict en producción

Conviene **después** de:

1. Ejecutar `scripts/migrate_formulas_wide_to_formula_rows.py` (o tener datos ya en `formula_rows`).
2. Probar en staging: crear/editar fórmula, precios, pantallas que lean la matriz.

**Impacto de strict:** un payload sucio desde cliente o datos legacy raros puede hacer **fallar** el guardado con error visible; es el comportamiento deseado para cerrar deuda de datos.

### Cuándo apagar legacy definitivamente

Cuando:

- `formula_rows` tiene las filas esperadas y validaste `/formulas` y costos que dependen de la fila Precio.
- `python scripts/check_formulas_readiness.py` indica que podés apagar el flag.

**Prerrequisitos antes de apagar `AGRICERDOS_LEGACY_FORMULAS_TABLE_READ`:**

- Migración ejecutada (o datos cargados por restaurar UI / defaults del script).
- Sin necesidad de leer precios respaldo desde la tabla ancha (la fila Precio vive en `formula_rows`).

## Orden correcto de migración (entorno nuevo o upgrade)

1. Aplicar esquema baseline (`scripts/apply_baseline_schema.py` o vuestro pipeline; debe crear `formula_rows`, `formula_matrix_meta`).
2. **Opcional transición:** si solo existe `formulas` con datos, podés poner `AGRICERDOS_LEGACY_FORMULAS_TABLE_READ=1` **solo** el tiempo necesario para el paso 3 (o migrar sin depender de la app leyendo legacy).
3. Ejecutar `python scripts/migrate_formulas_wide_to_formula_rows.py` (con `--force` solo si debés rehacer).
4. Validar UI y `python scripts/check_formulas_readiness.py`.
5. Poner `AGRICERDOS_LEGACY_FORMULAS_TABLE_READ=0` (omitir variable = off).
6. En staging/prod estable: activar `AGRICERDOS_FORMULAS_STRICT_VALIDATE=1` cuando corresponda.

## Cómo verificar que ya no dependemos de `formulas`

- En código de rutas activas, la lectura de formulación va a `formula_rows` vía `repositories/formulas_matrix.py`.
- Con legacy **off**, no debe haber filas **solo** en `formulas` que la app deba leer: o están vacías/migradas, o seguís en transición.
- Comprobación: `check_formulas_readiness` sin advertencia de “datos solo en legacy sin flag”.

## Checklist de despliegue (resumen)

- [ ] `AGRICERDOS_ENV=staging` o `production` definido en servidores (no solo en local).
- [ ] Esquema PostgreSQL aplicado (`formula_rows`, `formula_matrix_meta` presentes).
- [ ] Script de migración wide → rows ejecutado o datos sembrados.
- [ ] `python scripts/check_formulas_readiness.py` sin inconsistencias críticas (o con flags explícitos si estás en transición).
- [ ] Revisar log de arranque: línea `[formulas/config] ENV=... | strict=... | legacy=... | fail_on=... | mode=...`.
- [ ] Staging/prod: `AGRICERDOS_FORMULAS_STRICT_VALIDATE=1`; `AGRICERDOS_FAIL_ON_FORMULAS_CONFIG=1` recomendado.
- [ ] Legacy read off en prod consolidada.

## Plan de retiro de la tabla legacy `formulas`

1. **Condiciones para apagar lectura legacy:** `formula_rows` poblada; validación funcional; variable `AGRICERDOS_LEGACY_FORMULAS_TABLE_READ` no definida o `0`.
2. **Validar dependencias:** búsqueda en repo de `FROM formulas` fuera de `scripts/migrate_*` y `formulas_legacy.py`; no debe quedar uso en runtime con legacy off.
3. **Respaldo antes de DROP:** `pg_dump` completo de la base (o al menos esquema + datos de negocio).
4. **Eliminar o archivar la tabla:** razonable **después** de al menos un release en producción con legacy off y sin incidencias, y con backup archivado.
5. **Riesgo de dejar legacy vivo:** confusión operativa, creencia falsa de que los datos “viven” en `formulas`, y posibles scripts o dumps que restauren solo la tabla antigua sin actualizar JSONB.

## Comando de diagnóstico

```bash
python scripts/check_formulas_readiness.py
```

Muestra conteos, flags efectivos y texto explícito (¿puedo apagar legacy? ¿strict listo?).

Al **arranque**: primero `[formulas/config]` (estado + política), luego `[formulas/ops]` (datos). Con `AGRICERDOS_FAIL_ON_FORMULAS_CONFIG=1`, fatals de política o datos **impiden arrancar**.
