"""Los reproductores de bancos conservan el criterio con que se midió cada uno."""
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

DATOS = Path(__file__).resolve().parents[1] / "datos"


def test_conversacion_evalua_prosa_con_evidencia_independientemente_del_qa():
    literal = runpy.run_path(str(DATOS / "banco_conversaciones/medir.py"))["_literal"]
    resultado = SimpleNamespace(mensaje_usuario="El plazo es dos días hábiles.",
                                evidencias=[SimpleNamespace(texto="El plazo es dos días hábiles.")],
                                diagnostico={"contrato_http": {"respuesta_exacta": {"texto": "dos"}}})
    assert literal(resultado, "dos días hábiles")
    resultado.mensaje_usuario = "El plazo no aparece."
    assert not literal(resultado, "dos días hábiles")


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
