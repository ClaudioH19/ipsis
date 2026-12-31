"""Los reproductores de bancos conservan el criterio con que se midió cada uno."""
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

DATOS = Path(__file__).resolve().parents[1] / "datos"


def test_la_medicion_de_conversaciones_compara_con_y_sin_memoria():
    """Un motor falso que hereda en los turnos con «y»: el lugar «sin» sale de preguntar lo mismo en otra conversación."""
    medir = runpy.run_path(str(DATOS / "banco_conversaciones/medir.py"))
    fuentes = [SimpleNamespace(texto="Dentro del país, 45.000 pesos."), SimpleNamespace(texto="En el extranjero, 150 dólares.")]

    class Motor:
        opciones, reranker, lector, memoria = {}, None, None, None

        def consultar_con_presupuesto(self, pregunta, sesion, plazo, *, conversacion=None):
            hereda = bool(conversacion) and pregunta.startswith("¿y")
            return SimpleNamespace(evidencias=fuentes[::-1] if hereda else fuentes, contrato_http={
                "conversacion": conversacion or "c", **({"heredado": "viático"} if hereda else {})})

    filas = medir["recorrer"](Motor(), [{"pregunta": "¿Cuánto es el viático?", "respuesta": "45.000 pesos"},
                                        {"pregunta": "¿y en el extranjero?", "respuesta": "150 dólares", "hereda": True},
                                        {"pregunta": "¿y la capital?", "hereda": False}])
    assert [(f["sin"], f["con"]) for f in filas if "con" in f] == [(1, 1), (2, 1)]
    resumen = medir["resumir"](filas)
    assert resumen["seguimientos"] == {"n": 1, "sin_primera": 0, "sin_primeras": 1, "con_primera": 1, "con_primeras": 1}
    assert resumen["herencia_indebida"] == 1 and resumen["herencia_perdida"] == 0 and resumen["heredan"] == 2


def test_comparador_de_consultas_no_mezcla_criterios():
    comparar = runpy.run_path(str(DATOS / "banco_consultas/medir.py"))["comparar"]
    anterior = {"medium": {"es": {"criterio_respuesta": "respuesta_completa_v2"}}}
    nuevo = {"medium": {"es": {"criterio": "lugar_de_la_fuente_v3"}}}
    with pytest.raises(ValueError, match="distintos criterios"):
        comparar(anterior, nuevo)


def test_comparador_de_consultas_dice_que_casos_cambiaron_de_lugar():
    comparar = runpy.run_path(str(DATOS / "banco_consultas/medir.py"))["comparar"]

    def medida(lugar, primera):
        return {"light": {"es": {"criterio": "x", "primera": primera, "entre_primeras": 1, "media_ms": 5,
                                 "casos": {"c1": {"pregunta": "¿Y?", "lugar": lugar}}}}}

    lineas = comparar(medida(None, 0), medida(1, 1))
    assert "primera 0 → 1" in lineas[0] and "c1: no salió → 1" in lineas[1]
