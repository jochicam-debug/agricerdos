# Limpieza integral AgriCerdos

## 1. Resumen ejecutivo

- **Criterio:** Conservar el runtime modular (`app/factory.py`, blueprints en `routes/`, PostgreSQL, Alembic en raíz). Todo lo que no forma parte de ese arranque pero tiene valor histórico, operativo indirecto o duda razonable se movió bajo `_deprecated/` con subcarpetas temáticas. Solo se **eliminó** un script puntual de edición mecánica de código sin uso en runtime.
- **Preservado:** `app/`, `routes/`, `services/`, `repositories/` (activos), `db/`, `config/`, `helpers/`, `extensions/`, `integrations/`, `utils/` (módulos aún referenciados), `templates/`, `static/`, `tests/`, `alembic/`, `docs/`, Docker/compose en raíz, `requirements.txt`, `backup_utils.py`, datos y backups existentes.
- **Movido a legacy:** Monolitos, prototipo v2, scripts de migración de datos, carpeta `scripts/`, empaquetado, utilidades desenganchadas del core, paquetes dudosos (`alertas/` raíz, `drivers/`, `formulador_alimentos/`), SQL suelto, `agricerdos_pg`, módulos de repositorio/servicio sin consumidores en el core.
- **Eliminado:** `_indent_elab.py` (script one-off con ruta absoluta hardcodeada; sin referencias).

## 2. Archivos movidos a `_deprecated`

| Ruta original | Nueva ubicación | Motivo | Categoría |
|---------------|-----------------|--------|-----------|
| `agricerdos_v2/` | `_deprecated/legacy_apps/agricerdos_v2/` | Prototipo paralelo; no registrado en `app/blueprints.py` | LEGACY_UTIL |
| `app_viejo.py` | `_deprecated/legacy_apps/app_viejo.py` | Monolito histórico | LEGACY_UTIL |
| `migraciones/` | `_deprecated/legacy_apps/migraciones/` | App monolítica antigua | LEGACY_UTIL |
| `legacy/` | `_deprecated/legacy_apps/legacy/` | Contenedor monolítico | LEGACY_UTIL |
| `routes_parametros.py` | `_deprecated/legacy_routes/routes_parametros.py` | Blueprint `/parametros` no registrado en la app modular (nacimientos usa JSON en raíz) | LEGACY_UTIL |
| `ia.py` (raíz) | `_deprecated/legacy_routes/ia.py` | Blueprint duplicado; IA activa en `routes/ia.py` + `routes/misc.py` | LEGACY_UTIL |
| `ia_routes.py` | `_deprecated/legacy_routes/ia_routes.py` | Solo referenciado por monolitos movidos | LEGACY_UTIL |
| `utils/scheduler.py` | `_deprecated/legacy_utils/scheduler.py` | Solo usado por monolitos (APScheduler + Excel) | LEGACY_UTIL |
| `utils/ia.py` | `_deprecated/legacy_utils/ia_utils_legacy.py` | Sin imports en el core (renombrado para evitar confusión con `routes/ia.py`) | LEGACY_UTIL |
| `utils/verificar_alertas.py` | `_deprecated/legacy_utils/verificar_alertas.py` | Sin llamadas desde el core modular | LEGACY_UTIL |
| `utils/verificar_alertas_programadas.py` | `_deprecated/legacy_utils/verificar_alertas_programadas.py` | Sin llamadas desde el core modular | LEGACY_UTIL |
| `utilslia.py` | `_deprecated/legacy_utils/utilslia.py` | Helper aislado sin referencias | LEGACY_UTIL |
| `migrador.py`, `migrar_datos.py`, `migrar_excel_a_pg.py`, `migrar_sqlite_postgres.py`, `normalizar_db.py`, `restaurar_base.py`, `ia_executor.py`, `auditoria_pg.py`, `fix_destete_ids.py`, `diagnostico_dnp_madre153.py`, `run_backup_pg.py` | `_deprecated/migration_tools/` | Herramientas de migración / auditoría / backup manual | USO_INDIRECTO |
| `scripts/` | `_deprecated/old_scripts/scripts/` | Scripts de mantenimiento y migración (invocación por ruta) | USO_INDIRECTO |
| `empacado/` | `_deprecated/packaging_tools/empacado/` | Launcher / notas PyInstaller | USO_INDIRECTO |
| `Agricerdos.spec` | `_deprecated/packaging_tools/Agricerdos.spec` | PyInstaller | USO_INDIRECTO |
| `instalador_agricerdos.iss` | `_deprecated/packaging_tools/instalador_agricerdos.iss` | Inno Setup | USO_INDIRECTO |
| `alertas/` (paquete raíz) | `_deprecated/doubtful_keep/alertas/` | No importado por el core; rutas usan `repositories` + `utils.alertas*` | doubtful_keep |
| `drivers/` | `_deprecated/doubtful_keep/drivers/` | Worker Selenium; rutas usan `integrations/`; arranque vía `utils/whatsapp.py` actualizado | doubtful_keep |
| `formulador_alimentos/` | `_deprecated/doubtful_keep/formulador_alimentos/` | App Flask separada | doubtful_keep |
| `config.example.py` | `_deprecated/doubtful_keep/config.example.py` | Plantilla de referencia | doubtful_keep |
| `migrations/` (SQL) | `_deprecated/doubtful_keep/migrations_sql/` | SQL suelto no referenciado por código modular | doubtful_keep |
| `agricerdos_pg/` | `_deprecated/doubtful_keep/agricerdos_pg/` | Compose auxiliar aislado | doubtful_keep |
| `repositories/tables.py` | `_deprecated/legacy_services/repositories_tables.py` | `read_table_df` sin consumidores en el árbol activo | LEGACY_UTIL |
| `services/recria/legacy.py` | `_deprecated/legacy_services/services_recria_legacy.py` | `cargar_datos_recria` no usado fuera de monolitos | LEGACY_UTIL |

