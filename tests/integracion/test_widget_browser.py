from __future__ import annotations

import re
import json
import socket
import threading
import time
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse, HTMLResponse

if __name__ != "__main__":
    playwright = pytest.importorskip("playwright.sync_api")
    expect = playwright.expect
    sync_playwright = playwright.sync_playwright


RAIZ = Path(__file__).resolve().parents[2]
WIDGET = RAIZ / "ipsis/servicio/estaticos/widget.js"


def _pagina(api: str) -> str:
    return f"""<!doctype html>
<html lang=\"es\"><head><meta charset=\"utf-8\">
<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\"></head>
<body><button id=\"antes\">Antes del widget</button>
<ipsis-chat api=\"{api}\" titulo=\"Ayuda documental\"></ipsis-chat>
<script src=\"/widget.js\"></script></body></html>"""


def _crear_app_prueba(base: str) -> FastAPI:
    app = FastAPI()

    @app.get("/", response_class=HTMLResponse)
    def pagina():
        return _pagina(base)

    @app.get("/fallo", response_class=HTMLResponse)
    def pagina_fallo():
        return _pagina("http://127.0.0.1:1")

    @app.get("/widget.js")
    def javascript():
        return FileResponse(WIDGET, media_type="text/javascript")

    @app.get("/config")
    def config():
        return {
            "assistant_name": "Biblioteca",
            "domain_description": "Prueba de navegador",
            "greeting": "Hola desde la prueba.",
            "preset": "classic",
            "density": "comfortable",
            "response_mode": "ranked_sources",
        }

    @app.post("/ask")
    def consultar():
        return {
            "status": "related",
            "response_mode": "ranked_sources",
            "answer": "1 fuente para revisar.",
            "fragments": [{
                "doc_title": "Manual",
                "section": "Inicio",
                "text": "Texto literal de respaldo.",
            }],
        }
    return app


@pytest.fixture(scope="module")
def servidor_widget():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        puerto = sock.getsockname()[1]
    base = f"http://127.0.0.1:{puerto}"
    app = _crear_app_prueba(base)

    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=puerto, log_level="error"))
    hilo = threading.Thread(target=server.run, daemon=True)
    hilo.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.02)
    else:
        raise RuntimeError("El servidor del widget no arrancó")
    yield base
    server.should_exit = True
    hilo.join(timeout=5)


@pytest.fixture(scope="module")
def navegador():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.mark.browser
def test_teclado_dialogo_aria_y_captura_de_foco(navegador, servidor_widget):
    page = navegador.new_page()
    page.goto(servidor_widget)
    abrir = page.get_by_role("button", name=re.compile("Abrir buscador"))
    abrir.focus()
    page.keyboard.press("Enter")

    dialogo = page.get_by_role("dialog")
    expect(dialogo).to_be_visible()
    assert dialogo.get_attribute("aria-modal") == "true"
    assert page.evaluate("document.querySelector('ipsis-chat').shadowRoot.activeElement.id") == "rw-input"

    # El primer enfocable es la ayuda «?» del encabezado.
    ayuda = page.locator(".rw-voz-menu > summary")
    ayuda.focus()
    page.keyboard.press("Shift+Tab")
    # El último enfocable es el enlace «Código fuente» (AGPL §13), bajo el campo.
    assert page.evaluate(
        "document.querySelector('ipsis-chat').shadowRoot.activeElement.className"
    ) == "rw-fuente"
    page.keyboard.press("Tab")
    expect(ayuda).to_be_focused()
    page.keyboard.press("Tab")
    expect(page.get_by_role("button", name="Cerrar buscador")).to_be_focused()

    page.keyboard.press("Escape")
    expect(dialogo).to_be_hidden()
    assert page.evaluate(
        "document.querySelector('ipsis-chat').shadowRoot.activeElement.className"
    ) == "rw-boton"
    page.close()


@pytest.mark.browser
def test_fuentes_ordenadas_muestra_tarjetas_y_contexto_sin_html_crudo(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    fuente = 'Antes 😊.\nProducto A: <img src=x onerror="window.inyectado=true"> stock 10.\nDespués.'
    publico = {"status": "related", "response_mode": "ranked_sources", "answer": "1 resultado para revisar.",
        "answer_blocks": [{"type": "message", "text": "1 resultado para revisar."}],
        "fragments": [{"chunk_id": "producto", "doc_title": "Inventario", "section": "Productos", "version": "1",
            "source_name": "inventario.txt",
            "rank": 1, "offset_start": 100, "offset_end": 100 + len(fuente), "text": fuente,
            "match_start": 100 + fuente.index("Producto"), "match_end": 100 + fuente.index("\nDespués"),
            "truncated": False}]}
    page.route("**/ask", lambda ruta: ruta.fulfill(json=json.loads(json.dumps(publico))))
    page.goto(servidor_widget)
    page.get_by_role("button", name=re.compile("Abrir buscador")).click()
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    tarjeta = page.locator(".rw-resultado")
    expect(tarjeta).to_have_count(1)
    expect(tarjeta.locator(".rw-resultado-seccion")).to_have_text("Productos")
    expect(tarjeta.locator(".rw-resultado-contexto")).to_be_hidden()
    expect(tarjeta.locator(".rw-resultado-vista")).to_be_visible()
    expect(tarjeta.locator(".rw-resultado-vista")).to_contain_text("stock 10")
    expect(tarjeta.locator(".rw-resultado-vista")).to_have_text(fuente[fuente.index("Producto"):fuente.index("\nDespués")])
    assert tarjeta.locator("summary, details").count() == 0                       # la hoja es su propia referencia
    tarjeta.locator(".rw-resultado-titulo").click()
    expect(tarjeta.locator(".rw-resultado-datos")).to_contain_text("Inventario \u00b7 v1")
    expect(tarjeta.locator(".rw-resultado-datos")).to_contain_text("inventario.txt")
    assert page.locator(".rw-citas").count() == 0
    expect(tarjeta.locator(".rw-resultado-contexto")).to_have_text(fuente)
    assert tarjeta.locator("img").count() == 0 and page.evaluate("window.inyectado === undefined")
    assert tarjeta.evaluate("e => e.getBoundingClientRect().right") <= 375
    page.close()


def _pagina_fuentes(inicio=0, continuar=True):
    return {"status": "related", "response_mode": "ranked_sources", "answer": "Sources",
            "answer_blocks": [{"type": "message", "text": "3 results"}],
            "has_more": continuar, "continuation": "pagina-2" if continuar else None,
            "fragments": [{"chunk_id": str(i), "doc_title": "Inventory", "section": "Products",
                "version": "1", "rank": i + 1, "offset_start": 0, "offset_end": 8,
                "text": "Stock 10", "match_start": 0, "match_end": 8} for i in range(inicio, inicio + 3)]}


@pytest.mark.browser
@pytest.mark.parametrize("ancho", [375, 900])
def test_tablas_reales_con_columnas_contexto_literal_y_tipografia(navegador, servidor_widget, tmp_path, ancho):
    from tests.indice.test_presentacion import documento_tabla
    from ipsis.ingesta.parsear import parsear_docx
    from ipsis.indice.presentacion import bloques_fuente

    d = parsear_docx(str(documento_tabla(tmp_path)), "d", "Manual", "1")
    fuente = d.texto_completo
    inicio = fuente.index("Control")
    f = {"chunk_id": "tabla", "doc_title": "Manual", "section": "Evaluación > Tabla 1 > Instrumento | Peso | Observaciones",
         "version": "1", "rank": 1, "offset_start": 0, "offset_end": len(fuente), "text": fuente,
         "match_start": inicio, "match_end": fuente.index("\n", inicio),
         "source_blocks": bloques_fuente(d, 0, len(fuente))}
    page = navegador.new_page(viewport={"width": ancho, "height": 900})
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Manual", "response_mode": "ranked_sources",
               "preset": "search", "text_align": "justify"}))
    page.route("**/ask", lambda r: r.fulfill(json={"status": "related", "response_mode": "ranked_sources", "fragments": [f]}))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Manual").click()
    page.locator("#rw-input").fill("seguridad")
    page.get_by_role("button", name="Buscar", exact=True).click()
    titulo = page.get_by_role("heading", name="Tabla 1", level=4)
    expect(titulo).to_be_visible()
    expect(page.locator(".rw-busqueda-contador")).to_have_text('1 resultado para «seguridad»')
    vista = page.locator(".rw-resultado-vista")
    expect(vista.locator("table")).to_be_visible()
    expect(vista.locator("th")).to_have_count(3)
    expect(vista.locator("tr").nth(1).locator("td")).to_have_count(3)
    expect(vista.locator("tr").nth(1).locator("td").last).to_have_text("")
    expect(vista.locator("strong")).to_have_text("seguridad")
    page.locator(".rw-resultado-titulo").first.click()
    contexto = page.locator(".rw-resultado-contexto")
    expect(contexto.get_by_role("heading", name="Evaluación", level=5)).to_be_visible()
    assert contexto.locator("p").first.evaluate("e => getComputedStyle(e).textAlign") == "justify"
    assert contexto.locator("td").first.evaluate("e => getComputedStyle(e).textAlign") == "start"
    scroll = contexto.locator(".rw-tabla-scroll")
    scroll.focus()
    expect(scroll).to_be_focused()
    assert scroll.evaluate("e => e.getBoundingClientRect().right") <= ancho
    assert scroll.evaluate("e => e.scrollWidth <= e.clientWidth")          # «20%» no ocupa lo que un texto: cabe también en el móvil
    page.get_by_text("Ver texto original", exact=True).click()
    expect(page.locator(".rw-fuente-literal pre")).to_have_text(fuente)
    assert page.locator(".rw-resultado img").count() == 0
    page.screenshot(path=str(tmp_path / f"tabla-{ancho}.png"))
    page.close()


