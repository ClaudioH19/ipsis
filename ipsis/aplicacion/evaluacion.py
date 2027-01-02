"""Casos de uso de evaluación: ejecutar el motor sobre un banco y comparar."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from ipsis.configuracion import rutas
from ipsis.configuracion.archivos import escribir, leer
from ipsis.evaluacion.banco import (
    BancoEvaluacion,
    CorpusCambiado,
    cargar_banco,
    hash_banco,
    validar_evidencias_contra_corpus,
)
from ipsis.evaluacion.benchmark import percentil
from ipsis.evaluacion.comparacion import cargar_artefacto, comparar_artefactos
from ipsis.evaluacion.metricas import (
    PRIMERAS,
    ArtefactoEvaluacion,
    ObservacionEvaluacion,
    evaluar_observaciones,
)
from ipsis.ingesta.catalogo import cargar_catalogo
from ipsis.recursos.mensajes import t


def cargar_corpus_del_banco(manifiesto: Path, banco: BancoEvaluacion, main: Callable[[list[str]], int]) -> None:
    """``ipsis load`` de cada archivo del banco en el proyecto temporal. Si el banco es el de un proyecto, con las tablas
    y columnas que ese proyecto muestra u oculta: sin ellas el texto indexado, y sus offsets, serían otros."""
    corpus = (manifiesto.parent / banco.manifiesto.corpus.directorio).resolve()
    catalogo = corpus / Path(rutas.CATALOGO).name
    entradas = {e["archivo"]: e for e in cargar_catalogo(str(catalogo))} if catalogo.is_file() else {}
    for archivo in banco.manifiesto.corpus.archivos:
        entrada = entradas.get(archivo.ruta, {})
        reglas = [parte for opcion, campo in (("--include", "incluir"), ("--exclude", "excluir")) if entrada.get(campo)
                  for parte in (opcion, *entrada[campo])]
        if main(["load", str(corpus / archivo.ruta), *reglas]) != 0:
            raise RuntimeError(t("app.load_failed", file=archivo.ruta))


def _lugares(resultado) -> list[int]:
    """Lugar de cada fuente dentro de su pregunta: un mensaje partido en varias tiene una primera por cada una."""
    fragmentos = (resultado.diagnostico.get("contrato_http") or {}).get("fragmentos") or []
    grupos = [f.get("indice_pregunta") for f in fragmentos]
    if len(grupos) != len(resultado.evidencias):
        return list(range(1, len(resultado.evidencias) + 1))
    cuenta: Counter = Counter()
    lugares = []
    for grupo in grupos:
        cuenta[grupo] += 1
        lugares.append(cuenta[grupo])
    return lugares


def evaluar_backend_activo(ruta_manifiesto: str) -> ArtefactoEvaluacion:
    """Hace cada pregunta del banco al motor del proyecto, como la haría una persona, y mide sus fuentes."""
    from ipsis.aplicacion.consulta import construir_motor
    from ipsis.configuracion.carga import cargar_dominio, cargar_proyecto
    from ipsis.ingesta.ingesta import textos_del_corpus
    from ipsis.modelos.catalogo import obtener
    from ipsis.nucleo.progreso import informar, observar_progreso

    try:
        banco = cargar_banco(Path(ruta_manifiesto).resolve())
    except CorpusCambiado as e:
        raise ValueError(t("app.bank_corpus_changed")) from e
    documentos = textos_del_corpus(rutas.DOCUMENTOS)
    ajenos = sorted({e.doc_id for caso in banco.casos for e in caso.evidencias} - set(documentos))
    if ajenos:
        raise ValueError(t("evaluation.not_in_project", documents=", ".join(ajenos)))
    try:
        validar_evidencias_contra_corpus(banco, documentos)
    except ValueError as e:  # mismos archivos, otro texto: se ocultaron columnas o cambió la lectura
        raise ValueError(t("app.bank_corpus_changed")) from e

    cfg = cargar_proyecto()
    cfg_dominio = cargar_dominio()
    motor = construir_motor(cfg, cfg_dominio=cfg_dominio)
    etiqueta_backend = (
        f"qdrant_{cfg['recuperacion']['modo']}"
        if motor.backend == "qdrant"
        else motor.backend
    )
    observaciones = []
    try:
        motor.calentar()
        for numero, caso in enumerate(banco.casos, start=1):
            informar("pregunta", actual=numero, total=len(banco.casos))
            with observar_progreso(lambda *_a, **_k: None):  # las etapas de cada pregunta no se narran
                inicio = time.perf_counter()
                resultado = motor.consultar(caso.pregunta, f"evaluacion:{caso.id}")
                latencia = (time.perf_counter() - inicio) * 1000
            observaciones.append(ObservacionEvaluacion(
                caso_id=caso.id,
                backend=etiqueta_backend,
                estado=resultado.estado.value,
                evidencias=resultado.evidencias,
                lugares=_lugares(resultado),
                latencia_ms=round(latencia, 1),
                etapas_ms=dict(resultado.diagnostico.get("etapas") or {}),
                idioma=cfg_dominio.get("idioma"),
            ))
        retriever = motor.retriever
        indice = {
            "coleccion": getattr(getattr(retriever, "coleccion", None), "nombre", None),
            "modelo": cfg["recuperacion"].get("modelo"),
            "modo": cfg["recuperacion"].get("modo"),
            "version_coleccion": cfg["recuperacion"].get("version_coleccion"),
        }
    finally:
        motor.cerrar()
    reporte = evaluar_observaciones(banco, observaciones, documentos, primeras=min(PRIMERAS, motor.top_k))
    cfg = {**cfg, "perfil_resuelto": motor.perfil_instalacion.model_dump(mode="json"),
           "contratos_modelos": {rol: obtener(id_hf).model_dump(mode="json")
                                 for rol, id_hf in motor.perfil_instalacion.modelos.model_dump().items() if id_hf}}
    config_json = json.dumps(cfg, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return ArtefactoEvaluacion(
        backend=etiqueta_backend,
        dataset_id=banco.manifiesto.dataset_id,
        dataset_version=banco.manifiesto.dataset_version,
        dataset_sha256=hash_banco(banco),
        configuracion_sha256=hashlib.sha256(config_json.encode("utf-8")).hexdigest(),
        configuracion=cfg,
        indice=indice,
        reporte=reporte,
        observaciones=observaciones,
        tono=(motor.plantillas or {}).get("tono"),
    )


def ejecutar_benchmark(
    ruta_banco: str,
    directorio_salida: str,
    main: Callable[[list[str]], int],
) -> Path:
    """Evalúa los modos de recuperación sobre un proyecto temporal.

    ``main`` ejecuta un comando de la CLI (``ipsis.cli.main``). Se inyecta para
    que esta capa no dependa de la CLI.
    """
    manifiesto = Path(ruta_banco).resolve()
    banco = cargar_banco(manifiesto)
    salida = Path(directorio_salida).resolve()
    salida.mkdir(parents=True, exist_ok=True)
    anterior = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="rag_benchmark_") as temporal:
        proyecto = Path(temporal)
        try:
            os.chdir(proyecto)
            if main(["init"]) != 0:
                raise RuntimeError(t("app.init_failed_benchmark"))
            cargar_corpus_del_banco(manifiesto, banco, main)

            ruta_cfg = proyecto / rutas.MOTOR
            cfg = leer(ruta_cfg, "motor")
            artefactos = []
            ejecuciones = [
                ("qdrant", "vectorial", True),
                ("qdrant", "hibrida", False),
            ]
            for retriever, modo, reindexar in ejecuciones:
                cfg["componentes"]["retriever"] = retriever
                cfg["recuperacion"]["modo"] = modo
                escribir(ruta_cfg, cfg, "motor")
                if reindexar and main(["index"]) != 0:
                    raise RuntimeError(t("app.index_failed", what=f"{retriever}/{modo}"))
                etiqueta = f"qdrant_{modo}"
                ruta_artefacto = salida / f"{etiqueta}.json"
                main([
                    "evaluate", "--bank", str(manifiesto),
                    "--output", str(ruta_artefacto),
                ])
                if not ruta_artefacto.is_file():
                    raise RuntimeError(t("app.report_missing", name=etiqueta))
                artefactos.append(cargar_artefacto(ruta_artefacto))

            informe = comparar_artefactos(artefactos)
            ruta_informe = salida / "comparison.json"
            ruta_informe.write_text(informe.model_dump_json(indent=2), encoding="utf-8")
            return ruta_informe
        finally:
            os.chdir(anterior)


def medir_latencia(
    ruta_banco: str,
    perfiles: list[str],
    main: Callable[[list[str]], int],
    repeticiones: int = 20,
) -> dict:
    """p50 y p95 por etapa y totales de cada perfil, con las preguntas del banco.

    Crea un proyecto temporal por perfil (con su propio índice),
    calienta el motor y repite cada pregunta ``repeticiones`` veces.
    """
    from ipsis.aplicacion.benchmark import fijar_perfil
    from ipsis.aplicacion.consulta import construir_motor
    from ipsis.configuracion.carga import cargar_dominio, cargar_proyecto
    from ipsis.configuracion.perfiles import cargar_perfil_instalacion

    manifiesto = Path(ruta_banco).resolve()
    banco = cargar_banco(manifiesto)
    preguntas = [caso.pregunta for caso in banco.casos]
    informe: dict = {"banco": banco.manifiesto.dataset_id, "repeticiones": repeticiones, "perfiles": {}}
    anterior = Path.cwd()
    for perfil in perfiles:
        with tempfile.TemporaryDirectory(prefix=f"rag_latencia_{perfil}_") as temporal:
            try:
                os.chdir(temporal)
                if main(["init"]) != 0:
                    raise RuntimeError(t("app.init_failed_for", profile=perfil))
                fijar_perfil(perfil)
                cargar_corpus_del_banco(manifiesto, banco, main)
                if main(["index"]) != 0:
                    raise RuntimeError(t("app.index_failed", what=perfil))
                motor = construir_motor(cargar_proyecto(), cfg_dominio=cargar_dominio())
                motor.calentar()
                totales: list[float] = []
                por_etapa: dict[str, list[float]] = {}
                for _ in range(repeticiones):
                    motor.retriever.olvidar_consultas()  # si no, solo la primera vuelta calcularía el vector
                    for pregunta in preguntas:
                        resultado = motor.consultar(pregunta, "latencia")
                        totales.append(resultado.diagnostico["contrato_http"]["latencia_ms"])
                        for etapa, ms in resultado.diagnostico.get("etapas", {}).items():
                            por_etapa.setdefault(etapa.removesuffix("_ms"), []).append(ms)
                motor.cerrar()
            finally:
                os.chdir(anterior)
        presupuesto = cargar_perfil_instalacion(perfil).presupuesto_p95_ms
        p95 = percentil(totales, 0.95)
        informe["perfiles"][perfil] = {
            "presupuesto_p95_ms": presupuesto,
            "total": {"p50": round(percentil(totales, 0.5), 1), "p95": round(p95, 1)},
            "etapas": {e: {"p50": round(percentil(v, 0.5), 1), "p95": round(percentil(v, 0.95), 1)}
                       for e, v in por_etapa.items()},
            "cumple_presupuesto": p95 <= presupuesto,
        }
    return informe


def comparar_reportes(rutas_artefactos: list[str], salida: str | Path):
    """Compara artefactos de ``ipsis evaluate`` y escribe el informe en ``salida``."""
    informe = comparar_artefactos([cargar_artefacto(ruta) for ruta in rutas_artefactos])
    destino = Path(salida)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(informe.model_dump_json(indent=2), encoding="utf-8")
    return informe, destino
