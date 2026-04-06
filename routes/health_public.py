"""Salud pública para balanceadores y monitoreo (sin ENABLE_DIAGNOSTIC_ROUTES)."""
from __future__ import annotations

import os

from flask import Blueprint, jsonify

health_public_bp = Blueprint("health_public", __name__)


@health_public_bp.get("/health")
def health():
    """
    200 si la app responde y PostgreSQL acepta ``SELECT 1`` (salvo HEALTH_SKIP_DB).

    ``HEALTH_SKIP_DB=1``: solo comprueba que el proceso Flask está vivo (200 sin tocar BD).
    """
    skip_db = (os.environ.get("HEALTH_SKIP_DB") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    payload: dict = {"status": "ok", "service": "agricerdos"}
    if skip_db:
        payload["database"] = "skipped"
        return jsonify(payload), 200

    try:
        from db.connection import db_conn

        with db_conn() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        payload["database"] = "ok"
        return jsonify(payload), 200
    except Exception as e:
        payload["status"] = "degraded"
        payload["database"] = "error"
        payload["error"] = str(e)[:400]
        return jsonify(payload), 503
