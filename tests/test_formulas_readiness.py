"""Reglas operativas de formulación (sin PostgreSQL)."""
from __future__ import annotations

from config.config import get_agricerdos_deployment_tier
from db.formulas_readiness import (
    FormulasStorageSnapshot,
    evaluate_formulas_config_policy,
    evaluate_formulas_ops,
    fail_on_formulas_misconfig_enabled,
)


def test_evaluate_warns_stranded_legacy_without_flag():
    snap = FormulasStorageSnapshot(
        formula_rows_count=0,
        formulas_table_exists=True,
        formulas_row_count=5,
        legacy_read_enabled=False,
        strict_validate_enabled=False,
    )
    w, f = evaluate_formulas_ops(snap, is_production=False)
    assert any("migr" in x.lower() or "legacy" in x.lower() for x in w)
    assert len(f) == 1


def test_evaluate_warns_legacy_unnecessary_when_rows_exist():
    snap = FormulasStorageSnapshot(
        formula_rows_count=3,
        formulas_table_exists=True,
        formulas_row_count=0,
        legacy_read_enabled=True,
        strict_validate_enabled=False,
    )
    w, f = evaluate_formulas_ops(snap, is_production=True)
    assert any("desactive" in x.lower() for x in w)
    assert len(f) == 1 and "producción" in f[0].lower()


def test_fail_flag_helper_reads_env(monkeypatch):
    monkeypatch.delenv("AGRICERDOS_FAIL_ON_FORMULAS_CONFIG", raising=False)
    assert fail_on_formulas_misconfig_enabled() is False
    monkeypatch.setenv("AGRICERDOS_FAIL_ON_FORMULAS_CONFIG", "1")
    assert fail_on_formulas_misconfig_enabled() is True


def test_config_policy_staging_requires_strict():
    snap = FormulasStorageSnapshot(1, True, 0, False, False)
    err, warn, fat = evaluate_formulas_config_policy("staging", snap)
    assert err and fat
    assert not warn


def test_config_policy_production_legacy_fatal_outside_migration():
    snap = FormulasStorageSnapshot(5, True, 0, True, True)
    err, warn, fat = evaluate_formulas_config_policy("production", snap)
    assert err and fat


def test_config_policy_production_legacy_transitional_no_fatal():
    snap = FormulasStorageSnapshot(0, True, 3, True, True)
    err, warn, fat = evaluate_formulas_config_policy("production", snap)
    assert err
    assert not fat


def test_config_policy_production_permissive_warns():
    snap = FormulasStorageSnapshot(1, True, 0, False, False)
    err, warn, fat = evaluate_formulas_config_policy("production", snap)
    assert warn and any("STRICT" in w for w in warn)
    assert not err
    assert not fat


def test_config_policy_development_relaxed():
    snap = FormulasStorageSnapshot(0, False, 0, True, False)
    err, warn, fat = evaluate_formulas_config_policy("development", snap)
    assert not err and not warn and not fat


def test_get_agricerdos_deployment_tier_canonical_and_fallback(monkeypatch):
    monkeypatch.setenv("AGRICERDOS_ENV", "staging")
    monkeypatch.delenv("FLASK_ENV", raising=False)
    assert get_agricerdos_deployment_tier() == "staging"
    monkeypatch.setenv("AGRICERDOS_ENV", "production")
    assert get_agricerdos_deployment_tier() == "production"
    monkeypatch.delenv("AGRICERDOS_ENV", raising=False)
    monkeypatch.setenv("FLASK_ENV", "staging")
    assert get_agricerdos_deployment_tier() == "staging"


def test_fail_on_combines_policy_and_ops_fatals():
    snap = FormulasStorageSnapshot(
        formula_rows_count=0,
        formulas_table_exists=True,
        formulas_row_count=5,
        legacy_read_enabled=False,
        strict_validate_enabled=False,
    )
    _, fatal_ops = evaluate_formulas_ops(snap, is_production=False)
    _, _, pol_fat = evaluate_formulas_config_policy("staging", snap)
    combined = fatal_ops + pol_fat
    assert any("solo en tabla" in x for x in combined)
    assert any("staging" in x.lower() for x in combined)