@pytest.mark.browser
def test_un_solo_registro_se_lee_como_ficha_sin_perder_campos(navegador, servidor_widget):
    """Una fila de planilla, JSON o base se lee hacia abajo: a lo ancho, el dato buscado quedaba fuera de la pantalla."""
    filas = [["id", "nombre", "categoria", "color", "garantia", "precio"],
             ["2", "Sierra circular", "Herramientas", "", "12 meses", "71990"]]
    fuente, celdas = "", []
    for fila in filas:
        celdas.append([])
        for x, valor in enumerate(fila):
            fuente += " | " if x else ""
            celdas[-1].append({"text": valor, "column": x, "column_span": 1, "row_span": 1, "locator": f"productos.{filas[0][x]}",
                               "offset_start": len(fuente), "offset_end": len(fuente) + len(valor)})
            fuente += valor
        fuente += "\n" if fila is filas[0] else ""
    publico = _pagina_fuentes(0, False)
    publico["fragments"] = [{"chunk_id": "r", "doc_title": "Tienda", "section": "productos > Sierra circular", "version": "1",
         "offset_start": 0, "offset_end": len(fuente), "text": fuente, "source_blocks": [
             {"kind": "table", "text": fuente, "offset_start": 0, "offset_end": len(fuente), "columns": 6,
              "rows": [{"header": True, "cells": celdas[0]}, {"header": False, "cells": celdas[1]}]}]}]
    page = navegador.new_page(viewport={"width": 390, "height": 780})
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    page.goto(servidor_widget)
    page.get_by_role("button", name=re.compile("Abrir buscador")).click()
    page.locator("#rw-input").fill("precio de la sierra")
    page.get_by_role("button", name="Buscar", exact=True).click()
    vista = page.locator(".rw-resultado-vista")
    expect(vista.locator("tr")).to_have_text(["id2", "nombreSierra circular", "categoriaHerramientas", "garantia12 meses", "precio71990"])
    expect(vista.get_by_role("rowheader", name="precio")).to_have_attribute("scope", "row")
    assert vista.locator("table").evaluate("e => e.parentElement.scrollWidth <= e.parentElement.clientWidth")
    page.locator(".rw-resultado-titulo").first.click()
    contexto = page.locator(".rw-resultado-contexto")
    expect(contexto.locator("tr")).to_have_count(6)  # el campo vacío también se lee ahí
    expect(page.locator(".rw-fuente-literal pre")).to_have_text(fuente)
    page.close()


@pytest.mark.browser
def test_estructura_inconsistente_o_barra_en_prosa_no_inventa_tablas(navegador, servidor_widget):
    page = navegador.new_page()
    fuente = "Usa A | B como alternativas.\n\nLa frase siguiente."
    publico = _pagina_fuentes(0, False)
    publico["fragments"] = [{"chunk_id": "texto", "doc_title": "Manual", "section": "Uso", "version": "1",
         "offset_start": 0, "offset_end": len(fuente), "text": fuente, "source_blocks": [
             {"kind": "table", "text": "contenido inventado", "offset_start": 0, "offset_end": len(fuente),
              "columns": 2, "rows": []}]}]
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    page.goto(servidor_widget)
    page.get_by_role("button", name=re.compile("Abrir buscador")).click()
    page.locator("#rw-input").fill("alternativas")
    page.get_by_role("button", name="Buscar", exact=True).click()
    page.locator(".rw-resultado-titulo").click()
    contexto = page.locator(".rw-resultado-contexto")
    expect(contexto).to_have_text(fuente)
    expect(contexto.locator("p")).to_have_count(2)
    assert contexto.locator("table").count() == 0
    page.close()


