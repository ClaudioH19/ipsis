"""Utilidades léxicas deterministas compartidas por el motor."""
from __future__ import annotations

import re
import threading
import unicodedata
from functools import lru_cache


def sin_acentos(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


# ---------------------------------------------------------------------------
# Términos y oraciones independientes del idioma
# ---------------------------------------------------------------------------
_RE_PALABRA = re.compile(r"\w+")
# Terminan una oración solo si les sigue un espacio o el fin del texto: así
# «1.5» o «e.g.» no la cortan.
_TERMINALES = ".!?。！？؟।"
# En escrituras sin espacios entre oraciones el signo basta.
_TERMINALES_SIN_ESPACIO = "。！？"


def _es_latino(caracter: str) -> bool:
    return caracter.isascii() or unicodedata.name(caracter, "").startswith("LATIN")


def normalizar(token: str) -> str:
    """Quita tildes solo en palabras de escritura latina; el resto queda igual."""
    if all(_es_latino(c) for c in token):
        return sin_acentos(token)
    return token


def tokenizar(texto: str, *, normalizado: bool = True) -> list[str]:
    """Palabras Unicode (``\\w+``) en minúsculas, sin tildes si ``normalizado``."""
    tokens = _RE_PALABRA.findall(texto.casefold())
    return [normalizar(t) for t in tokens] if normalizado else tokens


_POR_HILO = threading.local()


def _stemmer(nombre: str):
    """Un stemmer por hilo: snowballstemmer guarda el estado de la palabra en
    curso en la instancia, y el servicio atiende peticiones en varios hilos.
    Compartido, dos consultas simultáneas lo corrompían (``IndexError``)."""
    propios = getattr(_POR_HILO, "stemmers", None)
    if propios is None:
        propios = _POR_HILO.stemmers = {}
    stemmer = propios.get(nombre)
    if stemmer is None:
        import snowballstemmer

        stemmer = propios[nombre] = snowballstemmer.stemmer(nombre)
    return stemmer


@lru_cache(maxsize=100_000)
def _raiz(nombre: str, palabra: str) -> str:
    """Un corpus repite mucho sus palabras: sin recordarlas, indexar pasa la mayor parte del tiempo aquí."""
    return _stemmer(nombre).stemWord(palabra)


def terminos(texto: str, paquete=None) -> list[str]:
    """Términos para BM25 y señales léxicas: tokens normalizados y con stem.

    Es la ÚNICA conversión de texto a términos del proyecto: la indexación y
    la consulta usan la misma, así que sus puntajes son reproducibles. Sin
    paquete o sin stemmer en el paquete, devuelve los tokens normalizados.
    """
    tokens = tokenizar(texto)
    nombre = getattr(paquete, "stemmer", None)
    return [_raiz(nombre, token) for token in tokens] if nombre else tokens


def dividir_oraciones(texto: str) -> list[tuple[int, int]]:
    """Rangos ``[inicio, fin)`` de cada oración, sin espacios en los bordes.

    Para todo rango devuelto, ``texto[inicio:fin]`` es la oración literal.
    """
    rangos: list[tuple[int, int]] = []
    inicio: int | None = None
    i, n = 0, len(texto)
    while i < n:
        c = texto[i]
        if inicio is None:
            if c.isspace():
                i += 1
                continue
            inicio = i
        if c in _TERMINALES:
            j = i
            while j + 1 < n and texto[j + 1] in _TERMINALES:
                j += 1
            if c in _TERMINALES_SIN_ESPACIO or j + 1 == n or texto[j + 1].isspace():
                rangos.append((inicio, j + 1))
                inicio = None
            i = j + 1
            continue
        i += 1
    if inicio is not None:
        fin = n
        while fin > inicio and texto[fin - 1].isspace():
            fin -= 1
        rangos.append((inicio, fin))
    return _unir_rotulos(texto, rangos)


# «Artículo 4.», «Paso 3.», «4.2.»: un rótulo numerado no es una oración; va con la
# que sigue («Artículo 4. Si el cliente no está…»), que es la que enmarca.
_ROTULO = re.compile(r"(?:[^\W\d_][\w]*\s+)?\d+(?:\.\d+)*\.")


def _unir_rotulos(texto: str, rangos: list[tuple[int, int]]) -> list[tuple[int, int]]:
    salida: list[tuple[int, int]] = []
    pendiente: int | None = None
    for ini, fin in rangos:
        if pendiente is not None:
            ini, pendiente = pendiente, None
        if _ROTULO.fullmatch(texto[ini:fin]) and (texto[ini].isupper() or texto[ini].isdigit()):
            pendiente = ini
            continue
        salida.append((ini, fin))
    if pendiente is not None:
        salida.append((pendiente, rangos[-1][1]))
    return salida
