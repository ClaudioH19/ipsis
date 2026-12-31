"""Mide la memoria de la conversación: qué hereda cada turno y en qué lugar sale la fuente correcta, con y sin ella.

    python tests/datos/banco_conversaciones/medir.py <salida.json> [light,medium] [es,en,pt]

Tres pruebas por idioma, cada una sobre los documentos de su banco:

- ``conversaciones`` e ``informales``: conversaciones escritas a mano. «Seguimientos» son los turnos con ``hereda: true``.
- ``sueltas``: las preguntas de los bancos de consultas, informal, garantías y validación, barajadas con una semilla
  fija y hechas una tras otra en **una** conversación. Ninguna depende de la anterior, así que nada debería cambiar:
  es lo que cuesta la memoria a quien pregunta varias cosas seguidas. Solo se comparan las que heredaron.

``herencia_indebida`` cuenta los turnos con ``hereda: false`` que heredaron; ``herencia_perdida``, al revés. El lugar es
el de la primera fuente que muestra la respuesta entera. Sin memoria, la misma pregunta se busca en una conversación nueva.
"""
from __future__ import annotations

import contextlib
import copy
import io
import json
import os
import random
import sys
import tempfile
from pathlib import Path

import yaml

RAIZ = Path(__file__).resolve().parent
DATOS = RAIZ.parent
IDIOMAS = ("es", "en", "pt")
# Carpeta con los documentos -> bancos cuyas preguntas se hacen sobre ellos.
SUELTAS = {"banco_consultas": ("banco_consultas", "banco_informal"), "banco_garantias": ("banco_garantias",),
           "banco_validacion": ("banco_validacion",)}
SEMILLA, PRIMERAS, PLAZO_MS = 7, 3, 60_000


def _yaml(ruta: Path) -> list[dict]:
    return yaml.safe_load(ruta.read_text(encoding="utf-8"))


def _lugar(resultado, esperado: str | None) -> int | None:
    if not esperado:
        return None
    return next((i for i, e in enumerate(resultado.evidencias, start=1) if esperado in e.texto), None)


def recorrer(motor, turnos: list[dict], *, solo_heredados: bool = False) -> list[dict]:
    """Los turnos de una conversación. ``solo_heredados``: el lugar se mide solo en los que heredan (los demás dan lo mismo)."""
    from ipsis.consulta.seguimiento import MemoriaConversacion

    # Sin límite de tiempo: que la máquina esté ocupada no puede cambiar el resultado.
    motor.opciones = {**motor.opciones, "presupuesto_consulta_ms": PLAZO_MS}
    motor.memoria, charla, salida = MemoriaConversacion(), None, []
    reranker, lector = motor.reranker, motor.lector

    def preguntar(turno, conversacion=None, rapido=False):
        if rapido:
            motor.reranker = motor.lector = None  # qué se hereda no depende de ellos
        try:
            return motor.consultar_con_presupuesto(turno["pregunta"], "medir", PLAZO_MS, conversacion=conversacion)
        finally:
            motor.reranker, motor.lector = reranker, lector

    for turno in turnos:
        esperado, previa = turno.get("respuesta"), copy.deepcopy(motor.memoria._sesiones.get(charla)) if charla else None
        r = preguntar(turno, charla, rapido=solo_heredados)
        heredado = r.contrato_http.get("heredado", "")
        fila = {"pregunta": turno["pregunta"], "hereda": turno.get("hereda"), "heredado": heredado, "respondible": bool(esperado)}
        if esperado and heredado and solo_heredados and (reranker or lector):
            motor.memoria._sesiones[charla] = previa  # el mismo turno, ahora con los modelos
            r = preguntar(turno, charla)
            assert r.contrato_http.get("heredado") == heredado
        charla = r.contrato_http.get("conversacion", charla)
        if esperado and (heredado or not solo_heredados):
            fila["con"] = _lugar(r, esperado)
            fila["sin"] = _lugar(preguntar(turno), esperado) if heredado else fila["con"]
        salida.append(fila)
    return salida


