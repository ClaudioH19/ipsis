"""La hoja se despliega para leer alrededor del pasaje y buscar en su documento (ADR 0015)."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

expect = pytest.importorskip("playwright.sync_api").expect

from ipsis.aplicacion.proyecto import interfaz_del_widget  # noqa: E402
from ipsis.indice.lectura_documento import LectorDeDocumentos  # noqa: E402
from tests.indice.test_lectura_documento import TEXTO, _lector  # noqa: E402
from tests.integracion.test_widget_browser import navegador, servidor_widget  # noqa: E402, F401

READER = Path(__file__).resolve().parents[2] / "ipsis/servicio/estaticos/reader.js"


def _publico(v):
    return v and {"section": v["seccion"], "offset_start": v["offset_inicio"]}


def _largo(parrafos):
    """Cinco secciones, cada una más alta que la pantalla; el pasaje está al comienzo de la tercera."""
    frases, texto, unidades = ["La defensa oral dura 45 minutos."] + ["El informe se entrega firmado y por escrito."] * parrafos, "", []
    for n in range(1, 6):
        cuerpo = "\n\n".join(frases if n == 3 else frases[1:])
        texto += f"Artículo {n}\n"
        unidades.append(SimpleNamespace(offset_inicio=len(texto), offset_fin=len(texto) + len(cuerpo), seccion_path=["R", f"Artículo {n}"]))
        texto += cuerpo + "\n\n"
    doc = SimpleNamespace(texto_completo=texto, version="1", titulo="Reglamento", elementos=[], tablas=[])
    return LectorDeDocumentos({"r": doc}, {"r": unidades}), texto


def _abrir(navegador, base, *, activa=True, falla=False, ancho=390, alto=700, parrafos=0,  # noqa: F811
           falla_desde=99):
    (lector, texto), pedidos = _largo(parrafos) if parrafos else (_lector()[2], TEXTO), []
    page = navegador.new_page(viewport={"width": ancho, "height": alto}, reduced_motion="reduce")
    frase = "La defensa oral dura 45 minutos."
    a = texto.index(frase)
    fuente = {"chunk_id": "u", "doc_id": "r", "doc_title": "Reglamento", "section": "Reglamento > Artículo 2. Defensa",
              "version": "1", "rank": 1, "offset_start": a, "offset_end": a + len(frase), "text": frase,
              "match_start": a, "match_end": a + len(frase),
              "matched_terms": [{"term": "defensa", "forms": ["defensa"]}], "missing_terms": []}
    otra = {**fuente, "chunk_id": "v", "rank": 2, "section": "Reglamento > Artículo 3. Notas"}
    page.route("**/config", lambda r: r.fulfill(json={"assistant_name": "Biblioteca", "response_mode": "ranked_sources",
               "document_reading": activa, "interface": interfaz_del_widget()}))
    page.route("**/ask", lambda r: r.fulfill(json={"status": "related", "response_mode": "ranked_sources", "fragments": [fuente, otra]}))
    page.route("**/reader.js", lambda r: (pedidos.append("modulo"), r.fulfill(body=READER.read_text(encoding="utf-8"),
                                                                              content_type="text/javascript")))

    def leer(r):
        cuerpo = r.request.post_data_json
        pedidos.append(cuerpo)
        if falla or sum(p != "modulo" for p in pedidos) >= falla_desde:
            r.fulfill(status=404, json={})
            return
        t = lector.leer(cuerpo["doc_id"], cuerpo["version"], cuerpo["offset"])
        r.fulfill(json={**_publico(t), "offset_end": t["offset_fin"], "text": t["texto"], "source_blocks": [],
                        "previous": _publico(t["anterior"]), "next": _publico(t["siguiente"])})

    def buscar(r):
        cuerpo = r.request.post_data_json
        h = lector.buscar(cuerpo["doc_id"], cuerpo["version"], cuerpo["query"])
        r.fulfill(json={"terms": h["terminos"], "total": h["total"], "matches": [
            {"offset_start": m["offset_inicio"], "offset_end": m["offset_fin"]} for m in h["lugares"]]})

    page.route("**/document/read", leer)
    page.route("**/document/find", buscar)
    page.goto(base)
    page.locator(".rw-boton").click()
    page.locator("#rw-input").fill("defensa")
    page.locator(".rw-enviar").click()
    expect(page.locator(".rw-resultado")).to_have_count(2)
    assert pedidos == []                                                         # nada se pide hasta abrir
    page.locator(".rw-resultado-vista").first.click()
    return page, pedidos


@pytest.mark.browser
@pytest.mark.parametrize("ancho", [390, 1280])
def test_la_hoja_se_despliega_con_el_pasaje_marcado_y_suma_las_vecinas(navegador, servidor_widget, ancho):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, ancho=ancho)
    lector = page.get_by_role("region", name="Reglamento")
    expect(lector).to_be_visible()
    expect(page.locator(".rw-lector mark")).to_have_text("La defensa oral dura 45 minutos.")
    expect(page.locator(".rw-lector strong", has_text="defensa").and_(page.locator("mark strong"))).to_have_text("defensa")
    expect(page.locator(".rw-lector-donde strong")).to_have_text("Artículo 2. Defensa")
    expect(page.locator(".rw-resultado").first).to_be_hidden()
    expect(page.get_by_role("button", name="Volver a las respuestas")).to_be_focused()
    page.get_by_role("button", name="Anterior: Artículo 1. Inscripción").dispatch_event("click")
    expect(page.locator(".rw-lector-seccion")).to_have_count(2)
    page.get_by_role("button", name="Siguiente: Artículo 3. Notas").dispatch_event("click")
    secciones = page.locator(".rw-lector-seccion")
    expect(secciones).to_have_count(3)
    # Todo el documento, literal y en orden (los blancos entre párrafos los pone el diseño).
    assert "".join("".join(secciones.all_text_contents()).split()) == "".join(TEXTO.split())
    expect(page.get_by_role("button", name="Comienzo del documento")).to_be_disabled()
    expect(page.get_by_role("button", name="Fin del documento")).to_be_disabled()
    assert page.locator(".rw-mensajes").evaluate("e => e.scrollWidth <= e.clientWidth + 1")
    page.close()


@pytest.mark.browser
def test_el_documento_entero_se_recorre_desplazandose(navegador, servidor_widget):  # noqa: F811
    """Al acercarse a un borde se suma la sección que sigue, sin mover lo que se está leyendo."""
    page, pedidos = _abrir(navegador, servidor_widget, alto=420, parrafos=12)
    secciones, mensajes = page.locator(".rw-lector-seccion"), page.locator(".rw-mensajes")
    expect(secciones).to_have_count(1)                                            # nada se pide hasta desplazarse
    caja = mensajes.bounding_box()
    page.mouse.move(caja["x"] + 100, caja["y"] + 150)
    marca = page.locator(".rw-lector mark").first
    antes = marca.bounding_box()["y"]
    page.mouse.wheel(0, -20)                                                     # el pasaje abre a 24 px del tope
    expect(secciones).to_have_count(2)
    page.wait_for_timeout(200)
    assert abs(marca.bounding_box()["y"] - antes - 20) < 3                        # se movió lo desplazado, no lo agregado
    for sentido in (1, -1):
        for _ in range(40):
            page.mouse.wheel(0, 400 * sentido)
            page.wait_for_timeout(25)
    expect(secciones).to_have_count(5)
    expect(page.get_by_role("button", name="Comienzo del documento")).to_be_disabled()
    expect(page.get_by_role("button", name="Fin del documento")).to_be_disabled()
    assert len([p for p in pedidos if p != "modulo"]) == 5                       # cada sección se pide una vez
    page.close()


@pytest.mark.browser
def test_si_una_seccion_no_llega_al_desplazarse_el_boton_la_reintenta(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, alto=420, parrafos=12, falla_desde=2)
    caja = page.locator(".rw-mensajes").bounding_box()
    page.mouse.move(caja["x"] + 100, caja["y"] + 150)
    for _ in range(4):
        page.mouse.wheel(0, 300)
        page.wait_for_timeout(60)
    expect(page.locator(".rw-lector-seccion")).to_have_count(1)
    expect(page.locator(".rw-lector-aviso")).to_be_empty()                       # desplazarse no muestra un error
    page.locator(".rw-lector-vecina").last.click()
    expect(page.locator(".rw-lector-aviso")).to_have_text("No se pudo abrir el documento. Inténtalo de nuevo.")
    page.close()


@pytest.mark.browser
def test_el_campo_busca_en_el_documento_y_recorre_las_apariciones(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget)
    entrada = page.locator("#rw-input")
    expect(entrada).to_have_attribute("placeholder", "Buscar en este documento")
    entrada.fill("nota minima")
    entrada.press("Enter")
    aviso = page.locator(".rw-lector-aviso")
    expect(aviso).to_have_text("«nota minima»: 1 de 1")
    expect(page.locator(".rw-lector-hallado")).to_have_text("nota mínima")       # sin tildes, pero marca el texto real
    expect(page.locator(".rw-lector-donde strong")).not_to_be_empty()
    entrada.fill("defensa oral")
    for esperado, texto in (("1 de 2", "defensa oral"), ("2 de 2", "DEFENSA ORAL"), ("1 de 2", "defensa oral")):
        entrada.press("Enter")
        expect(aviso).to_have_text("«defensa oral»: " + esperado)
        assert "".join(page.locator(".rw-lector-hallado").all_text_contents()) == texto
    entrada.fill("beca")
    entrada.press("Enter")
    expect(aviso).to_have_text("«beca» no aparece en este documento.")
    expect(page.locator(".rw-lector-hallado")).to_have_count(0)
    page.close()


@pytest.mark.browser
def test_volver_o_escape_dejan_las_respuestas_como_estaban(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget)
    expect(page.locator(".rw-lector")).to_be_visible()
    page.keyboard.press("Escape")                                                # cierra la lectura, no el widget
    expect(page.locator(".rw-lector")).to_have_count(0)
    expect(page.get_by_role("dialog")).to_be_visible()
    hoja = page.locator(".rw-resultado-titulo").first
    expect(hoja).to_be_focused()
    expect(page.locator("#rw-input")).to_have_attribute("placeholder", "Haz otra pregunta")
    page.keyboard.press("Enter")
    page.get_by_role("button", name="Volver a las respuestas").click()
    expect(page.locator(".rw-resultado-vista").first).to_be_visible()
    # Con la lectura cerrada, el campo vuelve a preguntar a todos los documentos.
    page.locator("#rw-input").fill("plazo")
    page.locator(".rw-enviar").click()
    expect(page.locator(".rw-voz-pregunta")).to_have_text("plazo")
    page.close()


@pytest.mark.browser
def test_si_no_se_puede_leer_se_abre_el_contexto_de_la_fuente(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, falla=True)
    expect(page.locator(".rw-resultado-contexto").first).to_be_visible()
    expect(page.locator(".rw-lector")).to_have_count(0)
    page.close()


@pytest.mark.browser
def test_apagada_no_pide_nada_y_abre_el_contexto(navegador, servidor_widget):  # noqa: F811
    page, pedidos = _abrir(navegador, servidor_widget, activa=False)
    expect(page.locator(".rw-resultado-contexto").first).to_be_visible()
    assert pedidos == []
    page.close()


@pytest.mark.browser
@pytest.mark.parametrize("alto", [680, 900])
def test_en_escritorio_las_otras_hojas_quedan_al_costado_y_todo_cabe(navegador, servidor_widget, alto):  # noqa: F811
    """El panel flotante se ensancha con las fuentes: la abierta a la izquierda y las demás a su lado, sin desplazarse."""
    page, _ = _abrir(navegador, servidor_widget, ancho=1366, alto=alto)
    page.get_by_role("button", name="Volver a las respuestas").click()
    hojas = page.locator(".rw-resultado")
    for elegida in (1, 0):
        hojas.nth(elegida).locator(".rw-resultado-titulo").click()
        abierta, otra = hojas.nth(elegida).bounding_box(), hojas.nth(1 - elegida).bounding_box()
        assert otra["x"] > abierta["x"] + abierta["width"] - 30 and otra["y"] < abierta["y"] + abierta["height"]
    assert page.locator(".rw-panel").bounding_box()["width"] == 720
    assert page.locator(".rw-mensajes").evaluate("e => e.scrollHeight <= e.clientHeight + 1 && e.scrollWidth <= e.clientWidth + 1")
    page.close()


@pytest.mark.browser
def test_en_un_panel_angosto_las_otras_hojas_siguen_debajo(navegador, servidor_widget):  # noqa: F811
    page, _ = _abrir(navegador, servidor_widget, ancho=700)
    page.get_by_role("button", name="Volver a las respuestas").click()
    a, b = (page.locator(".rw-resultado").nth(i).bounding_box() for i in (0, 1))
    assert b["y"] > a["y"] + a["height"] - 40
    page.close()
