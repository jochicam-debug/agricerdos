"""
Envío de mensajes por WhatsApp Web usando Selenium + Chrome (misma idea que app.enviar_alerta_whatsapp).
Rutas configurables por variables de entorno.

ChromeDriver: por defecto Selenium 4+ descarga o elige el driver acorde a tu Chrome (Selenium Manager).
Opcional: CHROMEDRIVER_PATH=ruta\\chromedriver.exe si querés forzar un ejecutable concreto.
"""
from __future__ import annotations

import os
import time
import urllib.parse

# Tiempo máximo a esperar a que cargue el chat y el cuadro de mensaje (WhatsApp Web cambia el DOM seguido).
_WA_COMPOSE_TIMEOUT = int(os.environ.get("WA_COMPOSE_WAIT_SEC", "45"))


def _chrome_service_explicit_path() -> str | None:
    p = (os.environ.get("CHROMEDRIVER_PATH") or "").strip()
    if p and os.path.isfile(p):
        return p
    if p:
        print(f"[whatsapp_selenium] CHROMEDRIVER_PATH no existe ({p}); usando Selenium Manager.")
    return None


def _find_whatsapp_compose_box(driver, timeout_sec: int):
    """
    Localiza el div contenteditable del pie del chat. WhatsApp ya no usa siempre data-tab="10".
    """
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support import expected_conditions as EC
    from selenium.webdriver.support.ui import WebDriverWait

    wait = WebDriverWait(driver, min(15, timeout_sec))
    try:
        wait.until(EC.presence_of_element_located((By.ID, "main")))
    except Exception:
        pass

    deadline = time.monotonic() + timeout_sec
    last_error: Exception | None = None

    by_locators: list[tuple[str, str]] = [
        (By.CSS_SELECTOR, "#main footer div[contenteditable='true']"),
        (By.XPATH, "//div[@id='main']//footer//div[@contenteditable='true']"),
        (By.CSS_SELECTOR, "#main footer [contenteditable='true'][role='textbox']"),
        (By.XPATH, "//div[@id='main']//footer//div[@contenteditable='true' and @role='textbox']"),
        (By.CSS_SELECTOR, "footer div[contenteditable='true'][role='textbox']"),
        (By.XPATH, "//footer//div[@contenteditable='true' and @role='textbox']"),
        (By.CSS_SELECTOR, "div[contenteditable='true'][data-tab='11']"),
        (By.CSS_SELECTOR, "div[contenteditable='true'][data-tab='10']"),
        (By.XPATH, "//div[@contenteditable='true'][@data-tab='11']"),
        (By.XPATH, "//div[@contenteditable='true'][@data-tab='10']"),
        (By.XPATH, "//div[@contenteditable='true' and (@aria-label='Escribe un mensaje' or @aria-label='Type a message')]"),
    ]

    while time.monotonic() < deadline:
        for by, locator in by_locators:
            try:
                els = driver.find_elements(by, locator)
                for el in els:
                    try:
                        if el.is_displayed() and el.rect.get("height", 0) > 8:
                            driver.execute_script(
                                "arguments[0].scrollIntoView({block:'center'});", el
                            )
                            return el
                    except Exception:
                        continue
            except Exception as e:
                last_error = e
        time.sleep(0.45)

    hint = (
        " ¿WhatsApp Web abierto en ese perfil de Chrome? ¿Hay que escanear QR? "
        "Probá subir WA_COMPOSE_WAIT_SEC (ej. 60)."
    )
    raise TimeoutError(
        (str(last_error) + hint) if last_error else ("No apareció el cuadro de mensaje." + hint)
    )


def enviar_whatsapp_selenium(numero: str, mensaje: str) -> bool:
    """
    Abre Chrome, carga wa.me/send con texto precargado y pulsa Enter.
    numero: sin + ni espacios preferentemente (ej. 54911...)
    """
    numero = (numero or "").strip().replace("+", "").replace(" ", "")
    if not numero or not mensaje:
        return False

    user_data = os.environ.get("SELENIUM_WA_USER_DATA", r"C:\selenium\perfil")

    try:
        from selenium import webdriver
        from selenium.common.exceptions import WebDriverException
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service
        from selenium.webdriver.common.by import By
        from selenium.webdriver.common.keys import Keys
    except ImportError:
        print(
            "[whatsapp_selenium] Falta el paquete selenium. "
            "Instalá con: python -m pip install selenium   "
            "(o: pip install -r requirements.txt desde la carpeta del proyecto)"
        )
        return False

    options = Options()
    options.add_argument(f"--user-data-dir={user_data}")
    options.add_argument("--profile-directory=Default")
    options.add_argument("--start-maximized")

    explicit = _chrome_service_explicit_path()
    driver = None
    try:
        try:
            if explicit:
                driver = webdriver.Chrome(service=Service(executable_path=explicit), options=options)
            else:
                driver = webdriver.Chrome(service=Service(), options=options)
        except WebDriverException as e:
            msg = str(e).lower()
            if explicit and (
                "session not created" in msg
                or "only supports chrome version" in msg
                or "version" in msg and "chrome" in msg
            ):
                print(
                    "[whatsapp_selenium] El ChromeDriver de CHROMEDRIVER_PATH no coincide con tu Chrome; "
                    "reintentando con Selenium Manager (driver automático)."
                )
                driver = webdriver.Chrome(service=Service(), options=options)
            else:
                raise
        encoded = urllib.parse.quote(mensaje)
        url = f"https://web.whatsapp.com/send?phone={numero}&text={encoded}"
        driver.get(url)
        time.sleep(2)
        caja = _find_whatsapp_compose_box(driver, _WA_COMPOSE_TIMEOUT)
        caja.click()
        time.sleep(0.6)
        caja.send_keys(Keys.ENTER)
        time.sleep(2)
        return True
    except Exception as e:
        print(f"[whatsapp_selenium] Error: {e}")
        return False
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
