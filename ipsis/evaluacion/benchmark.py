"""Reporte del benchmark por perfiles (``ipsis benchmark --profiles``).

Funciones puras sobre observaciones ya producidas: compara en qué lugar sale la
fuente correcta (``reporte_lugares``), la latencia y el costo de cada perfil sobre los mismos
casos. Un banco de regresión sirve para **comparar** perfiles, no dice cómo irá
con los documentos de un cliente.
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from ipsis.evaluacion.metricas import CRITERIO, PRIMERAS, ObservacionEvaluacion, ReporteLugares, ResumenLugar
from ipsis.recursos.mensajes import t


def percentil(valores: list[float], q: float) -> float:
    """Percentil con interpolación lineal (el mismo de ``--latency-only``)."""
    ordenados = sorted(valores)
    if not ordenados:
        return 0.0
    posicion = (len(ordenados) - 1) * q
    abajo = int(posicion)
    arriba = min(abajo + 1, len(ordenados) - 1)
    return ordenados[abajo] + (ordenados[arriba] - ordenados[abajo]) * (posicion - abajo)


class Latencia(BaseModel):
    n: int
    p50: float
    p95: float
    etapas: dict[str, dict[str, float]] = Field(default_factory=dict)


def latencia_de(observaciones: list[ObservacionEvaluacion]) -> Latencia:
    """p50/p95 por consulta (motor ya calentado) y por etapa, desde las mediciones del propio motor."""
    totales = [o.latencia_ms for o in observaciones]
    por_etapa: dict[str, list[float]] = {}
    for o in observaciones:
        for etapa, ms in o.etapas_ms.items():
            por_etapa.setdefault(etapa.removesuffix("_ms"), []).append(ms)
    return Latencia(
        n=len(totales), p50=round(percentil(totales, 0.5), 1), p95=round(percentil(totales, 0.95), 1),
        etapas={e: {"p50": round(percentil(v, 0.5), 1), "p95": round(percentil(v, 0.95), 1)}
                for e, v in por_etapa.items()},
    )


class ModeloCargado(BaseModel):
    rol: str  # denso, reranker, lector
    id_hf: str
    parametros: int | None = None
    onnx_mb: float | None = None  # tamaño del archivo ONNX en caché; NO es la RAM usada


class ResultadoPerfil(BaseModel):
    nombre: str
    perfil: str
    presupuesto_p95_ms: int
    latencia: Latencia
    cumple_presupuesto: bool
    lugares: ReporteLugares
    modelos: list[ModeloCargado] = Field(default_factory=list)
    recuperacion: str = "hibrida"  # vectorial, hibrida o dispersa
    tiempo_indexado_s: float | None = None  # costo único, fuera de la latencia por consulta
    tono: str | None = None


class BancoUsado(BaseModel):
    dataset_id: str
    dataset_version: str
    uso: str
    idioma: str | None
    n_casos: int


class ReporteBenchmark(BaseModel):
    schema_version: int = 4
    criterio: str = CRITERIO
    bancos: list[BancoUsado]
    nota: str
    perfiles: list[ResultadoPerfil]
    artefactos: list[str] = Field(default_factory=list)  # ArtefactoEvaluacion por perfil y banco (ipsis compare)


def nota_de(bancos: list[BancoUsado]) -> str:
    regresion = any(b.uso == "regresion" for b in bancos)
    return t("evaluation.note_regression" if regresion else "evaluation.note_evaluation")


def codigo_salida(reporte: ReporteBenchmark) -> int:
    """≠ 0 si un perfil excede su presupuesto p95. El lugar de las fuentes se informa y lo juzga quien lo lee."""
    return int(any(not p.cumple_presupuesto for p in reporte.perfiles))


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------
def _de(resumen: ResumenLugar | None, campo: str) -> str:
    if resumen is None or not resumen.n:
        return "—"
    valor = getattr(resumen, campo)
    return f"{valor}/{resumen.n} ({valor / resumen.n:.0%})"


def markdown(reporte: ReporteBenchmark) -> str:
    perfil = t("evaluation.report_profile")
    lineas = [t("evaluation.report_title"), ""]
    for b in reporte.bancos:
        lineas.append(t("evaluation.report_bank", bank=f"{b.dataset_id}@{b.dataset_version}",
                        language=b.idioma or t("evaluation.report_project_language"), use=b.uso, cases=b.n_casos))
    primeras = reporte.perfiles[0].lugares.primeras if reporte.perfiles else PRIMERAS
    lineas += ["", f"> {reporte.nota}", "",
               t("evaluation.report_quality"), "",
               t("evaluation.report_quality_header", k=primeras),
               "|---|---|---|---|---|---|---|---|---|---|"]
    for p in reporte.perfiles:
        total, tipos = p.lugares.total, p.lugares.por_categoria
        lineas.append(
            f"| {p.nombre} | {_de(total, 'primera')} | {_de(total, 'entre_primeras')} | {total.n - total.publicada} | "
            f"{_de(tipos.get('exacta'), 'primera')} | {_de(tipos.get('parafrasis'), 'primera')} | "
            f"{p.latencia.p50} | {p.latencia.p95} | {p.presupuesto_p95_ms} | "
            f"{t('evaluation.report_yes') if p.cumple_presupuesto else t('evaluation.report_no')} |")
    idiomas = sorted({i for p in reporte.perfiles for i in p.lugares.por_idioma})
    if len(idiomas) > 1:
        lineas += ["", t("evaluation.report_by_language", k=primeras), "",
                   f"| {perfil} | " + " | ".join(idiomas) + " |", "|---|" + "---|" * len(idiomas)]
        for p in reporte.perfiles:
            celdas = [f"{_de(p.lugares.por_idioma.get(i), 'primera')} · {_de(p.lugares.por_idioma.get(i), 'entre_primeras')}"
                      for i in idiomas]
            lineas.append(f"| {p.nombre} | " + " | ".join(celdas) + " |")
    lineas += ["", t("evaluation.report_not_first"), ""]
    for p in reporte.perfiles:
        casos = [f for f in p.lugares.casos if f.respondible and f.lugar != 1]
        lineas.append(f"- **{p.nombre}**: " + (t("evaluation.report_none") if not casos else
                      "; ".join(f"`{f.caso_id}` «{f.pregunta}» ({f.lugar or t('evaluation.report_absent')})" for f in casos)))
    lineas += ["", t("evaluation.report_cost"), "",
               t("evaluation.report_cost_header"), "|---|---|---|---|"]
    for p in reporte.perfiles:
        modelos = "<br>".join(
            f"{m.rol}: {m.id_hf.split('/')[-1]} ({m.parametros / 1e6:.0f} M · "
            f"{'—' if m.onnx_mb is None else f'{m.onnx_mb:.0f} MB'})" for m in p.modelos) or "—"
        lineas.append(f"| {p.nombre} | {modelos} | {p.recuperacion} | "
                      f"{p.tiempo_indexado_s if p.tiempo_indexado_s is not None else '—'} |")
    lineas += ["", t("evaluation.report_onnx_note"), "",
               t("evaluation.report_stage_latency"), ""]
    etapas = list(dict.fromkeys(e for p in reporte.perfiles for e in p.latencia.etapas))
    lineas += [f"| {perfil} | " + " | ".join(etapas) + " |", "|---|" + "---|" * len(etapas)]
    for p in reporte.perfiles:
        lineas.append(f"| {p.nombre} | " + " | ".join(
            str(p.latencia.etapas.get(e, {}).get("p95", "—")) for e in etapas) + " |")
    return "\n".join(lineas) + "\n"


__all__ = [
    "BancoUsado", "Latencia", "ModeloCargado", "ReporteBenchmark",
    "ResultadoPerfil", "codigo_salida", "latencia_de", "markdown", "nota_de", "percentil",
]