@pytest.mark.browser
def test_tres_desplegables_continuacion_sin_doble_click_y_reformulacion(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    peticiones = []

    def responder(ruta):
        cuerpo = ruta.request.post_data_json
        peticiones.append(cuerpo)
        ruta.fulfill(json=_pagina_fuentes(3, False) if cuerpo.get("continuation") else _pagina_fuentes())

    page.route("**/ask", responder)
    page.goto(servidor_widget)
    page.get_by_role("button", name=re.compile("Abrir buscador")).click()
    entrada = page.locator("#rw-input")
    entrada.fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    expect(page.locator(".rw-resultado-contexto").first).to_be_hidden()
    page.locator(".rw-resultado-titulo").first.focus()
    page.keyboard.press("Enter")
    expect(page.locator(".rw-resultado-contexto").first).to_be_visible()
    page.get_by_role("button", name="Ninguna es la mía").evaluate("b => { b.click(); b.click(); }")
    expect(page.locator(".rw-resultado")).to_have_count(6)
    expect(page.get_by_text("No hay más resultados en esta búsqueda. Prueba reformulando la pregunta.")).to_be_visible()
    assert len(peticiones) == 2 and peticiones[1]["continuation"] == "pagina-2"
    assert page.locator(".rw-msg-usuario").count() == 0
    assert page.locator(".rw-resultado").evaluate_all("es => es.map(e => e.value)") == list(range(1, 7))
    entrada.fill("delivery")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-busqueda-contador")).to_contain_text("delivery")
    expect(page.locator(".rw-resultado")).to_have_count(3)
    assert "continuation" not in peticiones[2] and peticiones[2]["question"] == "delivery"
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("error", [409, 503])
def test_continuacion_expirada_o_reintento_de_error_temporal(navegador, servidor_widget, error):
    page = navegador.new_page()
    peticiones = []

    def responder(ruta):
        cuerpo = ruta.request.post_data_json
        peticiones.append(cuerpo)
        if len(peticiones) == 2:
            ruta.fulfill(status=error, json={"detail": "retry"})
        else:
            ruta.fulfill(json=_pagina_fuentes(3, False) if cuerpo.get("continuation") else _pagina_fuentes())

    page.route("**/ask", responder)
    page.goto(servidor_widget)
    page.get_by_role("button", name=re.compile("Abrir buscador")).click()
    entrada = page.locator("#rw-input")
    entrada.fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    mas = page.get_by_role("button", name="Ninguna es la mía")
    mas.click()
    expect(entrada).to_be_enabled()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    if error == 409:
        expect(mas).to_be_disabled()
        expect(page.locator(".rw-voz-texto")).to_have_text(
            "Esta búsqueda expiró. Vuelve a enviar tu pregunta.")
        entrada.fill("stock")
        page.get_by_role("button", name="Buscar", exact=True).click()
        expect(mas).to_be_enabled()
        expect(page.locator(".rw-resultado")).to_have_count(3)
        assert "continuation" not in peticiones[2]
    else:
        expect(mas).to_be_enabled()
        mas.click()
        expect(page.locator(".rw-resultado")).to_have_count(6)
        assert peticiones[1]["continuation"] == peticiones[2]["continuation"]
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("preset", ["classic", "minimal", "editorial", "contrast", "search", "search_compact"])
def test_busqueda_tiene_barra_abajo_extractos_visibles_y_teclado(navegador, servidor_widget, preset):
    page = navegador.new_page(viewport={"width": 375, "height": 667}, color_scheme="dark" if preset == "contrast" else "light")
    page.route("**/config", lambda r: r.fulfill(json={
        "assistant_name": "Library", "response_mode": "ranked_sources", "greeting": "Hello",
        "preset": preset, "density": "compact" if preset == "search_compact" else "comfortable"}))
    publico = _pagina_fuentes()
    publico["fragments"][0].update(section="Inventory > Products", text="Pr\u00e1ctica: stock 10.",
                                  offset_end=19, match_end=19, source_name="inventory.txt")
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Library").click()
    entrada = page.get_by_label("Escribe tu consulta")
    expect(page.locator(".rw-voz-texto").get_by_text("Hello")).to_be_visible()
    assert page.evaluate("Array.from(document.querySelector('ipsis-chat').shadowRoot.querySelectorAll('.rw-form,.rw-mensajes')).map(e => e.className)") == ["rw-mensajes", "rw-form"]
    entrada.fill("practica stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    resultados = page.get_by_role("region", name="Resultados de búsqueda")
    expect(resultados.locator(".rw-resultado")).to_have_count(3)
    expect(entrada).to_have_value("")                                            # listo para la siguiente
    expect(resultados.locator(".rw-voz-pregunta")).to_have_text("practica stock")
    expect(resultados.locator(".rw-resultado-vista").first).to_be_visible()
    expect(resultados.locator(".rw-resultado-vista strong").first).to_have_text("Pr\u00e1ctica")
    assert resultados.locator(".rw-msg-usuario").count() == 0
    titulo = resultados.locator(".rw-resultado-titulo").first
    titulo.focus()
    expect(titulo).to_have_attribute("aria-expanded", "true")                    # la primera llega abierta
    page.keyboard.press("Enter")                                                 # la hoja abierta muestra su sección entera
    expect(resultados.locator(".rw-resultado-contexto").first).to_be_visible()
    expect(titulo).to_have_attribute("aria-expanded", "true")                    # y siempre hay una a la vista
    page.keyboard.press("Enter")
    expect(resultados.locator(".rw-resultado-contexto").first).to_be_hidden()
    expect(resultados.locator(".rw-resultado-vista").first).to_be_visible()
    assert titulo.evaluate("e => e.getBoundingClientRect().right") <= 375
    page.close()


@pytest.mark.browser
def test_movil_ocupa_la_ventana_completa(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    page.goto(servidor_widget)
    page.get_by_role("button", name=re.compile("Abrir buscador")).click()
    page.evaluate("document.querySelector('ipsis-chat').shadowRoot.getAnimations().forEach(a => a.finish())")  # medir con la animación de entrada ya terminada
    caja = page.get_by_role("dialog").bounding_box()

    assert caja is not None
    assert caja["x"] == pytest.approx(0, abs=1)
    assert caja["y"] == pytest.approx(0, abs=1)
    assert caja["width"] == pytest.approx(375, abs=1)
    assert caja["height"] == pytest.approx(667, abs=1)
    page.close()


@pytest.mark.browser
def test_una_fuente_sin_posicion_se_muestra(navegador, servidor_widget):
    page = navegador.new_page()
    page.goto(servidor_widget)
    page.get_by_role("button", name=re.compile("Abrir buscador")).click()
    page.get_by_label("Escribe tu consulta").fill("¿Qué dice el manual?")
    page.get_by_role("button", name="Buscar", exact=True).click()

    expect(page.locator(".rw-subtitulo")).to_have_text("Busca y revisa las fuentes")
    expect(page.locator(".rw-resultado-vista")).to_have_text("Texto literal de respaldo.")
    expect(page.locator(".rw-resultado-seccion")).to_have_text("Inicio")
    page.close()


@pytest.mark.browser
def test_error_de_red_es_claro_y_permite_reintentar(navegador, servidor_widget):
    page = navegador.new_page()
    page.goto(servidor_widget + "/fallo")
    page.get_by_role("button", name=re.compile("Abrir buscador")).click()
    entrada = page.get_by_label("Escribe tu consulta")
    # Sin /config el asistente saluda igual, con el texto de repuesto del widget.
    expect(page.locator(".rw-voz-texto")).to_have_text("Hi, how can I help you?")
    entrada.fill("¿Hay conexión?")
    page.get_by_role("button", name="Buscar", exact=True).click()

    expect(page.locator(".rw-voz-texto")).to_have_text("No se pudo contactar al asistente. Revisa tu conexión e intenta de nuevo.")
    expect(entrada).to_be_enabled()
    expect(entrada).to_be_focused()
    page.close()


if __name__ == "__main__":
    puerto = 8765
    uvicorn.run(_crear_app_prueba(f"http://127.0.0.1:{puerto}"), host="127.0.0.1", port=puerto)


@pytest.mark.browser
@pytest.mark.parametrize("movimiento", ["no-preference", "reduce"])
def test_cerrar_anima_la_salida_y_luego_oculta(navegador, servidor_widget, movimiento):
    page = navegador.new_page(reduced_motion=movimiento)
    page.goto(servidor_widget)
    boton = page.get_by_role("button", name=re.compile("Abrir buscador"))
    boton.click()
    dialogo = page.get_by_role("dialog")
    expect(dialogo).to_be_visible()
    page.keyboard.press("Escape")
    # El estado cambia en el acto, aunque el panel todavía se esté encogiendo.
    assert page.evaluate("window.Ipsis.state().open") is False
    assert boton.get_attribute("aria-expanded") == "false"
    if movimiento == "reduce":
        assert page.evaluate("document.querySelector('ipsis-chat').shadowRoot"
                             ".querySelector('.rw-panel').hidden") is True
    expect(dialogo).to_be_hidden()
    # Reabrir enseguida cancela una salida a medias.
    boton.click()
    expect(dialogo).to_be_visible()
    page.wait_for_timeout(700)
    expect(dialogo).to_be_visible()
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("preset", ["classic", "minimal", "editorial", "contrast", "search", "search_compact",
                                    "ocean", "forest", "midnight", "glass"])
@pytest.mark.parametrize("modo", ["light", "dark"])
def test_temas_reales_demarcadores_y_titulos_personalizables(navegador, servidor_widget, tmp_path, preset, modo):
    from ipsis.aplicacion.estilos import render_css
    from ipsis.aplicacion.widget import aplicar_preset, presentacion_publica

    tema = aplicar_preset(preset, str(tmp_path / "styles.yaml"))
    page = navegador.new_page(viewport={"width": 375, "height": 800}, color_scheme=modo)
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources",
               **presentacion_publica(tema)}))
    page.route("**/styles.css", lambda r: r.fulfill(body=render_css(tema), content_type="text/css"))
    page.route("**/ask", lambda r: r.fulfill(json=_pagina_fuentes(continuar=False)))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    expect(page.locator(".rw-resultado-numero")).to_have_count(0)                # los números son opcionales
    tarjeta = page.locator(".rw-resultado").first
    # Cada fuente se distingue del fondo: por una línea o por ser una hoja con sombra.
    assert "drop-shadow" in tarjeta.evaluate("e => getComputedStyle(e).filter") or any(tarjeta.evaluate(f"e => parseFloat(getComputedStyle(e).{lado})") > 0
               for lado in ("borderBottomWidth", "borderTopWidth", "borderInlineStartWidth"))
    titulo = tarjeta.locator(".rw-resultado-titulo")
    assert titulo.evaluate("e => getComputedStyle(e).color") == titulo.evaluate(
        "e => { var x=document.createElement('span');x.style.color='var(--rw-titulo)';e.append(x);"
        "var c=getComputedStyle(x).color;x.remove();return c; }")
    assert tarjeta.evaluate("e => e.getBoundingClientRect().right") <= 375
    if preset in {"ocean", "forest", "midnight", "glass"}:
        page.screenshot(path=str(tmp_path / f"{preset}-{modo}.png"), full_page=True)
    # Una asignación personalizada gana incluso en search/search_compact/contrast.
    page.evaluate("document.querySelector('ipsis-chat').shadowRoot.querySelector('.rw-raiz').style.setProperty('--rw-tamano-titulo','23px')")
    assert titulo.evaluate("e => getComputedStyle(e).fontSize") == "23px"
    page.close()


@pytest.mark.browser
def test_preguntas_y_mensajes_localizados_sin_consultas_automaticas(navegador, servidor_widget, tmp_path):
    from ipsis.aplicacion.proyecto import interfaz_del_widget
    from ipsis.lenguaje.voz import respuesta_fija, voz_del_widget

    voz = voz_del_widget()
    interfaz = {**interfaz_del_widget(), **voz["interface"]}
    page = navegador.new_page(viewport={"width": 375, "height": 667}, reduced_motion="reduce")
    consultas = []
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources",
               "language": "es", "interface": interfaz, "assistant_messages": voz["messages"],
               "suggested_questions": voz["suggestions"], "default_questions": voz["questions"],
               "widget_content": {"welcome_title": "Mi biblioteca"}}))
    page.on("request", lambda r: consultas.append(r.url) if r.url.endswith('/ask') else None)
    page.goto(servidor_widget)
    page.get_by_role("button", name=interfaz["search_open"].replace("{title}", "Biblioteca")).click()
    expect(page.get_by_role("heading", name="Mi biblioteca")).to_be_visible()
    expect(page.locator(".rw-sugerencias button")).to_have_count(6)
    page.locator(".rw-sugerencias button").first.click()
    expect(page.locator("#rw-input")).to_have_value(voz["suggestions"][0])
    expect(page.locator("#rw-input")).to_be_focused()
    for categoria in ("about", "limits", "examples"):
        page.locator(".rw-voz-menu summary").click()
        page.get_by_role("button", name=interfaz["voice_" + categoria], exact=True).click()
        assert page.locator(".rw-voz-texto").inner_text() in voz["messages"][categoria]
    assert consultas == []
    page.locator(".rw-faq summary").click()
    expect(page.locator(".rw-faq-lista button")).to_have_count(len(voz["questions"]))
    page.locator(".rw-faq select").select_option(voz["questions"][0]["topic"])
    expect(page.locator(".rw-faq-lista button")).to_have_count(
        sum(p["topic"] == voz["questions"][0]["topic"] for p in voz["questions"]))
    page.locator(".rw-faq-lista button").first.click()
    pregunta_faq = voz["questions"][0]["question"]
    expect(page.locator("#rw-input")).to_have_value(pregunta_faq)
    assert consultas == []
    page.route("**/ask", lambda r: r.fulfill(json={"status": "conversational", "conversational_category": "help",
               "answer": respuesta_fija(r.request.post_data_json["question"]), "fragments": []}))
    page.get_by_role("button", name=interfaz["search_send"], exact=True).click()
    expect(page.locator(".rw-voz-texto")).to_have_text(respuesta_fija(pregunta_faq))
    expect(page.locator(".rw-faq")).to_be_visible()
    assert len(consultas) == 1
    page.screenshot(path=str(tmp_path / "bienvenida.png"), full_page=True)
    page.close()


