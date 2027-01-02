"""División de un mensaje con varias preguntas (ADR 0014): signos de interrogación, interrogativas y tope."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from ipsis.lenguaje.paquete import cargar_paquete
from ipsis.lenguaje.subpreguntas import dividir


def partes(mensaje, **kwargs):
    return list(dividir(mensaje, cargar_paquete(), **kwargs).partes)


@pytest.mark.parametrize("mensaje, esperado", [
    ("¿Cuánto cuesta el P1? ¿Y cuánto dura la garantía?", ["¿Cuánto cuesta el P1?", "¿Cuánto dura la garantía?"])
])
def test_dos_preguntas_con_su_signo_se_separan_y_pierden_el_enlace_inicial(mensaje, esperado):
    assert partes(mensaje) == esperado


@pytest.mark.parametrize("mensaje, esperado", [
    ("¿Cuánto cuesta el purificador P1 y cuánto cuesta el purificador P2?",
     ["¿Cuánto cuesta el purificador P1?", "¿Cuánto cuesta el purificador P2?"]),
    ("¿Cuánto cuesta el P1, cuánto dura la garantía del filtro?",
     ["¿Cuánto cuesta el P1?", "¿Cuánto dura la garantía del filtro?"])
])
def test_una_pregunta_que_arranca_dentro_de_otra_se_corta_con_las_palabras_del_idioma(mensaje, esperado):
    assert partes(mensaje) == esperado


@pytest.mark.parametrize("mensaje", [
    "¿Cómo y cuándo se paga?",  # una mitad quedaría sin tema
    "¿Qué es X y cómo se usa?",
    "¿Cuál es el plazo de la garantía?",
    "garantía devolución",  # búsqueda por palabras clave
    "hola"
])
def test_lo_que_no_es_claramente_mas_de_una_pregunta_se_devuelve_intacto(mensaje):
    division = dividir(mensaje, cargar_paquete())
    assert not division.multiple and list(division.partes) == [mensaje]


def test_saludos_y_agradecimientos_no_son_preguntas_ni_ensucian_la_busqueda():
    division = dividir("Hola, ¿cuánto cuesta el P1? ¿cuándo se paga el reembolso? Gracias", cargar_paquete())
    assert list(division.partes) == ["¿Cuánto cuesta el P1?", "¿Cuándo se paga el reembolso?"]


def test_el_tope_deja_las_demas_como_omitidas_sin_perderlas():
    division = dividir("¿A tarifa? ¿B tarifa? ¿C tarifa? ¿D tarifa? ¿F tarifa?", cargar_paquete(), maximo=3)
    assert list(division.partes) == ["¿A tarifa?", "¿B tarifa?", "¿C tarifa?"]
    assert list(division.omitidas) == ["¿D tarifa?", "¿F tarifa?"]


def test_un_enlace_pegado_a_la_palabra_siguiente_no_se_quita():
    assert partes("¿Cuánto cuesta el P1? ¿E-mail de contacto?")[1] == "¿E-mail de contacto?"


def test_unir_falso_deja_solo_los_signos_de_interrogacion():
    pregunta = "¿Cuánto cuesta el purificador P1 y cuánto cuesta el purificador P2?"
    assert not dividir(pregunta, cargar_paquete(), unir=False).multiple
    assert dividir("¿Cuánto cuesta P1? ¿Cuánto cuesta P2?", cargar_paquete(), unir=False).multiple


def test_dividir_una_parte_devuelve_la_misma_parte():
    paquete = cargar_paquete()
    for parte in partes("¿Cuánto cuesta el purificador P1 y cuánto cuesta el purificador P2? ¿Y la garantía del filtro?"):
        assert list(dividir(parte, paquete).partes) == [parte]


def test_sin_paquete_solo_cuentan_los_signos_y_nada_falla():
    for idioma in (None, SimpleNamespace(codigo="xx")):
        assert list(dividir("Wie viel kostet P1? Und die Garantie?", idioma).partes) == [
            "Wie viel kostet P1?", "Und die Garantie?"]
        # sin interrogativas del idioma no se corta por palabras
        assert not dividir("Wie viel kostet das und wie lange dauert es?", idioma).multiple


def test_maximo_menor_que_dos_desactiva_la_division():
    assert not dividir("¿A tarifa? ¿B tarifa?", cargar_paquete(), maximo=1).multiple


def test_el_paquete_declara_interrogativas_y_enlaces_sin_tildes_ni_mayusculas():
    datos = cargar_paquete().varias_preguntas
    assert len(datos.interrogativos) >= 8 and len(datos.enlaces) >= 3
    for palabra in datos.interrogativos + datos.enlaces:
        assert palabra == palabra.lower() and palabra.isascii(), palabra


CLAVES_INTERFAZ = ("multi_sources", "multi_heading", "multi_jump_label", "multi_question_n",
                   "multi_group_empty", "multi_group_exhausted", "multi_no_results_chip", "multi_unsearched", "multi_added", "voice_count_questions")


def _marcadores(texto):
    import re

    return set(re.findall(r"\{(\w+)\}", texto))


def test_el_respaldo_del_widget_tiene_los_mismos_textos_que_el_servicio():
    """Si ``/config`` no responde, el widget y el lector hablan con sus propios textos: que no se separen."""
    import json
    import re
    from pathlib import Path

    from ipsis.aplicacion.proyecto import interfaz_del_widget
    from ipsis.lenguaje.voz import voz_del_widget

    estaticos = Path(__file__).resolve().parents[2] / "ipsis/servicio/estaticos"
    servicio = {**interfaz_del_widget(), **voz_del_widget()["interface"]}
    widget = (estaticos / "widget.js").read_text(encoding="utf-8")
    textos = dict(re.findall(r'^    (\w+): ("(?:[^"\\]|\\.)*"),$', widget[widget.index("var TEXTOS = {"):].split("\n  };")[0], re.M))
    lector = (estaticos / "reader.js").read_text(encoding="utf-8")
    textos |= dict(re.findall(r'(reader_\w+): ("[^"]*")', lector.split("};")[0]))
    assert set(CLAVES_INTERFAZ) - set(textos) == {"multi_sources"}  # solo lo usa el servicio, en ``answer``
    assert len(textos) > 90
    for clave, valor in textos.items():
        assert json.loads(valor) == servicio[clave], clave


def test_los_mensajes_de_voz_de_varias_preguntas_existen_y_solo_usan_marcadores_conocidos():
    from ipsis.lenguaje.voz import voz_del_widget

    mensajes = voz_del_widget()["messages"]["results_multi"]
    assert len(mensajes) >= 6
    for texto in mensajes:
        usados = _marcadores(texto)
        assert usados and usados <= {"count", "questions", "n", "query"}, texto
    # Describen la página; ninguno afirma que una fuente responda (ADR 0001).
    import re

    assert not any(re.search(r"\b(correct\w*|respuesta correcta)\b", t, re.I)
                   for t in mensajes)
