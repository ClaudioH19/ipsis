"""Medidas de un banco de evaluación: en qué lugar sale la fuente correcta.

El motor publica fuentes literales y no decide una respuesta (ADR 0012), así que se mide lo que ve la
persona: si la primera fuente muestra la respuesta marcada en el banco y si la muestra alguna de las
primeras. Las preguntas sin respuesta en los documentos no tienen fuente correcta y no cuentan.
"""
from __future__ import annotations

import math
from collections import defaultdict
from statistics import mean
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from ipsis.evaluacion.banco import BancoEvaluacion, CasoEvaluacion
from ipsis.nucleo.esquemas import EvidenceSpan

# Cambia cuando cambia lo que se cuenta: dos informes con distinto criterio no se comparan.
CRITERIO = "lugar_de_la_fuente_v3"
PRIMERAS = 3


class ObservacionEvaluacion(BaseModel):
    """Lo que publicó el motor para un caso: sus fuentes, en orden, y lo que tardó."""

    model_config = ConfigDict(extra="forbid")

    caso_id: str
    backend: str
    estado: str
    evidencias: list[EvidenceSpan] = Field(default_factory=list)
    # Lugar de cada evidencia. Vacío: su orden. Un mensaje partido en varias preguntas tiene varias «primeras».
    lugares: list[int] = Field(default_factory=list)
    latencia_ms: float = Field(default=0, ge=0)
    etapas_ms: dict[str, float] = Field(default_factory=dict)
    idioma: str | None = None


class ResumenLugar(BaseModel):
    """Conteos sobre las preguntas con respuesta marcada (``n``)."""

    n: int
    primera: int  # la primera fuente muestra la respuesta
    entre_primeras: int  # la muestra alguna de las primeras
    publicada: int  # la muestra alguna de las publicadas


class FilaCaso(BaseModel):
    caso_id: str
    idioma: str | None
    split: str
    categoria: str
    pregunta: str
    respondible: bool
    lugar: int | None  # de la primera fuente correcta; None si no salió o si no hay respuesta marcada


class ReporteLugares(BaseModel):
    primeras: int
    total: ResumenLugar
    por_categoria: dict[str, ResumenLugar]
    por_idioma: dict[str, ResumenLugar]
    casos: list[FilaCaso]


class ReporteMetricas(BaseModel):
    schema_version: int = 3
    criterio: str = CRITERIO
    dataset_id: str
    dataset_version: str
    n_casos: int
    lugares: ReporteLugares
    # Fuentes cuyo texto no es el del documento en sus offsets. Debe ser 0 (ADR 0001).
    fuentes_no_literales: int
    latencia_media_ms: float
    latencia_p95_ms: float
    latencia_etapas_media_ms: dict[str, float]


class ArtefactoEvaluacion(BaseModel):
    schema_version: int = 3
    backend: str
    dataset_id: str
    dataset_version: str
    dataset_sha256: str
    configuracion_sha256: str
    configuracion: dict[str, Any]
    indice: dict[str, Any]
    reporte: ReporteMetricas
    observaciones: list[ObservacionEvaluacion] = Field(default_factory=list)
    tono: str | None = None


def muestra_la_respuesta(caso: CasoEvaluacion, fuente: EvidenceSpan) -> bool:
    """La fuente contiene entera la respuesta literal, en el lugar del documento que marcó el banco."""
    literal = caso.respuesta_literal
    if not literal:
        return False
    for esperada in caso.evidencias:
        if fuente.doc_id != esperada.doc_id:
            continue
        desde = esperada.texto.find(literal)
        while desde >= 0:
            inicio = esperada.offset_inicio + desde
            if fuente.offset_inicio <= inicio and inicio + len(literal) <= fuente.offset_fin:
                return True
            desde = esperada.texto.find(literal, desde + 1)
    return False


