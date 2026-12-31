from __future__ import annotations

import json

import pytest

from ipsis.evaluacion.comparacion import cargar_artefacto, comparar_artefactos
from ipsis.evaluacion.metricas import ArtefactoEvaluacion, ReporteLugares, ReporteMetricas, ResumenLugar


def _artefacto(backend: str, *, dataset_sha256: str = "a" * 64, primeras: int = 3) -> ArtefactoEvaluacion:
    reporte = ReporteMetricas(
        dataset_id="banco", dataset_version="1.0.0", n_casos=12,
        lugares=ReporteLugares(primeras=primeras, total=ResumenLugar(n=8, primera=6, entre_primeras=7, publicada=8),
                               por_categoria={}, por_idioma={}, casos=[]),
        fuentes_no_literales=0, latencia_media_ms=10.0, latencia_p95_ms=15.0,
        latencia_etapas_media_ms={"recuperacion_ms": 2.0},
    )
    return ArtefactoEvaluacion(
        backend=backend, dataset_id="banco", dataset_version="1.0.0", dataset_sha256=dataset_sha256,
        configuracion_sha256=("b" if backend == "qdrant_vectorial" else "c") * 64,
        configuracion={}, indice={"version": 1}, reporte=reporte,
    )


def test_compara_y_conserva_procedencia():
    informe = comparar_artefactos([_artefacto("qdrant_vectorial"), _artefacto("qdrant_hibrida")])
    assert [fila.backend for fila in informe.filas] == ["qdrant_vectorial", "qdrant_hibrida"]
    assert (informe.dataset_version, informe.primeras) == ("1.0.0", 3)
    assert informe.filas[0].lugares.primera == 6
    assert all(fila.configuracion_sha256 for fila in informe.filas)


@pytest.mark.parametrize("cambio", [{"dataset_sha256": "d" * 64}, {"primeras": 2}])
def test_rechaza_reportes_que_no_miden_lo_mismo(cambio):
    with pytest.raises(ValueError, match="no usan las mismas preguntas"):
        comparar_artefactos([_artefacto("qdrant_vectorial"), _artefacto("qdrant_hibrida", **cambio)])


def test_un_reporte_de_otra_version_pide_volver_a_evaluar(tmp_path):
    ruta = tmp_path / "antiguo.json"
    datos = _artefacto("light").model_dump(mode="json")
    # Así eran los de antes: sin «criterio» y con medidas que ya no existen.
    datos["reporte"] = {"k": 5, "recall_at_k": 1.0, "criterio_respuesta": "respuesta_completa_v2"}
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    with pytest.raises(ValueError, match="vuelve a evaluarlo"):
        cargar_artefacto(ruta)


@pytest.mark.parametrize("contenido", ["[]", "{}", '{"reporte": 3}'])
def test_un_json_cualquiera_no_es_un_reporte(tmp_path, contenido):
    ruta = tmp_path / "x.json"
    ruta.write_text(contenido, encoding="utf-8")
    with pytest.raises(ValueError, match="no es un reporte"):
        cargar_artefacto(ruta)


def test_cli_comparar_muestra_las_medidas_y_escribe_el_informe(tmp_path, capsys):
    from ipsis.cli import main

    rutas = []
    for backend in ("qdrant_vectorial", "qdrant_hibrida"):
        ruta = tmp_path / f"{backend}.json"
        ruta.write_text(_artefacto(backend).model_dump_json(indent=2), encoding="utf-8")
        rutas.append(str(ruta))
    salida = tmp_path / "comparacion.json"
    assert main(["compare", *rutas, "--output", str(salida)]) == 0
    assert "primera 6 de 8 (75 %) · entre las 3 primeras 7 de 8 (88 %)" in capsys.readouterr().out
    assert json.loads(salida.read_text(encoding="utf-8"))["filas"][1]["lugares"]["entre_primeras"] == 7
