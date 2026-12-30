"""Las imágenes de los documentos en el widget: en su lugar del texto, con su pie, y sin cambiar las fuentes (ADR 0016)."""
from __future__ import annotations

import base64
import re
from pathlib import Path

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

from ipsis.aplicacion.proyecto import interfaz_del_idioma  # noqa: E402
from tests.ingesta.test_imagenes import dibujo  # noqa: E402
from tests.integracion.test_widget_browser import navegador, servidor_widget  # noqa: E402, F401

READER = Path(__file__).resolve().parents[2] / "ipsis/servicio/estaticos/reader.js"
MARCA = "![Panel trasero](panel.png)"
TEXTO = f"Conecte el cable azul 😊 al puerto uno.\n\n{MARCA}\n\nFigura 2. Panel del equipo.\n\nLuego encienda el equipo."
PIXEL = dibujo(tamano=(150, 100))


def _imagen(ident, inicio, fin=None, **campos):
    return {"image_id": ident, "offset_start": inicio, "offset_end": inicio if fin is None else fin, "width": 600, "height": 400,
            "alt": None, "caption": None, "page": None, **campos}


PANEL = _imagen("panel", TEXTO.index("!["), TEXTO.index("![") + len(MARCA), alt="Panel trasero", caption="Figura 2. Panel del equipo.")


def _fuente(texto=TEXTO, imagenes=(PANEL,), **campos):
    f = {"chunk_id": "u", "doc_id": "g", "doc_title": "Guía", "section": "Guía > Conexión", "version": "1", "rank": 1,
         "offset_start": 0, "offset_end": len(texto), "text": texto, "match_start": 0, "match_end": len(texto), **campos}
    if imagenes:
        f["images"] = list(imagenes)
    return f


def _abrir(navegador, base, *fuentes, falla=False, ancho=390, alto=780, lectura=False):  # noqa: F811
    page, pedidos = navegador.new_page(viewport={"width": ancho, "height": alto}, reduced_motion="reduce"), []
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Guía", "response_mode": "ranked_sources",
               "document_reading": lectura, "interface": interfaz_del_idioma("es")}))
    page.route("**/ask", lambda r: r.fulfill(json={"status": "related", "response_mode": "ranked_sources", "fragments": list(fuentes)}))
    page.route("**/reader.js", lambda r: r.fulfill(body=READER.read_text(encoding="utf-8"), content_type="text/javascript"))

    def imagen(r):
        pedidos.append(r.request.url.rsplit("/", 1)[-1])
        r.fulfill(status=404, json={}) if falla else r.fulfill(body=PIXEL, content_type="image/webp")

    page.route("**/document/image/*", imagen)
    page.goto(base)
    page.locator(".rw-boton").click()
    page.locator("#rw-input").fill("cable azul")
    page.locator(".rw-enviar").click()
    expect(page.locator(".rw-resultado")).to_have_count(len(fuentes))
    return page, pedidos


@pytest.mark.browser
@pytest.mark.parametrize("ancho", [390, 1280])
def test_la_imagen_ocupa_el_lugar_de_su_marca_y_no_repite_el_pie(navegador, servidor_widget, ancho):  # noqa: F811
    page, pedidos = _abrir(navegador, servidor_widget, _fuente(), _fuente(chunk_id="v", rank=2, section="Guía > Otra"), ancho=ancho)
    vista = page.locator(".rw-resultado[data-abierta] .rw-resultado-vista")
    imagen = vista.get_by_role("img", name="Panel trasero", include_hidden=True)
    expect(imagen).to_have_attribute("src", "data:image/webp;base64," + base64.b64encode(PIXEL).decode())
    assert pedidos == ["panel"]                                               # la de la hoja cerrada no se pide
    contenido = vista.inner_text()
    assert "![" not in contenido and contenido.count("Figura 2. Panel del equipo.") == 1
    assert contenido.index("puerto uno.") < contenido.index("Figura 2") < contenido.index("Luego encienda")
    arriba, abajo = vista.locator("p").first.bounding_box(), vista.locator("p").nth(1).bounding_box()
    caja = imagen.bounding_box()
    assert arriba["y"] < caja["y"] < abajo["y"] and caja["height"] <= 181
    assert page.locator(".rw-mensajes").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    page.close()


