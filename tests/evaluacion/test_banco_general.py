"""Corpus congelado y guardia por caso: se ejecuta siempre, sin modelos ni red."""
import importlib.util
from pathlib import Path

import pytest

from ipsis.evaluacion.banco import cargar_banco, validar_evidencias_contra_corpus
from ipsis.ingesta.parsear import parsear_documento

RAIZ = Path(__file__).resolve().parents[2]
BANCO = RAIZ / "tests/datos/banco_general"


def general():
    spec = importlib.util.spec_from_file_location("regresion_general", RAIZ / "herramientas/evaluacion/general.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.mark.parametrize("calidad", ["bueno", "medio", "malo"])
def test_cada_calidad_tiene_mismos_hechos_preguntas_y_offsets_congelados(calidad):
    ruta = BANCO / calidad
    banco = cargar_banco(ruta / "manifiesto.json")
    base = cargar_banco(BANCO / "bueno/manifiesto.json")
    assert len(banco.casos) == 28
    assert banco.manifiesto.dataset_version == "1.1.0"
    assert {c.pregunta for c in banco.casos if c.id.startswith("referencia-")} == {"¿Quién lo aprueba?", "¿Cuánto es?"}
    assert sum(c.respondible for c in banco.casos) == 12
    assert {a.doc_id for a in banco.manifiesto.corpus.archivos} == {"rrhh", "compras", "tecnico", "logistica"}
    assert {Path(a.ruta).suffix for a in banco.manifiesto.corpus.archivos} == {".md", ".pdf", ".docx", ".txt"}
    assert [(c.id, c.pregunta, c.respuesta_literal) for c in banco.casos] == [(c.id, c.pregunta, c.respuesta_literal) for c in base.casos]
    textos = {a.doc_id: parsear_documento(str(ruta / "corpus" / a.ruta), doc_id=a.doc_id, doc_titulo=a.doc_id,
                                         version="1").texto_completo for a in banco.manifiesto.corpus.archivos}
    validar_evidencias_contra_corpus(banco, textos)


def reporte(lugares, sha="mismo", p95=100):
    """Un resultado con el lugar de la fuente correcta de cada caso."""
    casos = [{"caso_id": i, "lugar": lugar} for i, lugar in lugares.items()]
    return {"criterio": "x", "hardware": {"cpu": "misma"}, "resultados": [
        {"nombre": "medium", "dataset_id": "general", "dataset_sha256": sha, "lugares": {"primeras": 3, "casos": casos},
         "latencia": {"p95": p95}, "presupuesto_p95_ms": 150}]}


def test_encontrar_una_fuente_no_oculta_la_perdida_de_otra():
    m = general()
    (fallo,) = m.comparar(reporte({"a": None, "b": 1}), reporte({"a": 1, "b": None}))
    assert "['a']" in fallo


def test_cambiar_de_lugar_entre_las_primeras_no_falla_y_salir_de_ellas_si():
    m = general()
    assert not m.comparar(reporte({"a": 3}), reporte({"a": 1}))
    assert m.comparar(reporte({"a": 4}), reporte({"a": 1}))


def test_referencia_distinta_y_casos_omitidos_se_rechazan():
    m = general()
    base = reporte({"a": 1, "b": 1})
    assert m.comparar(reporte({"a": 1}), base)
    assert m.comparar(reporte({"a": 1, "b": 1}, sha="otro"), base)
    assert m.comparar({**reporte({"a": 1, "b": 1}), "criterio": "otro"}, base)


def test_presupuesto_relativo_admite_ruido_y_detecta_degradacion():
    m = general()
    base = reporte({"a": 1}, p95=200)
    assert not m.comparar(reporte({"a": 1}, p95=230), base)
    assert m.comparar(reporte({"a": 1}, p95=300), base)


def test_ejecucion_sin_resultados_no_puede_pasar():
    m = general()
    assert m.comparar({**reporte({}), "resultados": []}, reporte({"a": 1}))
