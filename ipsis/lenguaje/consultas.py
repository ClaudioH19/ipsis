"""Comprensión determinista de la consulta: qué relación se pregunta y sobre qué.

En «¿cuándo empieza la compra?» se pregunta por el **inicio** (la relación) de la
**compra** (el tema). «empieza» no suele estar en el documento, así que contarla como
tema confunde a quien compara términos: la memoria de conversación
(``ipsis.consulta.seguimiento``) y las equivalencias del proyecto (``ipsis.lenguaje.sinonimos``).

Cada paquete de idioma declara sus intenciones (``intenciones`` en
``ipsis/recursos/idiomas/<idioma>.yaml``): patrones que las reconocen en la pregunta. Las
palabras de la relación no cuentan como contenido (``terminos_de_contenido``).

No reescribe la pregunta ni inventa texto. Los patrones se escriben en minúsculas y sin
tildes; se comparan como palabras completas.
"""
from __future__ import annotations

import re
from collections import OrderedDict
from dataclasses import dataclass, field

from ipsis.lenguaje.lexico_base import (
    plano as _plano_lexico, grupos_por_raiz as _grupos_lexicos,
    terminos_genericos as _genericos_lexicos,
)

@dataclass(frozen=True)
class Comprension:
    intencion: str | None = None
    relacion: str = ""  # el texto de la pregunta que la reconoció
    terminos_relacion: frozenset[str] = field(default_factory=frozenset)  # stems


def plano(texto: str) -> str:
    return _plano_lexico(texto)


def _como_palabras(patron: str) -> str:
    return rf"(?<!\w)(?:{patron})(?!\w)"


def comprender(pregunta: str, paquete) -> Comprension:
    """La primera intención del paquete cuyo patrón aparece en la pregunta."""
    intenciones = getattr(paquete, "intenciones", None) or {}
    texto = plano(pregunta)
    for nombre, intencion in intenciones.items():
        for patron in intencion.patrones:
            encontrado = re.search(_como_palabras(patron), texto)
            if encontrado:
                from ipsis.lenguaje.texto import terminos

                # Solo las palabras escritas en los patrones son de la relación: en
                # «when does the purchase start» el patrón abarca «the purchase»,
                # que es el tema y no se quita.
                vocabulario = {p for patron_i in intencion.patrones for p in re.findall(r"[a-z]+", patron_i)}
                relacion = " ".join(p for p in encontrado.group(0).split() if p in vocabulario)
                return Comprension(
                    intencion=nombre,
                    relacion=encontrado.group(0),
                    terminos_relacion=frozenset(terminos(relacion, paquete)) if relacion else frozenset(),
                )
    return Comprension()


def terminos_de_contenido(pregunta: str, paquete, estadisticas=None, *, sin_genericas: bool = True) -> list[str]:
    """Los términos de contenido de la pregunta sin las palabras de su relación
    que no están en el corpus («empieza» en «¿cuándo empieza la compra?»: la
    respuesta dice «Una vez aprobado…»). Una palabra de la relación que sí está
    («até» en «Até quando posso pedir o reembolso?» y en su respuesta) se queda:
    ayuda a buscar. Sin ``estadisticas`` se quitan todas. Si la relación
    fuera todo lo que hay, se dejan los términos completos.

    Memoizado por pregunta, paquete y estadísticas."""
    df = getattr(estadisticas, "df", None)
    clave = (pregunta, id(paquete), id(estadisticas), id(df), len(df) if df is not None else -1, sin_genericas)
    if clave in _CONTENIDO:
        _CONTENIDO.move_to_end(clave)
        return list(_CONTENIDO[clave][1])
    salida = _terminos_de_contenido(pregunta, paquete, estadisticas, sin_genericas)
    # Guarda paquete y estadísticas junto al resultado para que sus id no se reutilicen.
    _CONTENIDO[clave] = ((paquete, estadisticas), tuple(salida))
    if len(_CONTENIDO) > 64:
        _CONTENIDO.popitem(last=False)
    return salida