@pytest.mark.browser
def test_se_amplia_con_el_teclado_y_escape_cierra_solo_la_imagen(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, _fuente())
    boton = page.get_by_role("button", name="Panel trasero. Ampliar")
    expect(boton).to_be_enabled()
    boton.focus()
    page.keyboard.press("Enter")
    visor = page.get_by_role("dialog", name="Panel trasero")
    expect(visor).to_be_visible()
    expect(visor.locator("p")).to_have_text("Figura 2. Panel del equipo.")
    expect(visor.get_by_role("button", name="Cerrar imagen")).to_be_focused()
    page.keyboard.press("Escape")
    expect(visor).to_have_count(0)
    expect(page.locator(".rw-panel")).to_be_visible()
    expect(boton).to_be_focused()
    page.close()


@pytest.mark.browser
def test_una_imagen_lejos_del_extracto_se_muestra_igual_y_las_demas_se_anuncian(navegador, servidor_widget):  # noqa: F811
    largo = "Conecte el cable azul. " + "Relleno de la sección. " * 60
    lejos = [_imagen("una", 900, caption="Figura 7. La más cercana."), _imagen("otra", 1200), _imagen("final", len(largo))]
    page, pedidos = _abrir(navegador, servidor_widget, _fuente(largo, lejos))
    vista = page.locator(".rw-resultado-vista")
    expect(vista.locator("figcaption")).to_have_text("Figura 7. La más cercana.")  # lejos de su texto: necesita su pie
    expect(vista.locator("img")).to_have_count(1)
    assert vista.locator("img").get_attribute("alt") == "Imagen del documento"     # nadie la describió: no se inventa
    page.get_by_role("button", name="Ver 2 imágenes más").click()
    contexto = page.locator(".rw-resultado-contexto")
    expect(contexto.locator("img")).to_have_count(3)
    contexto.locator("img").last.scroll_into_view_if_needed()
    expect(contexto.locator("img").last).to_have_attribute("src", re.compile("^data:"))
    assert pedidos.count("una") == 1                                             # se ve dos veces, se pide una
    page.close()


@pytest.mark.browser
def test_las_imagenes_de_una_tabla_van_en_su_celda(navegador, servidor_widget):  # noqa: F811
    celdas = ["Señal", "Significado", "Alto", "Detenerse"]
    texto = "Señal | Significado\nAlto | Detenerse"
    filas = [{"header": f == 0, "cells": [{"column": c, "column_span": 1, "row_span": 1, "text": celdas[2 * f + c],
              "offset_start": texto.index(celdas[2 * f + c]), "offset_end": texto.index(celdas[2 * f + c]) + len(celdas[2 * f + c])}
             for c in range(2)]} for f in range(2)]
    tabla = {"kind": "table", "text": texto, "offset_start": 0, "offset_end": len(texto), "columns": 2, "rows": filas}
    fin = texto.index("Alto") + 4
    page, _ = _abrir(navegador, servidor_widget, _fuente(texto, [_imagen("alto", fin)], source_blocks=[tabla]))
    celda = page.locator(".rw-resultado-vista td").first
    expect(celda.locator("img")).to_have_count(1)
    expect(page.locator(".rw-resultado-vista img")).to_have_count(1)
    assert celda.inner_text().strip() == "Alto"
    page.close()


@pytest.mark.browser
def test_si_no_carga_lo_dice_y_el_texto_sigue(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, _fuente(), falla=True)
    expect(page.locator(".rw-resultado-vista .rw-figura")).to_have_text("No se pudo cargar la imagen.")
    expect(page.locator(".rw-resultado-vista")).to_contain_text("Luego encienda el equipo.")
    page.close()


@pytest.mark.browser
def test_sin_imagenes_la_hoja_es_la_de_siempre(navegador, servidor_widget):  # noqa: F811
    page, pedidos = _abrir(navegador, servidor_widget, _fuente(imagenes=()))
    expect(page.locator(".rw-resultado-vista")).to_contain_text(MARCA)
    assert page.locator(".rw-figura").count() == 0 and pedidos == []
    page.close()


