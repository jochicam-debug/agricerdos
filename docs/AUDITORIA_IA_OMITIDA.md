# Auditoría — IA omitida al registrar partos

Documento vivo: comportamiento funcional, impacto en KPI/DNP y operación.

## Problema

Al cargar un **parto** sin una **inseminación (IA)** casada en ventana de gestación (110–130 días desde IA hasta parto), el ciclo queda roto: DNP, tasa de preñez, listados “IA sin match” y cruces madre–parto fallan o muestran huecos.

## Flujo en formulario (nacimientos nuevo / editar)

1. Tras validar fila (fecha, madre, camada), el sistema busca IA de la misma madre cuya fecha caiga en ventana 110–130 d respecto al parto.
2. Si **no hay IA en ventana**, se bloquea el guardado final y se muestra panel **IA omitida** con opciones:

| Opción | Acción | `ia_procedencia` |
|--------|--------|------------------|
| **A** | Solo parto; sin reconstruir IA | `parto_sin_ia_declarado` |
| **B** | Crear IA reconstruida (fecha = parto − 114 d) | `reconstruida_omitida_estimada` |
| **C** | Crear IA con fecha confirmada (dentro de 110–130 d) | `reconstruida_omitida_confirmada` |
| **D** | Vincular fila IA existente (`fecha_parto`, `llego_a_parto`, `nacimiento_id_vinculo`) | `reconstruida_vinculo_existente` |
| **E** | No guardar este evento en el envío | — |

3. El usuario confirma opciones y vuelve a pulsar **Guardar**. Todo ocurre en **una transacción** (parto + IA + auditoría).

## Persistencia

### Columnas opcionales en tabla de IA (migración idempotente)

- `ia_reconstruida` (boolean)
- `ia_procedencia` (text)
- `nacimiento_id_vinculo` (text, FK lógica a `nacimientos.id`)
- `justificacion_ia_omitida` (text)

### Tabla `auditoria_ia_omitida`

Registra cada resolución con `idempotency_key` (SHA-256 de madre, parto, opción, fechas e ids). Reintentos no duplican efectos.

## Validación (segunda pasada)

IA reconstruida (B/C) usa reglas específicas en `mensajes_validacion_inseminacion`:

- Debe ser **posterior** al parto anterior de la madre (si existe).
- Debe ser **anterior** al parto que se registra.

Evita rechazos incorrectos de `validar_ia_posterior_ultimo_parto` cuando el parto aún no estaba en BD.

## Impacto KPI / DNP

- **DNP y matching** (`utils.repro`, listados): las IA reconstruidas casan el parto como cualquier IA con fecha válida.
- **Tasa de preñez semanal** (`services.repro_tasa_preniez_semanal`): filas con `ia_reconstruida = true` **no entran** al denominador `n_ia_censura` (no inflan fertilidad histórica); sí pueden aparecer en matching para integridad.

## Migración

```bash
python scripts/migrate_ia_omitida_schema.py
```

## Pruebas

### En CI / cloud (sin BD lab)

```bash
pip install -r requirements.txt
pytest tests/test_ia_omitida_nacimientos.py -q
pytest tests/test_nacimientos_use_cases.py tests/test_repro_validation.py -q
```

### En laptop (BD `agricerdos_prueba`, puerto **5433**, app **5110**)

1. Ejecutar migración contra la BD lab.
2. Registrar parto madre **4838** sin IA previa en ventana → debe aparecer panel IA omitida.
3. Opción **B** con justificación → verificar fila en `inseminacion` / `inseminaciones`, `auditoria_ia_omitida`, y que listado inseminación muestre “Llegó a parto”.
4. Capturas: formulario nuevo con panel, y ficha madre 4838 tras guardar.

**Producción (5432): no usar para pruebas destructivas.**

## Archivos principales

- `services/nacimientos/ia_omitida.py` — dominio
- `services/nacimientos/use_cases.py` — orquestación
- `templates/nacimientos_nuevo.html`, `templates/nacimientos_editar.html` — UI
- `utils/repro_validation.py` — excepción validación reconstruida
- `services/repro_tasa_preniez_semanal.py` — exclusión denominador

## Historial de cambios

| Fecha | Notas |
|-------|--------|
| 2025-12-28 | Implementación inicial end-to-end (modal A–E, auditoría, KPI, migración). |