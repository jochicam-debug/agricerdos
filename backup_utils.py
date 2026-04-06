"""
Política de backup (un solo criterio operativo):

- **PostgreSQL** es la copia automática: `pg_dump` en texto plano, con rotación en
  `data/backups/` (junto a backups Excel opcionales). Se intenta en este orden:
  1. **Nativo**: binario `pg_dump` del sistema + variables `PGHOST`, `PGPORT`,
     `PGDATABASE`, `PGUSER`, `PGPASSWORD` (mismas que usa la app Flask / `.env`).
  2. **Docker**: si existe `docker-compose.yml` en la raíz del proyecto, se usa
     `docker compose exec … pg_dump` (útil cuando Postgres solo corre en contenedor).

- **Excel** (`data/agricerdos.xlsx`) es **opcional**: usar `crear_backup_excel()`
  o `crear_backup_excel_con_rotacion()` desde scripts o tareas manuales; no se
  ejecuta en el hilo periódico de la app.

Variables de entorno opcionales:

- `BACKUP_PG_METHOD`: `auto` (defecto), `native` solo pg_dump, `docker` solo compose.
- `BACKUP_PG_DISABLE`: si es `1`/`true`, no se inicia el hilo periódico ni el backup al salir.
- `BACKUP_PG_INTERVAL_MINUTES`: intervalo del hilo (defecto 30).
- `BACKUP_PG_ON_EXIT`: `0`/`false` desactiva el volcado en `atexit` (varias instancias o cierre brusco).
"""
from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

# =========================
# RUTAS
# =========================

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CARPETA_BACKUPS = DATA_DIR / "backups"
CARPETA_BACKUPS_EXCEL = CARPETA_BACKUPS
ARCHIVO_ORIGEN_EXCEL = DATA_DIR / "agricerdos.xlsx"
CARPETA_BACKUPS_PG = CARPETA_BACKUPS
MAX_BACKUPS_PG = 30

# Docker (solo si BACKUP_PG_METHOD=docker o fallback)
DB_SERVICE = "db"
DB_NAME_DOCKER = "agricerdos"
DB_USER_DOCKER = "postgres"


def _ensure_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)


def _ensure_dir_private(path: Path) -> None:
    """Crea carpeta de backups; en POSIX solo usuario (0700)."""
    path.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path, stat.S_IRWXU)
        except OSError:
            pass


def _restrict_file_private(path: Path) -> None:
    """Dump/copia recién creado: solo propietario (POSIX 0600). En Windows es limitado."""
    try:
        if os.name == "nt":
            os.chmod(path, stat.S_IREAD | stat.S_IWRITE)
        else:
            os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)
    except OSError:
        pass


