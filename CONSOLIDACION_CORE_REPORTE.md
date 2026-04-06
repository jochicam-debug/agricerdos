# Consolidación del core (sin dependencia de `_deprecated/`)

## Objetivo

Que el código operativo de AgriCerdos (app, routes, services, repositories, db, config, helpers, utils, integrations, extensions, `scripts/`, `drivers/`, entrypoints en raíz) **no importe, ejecute ni cite rutas** bajo `_deprecated/`.

## Verificación

Búsqueda de la cadena `_deprecated` en: `app/`, `routes/`, `services/`, `repositories/`, `db/`, `utils/`, `tests/`, `scripts/` → **sin coincidencias** tras los cambios.

---

## Tabla: Archivo | Dependencia detectada | Acción tomada | Riesgo

| Archivo | Dependencia detectada | Acción tomada | Riesgo |
|---------|------------------------|---------------|--------|
| `run_backup_pg.py` | `runpy` ejecutaba `_deprecated/migration_tools/run_backup_pg.py` | Contenido del backup inlinado en la raíz (solo `backup_utils`). Eliminado el duplicado en `_deprecated/migration_tools/`. | Bajo: mismo comportamiento que el script original. |
| `utils/whatsapp.py` | Ruta hardcodeada a `_deprecated/doubtful_keep/drivers/whatsapp.py` | `drivers/` restaurado en la raíz del proyecto; el worker se busca en `whatsapp.py` (raíz) o `drivers/whatsapp.py`. | Medio: si alguien solo conservaba el worker bajo `_deprecated`, deberá usar `drivers/` en la raíz (acción ya aplicada al mover la carpeta). |
| `db/schema_verify.py` | Mensaje de error citaba `_deprecated/old_scripts/...` | Texto actualizado a `scripts/apply_baseline_schema.py`. | Bajo. |
| `db/formulas_readiness.py` | Docstring y mensaje citaban `_deprecated/old_scripts/...` | Texto actualizado a `scripts/...`. | Bajo. |
| `db/migrations.py` | Docstring citaba `_deprecated/...` | Texto actualizado a `scripts/apply_baseline_schema.py`. | Bajo. |
| `utils/repro_normalization.py` | Docstring citaba `_deprecated/...` | Texto actualizado a `scripts/migrate_inseminacion_id_column.py`. | Bajo. |
| `routes/nutricion.py` | Docstring citaba `_deprecated/...` | Texto actualizado a `scripts/apply_baseline_schema.py`. | Bajo. |
| `services/precios_insumos.py` | Docstring citaba `_deprecated/...` | Texto actualizado a `scripts/apply_baseline_schema.py`. | Bajo. |
| `repositories/formulas_legacy.py` | Docstring citaba `_deprecated/...` | Texto actualizado a `scripts/...`. | Bajo. |
| `scripts/` (carpeta) | Estaba bajo `_deprecated/old_scripts/scripts` | **Movida de vuelta a la raíz** como `scripts/` (core de mantenimiento, sin acoplamiento al árbol legacy). | Bajo: rutas documentadas y herramientas vuelven a ser `python scripts/...`. |
| `drivers/` (carpeta) | Estaba bajo `_deprecated/doubtful_keep/drivers` | **Movida de vuelta a la raíz** como `drivers/`. | Medio: revisar rutas internas del worker Selenium (`data/`, `log/`) frente a la raíz del repo en tu despliegue. |

---

## Qué permanece en `_deprecated/` (el core no lo usa)

Monolitos, prototipo v2, rutas/servicios legacy renombrados, migradores puntuales, empaquetado y `doubtful_keep` (p. ej. `alertas/` paquete raíz, `formulador_alimentos/`, SQL sueltos). Ninguno de estos debe ser importado por `create_app()`.

---

## Documentación histórica

`LIMPIEZA_INTEGRAL_REPORTE.md` describe el estado tras la primera limpieza; las rutas `scripts/` y `drivers/` y la política de backup quedaron actualizadas en esta consolidación. `_deprecated/README.md` fue alineado con el estado actual.

---

*2026-04-04 — Consolidación core sin dependencia de `_deprecated/`.*
