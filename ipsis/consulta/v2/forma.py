"""Forma de una página de resultados (ADR 0010).

Describe cómo se parecen entre sí las primeras fuentes publicadas, para que el widget elija el mensaje y la disposición
(«Esto dice…», «Depende de tu caso», «Lo encontré en dos documentos»). **No cambia qué se publica ni su orden**: es una
función pura sobre lo ya publicado, y una descripción de la página, no una afirmación de que la primera fuente responda
(ADR 0001, ADR 0010).

Cada fuente es un ``dict`` con ``score``, ``tipo_puntaje``, ``doc_id``, ``seccion_path`` (lista) y ``alcance``.

Formas, en este orden de decisión:

* ``clara``: la primera fuente se separa de la segunda por al menos ``margen_claro`` (solo con un margen medido);
* ``variantes``: las dos primeras son casos de lo mismo: salen del mismo documento y sus nombres solo cambian en una o dos
  palabras («Práctica Profesional I», «Práctica Inicial»). También si lo son la primera y otra, y la pregunta habla de eso, o
  si la primera los distingue en su propio texto (``ipsis/consulta/v2/casos.py``). Si la pregunta ya dice cuál de ellos es, no
  hay nada que elegir;
* ``documentos``: las dos primeras vienen de documentos distintos;
* ``neutral``: cualquier otro caso, la función apagada o una sola fuente.
"""
from __future__ import annotations

import re
from collections.abc import Callable

from ipsis.lenguaje.lexico_base import plano

FORMAS = ("clara", "variantes", "documentos", "neutral")

PALABRAS_DISTINTAS = 2  # cuántas pueden cambiar entre los nombres de dos casos
LETRAS_EN_COMUN = 4     # lo que mide, al menos, una palabra que los une: «de» o «Art.» no dicen de qué son
_NUMERACION = re.compile(r"\W*(?:(?:[ivxlc]+|\d+|[a-z])(?:\s?\.\s?\d+)*\s*[.):\-]+\s+|\d+(?:\.\d+)+\s+)+", re.IGNORECASE)


def margen(fuentes: list[dict]) -> float | None:
    """``score`` de la primera fuente menos el de la segunda.

    ``None`` si hay menos de dos fuentes, si falta algún puntaje o si no son del mismo tipo (un logit del reranker y un
    puntaje de recuperación no se restan).
    """
    if len(fuentes) < 2:
        return None
    primera, segunda = fuentes[0], fuentes[1]
    if primera.get("score") is None or segunda.get("score") is None:
        return None
    if primera.get("tipo_puntaje") != segunda.get("tipo_puntaje"):
        return None
    return float(primera["score"]) - float(segunda["score"])


def _padre(fuente: dict) -> tuple:
    return tuple((fuente.get("seccion_path") or [])[:-1])


def _nombres(a: dict, b: dict) -> tuple[str, str] | None:
    """Los nombres que podrían ser dos casos de un documento: sus alcances o, si son secciones hermanas, sus títulos."""
    if a.get("doc_id") != b.get("doc_id"):
        return None
    if a.get("alcance") and b.get("alcance") and a["alcance"] != b["alcance"]:
        return a["alcance"], b["alcance"]
    ruta_a, ruta_b = tuple(a.get("seccion_path") or ()), tuple(b.get("seccion_path") or ())
    return (ruta_a[-1], ruta_b[-1]) if ruta_a != ruta_b and _padre(a) and _padre(a) == _padre(b) else None