@pytest.mark.browser
def test_vista_previa_autonoma_renderiza_widget_real_y_texto_seguro(navegador, tmp_path):
    from ipsis.aplicacion.widget import aplicar_preset, cambiar_estilo, generar_vista_previa

    ruta = str(tmp_path / "styles.yaml")
    aplicar_preset("forest", ruta)
    cambiar_estilo(['content.title=</script><img src=x onerror=alert(1)>', 'presentation.expand_context=true',
                    'presentation.show_result_numbers=false', 'presentation.show_section_path=false'], ruta)
    vista = generar_vista_previa(str(tmp_path / "preview.html"), ruta)
    page = navegador.new_page(viewport={"width": 1000, "height": 1000}, reduced_motion="reduce")
    errores = []
    page.on('pageerror', lambda e: errores.append(str(e)))
    page.goto(vista.as_uri())
    expect(page.locator('.rw-sugerencias button')).to_have_count(6)
    page.locator('#mostrar').click()
    expect(page.locator('.rw-resultado')).to_have_count(3)
    expect(page.locator('.rw-resultado-contexto').first).to_be_visible()
    expect(page.locator('.rw-resultado-contexto').nth(2)).to_be_visible()        # expand_context: ninguna se cierra
    page.locator('.rw-resultado-titulo').nth(1).click()
    expect(page.locator('.rw-resultado-contexto').nth(1)).to_be_hidden()
    expect(page.locator('.rw-resultado-contexto').nth(0)).to_be_visible()
    assert page.locator('.rw-resultado-numero').count() == 0
    assert '\u203a' not in page.locator('.rw-resultado-datos').first.inner_text()   # sin la ruta de secciones
    expect(page.locator('#rw-titulo')).to_have_text('</script><img src=x onerror=alert(1)>')
    assert page.locator('img').count() == 0 and errores == []
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("movimiento,activadas", [("no-preference", True), ("reduce", True), ("no-preference", False)])
def test_carga_transicion_ayuda_compacta_y_scrollbar(navegador, servidor_widget, movimiento, activadas):
    page = navegador.new_page(viewport={"width": 375, "height": 667}, reduced_motion=movimiento)
    pendientes = []
    llamadas = []
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources",
               "animations_enabled": activadas, "assistant_messages": {"results": ["Review the source context. " * 15]}}))
    def responder(ruta):
        llamadas.append(ruta.request.post_data_json)
        if len(llamadas) == 1:
            ruta.fulfill(json=_pagina_fuentes(continuar=False))
        else:
            pendientes.append(ruta)
    page.route("**/ask", responder)
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("stock inicial")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    alto_resultados = page.locator(".rw-mensajes").evaluate("e => e.getBoundingClientRect().height")
    assert alto_resultados >= 350
    page.locator(".rw-voz-menu summary").click()
    expect(page.get_by_role("button", name="Cómo buscar", exact=True)).to_be_visible()
    assert page.locator(".rw-mensajes").evaluate("e => e.getBoundingClientRect().height") == alto_resultados
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_be_visible()
    expect(page.locator(".rw-voz-menu")).not_to_have_attribute("open", "")
    page.locator("#rw-input").fill("stock actualizado")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-mensajes")).to_have_attribute("aria-busy", "true")
    expect(page.locator(".rw-carga")).to_be_visible()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    siguiente = _pagina_fuentes(continuar=False)
    for fuente in siguiente["fragments"]:
        fuente["text"] = "Stock 17"
    assert len(pendientes) == 1
    pendientes[0].fulfill(json=siguiente)
    expect(page.locator(".rw-resultado-vista").first).to_have_text("Stock 17")
    expect(page.locator(".rw-mensajes")).to_have_attribute("aria-busy", "false")
    expect(page.locator(".rw-carga")).to_be_hidden()
    animacion = page.locator(".rw-resultado").first.evaluate("e => getComputedStyle(e).animationName")
    assert animacion == ("rw-resultados-entrar" if activadas and movimiento != "reduce" else "none")
    assert page.locator(".rw-mensajes").evaluate("e => getComputedStyle(e).scrollbarWidth") == "thin"
    assert page.locator(".rw-mensajes").evaluate("e => getComputedStyle(e).scrollbarColor") != "auto"
    page.close()


@pytest.mark.browser
def test_resultado_muestra_titulo_del_documento_y_archivo_como_dato_secundario(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    publico = _pagina_fuentes(continuar=False)
    for i, f in enumerate(publico["fragments"]):
        f.update(doc_title="Reglamento de Prácticas (Plan 26)", source_name="Reglamento_Practicas_Plan26_v4.docx", section=f"Artículo {i}")
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources"}))
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("plazo")
    page.get_by_role("button", name="Buscar", exact=True).click()
    tarjeta = page.locator(".rw-resultado").first
    expect(tarjeta.locator(".rw-resultado-vista")).to_be_visible()
    assert "Reglamento" not in tarjeta.inner_text()                               # un solo documento: no hace falta nombrarlo
    tarjeta.locator(".rw-resultado-titulo").click()
    expect(tarjeta.locator(".rw-resultado-datos")).to_contain_text("Reglamento de Prácticas (Plan 26) · v1")
    expect(tarjeta.locator(".rw-resultado-datos")).to_contain_text("Reglamento_Practicas_Plan26_v4.docx")
    page.close()


@pytest.mark.browser
def test_mientras_busca_el_asistente_va_al_centro_y_las_hojas_entran_en_secuencia(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    pendientes = []
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources",
                                                       "assistant_messages": {"searching": ["Looking."]}}))
    page.route("**/ask", lambda ruta: pendientes.append(ruta))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    panel = page.locator(".rw-panel")
    expect(panel).to_have_attribute("data-fase", "inicio")
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-voz-texto")).to_have_text("Looking.")
    expect(page.locator(".rw-busqueda-vacia")).to_be_hidden()
    pendientes[0].fulfill(json=_pagina_fuentes(continuar=False))
    expect(page.locator(".rw-resultado")).to_have_count(3)
    expect(panel).to_have_attribute("data-fase", "fuentes")
    indices = page.locator(".rw-resultado").evaluate_all("els => els.map(e => e.style.getPropertyValue('--rw-i'))")
    assert indices == ["0", "1", "2"]
    # Otra búsqueda vuelve al centro sin borrar lo anterior; si falla, las fuentes siguen ahí.
    page.locator("#rw-input").fill("plazo")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(panel).to_have_attribute("data-fase", "inicio")
    expect(page.locator(".rw-resultado").first).to_be_hidden()
    pendientes[1].fulfill(status=503, json={})
    expect(panel).to_have_attribute("data-fase", "fuentes")
    expect(page.locator(".rw-resultado").first).to_be_visible()
    expect(page.locator("#rw-input")).to_have_value("plazo")                     # y la pregunta no se pierde
    page.close()


