# Arquitectura por dominio (AgriCerdos)

Convención interna para módulos de negocio **después** del refactor de referencia en **inseminación** y **nacimientos**. El objetivo es separar responsabilidades sin mezclar HTTP, SQL y reglas de negocio en un solo archivo.

---

## Capas objetivo

| Capa | Ubicación típica | Responsabilidad |
|------|------------------|-----------------|
| **HTTP** | `routes/<dominio>.py` (o Blueprint equivalente) | Leer `request`, abrir/cerrar conexión cuando haga falta, llamar a un caso de uso, `render_template` / `redirect` / `flash` / códigos HTTP. |
| **Casos de uso** | `services/<dominio>/use_cases.py` | Orquestación: validar entradas, armar filas para el repo, **definir la unidad transaccional** (`commit` / `rollback`), componer respuestas para la ruta (dict con `kind`, `flashes`, etc.). |
| **Repositorio** | `repositories/<dominio>_repository.py` o `repositories/<dominio>.py` | **Solo SQL** (y cursores): lecturas/escrituras parametrizadas. Sin pandas pesado de negocio, sin reglas de validación de negocio, **sin `commit`/`rollback`** salvo casos muy localizados y documentados. |
| **Dominio** | `services/<dominio>/domain.py` | Composición del contexto para plantillas, reglas centrales puras, constantes de presentación (paletas, umbrales por defecto), funciones reutilizables por varios casos de uso del mismo dominio. |
| **Subdominio** | `services/<dominio>/domain_<tema>.py` | Cuando `domain.py` crece: PDF, gráficos, normalización/merge, KPIs, etc. **Sin** importar `domain.py` desde un submódulo si eso genera ciclo; el submódulo debe ser hoja o importado solo desde `domain` / `use_cases`. |

---

## Qué **no** va en cada capa

### `routes/`

- No SQL directo salvo excepciones puntuales ya existentes (p. ej. utilidades muy acopladas a la respuesta HTTP); la tendencia es **mover SQL al repositorio**.
- No reglas de negocio complejas ni `pandas` de transformación principal: delegar en `use_cases` o `domain`.
- No `commit`/`rollback`: eso vive en `use_cases` (o en un context manager explícito compartido, documentado).

### `use_cases.py`

- No definir endpoints ni leer `request` directamente (la ruta pasa argumentos ya extraídos).
- Evitar SQL embebido largo: delegar en el repositorio.
- Mantener transacciones aquí cuando varias escrituras deben ser atómicas.

### `repositories/`

- No flash, no templates, no `url_for`.
- No orquestar varios flujos de usuario; una función = una operación de persistencia o consulta clara.

### `domain.py` / `domain_*.py`

- No abrir conexiones a BD.
- No `commit`/`rollback`.
- Idealmente sin dependencias de Flask en funciones puras; si hace falta `url_for` para enlaces en contexto (como parámetros), aislarlo en funciones pequeñas de “armado de contexto”.

---

## `services/<dominio>/__init__.py`: criterio de reexport

- **Sí**: símbolos que el resto del proyecto ya importa desde el paquete (`from services.nacimientos import …`), builders de página usados por rutas o tests, y `use_cases` como namespace.
- **No**: reexport masivo de todo el repositorio ni de helpers internos de un solo caso de uso.
- Preferir imports **relativos dentro del paquete** (`from .domain import …`, `from . import use_cases`) para evitar ciclos y acoplar el subpaquete a sí mismo.
- Los imports desde **fuera** del dominio siguen siendo `from services.<dominio> import …` o `from repositories.<archivo> import …`.

---

## Auditoría: inseminación vs nacimientos (estado actual)

| Aspecto | Inseminación | Nacimientos | Notas |
|---------|--------------|-------------|--------|
| Repositorio | `repositories/inseminacion_repository.py` | `repositories/nacimientos_repository.py` | Mismo rol; docstrings alineados (sin commit en repo). |
| Casos de uso | `services/inseminacion/use_cases.py` | `services/nacimientos/use_cases.py` | Transacciones en use case; alias `repo` al importar el repositorio. |
| Dominio | `domain.py` monolítico | `domain.py` + `domain_*` (KPIs, charts, PDF, normalize) | Nacimientos partido por tamaño; inseminación puede seguir el mismo patrón al crecer. |
| Rutas | `routes/inseminacion.py` (`register_*`) | `routes/nacimientos.py` (Blueprint) | Diferencia de registro Flask **aceptada**; ambas capas delegan en use cases / servicio. |
| Errores / retorno | Dicts con `kind` + `flashes`; contextos para templates | `NacimientosPageResult` para la página principal; tuplas `(body, status)` en algunas estadísticas | Varios patrones válidos; lo importante es **predecibilidad dentro del mismo dominio**. |
| Conexión | Rutas obtienen `get_connection()` / `db_conn`, cierran en `finally` | Igual | Mismo contrato: la ruta posee el ciclo de vida de la conexión salvo casos sin BD. |

---

## Convenciones de nombres

- Repositorio: preferir **`<dominio>_repository.py`** cuando haya muchos repos (claridad en búsquedas). Nombres ya existentes como `repositories/destete.py` se mantienen hasta un refactor explícito del módulo.
- Casos de uso: prefijo `run_` o `build_` + verbo (`run_nueva_inseminacion_post`, `run_build_nacimientos_page`).
- Dominio: verbos de preparación (`preparar_*`, `build_*`, `normalize_*`).

---

## Próximo dominio recomendado para aplicar el patrón: **Destete**

**Motivos:**

1. **Volumen y deuda**: `routes/destete.py` supera ~1000 líneas con SQL inline (p. ej. corrección de `id` NULL, borrado de duplicados), lógica de negocio y matplotlib mezclados.
2. **Estado intermedio**: ya existe `repositories/destete.py` y `services/destete.py`, pero la ruta sigue concentrando demasiado; el salto a `use_cases` + repositorio ampliado ofrece **ganancia clara** sin rediseñar funcionalidad.
3. **Impacto**: destete se acopla a datos de producción y a reportes; consolidar transacciones y SQL reduce riesgo de inconsistencias y facilita pruebas.

**Orden sugerido de trabajo:** inventariar SQL y transacciones en la ruta → mover a `repositories/destete.py` (o `destete_repository.py` si se renombra en ese refactor) → crear `services/destete/use_cases.py` y empaquetar → dejar `routes/destete.py` como capa HTTP; extraer gráficos a `domain_charts_*` si el archivo de dominio crece.

---

## Referencias en el código

- Inseminación: `services/inseminacion/`, `repositories/inseminacion_repository.py`, `routes/inseminacion.py`.
- Nacimientos: `services/nacimientos/`, `repositories/nacimientos_repository.py`, `routes/nacimientos.py`.
- Recría (estadísticas unificadas): `services/recria/domain_estadisticas.py`, fachada `services/recria/__init__.py`; reglas en `docs/recria_estadisticas_dominio.md`.
- Recría (operativo / listado): `services/recria/domain_listado.py`, `services/recria/use_cases.py`, SQL en `repositories/recria.py`; checklist manual en `docs/validacion_manual_recria.md`.
- Indicadores (solo D/R/T, ETAPA 1): carga unificada `services/indicadores_drt.py`; historial `repositories/indicadores_drt_historial.py`; nota `docs/indicadores_drt.md`. El resto del dashboard sigue en `services/indicadores_context.py`.

Este documento es normativo a nivel de **estructura y responsabilidades**; no sustituye decisiones de producto ni exige reescribir dominios legados de un solo golpe.
