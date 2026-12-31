"""La memoria de la conversación en el widget: lo heredado se ve, se quita y se puede empezar de nuevo (ADR 0019)."""
from __future__ import annotations

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

from ipsis.aplicacion.proyecto import interfaz_del_idioma  # noqa: E402
from tests.integracion.test_widget_browser import _publico_varias, navegador, servidor_widget  # noqa: E402, F401

TEMA, SEGUIMIENTO = "¿Cuánto es el viático diario?", "¿y en el extranjero?"


def _fuente(cid, rango, texto):
    return {"chunk_id": cid, "doc_id": "viaticos", "doc_title": "Política de viáticos", "section": f"Sección {rango}",
            "version": "1", "rank": rango, "offset_start": 0, "offset_end": len(texto), "text": texto}


def _abrir(navegador, base, *, memoria=True, ancho=390, respuesta=None, estado=None):  # noqa: F811
    """El widget contra un ``/ask`` simulado que recuerda como el servicio. Devuelve la página y lo que recibió."""
    recibido = []
    page = navegador.new_page(viewport={"width": ancho, "height": 760}, reduced_motion="reduce")
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources",
                                                      "greeting": "Hola.", "interface": interfaz_del_idioma("es")}))

    def responder(r):
        cuerpo = r.request.post_data_json
        recibido.append(cuerpo)
        if estado and len(recibido) == estado:
            r.fulfill(status=503, json={})
            return
        publico = dict(respuesta or {"status": "related", "response_mode": "ranked_sources", "fragments": [
            _fuente("v1", 1, "El viático diario es de 45.000 pesos."), _fuente("v2", 2, "En el extranjero, 150 dólares.")]})
        if memoria:
            publico["conversation"] = cuerpo.get("conversation") or f"charla-{len(recibido)}"
            if cuerpo.get("conversation") and cuerpo.get("inherit") is not False and cuerpo["question"].startswith("¿y"):
                publico["inherited"] = "viático <b>diario</b>"
        r.fulfill(json=publico)

    page.route("**/ask", responder)
    page.goto(base)
    page.locator(".rw-boton").click()
    return page, recibido


def _preguntar(page, recibido, pregunta):
    antes = len(recibido)
    page.locator("#rw-input").fill(pregunta)
    page.locator(".rw-enviar").click()
    expect(page.locator(".rw-voz .rw-voz-pregunta")).to_have_text(pregunta)
    assert len(recibido) == antes + 1


@pytest.mark.browser
@pytest.mark.parametrize("ancho", [375, 1280])
def test_lo_heredado_se_ve_y_se_quita(navegador, servidor_widget, ancho):  # noqa: F811
    page, recibido = _abrir(navegador, servidor_widget, ancho=ancho)
    linea = page.locator(".rw-voz .rw-heredado")
    _preguntar(page, recibido, TEMA)
    expect(page.get_by_role("button", name="Nueva conversación")).to_be_hidden()
    assert not {"conversation", "inherit", "context_source"} & set(recibido[0])  # nada que recordar todavía
    expect(linea).to_be_hidden()
    _preguntar(page, recibido, SEGUIMIENTO)
    assert recibido[1]["conversation"] == "charla-1" and "context_source" not in recibido[1]  # abierta sola: no cuenta
    expect(linea).to_be_visible()
    expect(linea.locator("b")).to_have_text("viático <b>diario</b>")  # texto, nunca HTML
    expect(linea).to_contain_text("También busqué:")
    expect(page.locator("[aria-live]").filter(has_text="También busqué: viático")).to_have_count(1)
    assert page.locator(".rw-mensajes").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    fila = [page.locator(s).bounding_box() for s in (".rw-voz-pregunta", ".rw-nueva")]
    assert fila[1]["y"] < fila[0]["y"] + fila[0]["height"]  # «Nueva conversación» no gasta otra línea
    assert min(linea.locator("button").evaluate_all("bs => bs.map(b => b.getBoundingClientRect().height)")) >= 32

    page.get_by_role("button", name="Buscar sin «viático <b>diario</b>»").click()
    expect(linea).to_be_hidden()
    assert recibido[2]["question"] == SEGUIMIENTO and recibido[2]["inherit"] is False
    assert recibido[2]["conversation"] == "charla-1"
    page.close()


