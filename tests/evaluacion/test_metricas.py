"""Medidas de la evaluación: en qué lugar sale la fuente que muestra la respuesta marcada. Sin modelos."""
from __future__ import annotations

import pytest
from apoyo import BANCO_SINTETICO, CORPUS

from ipsis.evaluacion.banco import CasoEvaluacion, CategoriaPregunta, EvidenciaEsperada, cargar_banco
from ipsis.evaluacion.metricas import (
    ObservacionEvaluacion,
    evaluar_observaciones,
    lugar_correcto,
    muestra_la_respuesta,
    reporte_lugares,
)
from ipsis.ingesta.parsear import parsear_markdown
from ipsis.nucleo.esquemas import EvidenceSpan

TEXTO = "Garantía\nLa garantía dura 24 meses. Los golpes no se cubren. El reembolso tarda 24 meses."
ORACION = "La garantía dura 24 meses."


def _caso(id_: str = "r1", categoria=CategoriaPregunta.EXACTA) -> CasoEvaluacion:
    inicio = TEXTO.index(ORACION)
    return CasoEvaluacion(
        dataset_version="1", id=id_, split="dev", categoria=categoria, pregunta="¿Cuánto dura?",
        estado_esperado="respuesta_directa", respondible=True, respuesta_literal="24 meses",
        evidencias=[EvidenciaEsperada(doc_id="d", offset_inicio=inicio, offset_fin=inicio + len(ORACION), texto=ORACION)],
    )


def _sin_respuesta(id_: str) -> CasoEvaluacion:
    return CasoEvaluacion(dataset_version="1", id=id_, split="dev", categoria=CategoriaPregunta.SIN_RESPUESTA,
                          pregunta="¿Quién la firma?", estado_esperado="sin_respuesta", respondible=False)


def _fuente(texto: str, doc_id: str = "d") -> EvidenceSpan:
    inicio = TEXTO.index(texto)
    return EvidenceSpan(doc_id=doc_id, chunk_id="c", texto=texto, offset_inicio=inicio, offset_fin=inicio + len(texto))


OTRA = "Los golpes no se cubren."


def _obs(id_: str, *textos: str, idioma: str = "es", **campos) -> ObservacionEvaluacion:
    return ObservacionEvaluacion(caso_id=id_, backend="b", estado="relacionado", idioma=idioma,
                                 evidencias=[_fuente(t) for t in textos], **campos)


# --- la regla ------------------------------------------------------------------------
@pytest.mark.parametrize(("fuente", "correcta"), [
    (_fuente(TEXTO), True),  # la sección entera
    (_fuente("dura 24 meses"), True),
    (_fuente("La garantía dura 24"), False),  # corta la respuesta por la mitad
    (_fuente(OTRA), False),
    (_fuente("El reembolso tarda 24 meses."), False),  # las mismas palabras, pero de otra cosa
    (_fuente(ORACION, doc_id="otro"), False),
])
def test_la_fuente_es_correcta_si_muestra_entera_la_respuesta_marcada(fuente, correcta):
    assert muestra_la_respuesta(_caso(), fuente) is correcta


def test_sin_respuesta_marcada_ninguna_fuente_es_correcta():
    assert lugar_correcto(_sin_respuesta("t1"), _obs("t1", ORACION)) is None


def test_el_lugar_es_el_de_la_primera_fuente_correcta():
    assert lugar_correcto(_caso(), _obs("r1", ORACION, TEXTO)) == 1
    assert lugar_correcto(_caso(), _obs("r1", OTRA, ORACION)) == 2
    assert lugar_correcto(_caso(), _obs("r1", OTRA)) is None
    assert lugar_correcto(_caso(), _obs("r1")) is None


def test_con_varias_preguntas_el_lugar_se_cuenta_dentro_de_la_suya():
    """Un mensaje partido en dos preguntas publica dos «primeras» fuentes."""
    assert lugar_correcto(_caso(), _obs("r1", OTRA, OTRA, ORACION, lugares=[1, 2, 1])) == 1


# --- conteos --------------------------------------------------------------------------
def test_cuenta_primera_entre_las_primeras_y_las_que_no_salieron():
    pares = [
        (_caso("a"), _obs("a", ORACION)),
        (_caso("b"), _obs("b", OTRA, OTRA, ORACION)),
        (_caso("c", CategoriaPregunta.PARAFRASIS), _obs("c", OTRA, OTRA, OTRA, ORACION, idioma="pt")),
        (_caso("d", CategoriaPregunta.PARAFRASIS), _obs("d", OTRA, idioma="pt")),
        (_sin_respuesta("t"), _obs("t", ORACION)),
    ]
    reporte = reporte_lugares(pares, primeras=3)
    assert reporte.total.model_dump() == {"n": 4, "primera": 1, "entre_primeras": 2, "publicada": 3}
    assert reporte.por_categoria["exacta"].model_dump() == {"n": 2, "primera": 1, "entre_primeras": 2, "publicada": 2}
    assert reporte.por_categoria["parafrasis"].primera == 0
    assert set(reporte.por_categoria) == {"exacta", "parafrasis"}  # lo que no tiene respuesta no se cuenta
    assert {i: r.n for i, r in reporte.por_idioma.items()} == {"es": 2, "pt": 2}
    assert {f.caso_id: f.lugar for f in reporte.casos} == {"a": 1, "b": 3, "c": 4, "d": None, "t": None}


# --- el reporte completo -----------------------------------------------------------------
def _documentos() -> dict[str, str]:
    salida = {}
    for ruta in CORPUS.glob("*.md"):
        doc_id = ruta.stem.replace("_", "-")
        salida[doc_id] = parsear_markdown(str(ruta), doc_id=doc_id, doc_titulo=doc_id, version="1").texto_completo
    return salida


def _observaciones_perfectas():
    banco = cargar_banco(BANCO_SINTETICO)
    return banco, [ObservacionEvaluacion(
        caso_id=caso.id, backend="qdrant_vectorial", estado="relacionado",
        evidencias=[EvidenceSpan(chunk_id=f"c-{caso.id}", **e.model_dump()) for e in caso.evidencias],
        latencia_ms=indice, etapas_ms={"recuperacion_ms": indice},
    ) for indice, caso in enumerate(banco.casos, start=1)]


def test_reporte_de_un_banco_completo():
    banco, observaciones = _observaciones_perfectas()
    reporte = evaluar_observaciones(banco, observaciones, _documentos())
    respondibles = sum(c.respondible for c in banco.casos)
    assert reporte.n_casos == 27 and 0 < respondibles < 27
    total = reporte.lugares.total
    assert total.n == total.primera == total.entre_primeras == total.publicada == respondibles
    assert reporte.fuentes_no_literales == 0
    assert reporte.latencia_media_ms == pytest.approx(14.0)
    assert reporte.latencia_p95_ms == 26.0
    assert reporte.latencia_etapas_media_ms == {"recuperacion_ms": 14.0}


def test_cuenta_las_fuentes_que_no_son_literales():
    banco, observaciones = _observaciones_perfectas()
    objetivo = next(o for o in observaciones if o.evidencias)
    objetivo.evidencias[0].texto = "X" * len(objetivo.evidencias[0].texto)
    assert evaluar_observaciones(banco, observaciones, _documentos()).fuentes_no_literales == 1


def test_rechaza_observaciones_incompletas():
    banco, observaciones = _observaciones_perfectas()
    with pytest.raises(ValueError, match="no coinciden exactamente"):
        evaluar_observaciones(banco, observaciones[:-1], _documentos())
