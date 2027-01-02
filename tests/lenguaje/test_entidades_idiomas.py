"""Reglas del idioma: plazos, fechas, referencias y cortesías."""
from __future__ import annotations

import pytest

from ipsis.consulta.plantillas import cargar_plantillas
from ipsis.lenguaje.entidades import extraer_articulos, extraer_fechas, extraer_plazos
from ipsis.lenguaje.paquete import cargar_paquete
from ipsis.lenguaje.voz import categoria_cortesia

PLAZOS = [
    ("dentro de cinco días hábiles", "5_dia_habiles"), ("dura 4 semanas", "4_semana"),
    ("cada 6 meses", "6_mes"), ("en 30 días corridos", "30_dia_corridos")]
FECHAS = [
    ("el 15 de marzo de 2024", "2024-03-15"), ("el 3 de abril", "--04-03"),
    ("el segundo viernes de enero", "2_dow5_m01")]
REFERENCIAS = [
    ("según el artículo 8", "articulo_8"), ("los artículos 13 y 14", "articulo_13_y_14"),
    ("el anexo 2", "anexo_2"), ("los artículos 20 a 23", "articulo_20_a_23")]
# Cortesías completas (v2 solo responde a la expresión entera; «hola, ¿cuánto dura…?» sigue buscando).
CONVERSACION = [
    ("hola", "greeting"), ("gracias", "thanks"), ("chao", "farewell"),
    ("¿qué puedes hacer?", "capability"), ("¿cuánto dura la garantía?", None),
    ("hola, ¿cuánto dura la garantía?", None)]


def _valores(entidades, texto):
    for e in entidades:
        assert texto[e.offset:e.offset + len(e.texto)] == e.texto
    return [e.valor_norm for e in entidades]


@pytest.mark.parametrize(("texto", "esperado"), PLAZOS)
def test_plazos(texto, esperado):
    assert _valores(extraer_plazos(texto, cargar_paquete()), texto) == [esperado]


@pytest.mark.parametrize(("texto", "esperado"), FECHAS)
def test_fechas(texto, esperado):
    assert _valores(extraer_fechas(texto, cargar_paquete()), texto) == [esperado]


@pytest.mark.parametrize(("texto", "esperado"), REFERENCIAS)
def test_referencias(texto, esperado):
    assert _valores(extraer_articulos(texto, cargar_paquete()), texto) == [esperado]


@pytest.mark.parametrize(("texto", "esperado"), CONVERSACION)
def test_conversacion(texto, esperado):
    plantillas = cargar_plantillas(cargar_paquete())
    assert categoria_cortesia(texto, plantillas) == esperado


def test_respuestas_conversacionales_sustituyen_variables():
    plantillas = cargar_plantillas(
        cargar_paquete(),
        {"nombre_asistente": "Ana", "descripcion_dominio": "el manual"},
    )
    for opciones in plantillas["conversacional"]["respuestas"].values():
        for texto in opciones if isinstance(opciones, list) else [opciones]:
            assert "{" not in texto


def test_sin_paquete_no_hay_reglas_de_idioma():
    from ipsis.lenguaje.entidades import configurar_idioma, idioma_activo

    anterior = idioma_activo()
    configurar_idioma(None)
    try:
        assert extraer_plazos("dentro de cinco días hábiles") == []
    finally:
        configurar_idioma(anterior)
