"""Banco de consultas naturales y banco de conversaciones: pruebas estructurales.

No usan modelos ni red. Las mediciones (lentas) se corren a mano con
``tests/datos/banco_conversaciones/medir.py`` y las herramientas del banco
universal; ver docs/methodology/evaluation.md.
"""
from __future__ import annotations

import importlib.util
from collections import Counter
from pathlib import Path

import pytest
import yaml

from ipsis.ingesta.parsear import parsear_documento

DATOS = Path(__file__).resolve().parents[1] / "datos"
CONSULTAS = DATOS / "banco_consultas"
CONVERSACIONES = DATOS / "banco_conversaciones"
CAPACIDADES = {"cantidad", "duracion", "fecha", "persona", "ubicacion", "condicion", "causa", "procedimiento",
               "lista", "si_no"}


def _construir():
    spec = importlib.util.spec_from_file_location("banco_consultas_construir", CONSULTAS / "construir.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_los_derivados_del_banco_de_consultas_estan_al_dia():
    manifiesto, casos = _construir().construir()
    assert (CONSULTAS / "es" / "manifiesto.json").read_text(encoding="utf-8") == manifiesto
    assert (CONSULTAS / "es" / "banco.jsonl").read_text(encoding="utf-8") == casos


def test_el_banco_de_consultas_tiene_60_casos_y_sus_categorias():
    casos = yaml.safe_load((CONSULTAS / "es" / "casos.yaml").read_text(encoding="utf-8"))
    assert len(casos) == 60 and len({c["id"] for c in casos}) == 60
    categorias = Counter(c["id"].split("-")[1] for c in casos)
    assert categorias == {"exacta": 14, "parafrasis": 20, "trampa": 16, "fuera": 4, "premisa": 3, "ambigua": 3}
    assert {c["capacidad"] for c in casos if "capacidad" in c} <= CAPACIDADES


def _textos_corpus() -> list[str]:
    carpeta = CONSULTAS / "es" / "corpus"
    return [parsear_documento(str(p), doc_id=p.stem, doc_titulo=p.stem, version="1").texto_completo
            for p in sorted(carpeta.glob("*.md"))]


def test_cada_respuesta_esperada_de_las_conversaciones_esta_literal_en_el_corpus():
    conversaciones, informales = (yaml.safe_load((CONVERSACIONES / "es" / f"{n}.yaml").read_text(encoding="utf-8"))
                                  for n in ("conversaciones", "informales"))
    assert len({c["id"] for c in conversaciones}) == len(conversaciones) == 20
    assert Counter(t["hereda"] for c in informales for t in c["turnos"][1:]) == {True: 10, False: 5}
    textos = _textos_corpus()
    for conversacion in conversaciones + informales:
        primero, *resto = conversacion["turnos"]
        assert "hereda" not in primero, conversacion["id"]  # el primer turno no tiene de quién heredar
        for turno in conversacion["turnos"]:
            assert set(turno) <= {"pregunta", "hereda", "respuesta", "directa"}, conversacion["id"]
            assert not ("respuesta" in turno and turno.get("directa") is False), conversacion["id"]
            if "respuesta" in turno:
                assert any(turno["respuesta"] in t for t in textos), (conversacion["id"], turno["respuesta"])


# --- banco informal de validación --------------------------------------------------------
INFORMAL = DATOS / "banco_informal"


def _construir_informal():
    spec = importlib.util.spec_from_file_location("banco_informal_construir", INFORMAL / "construir.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_los_derivados_del_banco_informal_estan_al_dia():
    manifiesto, casos = _construir_informal().construir()
    assert (INFORMAL / "es" / "manifiesto.json").read_text(encoding="utf-8") == manifiesto
    assert (INFORMAL / "es" / "banco.jsonl").read_text(encoding="utf-8") == casos


def test_el_banco_informal_usa_el_corpus_de_consultas():
    """Mismos documentos que el banco de consultas: mide la forma de preguntar, no otro corpus."""
    casos = yaml.safe_load((INFORMAL / "es" / "casos.yaml").read_text(encoding="utf-8"))
    assert len(casos) == 32 and len({c["id"] for c in casos}) == 32
    assert Counter(c["id"].split("-")[1] for c in casos) == {"parafrasis": 20, "trampa": 8, "premisa": 2, "fuera": 2}
    assert {c["capacidad"] for c in casos if "capacidad" in c} <= CAPACIDADES
    for archivo in (CONSULTAS / "es" / "corpus").glob("*.md"):
        assert (INFORMAL / "es" / "corpus" / archivo.name).read_bytes() == archivo.read_bytes()


# --- banco de garantías ------------------------------------------------------------------
GARANTIAS = DATOS / "banco_garantias"


def _construir_garantias():
    spec = importlib.util.spec_from_file_location("banco_garantias_construir", GARANTIAS / "construir.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_los_derivados_del_banco_de_garantias_estan_al_dia():
    manifiesto, casos = _construir_garantias().construir()
    assert (GARANTIAS / "es" / "manifiesto.json").read_text(encoding="utf-8") == manifiesto
    assert (GARANTIAS / "es" / "banco.jsonl").read_text(encoding="utf-8") == casos


def test_el_banco_de_garantias_tiene_sus_categorias_y_distractores():
    casos = yaml.safe_load((GARANTIAS / "es" / "casos.yaml").read_text(encoding="utf-8"))
    assert len(casos) == 134 and len({c["id"] for c in casos}) == 134
    assert Counter(c["id"].split("-")[1] for c in casos) == {
        "exacta": 51, "parafrasis": 47, "trampa": 20, "premisa": 6, "fuera": 6, "ambigua": 4}
    assert {c["capacidad"] for c in casos if "capacidad" in c} <= CAPACIDADES
    for archivo in (CONSULTAS / "es" / "corpus").glob("*.md"):  # distractores
        assert (GARANTIAS / "es" / "corpus" / archivo.name).read_bytes() == archivo.read_bytes()


# --- banco de validación -----------------------------------------------------------------
VALIDACION = DATOS / "banco_validacion"


def _construir_validacion():
    spec = importlib.util.spec_from_file_location("banco_validacion_construir", VALIDACION / "construir.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_los_derivados_del_banco_de_validacion_estan_al_dia():
    manifiesto, casos = _construir_validacion().construir()
    assert (VALIDACION / "es" / "manifiesto.json").read_text(encoding="utf-8") == manifiesto
    assert (VALIDACION / "es" / "banco.jsonl").read_text(encoding="utf-8") == casos


def test_el_banco_de_validacion_tiene_sus_categorias_y_distractores():
    """Retenido: documentos propios y los de consultas como distractores."""
    casos = yaml.safe_load((VALIDACION / "es" / "casos.yaml").read_text(encoding="utf-8"))
    assert len(casos) == 99 and len({c["id"] for c in casos}) == 99
    assert Counter(c["id"].split("-")[1] for c in casos) == {
        "exacta": 44, "parafrasis": 23, "trampa": 20, "premisa": 4, "fuera": 4, "ambigua": 4}
    assert {c["capacidad"] for c in casos if "capacidad" in c} <= CAPACIDADES
    for archivo in (CONSULTAS / "es" / "corpus").glob("*.md"):  # distractores
        assert (VALIDACION / "es" / "corpus" / archivo.name).read_bytes() == archivo.read_bytes()


# --- banco coloquial ---------------------------------------------------------------------
COLOQUIAL = DATOS / "banco_coloquial"


def _construir_coloquial():
    spec = importlib.util.spec_from_file_location("banco_coloquial_construir", COLOQUIAL / "construir.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_los_derivados_del_banco_coloquial_estan_al_dia():
    manifiesto, casos = _construir_coloquial().construir()
    assert (COLOQUIAL / "es" / "manifiesto.json").read_text(encoding="utf-8") == manifiesto
    assert (COLOQUIAL / "es" / "banco.jsonl").read_text(encoding="utf-8") == casos


def test_el_banco_coloquial_usa_el_corpus_de_validacion():
    """Mismos documentos que el banco de validación: mide el vocabulario, no otro corpus."""
    casos = yaml.safe_load((COLOQUIAL / "es" / "casos.yaml").read_text(encoding="utf-8"))
    assert len(casos) == 30 and len({c["id"] for c in casos}) == 30
    assert Counter(c["id"].split("-")[1] for c in casos) == {"parafrasis": 24, "trampa": 4, "fuera": 2}
    assert {c["capacidad"] for c in casos if "capacidad" in c} <= CAPACIDADES
    for archivo in (VALIDACION / "es" / "corpus").glob("*.md"):
        assert (COLOQUIAL / "es" / "corpus" / archivo.name).read_bytes() == archivo.read_bytes()


# --- banco de erratas --------------------------------------------------------------------
ERRATAS = DATOS / "banco_erratas"


def _modulo_erratas(nombre):
    spec = importlib.util.spec_from_file_location(f"banco_erratas_{nombre}", ERRATAS / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.mark.parametrize("conjunto", ["diseno", "validacion"])
def test_los_derivados_del_banco_de_erratas_estan_al_dia(conjunto):
    manifiesto, casos = _modulo_erratas("construir").construir(conjunto)
    assert (ERRATAS / conjunto / "es" / "manifiesto.json").read_text(encoding="utf-8") == manifiesto
    assert (ERRATAS / conjunto / "es" / "banco.jsonl").read_text(encoding="utf-8") == casos


def test_las_erratas_son_deterministas_y_cambian_la_pregunta():
    """La misma semilla da la misma errata; cada caso difiere de su original."""
    generar = _modulo_erratas("generar")
    for conjunto in ("diseno", "validacion"):
        casos = yaml.safe_load((ERRATAS / conjunto / "es" / "casos.yaml").read_text(encoding="utf-8"))
        assert casos and all(c["pregunta"] != c["original"] and c["erratas"] for c in casos)
        for c in casos[:10]:
            assert generar.errar(c["original"], f"{conjunto}:{c['id']}")[0] == c["pregunta"]


# --- banco de términos (diseño y validación retenida) ----------------------------------------
TERMINOS = DATOS / "banco_terminos"


def _construir_terminos():
    spec = importlib.util.spec_from_file_location("banco_terminos_construir", TERMINOS / "construir.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.mark.parametrize("conjunto", ("diseno", "validacion"))
def test_los_derivados_del_banco_de_terminos_estan_al_dia(conjunto):
    manifiesto, casos = _construir_terminos().construir(conjunto)
    assert (TERMINOS / conjunto / "es" / "manifiesto.json").read_text(encoding="utf-8") == manifiesto
    assert (TERMINOS / conjunto / "es" / "banco.jsonl").read_text(encoding="utf-8") == casos