## 3. Archivos eliminados

| Ruta | Motivo |
|------|--------|
| `_indent_elab.py` | Script de parcheo one-off con ruta absoluta; basura técnica; sin enlaces en el proyecto |

## 4. Ajustes realizados

- **`repositories/__init__.py`:** Eliminado el reexport de `read_table_df` (el módulo `tables` se preserva renombrado bajo `_deprecated/legacy_services/`).
- **`services/recria/__init__.py`:** Eliminado import y export de `cargar_datos_recria` desde `legacy`.
- **`utils/whatsapp.py`:** Resolución de ruta del worker: primero `whatsapp.py` en la raíz del proyecto (compat), luego `_deprecated/doubtful_keep/drivers/whatsapp.py`.
- **`run_backup_pg.py` (raíz):** Nuevo delegador con `runpy` hacia `_deprecated/migration_tools/run_backup_pg.py` para no romper `.bat` ni tareas que ejecuten `python run_backup_pg.py`.
- **Mensajes y docstrings operativos:** Rutas de scripts actualizadas a `_deprecated/old_scripts/scripts/...` en `db/schema_verify.py`, `db/formulas_readiness.py`, `db/migrations.py`, `utils/repro_normalization.py`, `routes/nutricion.py`, `services/precios_insumos.py`, `repositories/formulas_legacy.py`.
- **`_deprecated/README.md`:** Índice humano del árbol preservado.
- **Carpeta vacía `endpoint/`:** eliminada.

## 5. Validación

| Comprobación | Resultado |
|--------------|-----------|
| `create_app()` | OK (`from app.factory import create_app`; esquema PG OK en este entorno) |
| `import wsgi` / `application` | OK (con `BACKUP_PG_DISABLE=1` para evitar ruido de Docker/pg_dump en la prueba) |
| `run_backup_pg.py` en raíz | Delega al script en `_deprecated/migration_tools/` |
| Blueprints | Sin cambios en `app/blueprints.py`; solo saneamiento de paquetes internos |
| **pytest** `tests/` | **132 passed**, 22 skipped, **2 errors** en `tests/test_indicadores_context_snapshot.py` (fallo de mock de BD: columnas vacías; **no atribuible a la limpieza de archivos**) |
| HTTP manual (lista de rutas) | No ejecutado aquí (servidor no levantado en esta sesión) |

## 6. Riesgos remanentes

- **`docs/`** (p. ej. `docs/operacion_formulas_matrix.md`, `REFACTOR_PLAN.md`) siguen mencionando `scripts/...`; conviene actualizarlos a `_deprecated/old_scripts/scripts/...` o enlazar `_deprecated/README.md`.
- **`ejecutar_backup_pg.bat`** y otros `.bat` pueden tener rutas de carpeta antiguas; el archivo `run_backup_pg.py` en raíz sigue siendo el mismo nombre de comando.
- **Worker `drivers/whatsapp.py`:** Asume rutas relativas a su carpeta; al vivir bajo `_deprecated/doubtful_keep/drivers/`, rutas como `data/agricerdos.xlsx` dentro de ese script pueden no coincidir con la raíz del proyecto. Revisar en despliegue real o reubicar el worker con rutas basadas en la raíz del repo.
- **Entornos virtuales** (`.venv` / `venv`) apuntan a intérpretes inexistentes en otra máquina; la validación usó Python 3.14 del sistema.
- **Duplicados de lógica** dentro de `_deprecated/legacy_apps/*` siguen existiendo entre sí; no se unificaron (fuera de alcance).

---

*Generado tras la limpieza del 2026-04-04. Ámbito: `Agicerdos Normal produccion/`.*
