"""
Automatización de escritorio con Selenium + Chrome + perfil local + WhatsApp Web.

.. warning::

    **No forma parte del runtime web de producción.** Requiere máquina con GUI,
    Chrome instalado y sesión de WhatsApp Web válida en el perfil de usuario.
    Rutas que lo usan deben ir detrás de ``ENABLE_DIAGNOSTIC_ROUTES`` y no deben
    invocarse desde el flujo operativo normal.

Variables de entorno (opcionales; sin ellas la función no intenta abrir el navegador):

- ``AGRICERDOS_CHROMEDRIVER_PATH``: ruta al ejecutable ``chromedriver``
- ``AGRICERDOS_SELENIUM_USER_DATA_DIR``: directorio de perfil de Chrome (user-data-dir)

Antes del refactor, estas rutas estaban hardcodeadas en ``routes/madres.py``,
lo que rompía despliegues y acoplaba el servidor al PC del desarrollador.
"""
from __future__ import annotations

import logging
import os
import time
import urllib.parse

logger = logging.getLogger("agricerdos")


def enviar_alerta_whatsapp_desktop(numero: str, mensaje: str) -> bool:
    """
    Abre WhatsApp Web en Chrome controlado por Selenium e intenta enviar un mensaje.

    Returns
    -------
    bool
        ``True`` si el flujo terminó sin excepción grave; ``False`` si faltan
        dependencias de entorno o Selenium falla.
    """
    chromedriver = (os.environ.get("AGRICERDOS_CHROMEDRIVER_PATH") or "").strip()
    user_data = (os.environ.get("AGRICERDOS_SELENIUM_USER_DATA_DIR") or "").strip()

    if not chromedriver or not os.path.isfile(chromedriver):
        logger.error(
            "WhatsApp/Selenium: defina AGRICERDOS_CHROMEDRIVER_PATH apuntando a un chromedriver válido."
        )
        return False
    if not user_data:
        logger.error(
            "WhatsApp/Selenium: defina AGRICERDOS_SELENIUM_USER_DATA_DIR (perfil de Chrome)."
        )
        return False

    try:
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver.common.by import By
        from selenium.webdriver.common.keys import Keys
    except ImportError:
        logger.error("WhatsApp/Selenium: paquete selenium no instalado.")
        return False

    options = Options()
    options.add_argument(f"--user-data-dir={user_data}")
    options.add_argument("--profile-directory=Default")
    options.add_argument("--start-maximized")

    try:
        driver = webdriver.Chrome(service=Service(chromedriver), options=options)
        mensaje_encoded = urllib.parse.quote(mensaje)
        url = f"https://web.whatsapp.com/send?phone={numero}&text={mensaje_encoded}"
        driver.get(url)

        time.sleep(15)

        try:
            caja = driver.find_element(By.XPATH, '//div[@contenteditable="true"][@data-tab="10"]')
            caja.click()
            time.sleep(1)
            caja.send_keys(Keys.ENTER)
            logger.info("WhatsApp/Selenium: ENTER enviado desde caja de texto.")
        except Exception as e:
            logger.error("WhatsApp/Selenium: no se pudo enviar desde la caja: %s", e, exc_info=True)
        finally:
            time.sleep(5)
            driver.quit()
        return True

    except Exception as e:
        logger.error("WhatsApp/Selenium: error al iniciar Chrome: %s", e, exc_info=True)
        return False