def lugar_correcto(caso: CasoEvaluacion, observacion: ObservacionEvaluacion) -> int | None:
    """Lugar de la primera fuente que muestra la respuesta, desde 1; ``None`` si no salió."""
    lugares = observacion.lugares or range(1, len(observacion.evidencias) + 1)
    return min((lugar for lugar, fuente in zip(lugares, observacion.evidencias, strict=True)
                if muestra_la_respuesta(caso, fuente)), default=None)


def resumir(filas: list[FilaCaso], primeras: int = PRIMERAS) -> ResumenLugar:
    lugares = [f.lugar for f in filas if f.respondible]
    return ResumenLugar(
        n=len(lugares),
        primera=sum(lugar == 1 for lugar in lugares),
        entre_primeras=sum(lugar is not None and lugar <= primeras for lugar in lugares),
        publicada=sum(lugar is not None for lugar in lugares),
    )


def reporte_lugares(pares: list[tuple[CasoEvaluacion, ObservacionEvaluacion]],
                    primeras: int = PRIMERAS) -> ReporteLugares:
    """Acepta pares de varios bancos (p. ej. es, en y pt) a la vez."""
    filas = [FilaCaso(caso_id=caso.id, idioma=obs.idioma, split=caso.split, categoria=caso.categoria.value,
                      pregunta=caso.pregunta, respondible=caso.respondible, lugar=lugar_correcto(caso, obs))
             for caso, obs in pares]

    def por(campo: str) -> dict[str, ResumenLugar]:
        grupos: dict[str, list[FilaCaso]] = defaultdict(list)
        for fila in filas:
            if fila.respondible and getattr(fila, campo):
                grupos[getattr(fila, campo)].append(fila)
        return {nombre: resumir(grupo, primeras) for nombre, grupo in sorted(grupos.items())}

    return ReporteLugares(primeras=primeras, total=resumir(filas, primeras), por_categoria=por("categoria"),
                          por_idioma=por("idioma"), casos=filas)


def _percentil_95(valores: list[float]) -> float:
    if not valores:
        return 0.0
    ordenados = sorted(valores)
    return float(ordenados[max(0, math.ceil(0.95 * len(ordenados)) - 1)])


def evaluar_observaciones(
    banco: BancoEvaluacion,
    observaciones: list[ObservacionEvaluacion],
    documentos: dict[str, str],
    *,
    primeras: int = PRIMERAS,
) -> ReporteMetricas:
    if primeras < 1:
        raise ValueError("primeras debe ser positivo")
    por_id = {observacion.caso_id: observacion for observacion in observaciones}
    if len(por_id) != len(observaciones):
        raise ValueError("hay observaciones duplicadas")
    if set(por_id) != {caso.id for caso in banco.casos}:
        raise ValueError("las observaciones no coinciden exactamente con los casos del banco")
    latencias = [o.latencia_ms for o in observaciones]
    etapas: dict[str, list[float]] = defaultdict(list)
    for observacion in observaciones:
        for nombre, valor in observacion.etapas_ms.items():
            etapas[nombre].append(valor)
    return ReporteMetricas(
        dataset_id=banco.manifiesto.dataset_id,
        dataset_version=banco.manifiesto.dataset_version,
        n_casos=len(observaciones),
        lugares=reporte_lugares([(caso, por_id[caso.id]) for caso in banco.casos], primeras),
        fuentes_no_literales=sum(
            documentos.get(e.doc_id, "")[e.offset_inicio:e.offset_fin] != e.texto
            for o in observaciones for e in o.evidencias),
        latencia_media_ms=round(mean(latencias), 1) if latencias else 0.0,
        latencia_p95_ms=_percentil_95(latencias),
        latencia_etapas_media_ms={nombre: round(mean(valores), 1) for nombre, valores in sorted(etapas.items())},
    )


__all__ = [
    "CRITERIO", "PRIMERAS", "ArtefactoEvaluacion", "FilaCaso", "ObservacionEvaluacion", "ReporteLugares",
    "ReporteMetricas", "ResumenLugar", "evaluar_observaciones", "lugar_correcto", "muestra_la_respuesta",
    "reporte_lugares", "resumir",
]