def _env_flag_true(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("1", "true", "yes", "on")


def _env_flag_false(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("0", "false", "no", "off")


def wants_periodic_pg_backup(app_config) -> bool:
    """
    Si debe iniciarse el hilo de ``pg_dump`` periódico.

    - ``BACKUP_PG_DISABLE``: nunca.
    - ``BACKUP_PG_ENABLE=1``: sí (útil en desarrollo con Docker/pg_dump).
    - Si no: solo si ``AGRICERDOS_PRODUCTION`` (p. ej. ``FLASK_ENV=production``).
    """
    if _env_flag_true("BACKUP_PG_DISABLE"):
        return False
    if _env_flag_true("BACKUP_PG_ENABLE"):
        return True
    return bool(app_config.get("AGRICERDOS_PRODUCTION"))


def debe_hacer_backup_pg_al_salir() -> bool:
    """atexit: solo en producción salvo BACKUP_PG_ENABLE; respeta BACKUP_PG_DISABLE y BACKUP_PG_ON_EXIT."""
    if _env_flag_true("BACKUP_PG_DISABLE"):
        return False
    if _env_flag_false("BACKUP_PG_ON_EXIT"):
        return False
    from config.config import is_production_env

    if is_production_env():
        return True
    return _env_flag_true("BACKUP_PG_ENABLE")


def _pgpass_line(host: str, port: str, db: str, user: str, password: str) -> bytes:
    def esc(s: str) -> str:
        return str(s).replace("\\", "\\\\").replace(":", "\\:")

    line = f"{esc(host)}:{esc(port)}:{esc(db)}:{esc(user)}:{esc(password)}\n"
    return line.encode("utf-8")


def _env_pg_dump_sin_password_en_hijo(
    base_env: dict[str, str], host: str, port: str, db: str, user: str
) -> tuple[dict[str, str], str | None]:
    """
    Si hay PGPASSWORD, escribe un pgpass temporal (0600) y lo pasa como PGPASSFILE
    al hijo sin repetir el secreto en el bloque de variables de entorno del proceso pg_dump.
    """
    if not os.environ.get("PGPASSWORD"):
        return base_env, None

    tmpfd, tmppath = tempfile.mkstemp(prefix="pgpass_", suffix=".tmp")
    try:
        os.write(tmpfd, _pgpass_line(host, port, db, user, os.environ["PGPASSWORD"]))
    finally:
        os.close(tmpfd)

    _restrict_file_private(Path(tmppath))

    child = {k: v for k, v in base_env.items() if k != "PGPASSWORD"}
    child["PGPASSFILE"] = tmppath
    return child, tmppath


def _timestamp() -> str:
    return datetime.now().strftime("%Y-%m-%d_%H-%M-%S")


def _rotar_archivos(carpeta: Path, patron_sufijo: str, max_copias: int) -> None:
    if not carpeta.exists():
        return
    archivos = sorted(
        [p for p in carpeta.iterdir() if p.is_file() and p.name.lower().endswith(patron_sufijo.lower())],
        key=lambda p: p.name,
        reverse=True,
    )
    for viejo in archivos[max_copias:]:
        try:
            viejo.unlink()
            print(f"[INFO] Backup eliminado (rotacion): {viejo.name}")
        except OSError as e:
            print(f"[WARN] No se pudo eliminar {viejo.name}: {e}")


# =========================
# EXCEL (opcional / manual)
# =========================


def crear_backup_excel() -> bool:
    """Copia de seguridad del Excel en `data/backups/`. No forma parte del job PG."""
    if not ARCHIVO_ORIGEN_EXCEL.exists():
        print("[ERROR] No se encontro el archivo de origen Excel.")
        return False
    _ensure_dir_private(CARPETA_BACKUPS_EXCEL)
    fecha = _timestamp()
    nombre_backup = f"agricerdos_backup_{fecha}.xlsx"
    ruta_destino = CARPETA_BACKUPS_EXCEL / nombre_backup
    try:
        shutil.copy2(ARCHIVO_ORIGEN_EXCEL, ruta_destino)
        _restrict_file_private(ruta_destino)
        print(f"[OK] Backup Excel creado: {nombre_backup}")
        return True
    except OSError as e:
        print(f"[ERROR] Error creando backup Excel: {e}")
        return False


def crear_backup_excel_con_rotacion(max_copias: int = 30) -> bool:
    ok = crear_backup_excel()
    if ok:
        _rotar_archivos(CARPETA_BACKUPS_EXCEL, ".xlsx", max_copias)
    return ok


# Alias histórico
crear_backup = crear_backup_excel


def listar_backups() -> list[str]:
    if not CARPETA_BACKUPS_EXCEL.exists():
        return []
    archivos = [f.name for f in CARPETA_BACKUPS_EXCEL.iterdir() if f.is_file() and f.suffix.lower() == ".xlsx"]
    archivos.sort(reverse=True)
    return archivos


def restaurar_backup(nombre: str) -> bool:
    ruta_backup = CARPETA_BACKUPS_EXCEL / nombre
    if not ruta_backup.exists():
        print(f"[ERROR] No se encontro el backup: {nombre}")
        return False
    try:
        shutil.copy2(ruta_backup, ARCHIVO_ORIGEN_EXCEL)
        print(f"[OK] Backup restaurado: {nombre}")
        return True
    except OSError as e:
        print(f"[ERROR] Error al restaurar backup: {e}")
        return False


# =========================
# POSTGRESQL: nativo + docker
# =========================


def _pg_env_from_os() -> dict[str, str]:
    env = os.environ.copy()
    # PGPASSWORD suele venir del .env / entorno del proceso Flask
    return env


def crear_backup_postgres_native() -> bool:
    """
    pg_dump usando el cliente instalado en el sistema (PATH).
    Usa PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD del entorno.
    """
    pg_dump = shutil.which("pg_dump")
    if not pg_dump:
        print("[INFO] pg_dump no está en PATH.")
        return False

    host = os.getenv("PGHOST", "127.0.0.1")
    port = os.getenv("PGPORT", "5432")
    db = os.getenv("PGDATABASE", "agricerdos")
    user = os.getenv("PGUSER", "postgres")

    _ensure_dir_private(CARPETA_BACKUPS_PG)
    fecha = _timestamp()
    nombre = f"backup_agricerdos_pg_{fecha}.sql"
    ruta = CARPETA_BACKUPS_PG / nombre

    base_env = _pg_env_from_os()
    child_env, passfile_tmp = _env_pg_dump_sin_password_en_hijo(
        base_env, host, str(port), db, user
    )
    cmd = [
        pg_dump,
        "-h",
        host,
        "-p",
        str(port),
        "-U",
        user,
        "-d",
        db,
        "-F",
        "p",
        "--no-owner",
        "--no-acl",
        "-f",
        str(ruta),
    ]
    try:
        proc = subprocess.run(
            cmd,
            env=child_env,
            capture_output=True,
            text=True,
            timeout=3600,
        )
        if proc.returncode != 0:
            if ruta.exists():
                try:
                    ruta.unlink()
                except OSError:
                    pass
            err = (proc.stderr or proc.stdout or "").strip()
            print(f"[ERROR] pg_dump nativo falló (código {proc.returncode}): {err[:2000]}")
            return False
        if not ruta.exists() or ruta.stat().st_size == 0:
            print("[ERROR] Backup PostgreSQL vacío o inexistente.")
            try:
                ruta.unlink()
            except OSError:
                pass
            return False
        try:
            with open(ruta, "r", encoding="utf-8", errors="ignore") as f:
                head = f.read(1000)
            if "PostgreSQL database dump" not in head:
                print("[WARN] El dump no contiene la cabecera típica de pg_dump.")
        except OSError as e:
            print(f"[WARN] No se pudo validar el dump: {e}")
        _restrict_file_private(ruta)
        print(f"[OK] Backup PostgreSQL (nativo): {nombre}")
        return True
    except FileNotFoundError:
        return False
    except subprocess.TimeoutExpired:
        print("[ERROR] pg_dump excedió el tiempo máximo (1 h).")
        if ruta.exists():
            try:
                ruta.unlink()
            except OSError:
                pass
        return False
    except Exception as e:
        print(f"[ERROR] pg_dump nativo: {e}")
        return False
    finally:
        if passfile_tmp:
            try:
                os.unlink(passfile_tmp)
            except OSError:
                pass


def crear_backup_postgres_docker() -> bool:
    """
    pg_dump dentro del contenedor vía docker compose (mismo criterio que antes).
    """
    _ensure_dir_private(CARPETA_BACKUPS_PG)
    compose_file = BASE_DIR / "docker-compose.yml"
    if not compose_file.is_file():
        print(f"[ERROR] No se encontró docker-compose.yml en {compose_file}")
        return False

    fecha = _timestamp()
    nombre_backup = f"backup_agricerdos_pg_{fecha}.sql"
    ruta_destino = CARPETA_BACKUPS_PG / nombre_backup

    comando = [
        "docker",
        "compose",
        "-f",
        str(compose_file),
        "exec",
        "-T",
        DB_SERVICE,
        "pg_dump",
        "-U",
        DB_USER_DOCKER,
        DB_NAME_DOCKER,
    ]

    try:
        with open(ruta_destino, "w", encoding="utf-8", newline="\n") as f_out:
            proc = subprocess.run(
                comando,
                cwd=str(BASE_DIR),
                stdout=f_out,
                stderr=subprocess.PIPE,
                text=True,
            )

        if proc.returncode != 0:
            if ruta_destino.exists():
                try:
                    ruta_destino.unlink()
                except OSError:
                    pass
            print("[ERROR] Error en pg_dump (docker compose exec):")
            stderr_txt = (proc.stderr or "").strip()
            print(stderr_txt or "[ERROR] Sin mensaje en stderr.")
            return False

        if not ruta_destino.exists() or ruta_destino.stat().st_size == 0:
            try:
                ruta_destino.unlink()
            except OSError:
                pass
            print("[ERROR] Backup PostgreSQL vacío.")
            return False

        _restrict_file_private(ruta_destino)
        print(f"[OK] Backup PostgreSQL (Docker): {nombre_backup}")
        return True

    except FileNotFoundError:
        print("[ERROR] No se encontró 'docker' en PATH.")
        return False
    except Exception as e:
        print(f"[ERROR] Error creando backup PostgreSQL (Docker): {e}")
        return False


def crear_backup_postgres() -> bool:
    """
    Punto único de entrada: según BACKUP_PG_METHOD y disponibilidad de herramientas.

    - auto: nativo → si falla, Docker si hay compose.
    - native: solo pg_dump en PATH.
    - docker: solo compose.
    """
    method = (os.getenv("BACKUP_PG_METHOD") or "auto").strip().lower()

    if method == "docker":
        return crear_backup_postgres_docker()
    if method == "native":
        return crear_backup_postgres_native()

    # auto
    if shutil.which("pg_dump"):
        if crear_backup_postgres_native():
            return True
        print("[WARN] pg_dump nativo falló; probando Docker…")
    else:
        print("[INFO] pg_dump no está en PATH; probando Docker…")

    if (BASE_DIR / "docker-compose.yml").is_file():
        return crear_backup_postgres_docker()

    print(
        "[ERROR] Backup PostgreSQL: instalá el cliente PostgreSQL (pg_dump en PATH) "
        "o definí BACKUP_PG_METHOD=docker y usá docker-compose."
    )
    return False


def crear_backup_postgres_con_rotacion(max_copias: int = MAX_BACKUPS_PG) -> bool:
    ok = crear_backup_postgres()
    if ok:
        _rotar_archivos(CARPETA_BACKUPS_PG, ".sql", max_copias)
    return ok


def listar_backups_postgres() -> list[str]:
    if not CARPETA_BACKUPS_PG.exists():
        return []
    archivos = [f.name for f in CARPETA_BACKUPS_PG.iterdir() if f.is_file() and f.suffix.lower() == ".sql"]
    archivos.sort(reverse=True)
    return archivos


def iniciar_backup_pg_periodico_si_habilitado() -> None:
    """
    Un hilo daemon que llama a `crear_backup_postgres_con_rotacion` cada N minutos.

    Llamar solo si `wants_periodic_pg_backup(app.config)` es True (producción o
    ``BACKUP_PG_ENABLE``), salvo que quieras delegar también en ``BACKUP_PG_DISABLE``.
    """
    if _env_flag_true("BACKUP_PG_DISABLE"):
        print("[BACKUP] Periódico deshabilitado (BACKUP_PG_DISABLE).")
        return
    raw = (os.environ.get("BACKUP_PG_INTERVAL_MINUTES") or "30").strip()
    try:
        interval = int(raw)
    except ValueError:
        interval = 30
    if interval < 1:
        interval = 30

    def loop() -> None:
        while True:
            try:
                crear_backup_postgres_con_rotacion()
            except Exception as e:
                print(f"[Backup] Error: {e}")
            time.sleep(interval * 60)

    threading.Thread(target=loop, daemon=True).start()
    print(f"[BACKUP] Hilo de backup PostgreSQL cada {interval} min.")