def resumir(filas: list[dict]) -> dict:
    def lugares(grupo: list[dict]) -> dict:
        medidos = [f for f in grupo if "con" in f]
        return {"n": len(medidos), **{f"{cual}_{nombre}": sum(bool(f[cual]) and f[cual] <= tope for f in medidos)
                                      for cual in ("sin", "con") for nombre, tope in (("primera", 1), ("primeras", PRIMERAS))}}

    return {"turnos": len(filas), "heredan": sum(bool(f["heredado"]) for f in filas),
            "herencia_indebida": sum(bool(f["heredado"]) and f["hereda"] is False for f in filas),
            "herencia_perdida": sum(not f["heredado"] and f["hereda"] is True for f in filas),
            "seguimientos": lugares([f for f in filas if f["hereda"]]),
            "heredados_con_respuesta": lugares([f for f in filas if f["heredado"]]),
            "otras": lugares([f for f in filas if not f["hereda"]])}


def pruebas(idioma: str, corpus: str) -> dict[str, list[list[dict]]]:
    """Nombre de la prueba -> conversaciones, para los documentos de ``corpus``."""
    casos = [c for banco in SUELTAS[corpus] for c in _yaml(DATOS / banco / idioma / "casos.yaml")]
    random.Random(SEMILLA).shuffle(casos)
    salida = {f"sueltas_{corpus.removeprefix('banco_')}": [[{"pregunta": c["pregunta"], "respuesta": c.get("respuesta")}
                                                           for c in casos]]}
    if corpus == "banco_consultas":
        salida |= {n: [c["turnos"] for c in _yaml(RAIZ / idioma / f"{n}.yaml")] for n in ("conversaciones", "informales")}
    return salida


def medir_motor(motor, idioma: str, corpus: str) -> dict:
    salida = {}
    for nombre, conversaciones in pruebas(idioma, corpus).items():
        filas = [f for turnos in conversaciones for f in recorrer(motor, turnos, solo_heredados=nombre.startswith("sueltas"))]
        salida[nombre] = {"resumen": resumir(filas), "turnos": filas}
    return salida


def medir(idioma: str, perfil: str, corpus: str) -> dict:
    from ipsis.aplicacion.consulta import construir_motor_del_proyecto
    from ipsis.cli import main
    from ipsis.lenguaje.entidades import configurar_idioma, configurar_perfil, idioma_activo, perfil_activo

    previo, anterior = (idioma_activo(), perfil_activo()), Path.cwd()
    with tempfile.TemporaryDirectory(prefix=f"conversaciones_{idioma}_{perfil}_", ignore_cleanup_errors=True) as tmp:
        motor = None
        try:
            os.chdir(tmp)
            with contextlib.redirect_stdout(io.StringIO()):
                assert main(["init", "--profile", perfil, "--language", idioma]) == 0
                assert main(["load", str(DATOS / corpus / idioma / "corpus")]) == 0
                assert main(["index"]) == 0
            motor = construir_motor_del_proyecto()
            return medir_motor(motor, idioma, corpus)
        finally:
            if motor is not None:
                motor.cerrar()
            os.chdir(anterior)
            configurar_idioma(previo[0])
            configurar_perfil(previo[1])


def linea(perfil: str, idioma: str, nombre: str, r: dict) -> str:
    def cambio(g: dict) -> str:
        return (f"primera {g['sin_primera']} → {g['con_primera']}, entre las {PRIMERAS} primeras "
                f"{g['sin_primeras']} → {g['con_primeras']} de {g['n']}")

    if nombre.startswith("sueltas"):
        return (f"{perfil} {idioma} {nombre}: heredan {r['heredan']} de {r['turnos']}; de esas, con respuesta: "
                f"{cambio(r['heredados_con_respuesta'])}")
    return (f"{perfil} {idioma} {nombre}: seguimientos {cambio(r['seguimientos'])}; otras {cambio(r['otras'])}; "
            f"herencia indebida {r['herencia_indebida']}, perdida {r['herencia_perdida']}")


def main_cli(argv: list[str]) -> None:
    salida = Path(argv[0])
    perfiles = (argv[1] if len(argv) > 1 else "light,medium").split(",")
    idiomas = (argv[2] if len(argv) > 2 else ",".join(IDIOMAS)).split(",")
    resultado: dict = {}
    for perfil in perfiles:
        for idioma in idiomas:
            for corpus in SUELTAS:
                medido = medir(idioma, perfil, corpus)
                resultado.setdefault(perfil, {}).setdefault(idioma, {}).update(medido)
                for nombre, m in medido.items():
                    print(linea(perfil, idioma, nombre, m["resumen"]), flush=True)
    salida.write_text(json.dumps(resultado, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main_cli(sys.argv[1:])
