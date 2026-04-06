"""
Diagnóstico operativo: matriz de formulación (formula_rows / legacy / flags).

- Script: ``python scripts/check_formulas_readiness.py``
- Arranque: ``verify_formulas_operational_on_startup`` (tier staging/prod endurecido + datos).

Variables: ``docs/operacion_formulas_matrix.md``.

Tier: ``get_agricerdos_deployment_tier()`` — ``AGRICERDOS_ENV`` y fallback ``FLASK_ENV`` / ``APP_ENV``.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass

from config.config import get_agricerdos_deployment_tier
from repositories.formulas_legacy import legacy_formulas_sql_read_enabled
from repositories.formulas_matrix_contract import strict_validation_enabled

logger = logging.getLogger("agricerdos")

LOG_CFG = "[formulas/config]"
LOG_OPS = "[formulas/ops]"


@dataclass(frozen=True)
class FormulasStorageSnapshot:
    formula_rows_count: int
    formulas_table_exists: bool
    formulas_row_count: int
    legacy_read_enabled: bool
    strict_validate_enabled: bool


def _table_exists(cur, table: str) -> bool:
    cur.execute(
        """
        SELECT 1 FROM information_schema.tables
        WHERE table_name = %s
          AND table_type = 'BASE TABLE'
          AND table_schema = ANY (current_schemas(true))
        LIMIT 1
        """,
        (table,),
    )
    return cur.fetchone() is not None


def collect_formulas_storage_snapshot(conn) -> FormulasStorageSnapshot:
    cur = conn.cursor()
    has_f = False
    n_f = 0
    n_fr = 0
    try:
        if _table_exists(cur, "formula_rows"):
            cur.execute("SELECT COUNT(*) FROM formula_rows")
            n_fr = int(cur.fetchone()[0])

        has_f = _table_exists(cur, "formulas")
        if has_f:
            cur.execute("SELECT COUNT(*) FROM formulas")
            n_f = int(cur.fetchone()[0])
    finally:
        cur.close()

    return FormulasStorageSnapshot(
        formula_rows_count=n_fr,
        formulas_table_exists=has_f,
        formulas_row_count=n_f,
        legacy_read_enabled=legacy_formulas_sql_read_enabled(),
        strict_validate_enabled=strict_validation_enabled(),
    )


def evaluate_formulas_config_policy(
    tier: str,
    snap: FormulasStorageSnapshot,
) -> tuple[list[str], list[str], list[str]]:
    """
    Reglas endurecidas para staging y producción.

    Devuelve:
        (mensajes_error_log, mensajes_warn_log, fatals_si_FAIL_ON)

    ``fatals_si_FAIL_ON`` se combinan con los fatals de ``evaluate_formulas_ops`` si
    ``AGRICERDOS_FAIL_ON_FORMULAS_CONFIG=1``.
    """
    err_logs: list[str] = []
    warn_logs: list[str] = []
    fatals: list[str] = []

    strict = snap.strict_validate_enabled
    legacy = snap.legacy_read_enabled
    fr = snap.formula_rows_count
    fn = snap.formulas_row_count

    if tier == "staging" and not strict:
        err_logs.append(
            "staging requiere AGRICERDOS_FORMULAS_STRICT_VALIDATE=1. "
            "Defina AGRICERDOS_ENV=staging y active el flag (docs/operacion_formulas_matrix.md)."
        )
        fatals.append(
            "staging sin validación estricta de formulación (AGRICERDOS_FORMULAS_STRICT_VALIDATE)."
        )

    if tier == "production":
        if legacy:
            transitional = fr == 0 and fn > 0
            err_logs.append(
                "ERROR: production con AGRICERDOS_LEGACY_FORMULAS_TABLE_READ=1. "
                "Desactivar inmediatamente salvo ventana de migración "
                "(formula_rows vacío y datos pendientes en tabla formulas)."
            )
            if not transitional:
                fatals.append(
                    "Producción: LEGACY_FORMULAS_TABLE_READ=1 no permitido "
                    "(fuera de migración: formula_rows poblada o sin datos legacy que migrar)."
                )
        if not strict:
            warn_logs.append(
                "WARN: production con AGRICERDOS_FORMULAS_STRICT_VALIDATE desactivado. "
                "Recomendado =1 tras smoke en staging para evitar JSONB permisivo indefinido."
            )

    return err_logs, warn_logs, fatals


def evaluate_formulas_ops(
    snap: FormulasStorageSnapshot,
    *,
    is_production: bool,
) -> tuple[list[str], list[str]]:
    """
    Devuelve (advertencias de datos, errores_fatales si FAIL_ON).

    Los errores fatales solo aplican si ``AGRICERDOS_FAIL_ON_FORMULAS_CONFIG=1``.
    """
    warnings: list[str] = []
    fatal: list[str] = []

    if snap.formula_rows_count == 0 and snap.formulas_row_count > 0 and not snap.legacy_read_enabled:
        warnings.append(
            "Hay filas en la tabla legacy `formulas` pero `formula_rows` está vacía y "
            "AGRICERDOS_LEGACY_FORMULAS_TABLE_READ no está activo: la app no leerá esos datos. "
            "Ejecute `python scripts/migrate_formulas_wide_to_formula_rows.py` o active el flag "
            "solo el tiempo necesario para migrar (ver docs/operacion_formulas_matrix.md)."
        )
        fatal.append(
            "Datos de formulación solo en tabla `formulas` sin lectura legacy permitida "
            "(migración pendiente o flag mal configurado)."
        )

    if snap.formula_rows_count == 0 and snap.formulas_row_count == 0:
        warnings.append(
            "No hay datos en `formula_rows` ni en `formulas`: primera instalación o BD vacía. "
            "Use /formulas → restaurar backup, o ejecute el script de migración (rellena defaults si no hay legacy)."
        )

    if snap.legacy_read_enabled and snap.formula_rows_count > 0:
        msg = (
            "AGRICERDOS_LEGACY_FORMULAS_TABLE_READ está activo pero `formula_rows` ya contiene datos: "
            "la app no usa la tabla `formulas` en rutas normales; desactive el flag tras validar el despliegue."
        )
        warnings.append(msg)
        if is_production:
            fatal.append(
                "Producción: lectura legacy de `formulas` innecesaria si `formula_rows` tiene datos."
            )

    if snap.strict_validate_enabled and snap.formula_rows_count == 0 and snap.formulas_row_count > 0:
        warnings.append(
            "AGRICERDOS_FORMULAS_STRICT_VALIDATE activo con datos solo en `formulas`: "
            "migre a `formula_rows` antes o desactive strict hasta completar la migración."
        )

    return warnings, fatal


def fail_on_formulas_misconfig_enabled() -> bool:
    return os.environ.get("AGRICERDOS_FAIL_ON_FORMULAS_CONFIG", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def format_readiness_report(snap: FormulasStorageSnapshot, *, tier: str | None = None) -> str:
    if tier is None:
        tier = get_agricerdos_deployment_tier()
    is_prod = tier == "production"
    warnings, fatal = evaluate_formulas_ops(snap, is_production=is_prod)
    pol_err, pol_warn, pol_fat = evaluate_formulas_config_policy(tier, snap)
    lines = [
        "=== AgriCerdos — readiness matriz de formulación ===",
        f"AGRICERDOS tier:       {tier}",
        f"formula_rows filas:     {snap.formula_rows_count}",
        f"tabla `formulas`:       {'sí' if snap.formulas_table_exists else 'no'}",
        f"formulas filas:         {snap.formulas_row_count}",
        f"LEGACY_FORMULAS_READ:   {snap.legacy_read_enabled}",
        f"FORMULAS_STRICT:        {snap.strict_validate_enabled}",
        f"FAIL_ON_FORMULAS_CFG:  {fail_on_formulas_misconfig_enabled()}",
        "",
    ]
    if pol_err or pol_warn:
        lines.append("Política de configuración (staging/producción):")
        for e in pol_err:
            lines.append(f"  [ERROR] {e}")
        for w in pol_warn:
            lines.append(f"  [WARN] {w}")
        lines.append("")
    if warnings:
        lines.append("Advertencias (datos):")
        for w in warnings:
            lines.append(f"  - {w}")
        lines.append("")
    lines.append("¿Puedo apagar AGRICERDOS_LEGACY_FORMULAS_TABLE_READ?")
    if snap.formula_rows_count > 0 and snap.formulas_row_count == 0:
        lines.append("  Sí, si validó /formulas y costos; no hay filas en `formulas`.")
    elif snap.formula_rows_count > 0 and snap.formulas_row_count > 0:
        lines.append(
            "  Tras backup: ejecute migración si aún no corrió, valide datos, luego desactive el flag; "
            "más adelante puede eliminar la tabla `formulas` (ver documentación)."
        )
    elif snap.formula_rows_count == 0 and snap.formulas_row_count > 0:
        lines.append("  No: primero migre datos a formula_rows o active el flag temporalmente.")
    else:
        lines.append("  Sí (no hay datos legacy que leer); asegúrese de tener datos en formula_rows (restaurar/migrar).")
    lines.append("")
    lines.append("¿Listo para AGRICERDOS_FORMULAS_STRICT_VALIDATE=1?")
    if snap.formula_rows_count > 0:
        lines.append("  Probablemente sí tras smoke test de guardado de formulación en staging.")
    else:
        lines.append("  Mejor tras poblar formula_rows y probar guardados.")
    all_fat = list(fatal) + list(pol_fat)
    if all_fat and fail_on_formulas_misconfig_enabled():
        lines.append("")
        lines.append("Con AGRICERDOS_FAIL_ON_FORMULAS_CONFIG=1 el arranque fallaría por:")
        for e in all_fat:
            lines.append(f"  ! {e}")
    return "\n".join(lines)


def verify_formulas_operational_on_startup(app) -> None:
    """Registra estado efectivo, política de config y datos; opcionalmente aborta."""
    if os.environ.get("AGRICERDOS_SKIP_SCHEMA_CHECK", "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return

    from db.connection import db_conn

    tier = get_agricerdos_deployment_tier()
    strict = strict_validation_enabled()
    legacy = legacy_formulas_sql_read_enabled()
    fail_on = fail_on_formulas_misconfig_enabled()
    mode = "strict" if strict else "permissive"

    logger.info(
        "%s ENV=%s | strict=%d | legacy=%d | fail_on=%d | mode=%s",
        LOG_CFG,
        tier,
        int(strict),
        int(legacy),
        int(fail_on),
        mode,
    )

    try:
        with app.app_context():
            with db_conn() as conn:
                snap = collect_formulas_storage_snapshot(conn)
    except Exception as exc:
        logger.warning("%s No se pudo leer BD para readiness de formulación: %s", LOG_CFG, exc)
        return

    pol_err, pol_warn, pol_fat = evaluate_formulas_config_policy(tier, snap)
    for msg in pol_err:
        logger.error("%s ERROR: %s", LOG_CFG, msg)
    for msg in pol_warn:
        logger.warning("%s WARN: %s", LOG_CFG, msg)

    warnings, fatal_ops = evaluate_formulas_ops(
        snap,
        is_production=(tier == "production"),
    )
    for w in warnings:
        logger.warning("%s %s", LOG_OPS, w)

    all_fatal = list(fatal_ops) + list(pol_fat)
    if fail_on and all_fatal:
        msg = (
            "Arranque abortado por configuración/datos de formulación. "
            "Ver docs/operacion_formulas_matrix.md. Detalle: "
            + " | ".join(all_fatal)
        )
        raise RuntimeError(msg)