@pytest.mark.browser
def test_boton_borrar_limpia_el_buscador_y_solo_aparece_con_texto(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources"}))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    borrar = page.get_by_role("button", name="Borrar búsqueda")
    expect(borrar).to_be_hidden()
    page.locator("#rw-input").fill("plazo de entrega")
    expect(borrar).to_be_visible()
    borrar.click()
    expect(page.locator("#rw-input")).to_have_value("")
    expect(borrar).to_be_hidden()
    expect(page.locator("#rw-input")).to_be_focused()
    page.close()


@pytest.mark.browser
def test_resultado_muestra_el_alcance_para_distinguir_practica_i_de_ii(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"][0].update(doc_title="Reglamento de Prácticas", scope="Práctica Profesional II")
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources"}))
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("defensa oral")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    expect(page.locator(".rw-resultado").first.locator(".rw-resultado-alcance")).to_have_text("Práctica Profesional II")
    expect(page.locator(".rw-resultado-alcance")).to_have_count(1)
    page.close()


@pytest.mark.browser
def test_resultado_muestra_los_terminos_que_lo_distinguen(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"][0].update(distinctive_terms=["II", "45%", "Defensa"])
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources"}))
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("defensa oral")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    page.locator(".rw-resultado-titulo").first.click()
    expect(page.locator(".rw-resultado-datos").first).to_contain_text("Se distingue por: II · 45% · Defensa")
    assert page.locator(".rw-resultado-datos", has_text="Se distingue por").count() == 1
    page.close()


@pytest.mark.browser
def test_sin_alcance_el_nombre_es_la_seccion_propia_y_la_hoja_entera_dice_donde_esta(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"][0].update(section="CAPÍTULO IV > Artículo 14. Proceso")
    publico["fragments"][1].update(section="Productos")           # sin sección padre ni alcance: sin etiqueta
    publico["fragments"][2].update(section="A > B > C", scope="Práctica Profesional I")
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources"}))
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("proceso")
    page.get_by_role("button", name="Buscar", exact=True).click()
    tarjetas = page.locator(".rw-resultado")
    expect(tarjetas).to_have_count(3)
    # El nombre es el alcance que declara el documento o, si no hay, la sección propia; nunca se inventa.
    expect(page.locator(".rw-resultado-seccion")).to_have_text(["Artículo 14. Proceso", "Productos"])
    expect(page.locator(".rw-resultado-alcance")).to_have_text(["Práctica Profesional I"])
    # La ruta completa se lee dentro.
    expect(tarjetas.nth(2).locator(".rw-resultado-datos")).to_contain_text("Inventory · v1 › A › B › C")
    page.close()


def _abrir_busqueda(page, servidor_widget, mensajes=None):
    config = {"assistant_name": "Biblioteca", "response_mode": "ranked_sources"}
    if mensajes:
        config["assistant_messages"] = mensajes
    page.route("**/config", lambda r: r.fulfill(json=config))
    page.route("**/ask", lambda r: r.fulfill(json=_pagina_fuentes(continuar=False)))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()


@pytest.mark.browser
def test_la_ayuda_es_un_icono_en_el_encabezado_y_el_conteo_es_para_lectores_de_pantalla(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _abrir_busqueda(page, servidor_widget, {"results": ["Review the sources."]})
    ayuda = page.locator(".rw-cabecera .rw-voz-menu summary")
    expect(ayuda).to_be_visible()
    expect(ayuda).to_have_attribute("aria-label", "Ayuda")
    assert page.locator(".rw-voz .rw-voz-menu").count() == 0              # ya no hay una fila de ayuda bajo el encabezado
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    expect(page.locator(".rw-voz-texto")).to_have_text("Review the sources.", timeout=8000)
    contador = page.locator(".rw-busqueda-contador")
    expect(contador).to_have_text("3 resultados para «stock»")
    assert contador.evaluate("e => e.getBoundingClientRect().height") <= 2          # solo para lectores de pantalla
    page.close()


@pytest.mark.browser
def test_las_plantillas_ubican_el_conteo_con_count_n_y_query(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _abrir_busqueda(page, servidor_widget, {"results": ["{count} for «{query}» ({n} in all). Open one."]})
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-voz-texto")).to_have_text("3 resultados for «stock» (3 in all). Open one.", timeout=8000)
    page.close()


def _buscar_con_forma(page, servidor_widget, mensajes, forma, documentos=("Inventory", "Inventory", "Inventory"), alcances=None):
    pagina = _pagina_fuentes(continuar=False)
    for i, (fragmento, doc) in enumerate(zip(pagina["fragments"], documentos)):
        fragmento["doc_title"], fragmento["doc_id"] = doc, doc.lower()
        if alcances:
            fragmento["scope"] = alcances[i]
    if forma:
        pagina["result_shape"] = forma
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources",
                                                       "assistant_messages": mensajes}))
    page.route("**/ask", lambda r: r.fulfill(json=pagina))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)


BANCO_FORMAS = {"results": ["Standard message."], "results_variants": ["{count}. It depends on your case."],
                "results_documents": ["{count} in {n_docs} documents."]}


@pytest.mark.browser
@pytest.mark.parametrize("forma, documentos, esperado", [
    ("variants", ("Inventory",) * 3, "3 resultados. It depends on your case."),
    ("documents", ("Inventory", "Orders", "Orders"), "3 resultados in 2 documents."),
    ("neutral", ("Inventory",) * 3, "Standard message."),
    (None, ("Inventory",) * 3, "Standard message.")])
def test_el_mensaje_sigue_la_forma_de_la_pagina(navegador, servidor_widget, forma, documentos, esperado):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_forma(page, servidor_widget, BANCO_FORMAS, forma, documentos)
    expect(page.locator(".rw-voz-texto")).to_have_text(esperado, timeout=8000)
    expect(page.locator(".rw-voz")).to_have_attribute("data-category", "results")   # la categoría visible no cambia
    page.close()


@pytest.mark.browser
def test_elegir_una_hoja_la_trae_al_frente_sin_cambiar_el_orden(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667}, reduced_motion="reduce")
    _buscar_con_forma(page, servidor_widget, BANCO_FORMAS, "variants", alcances=("Práctica I", "Práctica II", "Práctica III"))
    nombres = page.locator(".rw-resultado-alcance")
    vistas = page.locator(".rw-resultado-vista")
    titulos = page.locator(".rw-resultado-titulo")
    def visibles():
        return [vistas.nth(i).is_visible() for i in range(3)]
    def de_arriba_abajo():
        return page.locator(".rw-resultado").evaluate_all(
            "es => [...es].sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)"
            ".map(e => e.querySelector('.rw-resultado-alcance').textContent)")
    assert visibles() == [True, False, False] and de_arriba_abajo() == ["Práctica I", "Práctica II", "Práctica III"]
    titulos.nth(1).focus()
    page.keyboard.press("Enter")
    assert visibles() == [False, True, False] and de_arriba_abajo() == ["Práctica II", "Práctica I", "Práctica III"]
    expect(titulos.nth(1)).to_be_focused()                                       # sin mover el foco
    titulos.nth(2).click()
    assert visibles() == [False, False, True] and de_arriba_abajo() == ["Práctica III", "Práctica I", "Práctica II"]
    expect(nombres).to_have_text(["Práctica I", "Práctica II", "Práctica III"])  # el orden del ranking, intacto
    assert page.locator(".rw-resultado").evaluate_all("es => es.map(e => e.value)") == [1, 2, 3]
    expect(page.locator(".rw-resultado").first.locator(".rw-resultado-cercana")).to_have_text("La más cercana")
    assert page.locator(".rw-resultado").evaluate_all("es => Math.max(...es.map(e => e.getBoundingClientRect().right))") <= 375
    page.close()


@pytest.mark.browser
def test_dos_hojas_con_el_mismo_nombre_muestran_ademas_su_seccion(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_forma(page, servidor_widget, BANCO_FORMAS, "variants", alcances=("Práctica I", "Práctica II", "Práctica I"))
    detalles = page.locator(".rw-resultado-detalle")
    assert [detalles.nth(i).is_visible() for i in range(3)] == [True, False, True]
    expect(detalles.first).to_have_text("Products")
    page.close()


@pytest.mark.browser
def test_con_varios_documentos_cada_hoja_dice_el_suyo(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_forma(page, servidor_widget, BANCO_FORMAS, "documents", documentos=("Inventory", "Orders", "Orders"))
    detalles = page.locator(".rw-resultado-detalle")
    expect(detalles).to_have_text(["Inventory", "Orders", "Orders"])
    assert [detalles.nth(i).is_visible() for i in range(3)] == [True] * 3
    page.close()


def _ficha(**extra):
    return {"media_id": "m1", "title": "Orientation video", "kind": "video", "url": "https://example.org/watch",
            "description": "How to enroll.", "duration": 872, "version": "2026-03", **extra}


def _buscar_con_media(page, servidor_widget, media):
    pagina = _pagina_fuentes(continuar=False)
    if media is not None:
        pagina["media"] = media
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources"}))
    page.route("**/ask", lambda r: r.fulfill(json=pagina))
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)


@pytest.mark.browser
def test_la_ficha_multimedia_va_aparte_despues_de_las_fuentes_con_texto_literal(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_media(page, servidor_widget, [_ficha(chapter_title="Enroll in courses", start_seconds=410,
                                                     chapter_description="Pick sections and confirm.")])
    bloque = page.locator(".rw-media")
    expect(bloque.locator(".rw-media-titulo")).to_have_text("También hay un video sobre esto")
    tarjeta = bloque.locator(".rw-media-tarjeta")
    expect(tarjeta).to_have_count(1)
    expect(tarjeta.locator(".rw-media-tipo")).to_have_text("Video")
    expect(tarjeta.locator(".rw-media-meta")).to_contain_text("Duración 14:32")
    expect(tarjeta.locator(".rw-media-nombre")).to_have_text("Orientation video")
    expect(tarjeta.locator(".rw-media-capitulo")).to_have_text("Enroll in courses \u00b7 Desde 6:50")
    expect(tarjeta.locator(".rw-media-descripcion")).to_have_text("Pick sections and confirm.")  # la del capítulo, literal
    expect(tarjeta.locator(".rw-media-origen")).to_have_text("Según la descripción del video")
    # después de las tres fuentes, sin tocarlas ni su orden
    ultima = page.locator(".rw-resultado").nth(2)
    assert bloque.evaluate("(m, u) => !!(u.compareDocumentPosition(m) & Node.DOCUMENT_POSITION_FOLLOWING)", ultima.element_handle())
    assert page.locator(".rw-media").evaluate("e => e.getBoundingClientRect().right") <= 375
    assert tarjeta.locator("iframe, video, audio").count() == 0
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("media", [None, []])
def test_sin_fichas_no_hay_bloque_multimedia(navegador, servidor_widget, media):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_media(page, servidor_widget, media)
    assert page.locator(".rw-media").count() == 0
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("url, segundos, esperado", [
    ("https://www.youtube.com/watch?v=abc", 90, "https://www.youtube.com/watch?v=abc&t=90s"),
    ("https://youtu.be/abc", 90, "https://youtu.be/abc?t=90s"),
    ("https://vimeo.com/123", 90, "https://vimeo.com/123#t=90s"),
    ("https://example.org/video", 90, "https://example.org/video"),
    ("https://www.youtube.com/watch?v=abc", None, "https://www.youtube.com/watch?v=abc")])
def test_el_enlace_lleva_al_minuto_solo_en_youtube_y_vimeo(navegador, servidor_widget, url, segundos, esperado):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_media(page, servidor_widget, [_ficha(url=url, start_seconds=segundos, chapter_title="Cap" if segundos else None)])
    enlace = page.locator(".rw-media-abrir")
    expect(enlace).to_have_attribute("href", esperado)
    expect(enlace).to_have_attribute("target", "_blank")
    expect(enlace).to_have_attribute("rel", "noopener noreferrer")
    expect(enlace).to_have_attribute("aria-label", "Abrir el video: Orientation video (se abre en una pestaña nueva)")
    page.close()


@pytest.mark.browser
def test_un_enlace_que_no_es_http_no_se_muestra(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_media(page, servidor_widget, [_ficha(url="javascript:alert(1)"), _ficha(media_id="m2", url="data:text/html,x")])
    assert page.locator(".rw-media").count() == 0
    page.close()


@pytest.mark.browser
def test_audio_y_mezcla_usan_su_propio_encabezado(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_media(page, servidor_widget, [_ficha(kind="audio", title="Welcome talk", duration=None, version=None)])
    expect(page.locator(".rw-media-titulo")).to_have_text("También hay un audio sobre esto")
    expect(page.locator(".rw-media-origen")).to_have_text("Según la descripción del audio")
    expect(page.locator(".rw-media-abrir")).to_have_text("Abrir el audio")
    page.close()
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_media(page, servidor_widget, [_ficha(), _ficha(media_id="m2", kind="audio", title="Talk")])
    expect(page.locator(".rw-media-titulo")).to_have_text("También hay audio y video sobre esto")
    expect(page.locator(".rw-media-tarjeta")).to_have_count(2)
    page.close()


BANCO_CORRECCION = {"results": ["Standard."], "continuation": ["Added {count}."],
                    "results_retry": ["Then maybe this. {count} now."]}


def _buscar_para_corregir(page, servidor_widget, forma="variants", banco=None, continuar=True):
    """Primera página con (o sin) forma y, si se pide, una continuación de tres fuentes más."""
    peticiones = []

    def responder(ruta):
        cuerpo = ruta.request.post_data_json
        peticiones.append(cuerpo)
        if cuerpo.get("continuation"):
            ruta.fulfill(json=_pagina_fuentes(3, False))
            return
        pagina = _pagina_fuentes(continuar=continuar)
        for fragmento, alcance in zip(pagina["fragments"], ("Práctica I", "Práctica II", "Práctica III")):
            fragmento["scope"] = alcance
        if forma:
            pagina["result_shape"] = forma
        ruta.fulfill(json=pagina)

    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources",
                                                       "assistant_messages": banco or BANCO_CORRECCION}))
    page.route("**/ask", responder)
    page.goto(servidor_widget)
    page.get_by_role("button", name="Abrir buscador de Biblioteca").click()
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    expect(page.locator(".rw-voz-texto")).to_have_text("Standard.", timeout=8000)
    return peticiones


@pytest.mark.browser
def test_elegir_otra_hoja_no_cambia_el_mensaje_ni_consulta_al_servidor(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    peticiones = _buscar_para_corregir(page, servidor_widget)
    page.locator(".rw-resultado-titulo").nth(1).click()
    page.locator(".rw-resultado-titulo").nth(0).click()
    page.wait_for_timeout(300)
    expect(page.locator(".rw-voz-texto")).to_have_text("Standard.")
    assert len(peticiones) == 1
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("forma", ["variants", None])
def test_ninguna_es_la_mia_trae_otra_pila_y_se_puede_volver_a_la_anterior(navegador, servidor_widget, forma):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    peticiones = _buscar_para_corregir(page, servidor_widget, forma=forma)
    otras = page.get_by_role("button", name="Ninguna es la mía")
    page.locator(".rw-resultado-titulo").nth(1).click()
    otras.click()
    expect(page.locator(".rw-resultado")).to_have_count(6)
    assert len(peticiones) == 2 and peticiones[1]["continuation"] == "pagina-2"
    expect(page.locator(".rw-voz-texto")).to_have_text("Then maybe this. 6 resultados now.", timeout=8000)
    hojas = page.locator(".rw-resultado")
    def visibles():
        return [hojas.nth(i).is_visible() for i in range(6)]
    assert visibles() == [False] * 3 + [True] * 3
    expect(page.locator(".rw-resultado-titulo").nth(3)).to_be_focused()
    expect(page.locator(".rw-resultado-vista").nth(3)).to_be_visible()
    expect(otras).to_have_count(0)                                               # no hay más
    page.get_by_role("button", name="Volver a las 3 anteriores").click()
    assert visibles() == [True] * 3 + [False] * 3
    expect(page.locator(".rw-resultado-vista").nth(1)).to_be_visible()           # la que se leía sigue delante
    otras.click()                                                                # avanzar no vuelve a pedirlas
    assert visibles() == [False] * 3 + [True] * 3 and len(peticiones) == 2
    page.close()


@pytest.mark.browser
def test_sin_mas_paginas_no_se_ofrecen_otras(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_para_corregir(page, servidor_widget, continuar=False)
    assert page.get_by_role("button", name="Ninguna es la mía").count() == 0
    page.close()


@pytest.mark.browser
def test_sin_mensajes_de_correccion_en_el_banco_no_se_rompe_nada(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_para_corregir(page, servidor_widget, banco={"results": ["Standard."], "continuation": ["Added {count}."]})
    page.locator(".rw-resultado .rw-resultado-titulo").nth(1).click()
    page.wait_for_timeout(300)
    expect(page.locator(".rw-voz-texto")).to_have_text("Standard.")          # sin plantilla, no dice nada
    page.get_by_role("button", name="Ninguna es la mía").click()
    expect(page.locator(".rw-voz-texto")).to_have_text("Added 6 resultados.", timeout=8000)  # cae en «continuation»
    page.close()


@pytest.mark.browser
def test_sin_mensaje_propio_para_la_forma_se_usa_el_de_siempre(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _buscar_con_forma(page, servidor_widget, {"results": ["Standard message."]}, "variants")
    expect(page.locator(".rw-voz-texto")).to_have_text("Standard message.", timeout=8000)
    page.close()


@pytest.mark.browser
def test_el_asistente_habla_arriba_sin_burbuja_y_con_lugar_para_el_avatar(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 375, "height": 667})
    _abrir_busqueda(page, servidor_widget)
    assert page.evaluate("document.querySelector('ipsis-chat').shadowRoot.querySelector('.rw-mensajes').firstChild.className") == "rw-voz"
    assert page.locator(".rw-voz-avatar").count() == 1                    # sin avatar activo está vacío y oculto
    expect(page.locator(".rw-voz-avatar")).to_be_hidden()
    page.locator("#rw-input").fill("stock")
    page.get_by_role("button", name="Buscar", exact=True).click()
    expect(page.locator(".rw-resultado")).to_have_count(3)
    expect(page.locator(".rw-voz-pregunta")).to_have_text("stock")
    assert page.locator(".rw-voz").evaluate("e => e.getBoundingClientRect().bottom") <= page.locator(".rw-resultado").first.evaluate(
        "e => e.parentNode.getBoundingClientRect().top")
    page.close()


# --- varias preguntas en un mensaje (ADR 0014) ---------------------------------------------------------------------
def _fuente_grupo(cid, rango, texto, documento="Manual del purificador", seccion="Postventa > Garantía"):
    return {"chunk_id": cid, "doc_id": "manual", "doc_title": documento, "section": seccion, "version": "1",
            "rank": rango, "offset_start": 0, "offset_end": len(texto), "text": texto, "score": 1.0,
            "match_start": 0, "match_end": len(texto), "truncated": False}


def _publico_varias(con_sin_buscar=True):
    compartida = _fuente_grupo("garantia", 1, "La garantía cubre 12 meses desde la compra del purificador.")
    g1 = [compartida, _fuente_grupo("garantia-2", 2, "La garantía no cubre el desgaste normal del filtro.")]
    g2 = [_fuente_grupo("precios", 1, "Purificador P1: $120.000. Purificador P2: $180.000.", seccion="Precios"),
          dict(compartida, rank=2, question_index=2)]
    for f in g1:
        f["question_index"] = 1
    for f in g2[:1]:
        f["question_index"] = 2
    grupos = [
        {"index": 1, "question": "¿Cuánto dura la garantía?", "status": "related", "fragments": g1,
         "has_more": True, "continuation": "cursor-1"},
        {"index": 2, "question": "¿Cuánto cuesta el purificador P1?", "status": "related", "fragments": g2,
         "has_more": False},
        {"index": 3, "question": "¿Quién fabrica el repuesto de la bomba de agua?", "status": "no_answer",
         "fragments": [], "has_more": False},
    ]
    publico = {"status": "related", "response_mode": "ranked_sources", "answer": "Entendí 3 preguntas.",
               "answer_blocks": [{"type": "message", "text": "Entendí 3 preguntas."}],
               "fragments": g1 + g2, "has_more": False, "question_groups": grupos}
    if con_sin_buscar:
        publico["unsearched_questions"] = ["¿Dónde queda la sucursal?"]
    return publico


def _abrir_busqueda_varias(page, base, pregunta="¿Cuánto dura la garantía? ¿Cuánto cuesta el P1? ¿Quién fabrica la bomba?"):
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Manual", "response_mode": "ranked_sources",
               "preset": "search", "text_align": "start"}))
    page.goto(base)
    page.get_by_role("button", name="Abrir buscador de Manual").click()
    page.locator("#rw-input").fill(pregunta)
    page.get_by_role("button", name="Buscar", exact=True).click()


@pytest.mark.browser
@pytest.mark.parametrize("ancho", [375, 900])
def test_varias_preguntas_se_muestran_en_grupos_con_indice_y_sin_desborde(navegador, servidor_widget, tmp_path, ancho):
    page = navegador.new_page(viewport={"width": ancho, "height": 1500 if ancho == 375 else 800})
    page.route("**/ask", lambda r: r.fulfill(json=_publico_varias()))
    _abrir_busqueda_varias(page, servidor_widget)
    grupos = page.locator(".rw-grupo")
    expect(grupos).to_have_count(3)
    # Cada pregunta es un título de nivel 4 con su número, y su lista numera desde 1.
    expect(page.get_by_role("heading", name=re.compile("¿Cuánto dura la garantía"), level=4)).to_be_visible()
    expect(grupos.nth(0).locator(".rw-resultado")).to_have_count(2)
    expect(grupos.nth(1).locator(".rw-resultado")).to_have_count(2)
    expect(grupos.nth(2).locator(".rw-resultado")).to_have_count(0)
    expect(grupos.nth(2).locator(".rw-busqueda-ayuda")).to_contain_text("No encontré fuentes para esta pregunta")
    # Una misma fuente es la mejor de dos preguntas: aparece en las dos.
    assert page.locator(".rw-resultado-vista", has_text="La garantía cubre 12 meses").count() == 2
    expect(page.get_by_role("button", name="Ninguna es la mía (¿Cuánto dura la garantía?)")).to_have_count(1)
    expect(page.get_by_role("button", name=re.compile("Ninguna es la mía"))).to_have_count(1)     # solo donde hay más
    # Una abierta por grupo: abrir en uno no cierra las del otro.
    page.locator(".rw-grupo").nth(0).locator(".rw-resultado-titulo").nth(1).click()
    abiertas = page.locator(".rw-resultado-titulo").evaluate_all("es => es.map(e => e.getAttribute('aria-expanded'))")
    assert abiertas == ["false", "true", "true", "false"]
    # Índice: un botón por pregunta; la sin fuentes se ve apagada y lo dice a los lectores de pantalla.
    indice = page.get_by_role("navigation", name="Tus preguntas")
    expect(indice.get_by_role("button")).to_have_count(3)
    expect(indice.locator("button").nth(2)).to_have_attribute("data-vacio", "si")
    expect(indice.locator("button").nth(0)).to_have_attribute("aria-current", "true")
    # Los ids de los contextos no se repiten entre grupos.
    ids = page.locator(".rw-resultado-cuerpo").evaluate_all("els => els.map(e => e.id)")
    assert len(ids) == len(set(ids)) == 4
    # Las no buscadas se ofrecen como botón.
    expect(page.locator(".rw-sin-buscar")).to_contain_text("Solo busqué las primeras 3 preguntas")
    expect(page.locator(".rw-sin-buscar button")).to_have_text("¿Dónde queda la sucursal?")
    page.wait_for_timeout(700)  # la hoja elegida termina de pasar al frente
    assert page.evaluate("""() => { const r = document.querySelector('ipsis-chat').shadowRoot.querySelector('.rw-mensajes');
        return r.scrollWidth <= r.clientWidth + 1; }""")
    expect(grupos.nth(0).locator(".rw-resultado").nth(1)).to_be_visible()
    page.wait_for_timeout(1200)  # las tarjetas entran con una animación escalonada
    page.screenshot(path=str(tmp_path / f"varias-{ancho}.png"))
    # El índice lleva a la pregunta y deja el foco en su título.
    indice.locator("button").nth(1).click()
    expect(page.locator(".rw-grupo-pregunta").nth(1)).to_be_focused()
    page.close()


@pytest.mark.browser
def test_varias_preguntas_pedir_otras_amplia_solo_su_pila_y_las_no_buscadas_se_buscan_solas(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 420, "height": 800})
    peticiones = []

    def responder(ruta):
        cuerpo = ruta.request.post_data_json
        peticiones.append(cuerpo)
        if cuerpo.get("continuation") == "cursor-1":
            extra = _fuente_grupo("garantia-3", 3, "La garantía se anula si se abre el equipo.")
            ruta.fulfill(json={"status": "related", "response_mode": "ranked_sources", "fragments": [extra],
                               "has_more": False})
        elif cuerpo["question"] == "¿Dónde queda la sucursal?":
            ruta.fulfill(json={"status": "no_answer", "response_mode": "ranked_sources", "fragments": [],
                               "has_more": False})
        else:
            ruta.fulfill(json=_publico_varias())

    page.route("**/ask", responder)
    _abrir_busqueda_varias(page, servidor_widget)
    grupos = page.locator(".rw-grupo")
    page.get_by_role("button", name=re.compile("Ninguna es la mía")).click()
    expect(grupos.nth(0).locator(".rw-resultado")).to_have_count(3)
    expect(grupos.nth(1).locator(".rw-resultado")).to_have_count(2)
    # Para el servicio es una continuación ordinaria: el texto del grupo y el cursor del grupo.
    assert peticiones[-1]["question"] == "¿Cuánto dura la garantía?" and peticiones[-1]["continuation"] == "cursor-1"
    expect(grupos.nth(0).locator(".rw-busqueda-ayuda")).to_have_text("No hay más resultados para esta pregunta.")
    expect(grupos.nth(0).get_by_role("button", name=re.compile("Ninguna es"))).to_have_count(0)
    page.locator(".rw-sin-buscar button").click()
    expect(page.locator(".rw-voz-pregunta")).to_have_text("¿Dónde queda la sucursal?")
    assert peticiones[-1]["question"] == "¿Dónde queda la sucursal?" and not peticiones[-1].get("continuation")
    page.close()


@pytest.mark.browser
def test_una_sola_pregunta_no_cambia_su_presentacion(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 420, "height": 800})
    page.route("**/ask", lambda r: r.fulfill(json=_pagina_fuentes(0, True)))
    _abrir_busqueda_varias(page, servidor_widget, "stock")
    expect(page.locator(".rw-resultado")).to_have_count(3)
    assert page.locator(".rw-grupo").count() == 0 and page.locator(".rw-indice").count() == 0
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("ancho", [390, 1280])
def test_una_hoja_abierta_y_las_demas_asoman_detras(navegador, servidor_widget, ancho):
    page = navegador.new_page(viewport={"width": ancho, "height": 844}, reduced_motion="reduce")
    publico = _pagina_fuentes(continuar=False)
    for f in publico["fragments"]:
        f.update(section="Capítulo IV > Artículo 14. Evaluación")
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    _abrir_busqueda_varias(page, servidor_widget, "stock")
    titulos = page.locator(".rw-resultado-titulo")
    expect(titulos).to_have_count(3)
    assert titulos.evaluate_all("es => es.map(e => e.getAttribute('aria-expanded'))") == ["true", "false", "false"]
    for i in (1, 2):
        caja = titulos.nth(i).bounding_box()
        # Poco alto y fácil de tocar; al costado (escritorio) el nombre puede ocupar una línea más.
        assert 44 <= caja["height"] <= (60 if ancho < 900 else 72)
    # El pasaje va primero, y el botón controla el cuerpo que abre.
    assert page.locator(".rw-resultado-cuerpo").first.evaluate("e => [...e.children].map(x => x.classList[0] || x.localName)") == [
        "rw-resultado-vista", "rw-resultado-entera"]
    assert titulos.nth(1).get_attribute("aria-controls") == page.locator(".rw-resultado-cuerpo").nth(1).get_attribute("id")
    # Se dice que la primera es la más cercana, no que sea la respuesta; ninguna otra lo lleva.
    expect(page.locator(".rw-resultado-cercana")).to_have_text(["La más cercana"])
    titulos.nth(1).focus()
    page.keyboard.press("Space")
    assert titulos.evaluate_all("es => es.map(e => e.getAttribute('aria-expanded'))") == ["false", "true", "false"]
    page.keyboard.press("Space")                                                 # siempre queda una a la vista
    assert titulos.evaluate_all("es => es.map(e => e.getAttribute('aria-expanded'))") == ["false", "true", "false"]
    page.close()


