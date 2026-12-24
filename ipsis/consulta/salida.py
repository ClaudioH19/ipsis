"""Construcción del resultado y adaptador de salida, sin decisiones semánticas."""
from __future__ import annotations

from ipsis.nucleo.esquemas import AssistantResult, AssistantState


def construir_resultado(*, estado, motivo, mensaje, confianza, latencia_ms, plan,
                        diagnostico, evidencias=None, fragmentos_http=None,
                        bloques=None, modo_respuesta=None):
    estados_http = {
        AssistantState.RELACIONADO: "relacionado", AssistantState.CONVERSACIONAL: "conversacional",
        AssistantState.SIN_RESPUESTA: "sin_respuesta",
    }
    contrato = {
        "estado": estados_http[estado], "nivel_servicio": "normal", "respuesta": mensaje,
        "bloques": bloques or [{"tipo": "mensaje", "texto": mensaje}], "plan": plan,
        "fragmentos": fragmentos_http or [], "confianza": confianza, "latencia_ms": latencia_ms,
    }
    if modo_respuesta is not None:
        contrato["modo_respuesta"] = modo_respuesta
    if estado == AssistantState.CONVERSACIONAL and motivo.startswith("conversacional:"):
        contrato["categoria_conversacional"] = motivo.split(":", 1)[1]
    detalles = {**diagnostico, "contrato_http": contrato}
    return AssistantResult(estado=estado, motivo=motivo, mensaje_usuario=mensaje,
                           evidencias=evidencias or [], confianza=confianza,
                           contrato_http=contrato, diagnostico=detalles)