_CONTENIDO: OrderedDict = OrderedDict()


def _terminos_de_contenido(pregunta: str, paquete, estadisticas, sin_genericas: bool) -> list[str]:
    from ipsis.lenguaje.lexico import terminos_pregunta

    tq = terminos_pregunta(pregunta, paquete)
    sinonimos = sinonimos_presentes(pregunta, paquete, estadisticas) if estadisticas is not None else {}
    if sinonimos:
        # «necesita» no está y «requieren» sí: cuenta el sinónimo, no la ausencia.
        from ipsis.lenguaje.texto import terminos

        reemplazos = {raiz: [r for f in formas for r in terminos_pregunta(f, paquete)]
                      for p, formas in sinonimos.items() for raiz in terminos(p, paquete)}
        tq = list(dict.fromkeys(r for t in tq for r in reemplazos.get(t, [t])))
    relacion = comprender(pregunta, paquete).terminos_relacion
    df = getattr(estadisticas, "df", None)
    quitar = {t for t in relacion if df is None or df.get(t, 0) == 0}
    sin_relacion = [t for t in tq if t not in quitar]
    if not sin_genericas:
        return sin_relacion or tq
    # «hace» en «¿desde cuándo se hace la compra?» no es contenido.
    genericos = terminos_genericos(paquete)
    return [t for t in sin_relacion if t not in genericos] or sin_relacion or tq


def sinonimos_presentes(pregunta: str, paquete, estadisticas) -> dict[str, list[str]]:
    """Para cada palabra de la pregunta que no está en el corpus («necesita»), las
    formas de sus sinónimos que sí están («requieren»), según los grupos del
    paquete (``sinonimos``). Una palabra que ya está en el corpus nunca se toca, y
    tampoco las de la relación («empieza» en «¿cuándo empieza la compra?»):
    «inicia» traería otro tema."""
    grupos = _grupos_por_raiz(paquete)
    df = getattr(estadisticas, "df", None)
    if df is None:
        return {}
    clave = (pregunta, id(paquete), id(df), len(df))
    if clave in _PRESENTES:
        _PRESENTES.move_to_end(clave)
        return {k: list(v) for k, v in _PRESENTES[clave][1].items()}
    salida = _sinonimos_presentes(pregunta, paquete, grupos, df)
    from ipsis.lenguaje.sinonimos import expansion_dominio

    salida.update(expansion_dominio(pregunta, paquete, estadisticas))
    _PRESENTES[clave] = ((paquete, df), salida)
    if len(_PRESENTES) > 64:
        _PRESENTES.popitem(last=False)
    return {k: list(v) for k, v in salida.items()}


# Guarda el paquete y el df junto al resultado para que sus id no se reutilicen.
_PRESENTES: OrderedDict = OrderedDict()


def _sinonimos_presentes(pregunta, paquete, grupos, df) -> dict[str, list[str]]:
    from ipsis.lenguaje.lexico import terminos_pregunta
    from ipsis.lenguaje.texto import terminos

    contenido = set(terminos_pregunta(pregunta, paquete)) - comprender(pregunta, paquete).terminos_relacion
    salida: dict[str, list[str]] = {}
    for palabra in plano(pregunta).split():
        raices = terminos(palabra, paquete)
        if len(raices) != 1 or raices[0] not in contenido or df.get(raices[0], 0) > 0:
            continue
        presentes = [f for grupo in grupos.get(raices[0], ()) for f, rs in grupo
                     if any(df.get(r, 0) > 0 for r in rs)]
        if presentes:
            salida[palabra] = list(dict.fromkeys(presentes))
    return salida


def terminos_genericos(paquete) -> frozenset[str]:
    return _genericos_lexicos(paquete)


def _grupos_por_raiz(paquete) -> dict[str, list[list[tuple[str, tuple[str, ...]]]]]:
    return _grupos_lexicos(paquete)


__all__ = ["Comprension", "comprender", "plano", "sinonimos_presentes", "terminos_de_contenido", "terminos_genericos"]
