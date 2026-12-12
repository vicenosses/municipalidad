"""Prueba Selenium de solo lectura contra la instalación publicada en AWS.

Uso:
    AWS_BASE_URL=http://52.201.161.154 python tests_selenium/smoke_aws.py

Si se definen AWS_SMOKE_USERNAME y AWS_SMOKE_PASSWORD, también comprueba el
inicio de sesión. Nunca crea, modifica ni elimina registros.
"""

from __future__ import annotations

import os
import sys
import json
from urllib.error import HTTPError, URLError
from urllib.request import urlopen
from pathlib import Path
from urllib.parse import urljoin

from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


BASE_URL = os.getenv("AWS_BASE_URL", "http://52.201.161.154").rstrip("/")
TIMEOUT = int(os.getenv("AWS_SMOKE_TIMEOUT", "15"))
SCREENSHOT_DIR = Path(os.getenv("AWS_SMOKE_SCREENSHOTS", "test-results/aws-smoke"))


def url(path: str) -> str:
    return urljoin(f"{BASE_URL}/", path.lstrip("/"))


def crear_navegador() -> webdriver.Chrome:
    opciones = Options()
    if os.getenv("SELENIUM_HEADLESS", "1").lower() not in {"0", "false", "no"}:
        opciones.add_argument("--headless=new")
    opciones.add_argument("--window-size=1365,900")
    opciones.add_argument("--no-sandbox")
    opciones.add_argument("--disable-dev-shm-usage")
    navegador = webdriver.Chrome(options=opciones)
    navegador.set_page_load_timeout(TIMEOUT)
    return navegador


def esperar(navegador: webdriver.Chrome, condicion) -> None:
    WebDriverWait(navegador, TIMEOUT).until(condicion)


def comprobar(navegador: webdriver.Chrome, nombre: str, ruta: str, condicion) -> None:
    navegador.get(url(ruta))
    esperar(navegador, condicion)
    print(f"PASS {nombre}: {navegador.current_url}")


def comprobar_esquema_openapi() -> None:
    """Valida el esquema OpenAPI (JSON o YAML) sin abrirlo como página visual."""
    try:
        with urlopen(url("/api/esquema/"), timeout=TIMEOUT) as respuesta:
            if respuesta.status != 200:
                raise AssertionError(f"HTTP {respuesta.status}")
            contenido = respuesta.read()
        texto = contenido.decode("utf-8")
        try:
            esquema = json.loads(texto)
            faltantes = {"openapi", "info", "paths"} - esquema.keys()
        except json.JSONDecodeError:
            # El endpoint publicado actualmente entrega YAML con Content-Disposition.
            faltantes = {
                campo
                for campo in ("openapi", "info", "paths")
                if f"{campo}:" not in texto
            }
    except (HTTPError, URLError, TimeoutError, UnicodeDecodeError) as error:
        raise AssertionError(f"no se pudo validar el JSON OpenAPI: {error}") from error

    if faltantes:
        raise AssertionError(f"faltan campos OpenAPI: {', '.join(sorted(faltantes))}")
    print(f"PASS esquema OpenAPI: {url('/api/esquema/')} (JSON/YAML válido)")


def ejecutar() -> int:
    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    navegador = crear_navegador()
    try:
        comprobar(
            navegador,
            "pantalla de login",
            "/login/?next=/",
            lambda d: d.find_element(By.ID, "id_username"),
        )

        comprobar(
            navegador,
            "Swagger",
            "/api/swagger/",
            lambda d: "swagger" in d.page_source.lower(),
        )

        comprobar_esquema_openapi()

        navegador.get(url("/"))
        esperar(navegador, lambda d: d.current_url.startswith(url("/login/")))
        print(f"PASS ruta protegida sin sesión: {navegador.current_url}")

        usuario = os.getenv("AWS_SMOKE_USERNAME")
        password = os.getenv("AWS_SMOKE_PASSWORD")
        if usuario and password:
            navegador.get(url("/login/?next=/"))
            navegador.find_element(By.ID, "id_username").send_keys(usuario)
            navegador.find_element(By.ID, "id_password").send_keys(password)
            navegador.find_element(By.CSS_SELECTOR, "button[type='submit']").click()
            esperar(navegador, lambda d: not d.current_url.startswith(url("/login/")))
            print(f"PASS inicio de sesión de prueba: {navegador.current_url}")
        else:
            print("SKIP inicio de sesión: faltan AWS_SMOKE_USERNAME/AWS_SMOKE_PASSWORD")

        return 0
    except Exception as error:
        SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
        navegador.save_screenshot(str(SCREENSHOT_DIR / "fallo.png"))
        print(
            f"FAIL en {navegador.current_url or BASE_URL}: {error}",
            file=sys.stderr,
        )
        print(f"Captura: {SCREENSHOT_DIR / 'fallo.png'}", file=sys.stderr)
        return 1
    finally:
        navegador.quit()


if __name__ == "__main__":
    raise SystemExit(ejecutar())
