"""Los casos de una misma fuente en el widget: cada uno en su párrafo y con su nombre en negrita, sin agregar texto (ADR 0010)."""
from __future__ import annotations

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

from ipsis.consulta.v2.casos import casos_a_la_vista, casos_de  # noqa: E402
from ipsis.lenguaje.paquete import cargar_paquete  # noqa: E402
from tests.integracion.test_widget_browser import navegador, servidor_widget  # noqa: E402, F401
from tests.integracion.test_widget_imagenes import _abrir, _fuente, _imagen  # noqa: E402

CORTO = ("La práctica industrial 😊 deberá realizarse de forma presencial.\n"
         "La práctica profesional deberá realizarse de forma presencial, con un 20% remoto.")
LARGO = "\n".join(f"La práctica {n} deberá durar {'ocho semanas seguidas ' * 20}en la empresa." for n in ("industrial", "profesional"))
BASE = 40


def _con_casos(texto, visible=500, **campos):
    """La fuente tal como la envía la API, con los casos que calcula el motor."""
    casos = casos_a_la_vista(texto, casos_de(texto, cargar_paquete("es"))[0].casos, (0, min(visible, len(texto))))
    return _fuente(texto, (), offset_start=BASE, offset_end=BASE + len(texto), match_start=BASE, match_end=BASE + len(texto),
                   cases=[{k: v + BASE for k, v in c.items()} for c in casos], **campos)


@pytest.mark.browser
@pytest.mark.parametrize("ancho", [390, 1280])
def test_cada_caso_va_en_su_parrafo_con_su_nombre_en_negrita(navegador, servidor_widget, ancho):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, _con_casos(CORTO), ancho=ancho)
    vista, casos = page.locator(".rw-resultado-vista"), page.locator(".rw-resultado-vista .rw-caso")
    expect(casos).to_have_count(2)
    expect(vista.locator("b")).to_have_text(["práctica industrial", "práctica profesional"])
    assert [t.strip() for t in casos.all_inner_texts()] == CORTO.split("\n")        # literal, sin «…» porque caben
    peso = vista.locator("b").first.evaluate("e => [getComputedStyle(e).fontWeight, getComputedStyle(e.parentNode).fontWeight].map(Number)")
    assert peso[0] > peso[1]
    uno, dos = casos.nth(0).bounding_box(), casos.nth(1).bounding_box()
    assert 8 <= dos["y"] - uno["y"] - uno["height"] <= 24
    assert page.locator(".rw-mensajes").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    page.close()


@pytest.mark.browser
def test_si_no_caben_se_ve_como_empieza_cada_uno(navegador, servidor_widget):  # noqa: F811
    fuente = _con_casos(LARGO)
    page, _ = _abrir(navegador, servidor_widget, fuente)
    vistos = [t.strip() for t in page.locator(".rw-resultado-vista .rw-caso").all_inner_texts()]
    assert vistos == [LARGO[c["offset_start"] - BASE:c["excerpt_end"] - BASE] + "…" for c in fuente["cases"]]
    assert all(t.startswith(f"La práctica {n}") for t, n in zip(vistos, ("industrial", "profesional")))
    page.close()


@pytest.mark.browser
def test_tocar_un_caso_abre_el_documento_en_ese_caso(navegador, servidor_widget):  # noqa: F811
    fuente = _con_casos(LARGO)
    page, _ = _abrir(navegador, servidor_widget, fuente, lectura=True)
    page.route("**/document/read", lambda r: r.fulfill(json={"section": "Conexión", "offset_start": BASE, "offset_end": BASE + len(LARGO),
               "text": LARGO, "source_blocks": [], "previous": None, "next": None}))
    page.locator(".rw-caso").nth(1).click(position={"x": 30, "y": 10})
    marcado = page.locator(".rw-lector mark")
    expect(marcado.first).to_be_visible()
    assert "".join(marcado.all_inner_texts()).strip() == LARGO.split("\n")[1]       # el caso entero, no solo lo que se veía
    page.close()


@pytest.mark.browser
def test_en_una_tabla_solo_se_marca_el_nombre(navegador, servidor_widget):  # noqa: F811
    filas = [["Curso", "Créditos"], ["Práctica profesional I se inscribe en cuarto", "7"],
             ["Práctica profesional II se inscribe en quinto", "9"]]
    texto = "\n".join(" | ".join(f) for f in filas)

    def celda(f, c):
        inicio = texto.index(filas[f][0]) + (len(filas[f][0]) + 3 if c else 0)
        return {"column": c, "column_span": 1, "row_span": 1, "text": filas[f][c], "offset_start": BASE + inicio,
                "offset_end": BASE + inicio + len(filas[f][c])}

    tabla = {"kind": "table", "text": texto, "offset_start": BASE, "offset_end": BASE + len(texto), "columns": 2,
             "rows": [{"header": f == 0, "cells": [celda(f, 0), celda(f, 1)]} for f in range(3)]}
    page, _ = _abrir(navegador, servidor_widget, _con_casos(texto, source_blocks=[tabla]))
    vista = page.locator(".rw-resultado-vista")
    expect(vista.locator("td b")).to_have_text(["Práctica profesional I", "Práctica profesional II"])
    expect(vista.locator("table")).to_have_count(1)
    expect(vista.locator(".rw-caso")).to_have_count(0)
    page.close()


@pytest.mark.browser
def test_cada_imagen_queda_en_su_caso_y_ver_mas_abre_la_seccion(navegador, servidor_widget):  # noqa: F811
    segundo = BASE + LARGO.index("\n") + 1
    imagenes = [_imagen("uno", BASE + 30), _imagen("dos", segundo + 30), _imagen("tres", segundo + 60), _imagen("fuera", BASE + len(LARGO))]
    fuente = {**_con_casos(LARGO), "images": imagenes}
    page, _ = _abrir(navegador, servidor_widget, fuente)
    casos = page.locator(".rw-resultado-vista .rw-caso")
    expect(casos.nth(0).locator("img")).to_have_count(1)
    expect(casos.nth(1).locator("img")).to_have_count(2)
    page.locator(".rw-mas-imagenes").click()                                         # el botón abre la sección, no un caso
    expect(page.locator(".rw-resultado-contexto img")).to_have_count(4)
    page.close()


@pytest.mark.browser
def test_sin_casos_la_hoja_es_la_de_siempre(navegador, servidor_widget):  # noqa: F811
    fuente = _con_casos(LARGO)
    del fuente["cases"]
    page, _ = _abrir(navegador, servidor_widget, fuente)
    expect(page.locator(".rw-caso")).to_have_count(0)
    expect(page.locator(".rw-resultado-vista b")).to_have_count(0)
    assert page.locator(".rw-resultado-vista").inner_text().strip().startswith("La práctica industrial")
    page.close()