@pytest.mark.browser
def test_una_sola_fuente_no_se_marca_como_la_mas_cercana(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 390, "height": 844})
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"] = publico["fragments"][:1]
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    _abrir_busqueda_varias(page, servidor_widget, "stock")
    expect(page.locator(".rw-resultado-vista")).to_be_visible()
    assert page.locator(".rw-resultado-cercana").count() == 0
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("largo, inicio, esperado", [
    (True, 1000 + 602, "… 😊 La defensa dura 45 minutos."),       # no cabe entera: empieza donde coincidió
    (True, None, "Relleno. Relleno."),                                # sin el dato, como siempre
    (True, 99999, "Relleno. Relleno."),                               # un valor imposible no deja la tarjeta vacía
    (False, 1000 + 9, "Relleno. 😊 La defensa")])                      # cabe entera: se muestra entera
def test_el_extracto_empieza_en_el_trozo_que_coincidio(navegador, servidor_widget, largo, inicio, esperado):
    page = navegador.new_page(viewport={"width": 390, "height": 844})
    fuente = ("Relleno. " * 66 + "Fin.\n\n\n\n" if largo else "Relleno. ") + "😊 La defensa dura 45 minutos."
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"][0].update(text=fuente, offset_start=1000, offset_end=1000 + len(fuente), match_start=1000,
                                   match_end=1000 + len(fuente), excerpt_start=inicio)
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    _abrir_busqueda_varias(page, servidor_widget, "defensa")
    vista = page.locator(".rw-resultado-vista").first
    expect(vista).to_be_visible()
    assert vista.inner_text().startswith(esperado)
    page.locator(".rw-resultado-titulo").first.click()
    expect(page.locator(".rw-resultado-contexto").first).to_have_text(fuente)       # el contexto sigue completo
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("largo", [500, 501])
def test_el_extracto_muestra_hasta_500_caracteres(navegador, servidor_widget, largo):
    page = navegador.new_page(viewport={"width": 390, "height": 844})
    fuente = ("Relleno " * 70)[:largo - 1] + "Z"
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"][0].update(text=fuente, offset_start=0, offset_end=largo, match_start=0, match_end=largo,
                                   excerpt_start=8)
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    _abrir_busqueda_varias(page, servidor_widget, "relleno")
    # Con 500 cabe entero; con 501 empieza en el trozo y llega al final.
    esperado = fuente if largo == 500 else "… " + fuente[8:]
    expect(page.locator(".rw-resultado-vista").first).to_have_text(esperado)
    page.close()


