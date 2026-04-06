"""
SQL para historial de promedios destete–recría (indicadores DRT).

Contrato observable (paridad con la implementación previa en ``routes/indicadores.py``):

- ``insert_*``: un ``INSERT`` con placeholders ``%(nombre)s`` y las 12 columnas listadas;
  sin ``commit`` (la transacción la cierra ``db_conn()`` en la ruta).
- ``fetch_*``: ``SELECT`` de las mismas 14 columnas, ``ORDER BY guardado_at DESC``,
  ``LIMIT %s``; devuelve ``list[dict]`` con nombres de columna en minúsculas tal como
  devuelve el cursor (igual que ``dict(zip(cols, r))`` antes).
"""
from __future__ import annotations

from typing import Any


def insert_historial_promedios_destete_recria(conn, payload: dict[str, Any]) -> None:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            INSERT INTO historial_promedios_destete_recria (
                n_sem_dest, n_sem_rec, n_mes_dest, n_mes_rec,
                prom_dest_sem, prom_rec_sem, diff_sem, pct_sem,
                prom_dest_mes, prom_rec_mes, diff_mes, pct_mes
            ) VALUES (
                %(n_sem_dest)s, %(n_sem_rec)s, %(n_mes_dest)s, %(n_mes_rec)s,
                %(prom_dest_sem)s, %(prom_rec_sem)s, %(diff_sem)s, %(pct_sem)s,
                %(prom_dest_mes)s, %(prom_rec_mes)s, %(diff_mes)s, %(pct_mes)s
            )
            """,
            payload,
        )
    finally:
        cur.close()


def fetch_historial_promedios_destete_recria(conn, limite: int = 60) -> list[dict[str, Any]]:
    cur = conn.cursor()
    try:
        cur.execute(
            """
            SELECT id, guardado_at, n_sem_dest, n_sem_rec, n_mes_dest, n_mes_rec,
                   prom_dest_sem, prom_rec_sem, diff_sem, pct_sem,
                   prom_dest_mes, prom_rec_mes, diff_mes, pct_mes
            FROM historial_promedios_destete_recria
            ORDER BY guardado_at DESC
            LIMIT %s
            """,
            (limite,),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        cur.close()
