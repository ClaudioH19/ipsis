"""``ipsis benchmark --profiles`` con perfiles falsos: mismo banco, latencia,
presupuesto, reportes y código de salida. Sin modelos."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from ipsis.cli import main
from ipsis.evaluacion.benchmark import ReporteBenchmark, codigo_salida, latencia_de, markdown, percentil
from ipsis.evaluacion.metricas import ArtefactoEvaluacion, ObservacionEvaluacion, evaluar_observaciones
from ipsis.nucleo.esquemas import EvidenceSpan

UNIVERSAL_ES = Path(__file__).resolve().parents[1] / "datos" / "banco_universal" / "es" / "manifiesto.json"
# Latencia por consulta de cada perfil falso (ms); todos cumplen su presupuesto.
LATENCIA = {"bm25": 20, "light": 60, "medium": 700}


def _artefacto(banco, perfil: str) -> ArtefactoEvaluacion:
    """La fuente correcta sale primera en todas las preguntas menos la primera del banco, donde no sale."""
    observaciones, falta = [], True
    for caso in banco.casos:
        evidencias = [EvidenceSpan(chunk_id=f"c-{caso.id}", **e.model_dump()) for e in caso.evidencias]
        if caso.respondible and falta:
            falta, evidencias = False, []
        observaciones.append(ObservacionEvaluacion(
            caso_id=caso.id, backend="falso", estado="relacionado", evidencias=evidencias,
            latencia_ms=LATENCIA[perfil], etapas_ms={"recuperacion_ms": LATENCIA[perfil] // 2, "politica_ms": 1},
            idioma=banco.manifiesto.idioma))
    reporte = evaluar_observaciones(banco, observaciones, {})
    return ArtefactoEvaluacion(backend="falso", dataset_id=banco.manifiesto.dataset_id,
                               dataset_version=banco.manifiesto.dataset_version, dataset_sha256="0" * 64,
                               configuracion_sha256="1" * 64, configuracion={}, indice={}, reporte=reporte,
                               observaciones=observaciones)


def _evaluar_falso(perfil, manifiesto, banco):
    return _artefacto(banco, perfil), 1.5


def _benchmark(tmp_path, perfiles, bancos=(UNIVERSAL_ES,)):
    from ipsis.aplicacion.benchmark import ejecutar_benchmark_perfiles

    return ejecutar_benchmark_perfiles([str(b) for b in bancos], perfiles, main, tmp_path,
                                       evaluar_perfil=_evaluar_falso)


# --- funciones puras -----------------------------------------------------------------
def test_latencia_p50_p95_y_por_etapa():
    observaciones = [ObservacionEvaluacion(caso_id=str(i), backend="b", estado="x", latencia_ms=i,
                                           etapas_ms={"lectura_ms": 2 * i}) for i in range(1, 101)]
    latencia = latencia_de(observaciones)
    assert (latencia.p50, latencia.p95) == (pytest.approx(50.5), pytest.approx(95.05, abs=0.1))
    assert latencia.etapas["lectura"]["p95"] == pytest.approx(190.1, abs=0.1)
    assert percentil([], 0.95) == 0.0


# --- orquestación ----------------------------------------------------------------------
def test_mismos_casos_orden_estable_y_presupuesto(tmp_path, monkeypatch):
    monkeypatch.setitem(LATENCIA, "medium", 1500)  # medium excede su presupuesto (1000)
    reporte = _benchmark(tmp_path, ["medium", "bm25", "light"])
    assert [p.nombre for p in reporte.perfiles] == ["medium", "bm25", "light"]  # el orden pedido
    ids = {p.nombre: {f.caso_id for f in p.lugares.casos} for p in reporte.perfiles}
    assert len({frozenset(v) for v in ids.values()}) == 1  # todos midieron los mismos casos
    cumple = {p.nombre: p.cumple_presupuesto for p in reporte.perfiles}
    assert cumple == {"medium": False, "bm25": True, "light": True}
    assert codigo_salida(reporte) == 1  # medium excede


def test_un_perfil_que_omite_casos_falla(tmp_path):
    from ipsis.aplicacion.benchmark import ejecutar_benchmark_perfiles

    def incompleto(perfil, manifiesto, banco):
        artefacto = _artefacto(banco, perfil)
        return artefacto.model_copy(update={"observaciones": artefacto.observaciones[:-1]}), 0.0

    with pytest.raises(RuntimeError, match="exactamente los casos"):
        ejecutar_benchmark_perfiles([str(UNIVERSAL_ES)], ["light"], main, tmp_path, evaluar_perfil=incompleto)


def test_perfil_desconocido(tmp_path):
    with pytest.raises(ValueError, match="perfiles desconocidos"):
        _benchmark(tmp_path, ["light", "turbo"])


def test_reportes_json_markdown_y_artefactos_para_comparar(tmp_path):
    from ipsis.aplicacion.benchmark import escribir_reporte_benchmark
    from ipsis.evaluacion.comparacion import cargar_artefacto, comparar_artefactos

    reporte = _benchmark(tmp_path, ["light", "medium"])
    ruta_json, ruta_md = escribir_reporte_benchmark(reporte, tmp_path)
    assert ReporteBenchmark.model_validate_json(ruta_json.read_text(encoding="utf-8")) == reporte
    texto = ruta_md.read_text(encoding="utf-8")
    assert "| light | 14/15 (93%) | 14/15 (93%) | 1 |" in texto and "no la memoria usada" in texto
    assert "es-exacta-001" in texto and "(no salió)" in texto  # la pregunta que falló, con su texto
    assert "No dice cómo irá con los documentos de un cliente" in texto  # banco de regresión
    informe = comparar_artefactos([cargar_artefacto(r) for r in reporte.artefactos])
    assert len(informe.filas) == 2


def test_el_lugar_de_las_fuentes_informa_y_no_corta(tmp_path):
    reporte = _benchmark(tmp_path, ["light"])
    assert reporte.perfiles[0].lugares.total.model_dump() == {"n": 15, "primera": 14, "entre_primeras": 14, "publicada": 14}
    assert codigo_salida(reporte) == 0  # solo corta el presupuesto de latencia


def test_el_reporte_dice_como_recupera_cada_perfil(tmp_path):
    reporte = _benchmark(tmp_path, ["bm25", "light"])
    assert [p.recuperacion for p in reporte.perfiles] == ["dispersa", "hibrida"]
    assert "| bm25 |" in markdown(reporte) and "Variantes experimentales" not in markdown(reporte)


# --- bm25 de diagnóstico ---------------------------------------------------------------
def test_bm25_recupera_solo_con_bm25_y_no_se_instala(tmp_path, monkeypatch):
    from ipsis.configuracion.carga import config_recuperacion
    from ipsis.configuracion.perfiles import cargar_perfil_instalacion

    assert cargar_perfil_instalacion("bm25").recuperacion_modo == "dispersa"
    cfg = {"recuperacion": {"modelo": None, "modo": "hibrida", "coleccion_base": "x"}}
    assert config_recuperacion(cfg, perfil="bm25")["modo"] == "dispersa"
    assert config_recuperacion(cfg, perfil="light")["modo"] == "hibrida"
    monkeypatch.chdir(tmp_path)
    with pytest.raises(SystemExit):
        main(["init", "--profile", "bm25"])


# --- CLI -------------------------------------------------------------------------------
def test_cli_escribe_reportes_y_sale_segun_presupuesto(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("ipsis.aplicacion.benchmark._evaluar_en_proyecto",
                        lambda p, m, b, main: _evaluar_falso(p, m, b))
    salida = tmp_path / "reportes"
    assert main(["benchmark", "--bank", str(UNIVERSAL_ES), "--profiles", "bm25,light,medium",
                 "--output", str(salida)]) == 0
    texto = capsys.readouterr().out
    assert "primera 14 de 15 (93 %)" in texto and "[cumple]" in texto
    assert (salida / "benchmark-profiles.json").is_file() and (salida / "benchmark-profiles.md").is_file()
    datos = json.loads((salida / "benchmark-profiles.json").read_text(encoding="utf-8"))
    assert [p["nombre"] for p in datos["perfiles"]] == ["bm25", "light", "medium"]
    monkeypatch.setitem(LATENCIA, "medium", 1500)
    assert main(["benchmark", "--bank", str(UNIVERSAL_ES), "--profiles", "medium", "--output", str(salida)]) == 1
    assert "EXCEDE" in capsys.readouterr().out


# --- integración real (lenta) ----------------------------------------------------------
@pytest.mark.slow
@pytest.mark.modelos("intfloat/multilingual-e5-small", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",
                     "dewdev/mdeberta-v3-base-squad2-onnx")
def test_benchmark_real_light_y_medium_sobre_el_mismo_banco(tmp_path, capsys, monkeypatch):
    salida = tmp_path / "reportes"
    codigo = main(["benchmark", "--bank", str(UNIVERSAL_ES), "--profiles", "bm25,light,medium",
                   "--output", str(salida)])
    reporte = ReporteBenchmark.model_validate_json((salida / "benchmark-profiles.json").read_text(encoding="utf-8"))
    bm25, light, medium = reporte.perfiles
    assert bm25.recuperacion == "dispersa" and light.recuperacion == "hibrida"
    assert codigo == codigo_salida(reporte)
    assert {f.caso_id for f in light.lugares.casos} == {f.caso_id for f in medium.lugares.casos}
    assert light.latencia.n == medium.latencia.n == 30
    assert [m.rol for m in medium.modelos] == ["denso", "reranker", "lector"]
    assert min(light.lugares.total.entre_primeras, medium.lugares.total.entre_primeras) >= 13