def lo_que_cambia(a: dict, b: dict, partes_documento: frozenset[str] = frozenset(),
                  habla_de: Callable[[str], bool] | None = None) -> tuple[str, str] | None:
    """Lo que distingue a dos casos («Profesional I», «Inicial»), o ``None`` si sus nombres no son variantes de uno mismo.
    Con ``habla_de``, lo que comparten tiene que ser algo de lo que habla la pregunta.

    Dos secciones vecinas cualesquiera («Formato», «Duración») no son casos. Tampoco las que solo cuentan
    (``partes_documento``: «Artículo 8», «Artículo 9»), un tema y su detalle («Seguro», «Seguro escolar») ni las preguntas
    de una lista de preguntas frecuentes."""
    nombres = _nombres(a, b)
    if nombres is None or any("?" in n for n in nombres):
        return None
    x, y = ([p for p in re.split(r"[\W_]+", _NUMERACION.sub("", n, count=1)) if p] for n in nombres)
    px, py = [plano(p) for p in x], [plano(p) for p in y]
    corto = min(len(x), len(y))
    antes = next((i for i in range(corto) if px[i] != py[i]), corto)
    despues = next((i for i in range(corto - antes) if px[-1 - i] != py[-1 - i]), corto - antes)
    comun = px[:antes] + px[len(px) - despues:]
    if corto == antes + despues or max(len(x), len(y)) - antes - despues > PALABRAS_DISTINTAS or not any(
            len(p) >= LETRAS_EN_COMUN and p.isalpha() and p not in partes_documento and (habla_de is None or habla_de(p))
            for p in comun):
        return None
    return " ".join(x[antes:len(x) - despues]), " ".join(y[antes:len(y) - despues])


def _casos(fuentes: list[dict], partes_documento: frozenset[str], habla_de: Callable[[str], bool] | None) -> list[tuple[str, str]]:
    """Lo que distingue a la primera fuente de la segunda y, si la pregunta habla de eso, de las demás."""
    pares = [lo_que_cambia(fuentes[0], fuentes[1], partes_documento)]
    if habla_de is not None or pares[0]:
        pares += [lo_que_cambia(fuentes[0], f, partes_documento, None if pares[0] else habla_de) for f in fuentes[2:]]
    return [c for c in pares if c]


def relacion(fuentes: list[dict], partes_documento: frozenset[str] = frozenset(),
             habla_de: Callable[[str], bool] | None = None) -> str | None:
    """Cómo se relacionan las primeras fuentes: ``documentos`` (las dos primeras tienen distinto ``doc_id``), ``variantes``
    (dos casos de lo mismo, ``lo_que_cambia``) u ``otra``; ``None`` si hay menos de dos."""
    if len(fuentes) < 2:
        return None
    if fuentes[0].get("doc_id") != fuentes[1].get("doc_id"):
        return "documentos"
    return "variantes" if _casos(fuentes, partes_documento, habla_de) else "otra"


def forma_de_pagina(fuentes: list[dict], *, activo: bool = False, margen_claro: float | None = None,
                    partes_documento: frozenset[str] = frozenset(), menciona: Callable[[str], bool] | None = None,
                    habla_de: Callable[[str], bool] | None = None, casos_en_la_primera: bool = False) -> str:
    """La forma de la página (``FORMAS``). Apagada, o con menos de dos fuentes sin casos dentro, es siempre ``neutral``.

    ``menciona`` dice si la pregunta nombra algo: si ya dice el caso de la primera fuente y ningún otro, es ``neutral``.
    ``habla_de``, si habla de algo sin decir de cuál: solo entonces cuenta un caso que no está en las dos primeras.
    ``casos_en_la_primera``: la primera fuente distingue casos en su texto y la pregunta no dice cuál. Entonces ya no es
    ``clara``: por mucho que se separe de la segunda, la respuesta depende del caso."""
    if not activo or not fuentes:
        return "neutral"
    separacion = margen(fuentes)
    if not casos_en_la_primera and margen_claro is not None and separacion is not None and separacion >= margen_claro:
        return "clara"
    forma = {"variantes": "variantes", "documentos": "documentos"}.get(
        relacion(fuentes, partes_documento, habla_de), "neutral")
    if forma == "variantes" and menciona is not None:
        if all(menciona(suyo) and not menciona(ajeno) for suyo, ajeno in _casos(fuentes, partes_documento, habla_de)):
            forma = "neutral"
    return "variantes" if forma == "neutral" and casos_en_la_primera else forma


def margen_claro_efectivo(presentacion: dict, perfil: str | None) -> float | None:
    """El margen de ``presentacion`` (``PresentacionConfig`` volcada) para ``perfil``: el suyo, o el general."""
    por_perfil = presentacion.get("margen_claro_por_perfil") or {}
    if perfil is not None and perfil in por_perfil:
        return por_perfil[perfil]
    return presentacion.get("margen_claro")


__all__ = ["FORMAS", "forma_de_pagina", "lo_que_cambia", "margen", "margen_claro_efectivo", "relacion"]
