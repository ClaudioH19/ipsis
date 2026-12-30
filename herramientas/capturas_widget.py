"""Capturas reproducibles del widget real con datos de ejemplo, sin modelos ni API.

uv run --extra browser python herramientas/capturas_widget.py
"""
from __future__ import annotations

import base64
import os
from pathlib import Path
import sys

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ))

from ipsis.aplicacion.widget import aplicar_preset, generar_vista_previa, listar_presets

LETRA = "Inter, -apple-system, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"


def _abrir(browser, temporal, preset, ancho, alto, escala=1):
    """Una hoja abierta en el widget real con ese tema. Devuelve la imagen del panel."""
    ruta = str(temporal / f"{preset}.yaml")
    aplicar_preset(preset, ruta)
    vista = generar_vista_previa(str(temporal / f"{preset}.html"), ruta)
    page = browser.new_page(viewport={"width": ancho, "height": alto}, reduced_motion="reduce", device_scale_factor=escala)
    page.add_init_script("Math.random = function () { return 0; };")
    page.goto(vista.as_uri())
    page.locator(".rw-faq summary").wait_for()
    page.locator("#mostrar").click()
    page.locator(".rw-resultado").first.wait_for()
    imagen = page.locator(".rw-panel").screenshot(animations="disabled")
    page.close()
    return "data:image/png;base64," + base64.b64encode(imagen).decode()


def _componer(browser, html, ancho, alto, destino, escala=1):
    page = browser.new_page(viewport={"width": ancho, "height": alto}, device_scale_factor=escala)
    page.set_content(f"<!doctype html><meta charset=utf-8><style>*{{box-sizing:border-box;margin:0}}body{{font-family:{LETRA}}}</style>{html}")
    page.wait_for_function("Array.from(document.images).every(i => i.complete)")
    page.screenshot(path=str(destino))
    page.close()
    print(destino.relative_to(RAIZ))


def temas(browser, temporal, activos):
    """Todos los temas incluidos, en una sola imagen."""
    celdas = "".join(
        f"<figure><img src='{_abrir(browser, temporal, p, 375, 640)}'><figcaption>{p}</figcaption></figure>" for p in listar_presets())
    _componer(browser, "<style>main{display:grid;grid-template-columns:repeat(5,1fr);gap:22px 18px;padding:24px;background:#e2e8f0}"
              "img{width:100%;border-radius:10px;display:block}figcaption{text-align:center;font-size:17px;color:#334155;padding-top:8px}"
              f"</style><main>{celdas}</main>", 1500, 1322, activos / "themes.png")


def vista_social(browser, temporal, activos):
    """La imagen que muestra GitHub al compartir el enlace (se sube a mano en la configuración del repositorio)."""
    logo = (activos / "logo.svg").read_text(encoding="utf-8")
    panel = _abrir(browser, temporal, "classic", 375, 590, escala=2)
    _componer(browser, "<style>body{background:linear-gradient(120deg,#fff,#e8eefb)}main{display:flex;height:640px;padding:0 100px 0 80px;"
              "align-items:center;justify-content:space-between}svg{width:104px;height:104px}h1{font-size:104px;letter-spacing:-4px;color:#0f172a;"
              "line-height:1.15}p{font-size:31px;color:#475569;line-height:1.45}b{color:#2563eb}code{display:block;margin-top:22px;font-size:20px;"
              "color:#475569}img{width:348px;height:560px;object-fit:cover;object-position:top;border-radius:18px;box-shadow:0 18px 50px rgba(15,23,42,.18)}</style>"
              f"<main><div>{logo}<h1>ipsis</h1><p>Find sources in your documents.<br><b>Review their context.</b></p>"
              f"<code>no LLM · CPU · self-hosted · en · es · pt</code></div><img src='{panel}'></main>",
              1280, 640, activos / "social-preview.png")


def capturar():
    from playwright.sync_api import sync_playwright

    temporal = RAIZ / ".cache" / "capturas-widget"
    temporal.mkdir(parents=True, exist_ok=True)
    activos = RAIZ / "docs" / "assets"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        try:
            for idioma in ("en", "es"):
                os.environ["IPSIS_LANG"] = idioma
                ruta = str(temporal / (idioma + ".yaml"))
                aplicar_preset("ocean", ruta)
                vista = generar_vista_previa(str(temporal / (idioma + ".html")), ruta)
                for nombre, ancho, alto, esquema in (
                    ("sources", 1100, 1000, "light"),
                    ("sources-dark", 1100, 1000, "dark"),
                    ("mobile", 375, 1000, "light"),
                    ("faq", 1100, 1000, "light"),
                ):
                    page = browser.new_page(viewport={"width": ancho, "height": alto},
                                            color_scheme=esquema, reduced_motion="reduce", device_scale_factor=1)
                    errores = []
                    page.on("pageerror", lambda e: errores.append(str(e)))
                    page.add_init_script("Math.random = function () { return 0; };")
                    page.goto(vista.as_uri())
                    page.locator(".rw-faq summary").wait_for()
                    if nombre == "faq":
                        page.locator(".rw-faq summary").click()
                    else:
                        page.locator("#mostrar").click()
                        page.locator(".rw-resultado").first.wait_for()
                        page.locator(".rw-resultado summary").first.click()
                        page.locator(".rw-resultado-contexto").first.wait_for()
                    if errores:
                        raise RuntimeError(errores)
                    destino = activos / f"widget-{nombre}-{idioma}.png"
                    page.locator(".rw-panel").screenshot(path=str(destino), animations="disabled")
                    print(destino.relative_to(RAIZ))
                    page.close()
            os.environ["IPSIS_LANG"] = "en"
            temas(browser, temporal, activos)
            vista_social(browser, temporal, activos)
        finally:
            browser.close()


if __name__ == "__main__":
    capturar()
