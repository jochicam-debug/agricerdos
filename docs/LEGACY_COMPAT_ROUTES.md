# Compatibilidad temporal — rutas finanzas / gestión

Documentación breve de capas marcadas como **legacy** o **compatibilidad** tras la refactorización de rutas (2026).

## Finanzas

- **`exportar-pdf-historial-ingresos-egresos`**: usa columnas de plantilla tipo Excel (`Fecha`, `Tipo`, `Monto ($)`, …). La normalización y el HTML embebido viven en `services/finanzas/domain.py` y `services/finanzas/pdf_service.py`. Depende de **wkhtmltopdf** en rutas fijas de Windows.
- **`editar-movimiento` / `editar_movimiento.html`**: `services/finanzas/domain.legacy_mov_dict_from_ie_row` preserva el contrato de claves heredado.
- **`ventas_animales`**: gran bloque aún en `routes/finanzas.py` (SQL con cursor, resúmenes insertados en historial, PDF). Próximo paso natural: `services/finanzas/ventas_animales_use_cases.py` + `repositories/finanzas_ventas_animales_queries.py`.
- **`estadisticas_ventas_animales`**: lógica Plotly + pandas aún en la ruta; candidata a extracción a servicio dedicado.

## Gestión

- **`cerrar_semana`**: placeholder explícito (sin cierre semanal SQL).
- **`/cerrar` (POST)**: solo con `ENABLE_DIAGNOSTIC_ROUTES=1`; envía SIGINT al proceso (uso local).

## Misc

- **`/abrir_calculadora`**: ruta diagnóstica; subprocess aislado tras `abort_diagnostics_if_disabled()`.
