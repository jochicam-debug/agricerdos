"""
Arranque local (equivalente a iniciar_local.bat).

  python iniciar_local.py

No uses: python iniciar_local.bat  — los .bat se ejecutan con CMD, no con Python:
  iniciar_local.bat
  o doble clic en el archivo .bat

Por defecto **no** usa Docker: espera PostgreSQL local (o remoto) según .env / PG*.

Opcional — base en Docker del repo:
  AGRICERDOS_USE_DOCKER_DB=1  — ejecuta `docker compose up -d db` (puerto host 5433 en compose).

Si al fallar la ventana se cierra sola (doble clic en .py): abrí CMD/PowerShell en esta
carpeta y ejecutá  python iniciar_local.py  , o usá iniciar_local.bat (termina con pause).
Para no esperar Enter al error: AGRICERDOS_NO_PAUSE=1
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

_ROOT = Path(__file__).resolve().parent


def _pause_before_exit_on_error() -> None:
    """Evita que la consola se cierre al instante tras un error (típico al abrir .py con doble clic)."""
    if (os.getenv("AGRICERDOS_NO_PAUSE") or "").strip().lower() in (
        "1",
        "true",
        "yes",
    ):
        return
    if sys.platform != "win32":
        return
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        if sys.stdin.isatty():
            input("\n[AGRICERDOS] Presioná Enter para cerrar… ")
        else:
            # Algunos lanzadores no exponen stdin como TTY; `pause` de CMD suele funcionar igual.
            os.system("pause")
    except (EOFError, KeyboardInterrupt):
        pass


def _use_docker_db() -> bool:
    return (os.getenv("AGRICERDOS_USE_DOCKER_DB") or "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def _docker_engine_not_running(text: str) -> bool:
    """Windows: Docker CLI existe pero el motor (Docker Desktop) no está en marcha."""
    t = (text or "").lower().replace(" ", "")
    if "dockerdesktoplinuxengine" in t:
        return True
    if "//./pipe/docker" in text or "\\\\.\\pipe\\docker" in text.lower():
        if "cannot find the file" in text.lower() or "no such file" in text.lower():
            return True
    if "error during connect" in text.lower() and "pipe" in text.lower():
        return True
    return False


def _load_dotenv_early() -> None:
    p = _ROOT / ".env"
    if not p.is_file():
        return
    try:
        from dotenv import load_dotenv

        load_dotenv(p)
    except ImportError:
        pass


def _pg_probe_kwargs_from_env() -> dict:
    """Misma idea que config (DATABASE_URL o PG*)."""
    raw = (os.getenv("DATABASE_URL") or "").strip()
    if raw:
        u = urlparse(raw)
        if u.scheme in ("postgres", "postgresql"):
            return {"dsn": raw}
    return {
        "host": os.getenv("PGHOST", "127.0.0.1"),
        "port": int(os.getenv("PGPORT", "5432")),
        "dbname": os.getenv("PGDATABASE", "agricerdos"),
        "user": os.getenv("PGUSER", "postgres"),
        "password": os.getenv("PGPASSWORD", ""),
    }


def _pg_target_label(kw: dict) -> str:
    if "dsn" in kw:
        return "DATABASE_URL"
    return f"{kw['host']}:{kw['port']}"


def _classify_pg_connect_error(exc: BaseException) -> str:
    """refused | auth | database | other"""
    msg = str(exc).lower()
    if "password authentication failed" in msg:
        return "auth"
    if "database" in msg and "does not exist" in msg:
        return "database"
    if "10061" in msg or "connection refused" in msg:
        return "refused"
    if "could not connect to server" in msg:
        if "refused" in msg or "10061" in msg:
            return "refused"
        if "timed out" in msg or "timeout" in msg:
            return "refused"
    return "other"


def _wait_for_postgres(
    *,
    timeout_sec: float = 120.0,
    interval_sec: float = 2.0,
    refused_grace_sec: float = 18.0,
) -> bool:
    import psycopg2

    kw = _pg_probe_kwargs_from_env()
    target = _pg_target_label(kw)
    deadline = time.monotonic() + timeout_sec
    attempt = 0
    last_err: str | None = None
    refused_since: float | None = None

    while time.monotonic() < deadline:
        attempt += 1
        try:
            if "dsn" in kw:
                conn = psycopg2.connect(kw["dsn"], connect_timeout=5)
            else:
                conn = psycopg2.connect(connect_timeout=5, **kw)
            conn.close()
            if attempt > 1:
                print(f"[PG] PostgreSQL respondió (intento {attempt}).")
            return True
        except Exception as e:
            last_err = str(e).strip().split("\n")[0]
            kind = _classify_pg_connect_error(e)

            if kind == "auth":
                print(f"[PG] Error de autenticación: {last_err}")
                print(
                    "[PG] Revisá PGUSER y PGPASSWORD en .env (o la clave en DATABASE_URL)."
                )
                return False

            if kind == "database":
                print(f"[PG] Base o usuario no válidos: {last_err}")
                print(
                    "[PG] Creá la base (p. ej. agricerdos) o corregí PGDATABASE / PGUSER en .env."
                )
                return False

            if kind == "refused":
                if refused_since is None:
                    refused_since = time.monotonic()
                    print(
                        f"[PG] Nadie escucha en {target} (connection refused). "
                        f"Reintentando hasta ~{int(refused_grace_sec)} s por si el servicio está arrancando…"
                    )
                elif time.monotonic() - refused_since >= refused_grace_sec:
                    print(
                        f"[PG] Tras ~{int(refused_grace_sec)} s sigue sin haber PostgreSQL en {target}."
                    )
                    return False
            else:
                refused_since = None
                if attempt == 1:
                    print(f"[PG] Esperando PostgreSQL ({target})… ({last_err})")
                elif attempt % 5 == 0:
                    print(f"[PG] Sigue sin responder (intento {attempt}): {last_err}")

            time.sleep(interval_sec)

    print("[PG] No hubo conexión a tiempo.")
    if last_err:
        print(f"       Último error: {last_err}")
    return False


def _run_docker_db() -> str:
    """
    Devuelve:
      'ok' — contenedor db levantado
      'engine_down' — Docker Desktop / motor no en marcha (Windows típico)
      'failed' — otro error de compose
      'not_found' — no hay docker en PATH
    """
    for cmd in (
        ["docker", "compose", "up", "-d", "db"],
        ["docker-compose", "up", "-d", "db"],
    ):
        try:
            r = subprocess.run(
                cmd,
                cwd=_ROOT,
                capture_output=True,
                text=True,
                timeout=180,
            )
        except FileNotFoundError:
            continue
        except subprocess.TimeoutExpired:
            print("[DOCKER] Timeout al ejecutar:", " ".join(cmd))
            return "failed"
        if r.returncode == 0:
            return "ok"
        err = (r.stderr or r.stdout or "").strip()
        print(f"[DOCKER] Falló ({r.returncode}): {' '.join(cmd)}")
        if err:
            print(err[:3000])
        if _docker_engine_not_running(err):
            return "engine_down"
        return "failed"
    print(
        "[DOCKER] No está `docker` ni `docker-compose` en PATH, "
        "o Docker Desktop no está instalado."
    )
    return "not_found"


def _print_pg_help() -> None:
    kw = _pg_probe_kwargs_from_env()
    target = _pg_target_label(kw)
    print()
    print(
        ">>> Si usás PostgreSQL del docker-compose de este proyecto: "
        "cerrá esta ventana y hacé doble clic en Abrir_Agricerdos_Docker.vbs <<<"
    )
    print()
    print(f"No hay PostgreSQL accesible en {target}.")
    print()
    print("Si instalaste PostgreSQL en Windows:")
    print("  - Servicios: Win+R → services.msc → buscar «postgresql» → Iniciar.")
    print("  - El puerto por defecto suele ser 5432; si usás otro, poné PGPORT en .env.")
    print("  - Definí PGPASSWORD en .env si el servidor exige contraseña.")
    print()
    print("Si preferís la base del proyecto en Docker:")
    print("  - Abrí Docker Desktop, luego en esta carpeta:")
    print("    PowerShell:  $env:AGRICERDOS_USE_DOCKER_DB='1'  ;  python iniciar_local.py")
    print("  - O: docker compose up -d db   y en .env PGPORT=5433 (y clave del compose).")
    print()


def _print_docker_engine_help() -> None:
    print()
    print("Pediste AGRICERDOS_USE_DOCKER_DB=1 pero el motor de Docker no está disponible.")
    print("  - Abrí Docker Desktop y esperá a que esté listo, o")
    print("  - Quitá AGRICERDOS_USE_DOCKER_DB y usá PostgreSQL instalado en el equipo (.env con PG*).")
    print()


def main() -> None:
    os.chdir(_ROOT)
    _load_dotenv_early()

    # Valores por defecto alineados con config/settings.py (PostgreSQL local típico)
    os.environ.setdefault("PGHOST", "127.0.0.1")
    os.environ.setdefault("PGPORT", "5432")
    os.environ.setdefault("PGDATABASE", "agricerdos")
    os.environ.setdefault("PGUSER", "postgres")

    print("========================================")
    print("  AGRICERDOS - Produccion local (Python)")
    print("========================================")
    if not _use_docker_db():
        print()
        print(
            "[INFO] Modo sin Docker para la BD: se espera PostgreSQL en "
            f"{os.environ.get('PGHOST', '127.0.0.1')}:{os.environ.get('PGPORT', '5432')}."
        )
        print(
            "       Tener Docker Desktop abierto no crea Postgres en 5432. "
            "Si la base va en Docker, cerrá y usá Abrir_Agricerdos_Docker.vbs."
        )
    print()
    docker_outcome: str | None = None
    if _use_docker_db():
        print("[1/2] AGRICERDOS_USE_DOCKER_DB=1 — levantando servicio db con Docker Compose…")
        docker_outcome = _run_docker_db()
        if docker_outcome == "ok":
            # .env suele traer PGPORT=5432 para Postgres local; setdefault no lo pisa.
            # El compose del repo publica la BD en el host en 5433.
            prev_port = os.environ.get("PGPORT")
            os.environ["PGPORT"] = "5433"
            if prev_port and prev_port.strip() != "5433":
                print(
                    f"[INFO] PGPORT en .env era {prev_port!r}; "
                    "usando 5433 (mapeo host del servicio db en docker-compose)."
                )
            os.environ.setdefault("PGHOST", "127.0.0.1")
            # Misma clave que POSTGRES_PASSWORD en docker-compose.yml (o DOCKER_DB_PASSWORD en entorno).
            pw = (os.getenv("DOCKER_DB_PASSWORD") or "").strip() or "tu_password_seguro"
            os.environ["PGPASSWORD"] = pw
        elif docker_outcome == "engine_down":
            _print_docker_engine_help()
            _pause_before_exit_on_error()
            sys.exit(2)
        elif docker_outcome != "ok":
            print(
                "[AVISO] Docker no levantó db; se sigue esperando PostgreSQL "
                "(por si ya corre en el puerto de tu .env)."
            )
    else:
        print("[1/2] PostgreSQL según .env / entorno (sin Docker por defecto).")

    docker_db_up = docker_outcome == "ok"
    # Tras `docker compose up`, Postgres puede tardar un poco en aceptar conexiones.
    refused_grace = 75.0 if docker_db_up else 18.0
    overall_timeout = 120.0 if docker_db_up else 90.0

    print(
        f"[PG] Probando conexión a {_pg_target_label(_pg_probe_kwargs_from_env())}…"
    )
    if not _wait_for_postgres(
        timeout_sec=overall_timeout,
        refused_grace_sec=refused_grace,
    ):
        _print_pg_help()
        _pause_before_exit_on_error()
        sys.exit(1)

    print("[2/2] Servidor (run_waitress)…")
    from run_waitress import main as waitress_main

    waitress_main()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
