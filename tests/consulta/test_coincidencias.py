"""Por qué apareció una fuente: qué palabras de la pregunta están en ella y cuáles no (ADR 0021)."""
from __future__ import annotations

import pytest

from ipsis.consulta.v2.coincidencias import coincidencias, palabras_de
from ipsis.lenguaje.paquete import cargar_paquete

ES = cargar_paquete("es")
DURACION = "El período mínimo de la práctica corresponde a 180 horas de trabajo. Las prácticas se hacen en verano."


def explicar(pregunta, texto, *, rotulos="", paquete=ES, **extra):
    halladas, ausentes = coincidencias(palabras_de(pregunta, paquete, **extra), texto, rotulos, paquete)
    return {h["palabra"]: h["formas"] for h in halladas}, ausentes


def test_dice_que_coincide_como_esta_escrito_y_que_falta():
    halladas, ausentes = explicar("¿Cuánto pagan por las horas de practica?", DURACION)
    assert halladas == {"horas": ["horas"], "practica": ["práctica", "prácticas"]}   # todas las formas que se subrayan
    assert ausentes == ["pagan"]


@pytest.mark.parametrize("pregunta", ["¿Cuántas horas dura la práctica?", "cuantas horas tengo que hacer de practica",
                                      "¿Cuánto tarda la práctica, en horas?", "hola, quiero saber las horas de la práctica"])
def test_un_verbo_corriente_no_desmiente_a_una_fuente_que_si_responde(pregunta):
    """«No menciona: dura» encima de «180 horas» sería cierto y engañoso a la vez."""
    halladas, ausentes = explicar(pregunta, DURACION)
    assert set(halladas) == {"horas", "práctica"} or set(halladas) == {"horas", "practica"}
    assert ausentes == []


def test_un_sinonimo_cuenta_y_se_muestra_la_palabra_de_la_fuente():
    halladas, ausentes = explicar("mandar el plan", "El envío del plan se hace por correo.", sinonimos={"mandar": ["envío", "remitir"]})
    assert halladas == {"mandar": ["envío"], "plan": ["plan"]} and ausentes == []


def test_la_palabra_propia_pesa_mas_que_su_sinonimo():
    halladas, _ = explicar("mandar el plan", "Hay que mandar el plan. El envío es digital.", sinonimos={"mandar": ["envío"]})
    assert halladas["mandar"] == ["mandar"]


def test_lo_que_nombra_a_la_fuente_tambien_cuenta():
    halladas, ausentes = explicar("requisitos de la Práctica III", "Tener aprobado el sexto semestre.", rotulos="Requisitos Práctica III")
    assert halladas == {"requisitos": ["requisitos"], "Práctica": ["práctica"], "III": ["III"]} and ausentes == []


def test_lo_heredado_de_la_conversacion_no_se_echa_en_falta():
    halladas, ausentes = explicar("y la nota horas práctica", "La práctica se aprueba con informe.", propia="y la nota")
    assert list(halladas) == ["práctica"] and ausentes == ["nota"]


def test_un_numero_corto_no_se_da_por_ausente():
    """«la práctica 2» puede estar escrita «Práctica II»."""
    assert explicar("requisitos de la practica 2", "Requisitos de la Práctica II.")[1] == []
    assert explicar("precio del P2", "Precio del P3: 10.")[1] == ["P2"]
    assert explicar("ley 21369", "La ley 20370 rige la enseñanza.")[1] == ["21369"]


@pytest.mark.parametrize("idioma, pregunta, texto, ausentes", [
    ("en", "How long does the internship last and how much is the salary?", "The internship takes 160 hours.", ["salary"]),
    ("pt", "Quanto tempo dura o estágio e qual é o salário?", "O estágio tem 160 horas.", ["salário"]),
])
def test_en_los_tres_idiomas(idioma, pregunta, texto, ausentes):
    assert explicar(pregunta, texto, paquete=cargar_paquete(idioma))[1] == ausentes


def test_sin_las_palabras_del_idioma_no_explica_nada():
    """Un idioma sin paquete no distingue «qué» de «beca»: mejor callar que citar cualquier cosa."""
    assert palabras_de("¿qué dura la beca?", cargar_paquete("xx")) == [] == palabras_de("beca", None)
