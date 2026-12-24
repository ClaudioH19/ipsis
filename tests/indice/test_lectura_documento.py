"""Leer alrededor de una fuente y buscar en su documento: siempre texto literal con sus offsets (ADR 0015)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from ipsis.indice.lectura_documento import LectorDeDocumentos, plegar, tramos

TEXTO = ("Reglamento\nArtículo 1. Inscripción\nLa inscripción se hace en marzo.\n\nArtículo 2. Defensa\n"
         "La defensa oral dura 45 minutos.\nLa DEFENSA ORAL es pública.\n\nArtículo 3. Notas\nLa nota mínima es 4,0. 😊 Fin.\n")


def _unidad(seccion, frase):
    a = TEXTO.index(frase)
    return SimpleNamespace(offset_inicio=a, offset_fin=a + len(frase), seccion_path=["Reglamento", seccion])


def _lector():
    doc = SimpleNamespace(texto_completo=TEXTO, version="1", titulo="Reglamento", elementos=[], tablas=[])
    unidades = [_unidad("Artículo 1. Inscripción", "La inscripción se hace en marzo."),
                _unidad("Artículo 2. Defensa", "La defensa oral dura 45 minutos."),
                _unidad("Artículo 2. Defensa", "La DEFENSA ORAL es pública."),
                _unidad("Artículo 3. Notas", "La nota mínima es 4,0. 😊 Fin.")]
    return doc, unidades, LectorDeDocumentos({"r": doc}, {"r": unidades})


def test_los_tramos_cubren_el_documento_entero_y_en_orden():
    doc, unidades, _ = _lector()
    lista = tramos(doc, unidades)
    assert [t["seccion"][-1] for t in lista] == ["Artículo 1. Inscripción", "Artículo 2. Defensa", "Artículo 3. Notas"]
    # Lo que queda fuera de los tramos son solo blancos: ningún título ni párrafo se pierde.
    fuera, fin = "", 0
    for t in lista:
        fuera, fin = fuera + TEXTO[fin:t["inicio"]], t["fin"]
    assert not (fuera + TEXTO[fin:]).strip()


def test_una_seccion_larga_se_parte_entre_unidades():
    doc, unidades, _ = _lector()
    assert len(tramos(doc, unidades, max_caracteres=60)) == 4


def test_leer_devuelve_la_seccion_literal_y_sus_vecinas():
    _, _, lector = _lector()
    tramo = lector.leer("r", "1", TEXTO.index("45 minutos"))
    assert tramo["texto"] == TEXTO[tramo["offset_inicio"]:tramo["offset_fin"]]
    assert tramo["texto"].startswith("Artículo 2. Defensa") and tramo["seccion"] == "Artículo 2. Defensa"
    assert tramo["anterior"]["seccion"] == "Artículo 1. Inscripción"
    # Seguir a la vecina con el offset que se publicó lleva exactamente a ella.
    siguiente = lector.leer("r", "1", tramo["siguiente"]["offset_inicio"])
    assert siguiente["seccion"] == "Artículo 3. Notas" and siguiente["siguiente"] is None
    assert lector.leer("r", "1", 0)["anterior"] is None


@pytest.mark.parametrize("doc_id, version, offset", [("otro", "1", 0), ("r", "2", 0), ("r", "1", 10**6)])
def test_otro_documento_version_u_offset_no_devuelve_texto(doc_id, version, offset):
    _, _, lector = _lector()
    assert lector.leer(doc_id, version, offset) is None


def test_buscar_ignora_tildes_y_mayusculas_y_prefiere_la_frase():
    _, _, lector = _lector()
    hallado = lector.buscar("r", "1", "defensa oral")
    assert hallado["terminos"] == ["defensa oral"] and hallado["total"] == 2
    assert [TEXTO[m["offset_inicio"]:m["offset_fin"]] for m in hallado["lugares"]] == ["defensa oral", "DEFENSA ORAL"]
    assert lector.buscar("r", "1", "inscripcion")["total"] == 2


def test_si_la_frase_no_esta_busca_sus_palabras_y_si_no_dice_que_no():
    _, _, lector = _lector()
    hallado = lector.buscar("r", "1", "nota de la defensa")
    assert hallado["terminos"] == ["nota", "defensa"] and hallado["total"] == 5
    assert lector.buscar("r", "1", "beca (*") == {"terminos": [], "total": 0, "lugares": []}
    assert lector.buscar("r", "1", "?!")["total"] == 0
    assert lector.buscar("otro", "1", "nota") is None


def test_plegar_conserva_los_offsets():
    for texto in (TEXTO, "İstanbul ﬁn ß Ñandú"):
        assert len(plegar(texto)) == len(texto)