@pytest.mark.browser
def test_solo_cuenta_la_fuente_que_la_persona_elige(navegador, servidor_widget):  # noqa: F811
    page, recibido = _abrir(navegador, servidor_widget)
    _preguntar(page, recibido, TEMA)
    page.locator(".rw-resultado-titulo").nth(1).click()
    _preguntar(page, recibido, SEGUIMIENTO)
    assert recibido[1]["context_source"] == "v2"
    _preguntar(page, recibido, "¿y si vuelvo antes?")
    assert "context_source" not in recibido[2]  # era de la búsqueda anterior
    page.close()


@pytest.mark.browser
def test_conversacion_nueva_olvida_y_vuelve_al_comienzo(navegador, servidor_widget):  # noqa: F811
    page, recibido = _abrir(navegador, servidor_widget)
    _preguntar(page, recibido, TEMA)
    _preguntar(page, recibido, SEGUIMIENTO)
    page.get_by_role("button", name="Nueva conversación").click()
    expect(page.locator(".rw-resultado")).to_have_count(0)
    expect(page.locator(".rw-voz .rw-heredado")).to_be_hidden()
    expect(page.locator(".rw-voz-texto")).to_contain_text("Hola.")
    expect(page.locator("#rw-input")).to_be_focused()
    _preguntar(page, recibido, SEGUIMIENTO)
    assert "conversation" not in recibido[2]
    page.close()


@pytest.mark.browser
def test_un_error_no_pierde_la_conversacion(navegador, servidor_widget):  # noqa: F811
    page, recibido = _abrir(navegador, servidor_widget, estado=2)
    _preguntar(page, recibido, TEMA)
    page.locator("#rw-input").fill(SEGUIMIENTO)
    page.locator(".rw-enviar").click()
    expect(page.locator(".rw-enviar")).to_be_enabled()
    page.locator("#rw-input").fill(SEGUIMIENTO)
    page.locator(".rw-enviar").click()
    expect(page.locator(".rw-voz .rw-heredado")).to_be_visible()
    assert recibido[2]["conversation"] == "charla-1"
    page.close()


@pytest.mark.browser
def test_con_varias_preguntas_cada_grupo_muestra_lo_suyo(navegador, servidor_widget):  # noqa: F811
    publico = _publico_varias(con_sin_buscar=False)
    publico["question_groups"][0]["inherited"] = "purificador"
    page, recibido = _abrir(navegador, servidor_widget, respuesta=publico)
    page.locator("#rw-input").fill("¿y la garantía? ¿Cuánto cuesta el P1?")
    page.locator(".rw-enviar").click()
    grupos = page.locator(".rw-grupo")
    expect(grupos.nth(0).locator(".rw-heredado")).to_contain_text("purificador")
    expect(grupos.nth(1).locator(".rw-heredado")).to_be_hidden()
    expect(page.locator(".rw-voz .rw-heredado")).to_be_hidden()
    expect(page.get_by_role("button", name="Nueva conversación")).to_have_count(1)  # una, no una por pregunta
    grupos.nth(0).get_by_role("button", name="Buscar sin «purificador»").click()
    expect(page.locator(".rw-grupo")).to_have_count(3)
    assert recibido[1]["question"] == recibido[0]["question"] and recibido[1]["inherit"] is False
    page.close()


@pytest.mark.browser
def test_un_servicio_sin_memoria_se_usa_igual_que_antes(navegador, servidor_widget):  # noqa: F811
    page, recibido = _abrir(navegador, servidor_widget, memoria=False)
    _preguntar(page, recibido, TEMA)
    page.locator(".rw-resultado-titulo").nth(1).click()
    _preguntar(page, recibido, SEGUIMIENTO)
    assert all(set(c) == {"question", "session_id"} for c in recibido)
    expect(page.locator(".rw-voz .rw-heredado")).to_be_hidden()
    page.close()
