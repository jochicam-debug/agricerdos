import os
import shutil
import sys

def get_log_path():
    """
    Devuelve la ruta segura para guardar archivos de log en AppData.
    Si no existe, copia la carpeta 'log' del instalador o la crea vacía.
    """
    destino = os.path.join(os.getenv("APPDATA"), "AgriCerdos", "log")

    if not os.path.exists(destino):
        try:
            # Detecta si se está ejecutando como .exe (PyInstaller)
            if getattr(sys, 'frozen', False):
                base_dir = sys._MEIPASS if hasattr(sys, '_MEIPASS') else os.path.dirname(sys.executable)
            else:
                base_dir = os.path.dirname(os.path.abspath(__file__))

            origen = os.path.join(base_dir, "data", "logs")

            # En caso de que esté en una carpeta superior
            if not os.path.exists(origen):
                origen = os.path.join(os.path.dirname(base_dir), "data", "logs")

            if os.path.exists(origen):
                shutil.copytree(origen, destino)
            else:
                os.makedirs(destino, exist_ok=True)
        except Exception as e:
            print(f"[Error al preparar carpeta log] {e}")
            os.makedirs(destino, exist_ok=True)

    return destino


def escribir_log(nombre_archivo, texto):
    """
    Escribe una línea en un archivo de log dentro de AppData\AgriCerdos\log.
    Crea la carpeta y el archivo si no existen.
    """
    log_dir = get_log_path()
    ruta = os.path.join(log_dir, nombre_archivo)
    try:
        with open(ruta, 'a', encoding='utf-8') as f:
            f.write(texto + '\n')
    except Exception as e:
        print(f"[Error al escribir en log {nombre_archivo}] {e}")
