# Plan de refactor modular — AgriCerdos (Flask + PostgreSQL)

## 1. Inventario del monolito actual (`app.py`)

| Capa | Contenido típico | Riesgo al mover |
|------|-------------------|-----------------|
| **Configuración** | `SECRET_KEY`, `PG*`, `DATA_DIR`, `EXCEL_PATH`, `PUBLIC_TOKEN`, `WEATHER_*` | Bajo |
| **Acceso a datos** | `get_db_connection`, `db_cursor`, `db_conn`, `read_table_df` | Medio (muchas importaciones) |
| **Rutas HTTP** | `@app.route` (centenares) | Alto si se hace de todo una vez |
| **Lógica de negocio** | Cálculos DNP, costos, reportes, agregaciones | Alto (acoplamiento) |
| **Integraciones** | PDF (pdfkit), scrapers (cereales), Ollama/IA | Medio |
| **Utilidades** | formateo Jinja, normalización fechas, helpers | Bajo |
| **Registro** | Blueprints ya existentes (`public_bp`), IA inline | Medio |

**Duplicaciones ya existentes en el repo:** `routes/public_routes.py`, `backup_utils.py`, `ia_routes.py`, prototipo `agricerdos_v2/` — el objetivo es converger el monolito hacia el mismo criterio sin duplicar lógica.

---

## 2. Estructura de carpetas objetivo

```
Agicerdos Normal produccion/
├── app.py                    # Arranque, registro de blueprints, importaciones mínimas (fase final)
├── wsgi.py
├── config/
│   ├── __init__.py
│   └── settings.py           # init_app_config(app) → paths + app.config
├── db/
│   ├── __init__.py           # re-export público
│   └── connection.py         # PostgreSQL + register_db_app
├── repositories/             # (fases posteriores) consultas por tabla/dominio
├── services/                 # (fases posteriores) reglas de negocio sin HTTP
├── routes/                   # blueprints por dominio (nacimientos, ventas, …)
├── utils/                    # helpers puros compartidos
├── templates/
├── static/
└── docs/
    └── REFACTOR_PLAN.md
```

---

## 3. Etapas (gradual)

### Fase 1 ✅
- **[CREAR]** `config/settings.py`, `config/__init__.py`
- **[CREAR]** `db/connection.py`, `db/__init__.py`
- **[MODIFICAR]** `app.py`: delegar configuración y capa DB; mantener mismas funciones exportadas (`get_db_connection`, etc.)

### Fase 2 ✅
- **`utils/formatting.py`**: `format_num_2dec_html` (filtro Jinja `num_2dec`)
- **`utils/cereales.py`**: pizarra BCR (parseo, scrape, cache, `cereales_rosario_payload`)
- *Nota:* ya existía carpeta `utils/` con `repro.py`, `alertas.py`, etc.; se añaden módulos sin romper imports `utils.repro` etc.

### Fase 3 (iniciada)
- **`repositories/tables.py`**: `read_table_df` (lectura genérica PostgreSQL/pandas)
- **[MODIFICAR]** `app.py`: `read_table_df` importado desde `repositories` (mismo nombre, API igual)

### Fase 5 (parcial)
- **`routes/cereales.py`**: Blueprint `cereales_bp`, ruta `/api/cereales-rosario` (misma URL que antes)
- **[MODIFICAR]** `app.py`: `register_blueprint(cereales_bp)`; ruta duplicada eliminada del monolito
- **`routes/health.py`**: Blueprint `health_bp`, rutas `/test_pg` y `/db_check` (mismas URLs; sin `url_for` en templates)

### Fase 4
- **[CREAR]** `services/` — orquestación y reglas (ej. costo capón, resúmenes)
- **[MODIFICAR]** rutas delgadas: validar → servicio → respuesta

### Fase 5 (continuación)
- **[CREAR]** más `routes/<dominio>.py` (auth, dashboard, ventas, …) — mismo criterio que `cereales.py`
- **[MODIFICAR]** `app.register_blueprint(...)`; **no eliminar** `@app.route` hasta que el blueprint equivalente esté registrado y probado
- Opcional: `create_app()` factory cuando el registro de blueprints esté estabilizado

---

## 3b. Catálogo archivo por archivo (estado actual)

| Acción | Archivo | Contenido |
|--------|---------|-----------|
| ✅ CREAR | `config/__init__.py` | Export `init_app_config` |
| ✅ CREAR | `config/settings.py` | `init_app_config(app)` → secret, PG, DB_PATH, EXCEL_PATH, clima, PUBLIC_TOKEN |
| ✅ CREAR | `db/__init__.py` | Re-export conexión |
| ✅ CREAR | `db/connection.py` | `register_db_app`, `get_db_connection`, aliases, `db_cursor`, `db_conn` |
| ✅ CREAR | `utils/formatting.py` | `format_num_2dec_html` |
| ✅ CREAR | `utils/cereales.py` | BCR pizarra + cache + `cereales_rosario_payload` |
| ✅ MODIFICAR | `utils/__init__.py` | Export de formatting (coexiste con `utils/repro.py`, etc.) |
| ✅ CREAR | `repositories/__init__.py` | Export `read_table_df` |
| ✅ CREAR | `repositories/tables.py` | `read_table_df` (pandas + PG) |
| ✅ CREAR | `routes/cereales.py` | Blueprint `cereales_bp`, `/api/cereales-rosario` |
| ✅ CREAR | `routes/health.py` | Blueprint `health_bp`, `/test_pg`, `/db_check` |
| ✅ MODIFICAR | `routes/__init__.py` | Export `cereales_bp`, `health_bp` |
| ✅ CREAR | `services/__init__.py` | Placeholder Fase 4 |
| ✅ MODIFICAR | `app.py` | Imports anteriores; ~**122** `@app.route` en monolito (menos test_pg/db_check); resto por etapas |
| Sin mover | `routes/public_routes.py` | Blueprint panel público (ya modular) |
| Referencia | `agricerdos_v2/` | Prototipo paralelo; no es el runtime principal |

---

## 4. Reglas operativas

1. **PostgreSQL:** toda conexión sigue pasando por `get_db_connection` centralizado en `db/connection.py`.
2. **Compatibilidad:** `from app import get_db_connection` debe seguir funcionando (re-export en `app.py`).
3. **Sin comportamiento nuevo:** solo traslado de código y cableado.
4. **PRs pequeños:** tras cada fase, ejecutar app y una ruta crítica (login, dashboard, una lectura PG).

---

## 5. Próximas extracciones (bajo riesgo, sugeridas)

1. **[CREAR]** `routes/auth.py` — `login`, `logout`, `login_required`, `current_farm_id` (o auth en `utils` + rutas mínimas).
2. **[CREAR]** `repositories/ventas.py` — consultas SQL de `ventas` usadas por `ventas_animales`.
3. **[CREAR]** `services/costos_capon.py` — lógica ya agrupada en ruta costos capón (trasladar sin cambiar respuestas).
4. **[MODIFICAR]** mover IA embebida en `app.py` a `ia_routes.py` / blueprint existente (gran hito; hacer en sub-bloques).

Tras cada ítem: `python -c "import app"`, login manual, y una ruta del dominio tocado.

---

## 6. Archivos tocados en Fase 1 (histórico)

| Acción | Ruta |
|--------|------|
| CREAR | `docs/REFACTOR_PLAN.md` |
| CREAR | `config/__init__.py`, `config/settings.py` |
| CREAR | `db/__init__.py`, `db/connection.py` |
| MODIFICAR | `app.py` (sustituir bloques config + DB por imports) |
