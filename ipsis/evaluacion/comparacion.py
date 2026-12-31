"""Consolidación reproducible de ejecuciones de evaluación comparables."""
from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict

from ipsis.evaluacion.metricas import CRITERIO, ArtefactoEvaluacion, ResumenLugar
from ipsis.recursos.mensajes import t


class FilaComparacion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    backend: str
    configuracion_sha256: str
    indice: dict
    lugares: ResumenLugar
    latencia_media_ms: float
    latencia_p95_ms: float


class InformeComparativo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 3
    criterio: str = CRITERIO
    dataset_id: str
    dataset_version: str
    dataset_sha256: str
    primeras: int
    filas: list[FilaComparacion]


def cargar_artefacto(ruta: str | Path) -> ArtefactoEvaluacion:
    """Un informe de ``ipsis evaluate``. Los medidos con otro criterio se rechazan: sus cifras no significan lo mismo."""
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    reporte = datos.get("reporte") if isinstance(datos, dict) else None
    if not isinstance(reporte, dict):
        raise ValueError(t("evaluation.not_a_report", file=ruta))
    if reporte.get("criterio") != CRITERIO:
        raise ValueError(t("evaluation.compare_criterion", file=ruta))
    return ArtefactoEvaluacion.model_validate(datos)


def comparar_artefactos(artefactos: list[ArtefactoEvaluacion]) -> InformeComparativo:
    if len(artefactos) < 2:
        raise ValueError(t("evaluation.compare_two"))
    nombres = [artefacto.backend for artefacto in artefactos]
    if len(nombres) != len(set(nombres)):
        raise ValueError(t("evaluation.compare_labels"))

    def identidad(artefacto: ArtefactoEvaluacion) -> tuple:
        return (artefacto.dataset_id, artefacto.dataset_version, artefacto.dataset_sha256,
                artefacto.reporte.lugares.primeras)

    referencia = artefactos[0]
    if any(identidad(artefacto) != identidad(referencia) for artefacto in artefactos[1:]):
        raise ValueError(t("evaluation.compare_identity"))
    return InformeComparativo(
        dataset_id=referencia.dataset_id,
        dataset_version=referencia.dataset_version,
        dataset_sha256=referencia.dataset_sha256,
        primeras=referencia.reporte.lugares.primeras,
        filas=[FilaComparacion(
            backend=artefacto.backend,
            configuracion_sha256=artefacto.configuracion_sha256,
            indice=artefacto.indice,
            lugares=artefacto.reporte.lugares.total,
            latencia_media_ms=artefacto.reporte.latencia_media_ms,
            latencia_p95_ms=artefacto.reporte.latencia_p95_ms,
        ) for artefacto in artefactos],
    )


__all__ = ["FilaComparacion", "InformeComparativo", "cargar_artefacto", "comparar_artefactos"]
