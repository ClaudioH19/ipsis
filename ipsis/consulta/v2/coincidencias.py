"""Por qué apareció una fuente: qué palabras de la pregunta están en ella y cuáles no (ADR 0021).

Solo compara palabras, con la misma raíz y los mismos sinónimos de la búsqueda. Describe lo que ya se publicó: no cambia
qué fuentes salen, su orden ni su texto, y que falte una palabra no dice que la fuente no responda.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

_PALABRA = re.compile(r"\w+")
_ROMANO = re.compile(r"[IVX]+|[ivx]{2,}")


@dataclass(frozen=True)
class Palabra:
    escrita: str
    raiz: str
    sinonimos: frozenset[str] = frozenset()  # raíces de los sinónimos con que también se buscó
    propia: bool = True  # de esta pregunta; lo heredado de la conversación no se echa en falta


def _raiz(palabra: str, paquete) -> str:
    from ipsis.lenguaje.texto import terminos

    raices = terminos(palabra, paquete)
    return raices[0] if len(raices) == 1 else ""


def palabras_de(pregunta: str, paquete, sinonimos: dict[str, list[str]] | None = None, propia: str | None = None) -> list[Palabra]:
    """Las palabras de ``pregunta`` que dicen de qué se habla. ``propia`` es la pregunta sin lo que heredó de la conversación;
    ``sinonimos``, los que usó la búsqueda (``Expansion.formas``)."""
    from ipsis.lenguaje.lexico import terminos_pregunta
    from ipsis.lenguaje.lexico_base import grupos_por_raiz, plano
    from ipsis.lenguaje.texto import terminos

    # Sin las palabras del idioma, «qué» o «para» contarían como contenido.
    if not getattr(paquete, "stopwords", None):
        return []
    contenido = set(terminos_pregunta(pregunta, paquete)) - set(terminos(plano(" ".join(paquete.de_apoyo)), paquete))
    suyas = contenido if propia is None else set(terminos(propia, paquete))
    grupos, salida = grupos_por_raiz(paquete), {}
    for escrita in _PALABRA.findall(pregunta):
        raiz = _raiz(escrita, paquete)
        # «2» puede estar escrito «II» o «dos»; un código («P2») o un numeral romano sí distinguen.
        corta = escrita.isdigit() and len(escrita) < 4 or escrita.isalpha() and len(escrita) < 3
        if raiz not in contenido or raiz in salida or corta and not _ROMANO.fullmatch(escrita):
            continue
        formas = (sinonimos or {}).get(plano(escrita), [])
        iguales = {r for f in formas for r in terminos(f, paquete)} | {r for g in grupos.get(raiz, ()) for _, rs in g for r in rs}
        salida[raiz] = Palabra(escrita, raiz, frozenset(iguales - {raiz}), raiz in suyas)
    return list(salida.values())


def coincidencias(palabras: list[Palabra], texto: str, rotulos: str, paquete) -> tuple[list[dict], list[str]]:
    """``(halladas, ausentes)`` en una fuente. Cada hallada trae cómo está escrita en ella (``formas``), primero la más usada.
    ``rotulos`` es lo que la nombra (documento, sección, alcance): también cuenta, pero no se cita si está en el texto."""
    from ipsis.lenguaje.lexico_base import plano

    def por_raiz(contenido: str) -> dict[str, Counter]:
        salida: dict[str, Counter] = {}
        for forma, veces in Counter(_PALABRA.findall(contenido.lower())).items():
            salida.setdefault(_raiz(forma, paquete), Counter())[forma] += veces
        return salida

    if not palabras:
        return [], []
    en_texto, en_rotulos = por_raiz(texto), por_raiz(rotulos)
    halladas, ausentes = [], []
    for p in palabras:
        formas: Counter = Counter()
        for raices in ([p.raiz], sorted(p.sinonimos)):
            for donde in (en_texto, en_rotulos):
                for raiz in raices:
                    formas.update(donde.get(raiz, {}))
                if formas:
                    break
            if formas:
                break
        if formas:
            # Primero, como la escribió la persona si está así; si no, la más usada.
            escritas = sorted(formas, key=lambda f: (plano(f) != plano(p.escrita), -formas[f], f))
            # Un nombre o una sigla se muestra como lo escribió la persona.
            if p.escrita.isupper() and escritas[0] == p.escrita.lower():
                escritas[0] = p.escrita
            halladas.append({"palabra": p.escrita, "formas": escritas})
        elif p.propia:
            ausentes.append(p.escrita)
    return halladas, ausentes


def menciona(palabras: list[Palabra], pregunta: str, nombre: str, paquete) -> bool:
    """Si la pregunta dice ``nombre``, aunque sea en parte y con otra forma: «licitaciones privadas», o «2» por «II»."""
    from ipsis.lenguaje.entidades import romano_a_entero

    def numeros(escritas):
        return {int(p) if p.isdigit() else romano_a_entero(p.upper()) for p in escritas
                if p.isdigit() and len(p) < 4 or _ROMANO.fullmatch(p)}

    return bool(coincidencias(palabras, nombre, "", paquete)[0] or numeros(_PALABRA.findall(nombre)) & numeros(
        [*(p for p in _PALABRA.findall(pregunta) if p.isdigit()), *(p.escrita for p in palabras)]))


__all__ = ["Palabra", "coincidencias", "menciona", "palabras_de"]