def _tabla_en(partes, filas, base=0):
    """Una fuente «antes + tabla + después» con su bloque de tabla, como la publica la API."""
    antes, despues = partes
    texto, celdas = antes, []
    for i, fila in enumerate(filas):
        suyas = []
        for j, valor in enumerate(fila):
            texto += " | " if j else "\n" if i else ""
            suyas.append({"column": j, "column_span": 1, "row_span": 1, "text": valor, "offset_start": base + len(texto),
                          "offset_end": base + len(texto) + len(valor)})
            texto += valor
        celdas.append({"header": i == 0, "cells": suyas})
    fin = len(texto)
    tabla = {"kind": "table", "offset_start": base + len(antes), "offset_end": base + fin, "text": texto[len(antes):],
             "columns": len(filas[0]), "rows": celdas}
    texto += despues
    return {"text": texto, "offset_start": base, "offset_end": base + len(texto), "match_start": base,
            "match_end": base + len(texto), "source_blocks": [tabla]}


@pytest.mark.browser
@pytest.mark.parametrize("donde, filas, antes", [
    ("Plazo 3", ["Plazo 1", "Plazo 2", "Plazo 3", "Plazo 4"], False),      # empieza en la tabla: entera, con sus columnas
    ("Los plazos", ["Plazo 1", "Plazo 2", "Plazo 3", "Plazo 4"], True)])   # empieza antes y la alcanza: hasta su final
