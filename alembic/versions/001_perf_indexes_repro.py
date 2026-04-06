"""Índices PostgreSQL para consultas por madre/fecha (inseminación y nacimientos).

Revision ID: 001_perf_indexes
Revises:
Create Date: 2026-03-26

"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "001_perf_indexes"
down_revision = None
branch_labels = None
depends_on = None


def _table_owned_by_current_user(conn, table: str, schema: str = "public") -> bool:
    """Evita error 'debe ser dueño de la tabla' si hay tablas de otro owner."""
    row = conn.execute(
        sa.text(
            """
            SELECT EXISTS (
              SELECT 1 FROM pg_class c
              JOIN pg_namespace n ON n.oid = c.relnamespace
              JOIN pg_roles r ON r.oid = c.relowner
              WHERE n.nspname = :sch AND c.relname = :tbl AND r.rolname = current_user
            )
            """
        ),
        {"sch": schema, "tbl": table},
    ).scalar()
    return bool(row)


def upgrade() -> None:
    conn = op.get_bind()
    insp = sa.inspect(conn)
    names = set(insp.get_table_names(schema="public"))
    for tbl in ("inseminacion", "inseminaciones"):
        if tbl not in names or not _table_owned_by_current_user(conn, tbl):
            continue
        op.execute(
            sa.text(
                f'CREATE INDEX IF NOT EXISTS ix_agr_{tbl}_madre ON public."{tbl}" (madre)'
            )
        )
        op.execute(
            sa.text(
                f'CREATE INDEX IF NOT EXISTS ix_agr_{tbl}_fecha ON public."{tbl}" (fecha)'
            )
        )
    if "nacimientos" in names and _table_owned_by_current_user(conn, "nacimientos"):
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_agr_nacimientos_madre ON public.nacimientos (madre)"
        )
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_agr_nacimientos_fecha ON public.nacimientos (fecha)"
        )
    if "madres" in names and _table_owned_by_current_user(conn, "madres"):
        op.execute(
            "CREATE INDEX IF NOT EXISTS ix_agr_madres_madre ON public.madres (madre)"
        )


def downgrade() -> None:
    for ix in (
        "ix_agr_madres_madre",
        "ix_agr_nacimientos_fecha",
        "ix_agr_nacimientos_madre",
        "ix_agr_inseminaciones_fecha",
        "ix_agr_inseminaciones_madre",
        "ix_agr_inseminacion_fecha",
        "ix_agr_inseminacion_madre",
    ):
        op.execute(sa.text(f"DROP INDEX IF EXISTS public.{ix}"))