@pytest.mark.browser
def test_al_leer_el_documento_la_busqueda_no_se_pierde_por_las_imagenes(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, _fuente(), lectura=True)
    page.route("**/document/read", lambda r: r.fulfill(json={"section": "Conexión", "offset_start": 0, "offset_end": len(TEXTO),
               "text": TEXTO, "source_blocks": [], "images": [PANEL], "previous": None, "next": None}))
    lugares = [i for i in range(len(TEXTO)) if TEXTO.startswith("Panel", i)]
    page.route("**/document/find", lambda r: r.fulfill(json={"terms": ["panel"], "total": len(lugares), "matches": [
               {"offset_start": i, "offset_end": i + 5} for i in lugares]}))
    page.locator(".rw-resultado summary").first.click()
    expect(page.locator(".rw-lector .rw-figura img")).to_have_count(1)
    entrada = page.locator("#rw-input")
    entrada.fill("panel")
    entrada.press("Enter")
    aviso = page.locator(".rw-lector-aviso")
    expect(aviso).to_contain_text("1 de 2")                                      # está en la descripción de la imagen
    expect(page.locator(".rw-lector-hallado")).to_have_count(0)
    expect(page.locator(".rw-lector .rw-figura")).to_be_in_viewport()
    entrada.press("Enter")
    expect(aviso).to_contain_text("2 de 2")
    assert "Figura 2" in page.locator(".rw-lector-hallado").evaluate("e => e.parentNode.textContent")
    page.close()


ROTULOS = "Solicitud\n¿Cumple?\n\nSí No\n\nFirma"
FLUJO = f"El comité revisa la solicitud.\n\n{ROTULOS}\n\nFigura 1. Proceso.\n\nEl plazo es de diez días."


def _dibujo(ident="flujo", inicio=FLUJO.index(ROTULOS), fin=FLUJO.index(ROTULOS) + len(ROTULOS), **campos):
    return _imagen(ident, inicio, fin, labels=" ".join(FLUJO[inicio:fin].split()) or None, caption="Figura 1. Proceso.", page=2, **campos)


@pytest.mark.browser
@pytest.mark.parametrize("con_bloques", [False, True])
def test_los_rotulos_de_un_dibujo_se_leen_en_el_y_no_sueltos(navegador, servidor_widget, con_bloques):  # noqa: F811
    bloques, cursor = [], 0
    for parrafo in FLUJO.split("\n\n"):
        inicio = FLUJO.index(parrafo, cursor)
        cursor = inicio + len(parrafo)
        bloques.append({"kind": "paragraph", "text": parrafo, "offset_start": inicio, "offset_end": cursor})
    page, _ = _abrir(navegador, servidor_widget, _fuente(FLUJO, [_dibujo()], **({"source_blocks": bloques} if con_bloques else {})))
    # El extracto y el contexto completo.
    page.locator(".rw-resultado summary").click()
    for zona in (page.locator(".rw-resultado-vista"), page.locator(".rw-resultado details .rw-documento")):
        expect(zona.locator("img[src]")).to_have_attribute("alt", "Solicitud ¿Cumple? Sí No Firma")
        contenido = zona.inner_text()
        assert "Cumple" not in contenido and "Firma" not in contenido
        assert [contenido.count(x) for x in ("El comité revisa", "Figura 1. Proceso.", "El plazo es de")] == [1, 1, 1]
    page.close()


@pytest.mark.browser
def test_si_el_dibujo_no_carga_sus_rotulos_vuelven_como_texto(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, _fuente(FLUJO, [_dibujo()]), falla=True)
    expect(page.locator(".rw-resultado-vista")).to_contain_text("No se pudo cargar la imagen. Solicitud ¿Cumple? Sí No Firma")
    page.close()


@pytest.mark.browser
def test_dos_figuras_en_el_mismo_lugar_se_muestran_las_dos(navegador, servidor_widget):  # noqa: F811
    fin = FLUJO.index(ROTULOS) + len(ROTULOS)
    page, _ = _abrir(navegador, servidor_widget, _fuente(FLUJO, [_dibujo(), _dibujo("otra", fin, fin)]))
    expect(page.locator(".rw-resultado-vista .rw-figura")).to_have_count(2)
    page.close()