def test_la_tarjeta_no_corta_una_tabla_corta(navegador, servidor_widget, donde, filas, antes):
    page = navegador.new_page(viewport={"width": 390, "height": 844})
    datos = _tabla_en(("Relleno. " * 60 + "\n\nLos plazos son estos:\n\n", "\n\nDespués sigue otra cosa. " + "Más texto. " * 60),
                      [("Trámite", "Días"), *((n, f"{i + 1}0 días") for i, n in enumerate(filas))], base=1000)
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"][0].update(datos, excerpt_start=1000 + datos["text"].index(donde))
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    _abrir_busqueda_varias(page, servidor_widget, "plazos")
    vista = page.locator(".rw-resultado-vista").first
    expect(vista.locator("th")).to_have_text(["Trámite", "Días"])
    expect(vista.locator("tbody tr")).to_have_count(5)
    assert vista.inner_text().startswith("… Los plazos son estos:") is antes
    page.close()


@pytest.mark.browser
def test_de_una_tabla_larga_se_ven_las_columnas_y_las_filas_que_coincidieron(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 390, "height": 844})
    datos = _tabla_en(("", ""), [("Cuenta", "2023", "2022"), *((f"Cuenta número {i:03}", f"{i}.100", f"{i}.200") for i in range(90))], base=40)
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"][0].update(datos, excerpt_start=40 + datos["text"].index("Cuenta número 050"))
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    _abrir_busqueda_varias(page, servidor_widget, "cuenta 050")
    vista = page.locator(".rw-resultado-vista").first
    expect(vista.locator("th")).to_have_text(["Cuenta", "2023", "2022"])
    expect(vista.locator("tbody tr").nth(1).locator("td").first).to_have_text("Cuenta número 050")
    assert 10 <= vista.locator("tbody tr").count() <= 25
    assert vista.locator(".rw-tabla-scroll").evaluate("e => e.scrollWidth <= e.clientWidth")     # las cifras caben en el móvil
    assert vista.inner_text().rstrip().endswith("…")
    page.locator(".rw-resultado-titulo").first.click()
    expect(page.locator(".rw-resultado-contexto").first.locator("tbody tr")).to_have_count(91)   # el contexto sigue completo
    page.close()


@pytest.mark.browser
def test_una_tabla_ancha_se_desplaza_dentro_de_su_marco(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 390, "height": 844})
    texto = "Un texto que no es una cifra"
    publico = _pagina_fuentes(continuar=False)
    publico["fragments"][0].update(_tabla_en(("", ""), [tuple(f"Columna {i}" for i in range(6)), (texto,) * 6, (texto,) * 6]))
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    _abrir_busqueda_varias(page, servidor_widget, "texto")
    marco = page.locator(".rw-resultado-vista .rw-tabla-scroll").first
    assert marco.evaluate("e => e.scrollWidth > e.clientWidth && e.getBoundingClientRect().right <= innerWidth")
    assert min(marco.locator("td").evaluate_all("c => c.map(e => e.offsetWidth)")) >= 120      # legible, no una letra por renglón
    page.close()


# --- por qué apareció y el toque que abre la hoja (ADR 0021) ---------------------------------
def _explicada(**campos):
    publico = _pagina_fuentes(continuar=False)
    texto = "El envío del plan de trabajo se hace con cuatro semanas de anticipación, según el convenio."
    publico["fragments"][0].update(text=texto, offset_start=0, offset_end=len(texto), match_start=0, match_end=len(texto) - 20,
        matched_terms=[{"term": "mandar", "forms": ["envío"]}, {"term": "anticipacion", "forms": ["anticipación"]}],
        missing_terms=["online"], **campos)
    return publico


@pytest.mark.browser
@pytest.mark.parametrize("ancho", [320, 390, 1280])
def test_la_hoja_abierta_dice_por_que_aparecio_en_un_renglon(navegador, servidor_widget, ancho):
    page = navegador.new_page(viewport={"width": ancho, "height": 844}, reduced_motion="reduce")
    page.route("**/ask", lambda r: r.fulfill(json=_explicada()))
    _abrir_busqueda_varias(page, servidor_widget, "con cuanta anticipacion mando el plan online")
    porque = page.locator(".rw-porque")
    expect(porque).to_have_count(1)                                               # sin datos del motor no hay renglón
    expect(porque).to_have_text("Coincide en: envío, anticipaciónNo menciona: online")
    assert porque.evaluate("e => e.offsetHeight < 24 && e.scrollWidth <= e.clientWidth + 1")
    falta = porque.locator("span").last
    assert falta.evaluate("e => e.scrollWidth <= e.clientWidth + 1")              # lo que no menciona nunca se recorta
    # Se subraya lo que coincidió, sinónimos incluidos; no «con» ni el comienzo de «convenio».
    expect(page.locator(".rw-resultado-vista").first.locator("strong")).to_have_text(["envío", "anticipación"])
    page.close()


@pytest.mark.browser
def test_un_toque_en_cualquier_parte_de_la_hoja_la_abre_y_seleccionar_texto_no(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 390, "height": 844}, reduced_motion="reduce")
    page.route("**/ask", lambda r: r.fulfill(json=_explicada()))
    _abrir_busqueda_varias(page, servidor_widget, "plan")
    hoja, vista = page.locator(".rw-resultado").first, page.locator(".rw-resultado-vista").first
    titulo = hoja.get_by_role("button")
    expect(titulo).to_have_accessible_name(re.compile("Leer contexto completo$"))
    caja = vista.bounding_box()
    for (x, y), (x2, y2) in (((10, 12), (160, 12)), ((60, 12), (30, 42))):
        page.mouse.move(caja["x"] + x, caja["y"] + y)
        page.mouse.down()
        page.mouse.move(caja["x"] + x2, caja["y"] + y2)
        page.mouse.up()
        expect(vista).to_be_visible()                                             # arrastró para copiar: no es un toque
    vista.click()
    expect(hoja.locator(".rw-resultado-contexto")).to_be_visible()
    expect(vista).to_be_hidden()                                                  # la sección entera, sin repetir el pasaje
    expect(hoja.locator(".rw-resultado-contexto mark strong")).to_have_text(["envío", "anticipación"])
    hoja.locator(".rw-resultado-contexto").click()                                # leyéndola, un toque no la cierra
    expect(titulo).to_have_accessible_name(re.compile("Cerrar contexto$"))
    titulo.press("Enter")
    expect(vista).to_be_visible()
    page.close()


@pytest.mark.browser
def test_si_las_fuentes_son_de_varios_documentos_se_nombran_aunque_la_api_no_lo_diga(navegador, servidor_widget):
    page = navegador.new_page(viewport={"width": 390, "height": 844})
    publico = _pagina_fuentes(continuar=False)
    for i, f in enumerate(publico["fragments"]):
        f.update(doc_id=f"d{i}", doc_title=f"Manual {i}", section=f"Parte {i}")
    page.route("**/ask", lambda r: r.fulfill(json=publico))
    _abrir_busqueda_varias(page, servidor_widget, "stock")
    for i in range(3):
        expect(page.locator(".rw-resultado-detalle").nth(i)).to_be_visible()
        expect(page.locator(".rw-resultado-detalle").nth(i)).to_have_text(f"Manual {i}")
    page.close()
