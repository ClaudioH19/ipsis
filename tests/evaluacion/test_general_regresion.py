"""La suite normal también comprueba la regresión real cuando hay modelos."""
import importlib.util
from pathlib import Path

import pytest

from ipsis.configuracion.perfiles import ESTANDAR, cargar_perfil_instalacion

RAIZ = Path(__file__).resolve().parents[2]
BANCO = RAIZ / "tests/datos/banco_general"


def general():
    spec = importlib.util.spec_from_file_location("regresion_general", RAIZ / "herramientas/evaluacion/general.py")
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.mark.slow
@pytest.mark.modelos(*cargar_perfil_instalacion(ESTANDAR).modelos.model_dump().values())
def test_regresion_documental_real(tmp_path, monkeypatch):
    monkeypatch.setenv("IPSIS_ONNX_THREADS", "2")
    m = general()
    actual = m.ejecutar([], [BANCO / c / "manifiesto.json" for c in ("bueno", "medio", "malo")],
                       tmp_path / "reportes")
    assert not actual["fallos"], actual["fallos"]
    assert len(actual["resultados"]) == 3
    # Medido: 12 de 12 entre las primeras en las tres calidades. El piso admite una pregunta de diferencia entre equipos.
    for fila in actual["resultados"]:
        assert fila["lugares"]["total"]["entre_primeras"] >= 11, (fila["dataset_id"], fila["lugares"]["total"])
