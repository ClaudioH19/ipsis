"""Puntuación incremental: presupuesto de trabajo, sin descartar el resto."""
from __future__ import annotations

import math
import time

from ipsis.consulta.v2.resultados import texto_reranking
from ipsis.nucleo.traza import ejecutar_modelo_con_traza


def preparar_vistas(originales, contextos):
    """Cada fuente lleva sus trozos encontrados, en el orden de la búsqueda, para que el reranker los lea.

    El texto fuente y sus offsets nunca se sustituyen por estas vistas. Los hijos
    estructurales ya incluyen sección/encabezados; legacy conserva su pasaje.
    """
    por_id = {c.chunk.chunk_id: (i, c) for i, c in enumerate(originales)}
    nuevos = []
    for c in contextos:
        hijos = c.chunk.metadata.get("hijos_recuperados", [c.chunk.chunk_id])
        vistas = sorted((_vista(*por_id[i], c.chunk) for i in hijos if i in por_id), key=lambda v: v["orden"])
        if not vistas:
            nuevos.append(c)
            continue
        ch = c.chunk.model_copy(deep=True)
        ch.metadata["vistas_reranking"] = vistas
        ch.metadata["vista_reranking"] = vistas[0]  # la que representa a la fuente mientras no se lea otra mejor
        nuevos.append(c.model_copy(update={"chunk": ch}))
    return nuevos


def _vista(orden, origen, fuente):
    hijo = origen.chunk
    if hijo.doc_id != fuente.doc_id or hijo.version != fuente.version:
        raise ValueError("vista de reranking de otro documento o versión")
    return {"texto": texto_reranking(origen), "chunk_id": hijo.chunk_id, "orden": orden,
            "offset_inicio": hijo.offset_inicio, "offset_fin": hijo.offset_fin,
            "origen": "hijo_recuperado" if hijo.chunk_id != fuente.chunk_id else "pasaje"}


def trozos_pendientes(candidatos):
    """``(chunk_id de la fuente, vista)`` de las fuentes sin puntuar, en el orden de la búsqueda."""
    trozos = []
    for i, c in enumerate(candidatos):
        if c.signals.reranker_score is None:
            vistas = c.chunk.metadata.get("vistas_reranking") or [{"texto": texto_reranking(c), "orden": i}]
            trozos.extend((c.chunk.chunk_id, v) for v in vistas)
    return sorted(trozos, key=lambda t: t[1]["orden"])


def puntuar_progresivo(candidatos, pregunta, reranker, opciones, *, limite,
                      reloj=time.perf_counter, estimado_ms=None):
    """Conserva puntuados y pendientes; no inicia un lote que no cabe estimado.

    Lee los ``rerank_candidatos`` primeros trozos, aunque varios sean de la misma
    fuente, y cada fuente vale lo que su mejor trozo leído, que pasa a representarla.

    `limite` es absoluto, después de reservar el costo de publicación. El
    estimador se actualiza con cada lote; no constituye un plazo duro de ONNX.
    """
    trozos = trozos_pendientes(candidatos)
    cola = trozos[:opciones["rerank_candidatos"]] if reranker is not None else []
    coste = estimado_ms or 100.0
    leidos, mejores = 0, {}
    lotes = []
    if reranker is not None:
        lote = opciones["lote_reranker"]
        for i in range(0, len(cola), lote):
            grupo = cola[i:i + lote]
            disponible_ms = (limite - reloj()) * 1000
            if disponible_ms <= coste * len(grupo) * 1.25:
                break
            textos = [vista["texto"] for _, vista in grupo]
            inicio = reloj()
            scores = ejecutar_modelo_con_traza("reranker", pregunta, textos, reranker.puntuar)
            duracion = max(0.0, (reloj() - inicio) * 1000)
            if len(scores) != len(grupo):
                raise ValueError("reranker no devolvió un puntaje por candidato")
            if not all(math.isfinite(s) for s in scores):
                raise ValueError("reranker devolvió un puntaje no finito")
            coste = max(duracion / len(grupo), coste * 0.5, 1.0)
            lotes.append({"chunk_ids": [fuente for fuente, _ in grupo],
                          "caracteres": [len(t) for t in textos], "duracion_ms": round(duracion, 2)})
            leidos += len(grupo)
            for (fuente, vista), score in zip(grupo, scores, strict=True):
                if fuente not in mejores or score > mejores[fuente][0]:
                    mejores[fuente] = (float(score), vista)
    actuales = [_puntuado(c, *mejores[c.chunk.chunk_id]) if c.chunk.chunk_id in mejores else c for c in candidatos]
    puntuados = sorted((c for c in actuales if c.signals.reranker_score is not None),
                       key=lambda c: (-c.signals.reranker_score, c.chunk.chunk_id))
    # Un logit del modelo y un score híbrido no se comparan numéricamente.
    puntuados = [c.model_copy(update={"signals": c.signals.model_copy(
        update={"reranker_rank": i + 1})}) for i, c in enumerate(puntuados)]
    restantes = [c for c in actuales if c.signals.reranker_score is None]
    return puntuados + restantes, {
        "puntuados_esta_pagina": len(mejores), "trozos_leidos": leidos, "puntuados_disponibles": len(puntuados),
        "pendientes": len(restantes), "candidatos_conservados": len(actuales),
        "presupuesto_agotado": leidos < len(cola),
        "limite_candidatos_alcanzado": leidos == opciones["rerank_candidatos"] and len(trozos) > leidos,
        "orden": "puntuados_primero_pendientes_en_orden_hibrido",
        "estimado_ms_por_pasaje": coste, "lotes": lotes}


def _puntuado(candidato, score, vista):
    cambios = {"signals": candidato.signals.model_copy(update={"reranker_score": score})}
    if "vistas_reranking" in candidato.chunk.metadata:
        cambios["chunk"] = candidato.chunk.model_copy(
            update={"metadata": {**candidato.chunk.metadata, "vista_reranking": vista}})
    return candidato.model_copy(update=cambios)
