"""Banco universal (tests/datos/banco_universal): regresión del software.

Las pruebas estructurales no usan modelos ni red. La prueba lenta evalúa el banco y
comprueba que la fuente correcta salga entre las primeras.
"""
from __future__ import annotations

import importlib.util
import re
import socket
from collections import Counter
from pathlib import Path

import pytest

from ipsis.evaluacion.banco import cargar_banco, validar_evidencias_contra_corpus
from ipsis.ingesta.parsear import parsear_documento

RAIZ = Path(__file__).resolve().parents[1] / "datos" / "banco_universal"
BANCO = RAIZ / "es"
CAPACIDADES = {"cantidad", "duracion", "fecha", "persona", "ubicacion", "condicion", "causa", "procedimiento",
               "lista", "si_no"}


def _modulo(nombre: str):
    spec = importlib.util.spec_from_file_location(f"banco_universal_{nombre}", RAIZ / f"{nombre}.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture(scope="module")
def banco():
    return cargar_banco(BANCO / "manifiesto.json")


def _textos(banco) -> dict[str, str]:
    carpeta = BANCO / banco.manifiesto.corpus.directorio
    return {a.doc_id: parsear_documento(str(carpeta / a.ruta), doc_id=a.doc_id, doc_titulo=a.doc_id,
                                        version="1").texto_completo for a in banco.manifiesto.corpus.archivos}


def test_se_carga_sin_red(monkeypatch):
    def sin_red(*_a, **_k):
        raise AssertionError("el banco universal no debe usar la red")

    monkeypatch.setattr(socket, "socket", sin_red)
    assert cargar_banco(BANCO / "manifiesto.json").casos


def test_derivados_coinciden_con_las_fuentes():
    manifiesto, casos = _modulo("construir").construir()
    assert (BANCO / "manifiesto.json").read_text(encoding="utf-8") == manifiesto
    assert (BANCO / "banco.jsonl").read_text(encoding="utf-8") == casos


def test_tamano_balance_e_ids(banco):
    assert len(banco.casos) == 30 and len({c.id for c in banco.casos}) == 30
    assert Counter(c.id.split("-")[1] for c in banco.casos) == {
        "exacta": 10, "parafrasis": 5, "trampa": 10, "fuera": 3, "premisa": 1, "ambigua": 1}
    assert banco.manifiesto.dataset_id == "universal_es"


def test_respondibles_literales_en_sus_offsets(banco):
    textos = _textos(banco)
    validar_evidencias_contra_corpus(banco, textos)
    for caso in banco.casos:
        if caso.respondible:
            evidencia = caso.evidencias[0]
            assert evidencia.doc_id in textos
            assert caso.respuesta_literal in evidencia.texto
            assert textos[evidencia.doc_id].count(caso.respuesta_literal) >= 1


def test_trampas_sin_respuesta_y_en_par_con_una_respondible(banco):
    por_id = {c.id: c for c in banco.casos}
    trampas = [c for c in banco.casos if c.subtipo == "trampa_mismo_tema"]
    assert len(trampas) == 10
    for trampa in trampas:
        assert not trampa.respondible and trampa.respuesta_literal is None and not trampa.evidencias
        par = por_id[trampa.par]
        assert par.respondible and par.evidencias  # mismo documento: el de su par
        assert par.split == trampa.split  # el par se mide en el mismo split


def test_cubre_las_capacidades(banco):
    assert {c.notas.removeprefix("capacidad: ") for c in banco.casos if c.respondible} == CAPACIDADES


def test_el_banco_universal_es_de_regresion(banco):
    assert banco.manifiesto.uso == "regresion"
    golden = cargar_banco(Path(__file__).resolve().parents[1] / "datos" / "banco" / "manifiesto.json")
    assert golden.manifiesto.uso == "evaluacion"
    # Ningún código del producto apunta al banco universal: no se usa por defecto.
    raiz_rag = Path(__file__).resolve().parents[2] / "ipsis"
    assert not [p for p in raiz_rag.rglob("*.py") if re.search(r"banco_universal", p.read_text(encoding="utf-8"))]


# --- lugar de la fuente correcta (lenta, requiere modelos) ----------------------
E5 = "intfloat/multilingual-e5-small"
RERANKER = "onnx-community/bge-reranker-v2-m3-ONNX"


@pytest.mark.slow
@pytest.mark.modelos(E5, RERANKER)
def test_la_fuente_correcta_sale_entre_las_primeras():
    """Medido: 15 de 15. El piso admite dos de diferencia entre equipos."""
    reporte = _modulo("linea_base").evaluar_artefacto().reporte
    assert reporte.fuentes_no_literales == 0
    total = reporte.lugares.total
    assert total.n == 15
    assert total.entre_primeras >= 13, [f.caso_id for f in reporte.lugares.casos if f.respondible and not f.lugar]
