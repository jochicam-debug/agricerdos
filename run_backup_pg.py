"""
Backup PostgreSQL manual (pg_dump vía backup_utils).

Uso: python run_backup_pg.py
"""
from __future__ import annotations

import traceback

from backup_utils import crear_backup_postgres_con_rotacion

if __name__ == "__main__":
    try:
        ok = crear_backup_postgres_con_rotacion()
        if not ok:
            print("[ERROR] crear_backup_postgres_con_rotacion() devolvio False")
            raise SystemExit(1)

        print("[OK] Backup finalizado correctamente")
    except Exception:
        print("[ERROR] Excepcion durante el backup:")
        traceback.print_exc()
        raise SystemExit(1)
