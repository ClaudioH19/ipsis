"""Sinónimos para buscar: una palabra de la pregunta que no está en los documentos suma las que sí están.

Solo amplían la parte léxica de la búsqueda (BM25): el vector denso sigue siendo el de la pregunta original y lo que se
muestra no cambia. Salen de tres sitios, y cada uno pesa distinto porque no merece la misma confianza (ADR 0017):

- ``config/domain.yaml::synonyms``: lo declaró el proyecto, vale como la palabra original;
- los grupos del paquete de idioma: escritos a mano para preguntas de cualquier documento;
- los diccionarios (WordNet, tesauros y Wiktionary): un sinónimo de diccionario puede ser de otro sentido, así que hacen
  falta dos fuentes que lo digan (o una acepción de Wiktionary que lo dé como sinónimo directo) y pesa poco: desempata.

De los diccionarios solo interesan los pares que unen una palabra ausente del corpus con una presente:
:func:`construir_diccionario` los calcula una vez por índice y ``ipsis.indice.sinonimos`` los guarda junto a él.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from importlib.resources import files

from ipsis.lenguaje.lexico_base import grupos_por_raiz, plano, terminos_genericos
from ipsis.lenguaje.texto import terminos

VERSION = 1
PESO_PROYECTO, PESO_IDIOMA, PESO_DICCIONARIO = 1.0, 0.5, 0.3
MAX_POR_PALABRA = 4

_WORDNET, _TESAURO, _WIKTIONARY, _DIRECTO = _FUENTES = 1, 2, 4, 8
MIN_FUENTES = 2  # «directo» cuenta como otra: una acepción de Wiktionary que lo da como sinónimo basta
# Acepciones que Wiktionary marca como desusadas, vulgares o figuradas: no son equivalencias para buscar en un documento.
_MARCADAS = re.compile(
    r'"(?:vulgar|archaic|obsolete|dated|rare|uncommon|childish|derogatory|offensive|humorous|slang|dialectal|euphemistic|'
    r'historical|poetic|literary|figuratively|nonstandard|misspelling|ironic)"')


@dataclass(frozen=True)
class DiccionarioCorpus:
    """Los pares de los diccionarios que sirven para un corpus: ``pares[palabra] = [(sinónimo, raíz), …]``.

    ``por_raiz`` busca una palabra conjugada o en plural por su raíz. ``conocidas`` son las formas que el diccionario
    trae tal cual: esas no se buscan por raíz, porque «casa» y «caso» comparten la suya."""

    pares: dict[str, list[tuple[str, str]]] = field(default_factory=dict)
    por_raiz: dict[str, list[str]] = field(default_factory=dict)
    conocidas: frozenset[str] = frozenset()

    def buscar(self, palabra: str, raiz: str) -> list[tuple[str, str]]:
        if palabra in self.pares:
            return self.pares[palabra]
        if palabra in self.conocidas:
            return []
        mejores = {r: (forma, r) for otra in self.por_raiz.get(raiz, ()) for forma, r in reversed(self.pares[otra])}
        return sorted(mejores.values())[:MAX_POR_PALABRA]


@dataclass(frozen=True)
class Expansion:
    """``formas`` dice qué se sumó por cada palabra de la pregunta; ``pesos`` lo que BM25 usa: raíz → peso."""

    formas: dict[str, list[str]] = field(default_factory=dict)
    pesos: dict[str, float] = field(default_factory=dict)


def expandir(pregunta: str, paquete, estadisticas, diccionario: DiccionarioCorpus | None = None) -> Expansion:
    """Los sinónimos presentes en el corpus de cada palabra de contenido de la pregunta que no está en él."""
    from ipsis.lenguaje.consultas import comprender, sinonimos_presentes, terminos_de_contenido

    df = getattr(estadisticas, "df", None)
    if paquete is None or not df:
        return Expansion()
    propias = set(terminos(pregunta, paquete))
    formas: dict[str, list[str]] = {}
    pesos: dict[str, float] = {}

    def sumar(palabra: str, sinonimos, peso: float) -> None:
        for forma, raices in sinonimos:
            formas.setdefault(palabra, []).append(forma)
            for raiz in raices:
                if raiz not in propias:
                    pesos[raiz] = max(pesos.get(raiz, 0.0), peso)

    dominio = expansion_dominio(pregunta, paquete, estadisticas)
    vacias = set(paquete.stopwords)  # de «orden de compra» se busca «orden» y «compra»
    for palabra, sinonimos in dominio.items():
        sumar(palabra, [(f, terminos(" ".join(p for p in plano(f).split() if p not in vacias), paquete))
                        for f in sinonimos], PESO_PROYECTO)
    for palabra, sinonimos in sinonimos_presentes(pregunta, paquete, estadisticas).items():
        if palabra not in dominio:
            sumar(palabra, [(f, terminos(f, paquete)) for f in sinonimos], PESO_IDIOMA)
    if diccionario is None or not diccionario.pares:
        return Expansion(formas, pesos)
    contenido = (set(terminos_de_contenido(pregunta, paquete, estadisticas)) - terminos_genericos(paquete)
                 - comprender(pregunta, paquete).terminos_relacion)
    resueltas = grupos_por_raiz(paquete)  # las listas escritas a mano mandan sobre el diccionario
    for palabra in dict.fromkeys(plano(pregunta).split()):
        raices = terminos(palabra, paquete)
        if (palabra in formas or len(raices) != 1 or raices[0] not in contenido or df.get(raices[0], 0)
                or raices[0] in resueltas):
            continue
        sumar(palabra, [(f, (r,)) for f, r in diccionario.buscar(palabra, raices[0])], PESO_DICCIONARIO)
    return Expansion(formas, pesos)


def _pares_de_las_fuentes(codigo: str, raiz, df) -> Iterator[tuple[str, str, int]]:
    """``(palabra, sinónimo, fuente)`` de cada diccionario, sin filtrar por sentido."""
    carpeta = files("ipsis.recursos").joinpath("sinonimos")
    lexico = carpeta.joinpath(f"{codigo}.lexicon.tsv")
    if lexico.is_file():
        for linea in lexico.read_text(encoding="utf-8").split("\n"):
            formas = linea.split("\t")[2:]
            if linea.startswith("#") or len(formas) < 2:
                continue
            presentes = [f for f in formas if raiz(f) in df]
            for forma in formas if presentes else ():
                yield from ((forma, otra, _WORDNET) for otra in presentes)
    tesauro = carpeta.joinpath(f"{codigo}.thesaurus.tsv")
    if tesauro.is_file():
        # El tesauro inglés es otra edición de WordNet: que coincidan no es una segunda opinión.
        fuente = _WORDNET if codigo == "en" else _TESAURO
        for linea in tesauro.read_text(encoding="utf-8").split("\n"):
            if not linea or linea.startswith("#"):
                continue
            entrada, _, *formas = linea.split("\t")[2:]
            entrada = entrada.strip()
            if not raiz(entrada):
                continue
            for forma in formas:  # «(antonym)», «(generic term)»: anotaciones de otra relación
                forma = forma.strip()
                if not forma.endswith(")"):
                    yield entrada, forma, fuente
                    yield forma, entrada, fuente
    aristas = carpeta.joinpath("diccionarios", f"{codigo}.synonym-edges.tsv.gz")
    if aristas.is_file():
        for linea in gzip.decompress(aristas.read_bytes()).decode("utf-8").split("\n")[1:]:
            if not linea:
                continue
            _, _, _, entrada, forma, detalles = linea.split("\t")
            if detalles != "{}" and _MARCADAS.search(detalles.replace('""', '"')):
                continue
            # «source» son las listas temáticas de Wiktionary: más amplias que el sinónimo de una acepción.
            yield entrada, forma, _WIKTIONARY if "source" in detalles else _WIKTIONARY | _DIRECTO
            yield forma, entrada, _WIKTIONARY


def construir_diccionario(paquete, estadisticas) -> DiccionarioCorpus:
    """Recorre los diccionarios del idioma y se queda con lo que sirve para este corpus (unos segundos)."""
    df = getattr(estadisticas, "df", None) or {}
    if paquete is None or getattr(paquete, "respaldo", False) or not df:
        return DiccionarioCorpus()
    raices: dict[str, str] = {}

    def raiz(forma: str) -> str:
        """La raíz de una sola palabra en minúsculas; vacía para siglas, nombres propios y locuciones."""
        if forma not in raices:
            propias = terminos(forma, paquete) if forma.isalpha() and forma.islower() else ()
            raices[forma] = propias[0] if len(propias) == 1 else ""
        return raices[forma]

    apoyos: dict[str, dict[str, int]] = {}
    for palabra, sinonimo, fuente in _pares_de_las_fuentes(paquete.codigo.split("-")[0], raiz, df):
        ausente, presente = raiz(palabra), raiz(sinonimo)
        if ausente and presente and presente in df and ausente not in df:
            suyos = apoyos.setdefault(plano(palabra), {})
            suyos[sinonimo] = suyos.get(sinonimo, 0) | fuente
    vacias = {plano(p) for p in (*paquete.stopwords, *paquete.genericas)}
    pares: dict[str, list[tuple[str, str]]] = {}
    por_raiz: dict[str, list[str]] = {}
    for palabra, suyos in sorted(apoyos.items()):
        mejores: dict[str, tuple[int, str]] = {}
        for sinonimo, fuentes in suyos.items():
            nivel = sum(bool(fuentes & f) for f in _FUENTES)
            if nivel >= MIN_FUENTES and plano(sinonimo) not in vacias:
                mejores[raices[sinonimo]] = max(mejores.get(raices[sinonimo], (0, "")), (nivel, sinonimo))
        elegidos = sorted(((-nivel, forma, r) for r, (nivel, forma) in mejores.items()))[:MAX_POR_PALABRA]
        if elegidos:
            pares[palabra] = [(forma, r) for _, forma, r in elegidos]
            por_raiz.setdefault(terminos(palabra, paquete)[0], []).append(palabra)
    conocidas = frozenset(plano(f) for f, r in raices.items() if r in por_raiz)
    return DiccionarioCorpus(pares, por_raiz, conocidas)


def expansion_dominio(pregunta: str, paquete, estadisticas) -> dict[str, list[str]]:
    """Coincidencia de frase completa: «orden de compra» no equivale a «orden»."""
    from ipsis.lenguaje.consultas import comprender

    df = getattr(estadisticas, "df", {})
    relacion = comprender(pregunta, paquete).terminos_relacion
    texto = plano(pregunta)
    stop = set(getattr(paquete, "stopwords", ()))
    salida = {}
    for grupo in getattr(paquete, "sinonimos_dominio", ()):
        formas = [(plano(f), tuple(r for p in plano(f).split() if p not in stop for r in terminos(p, paquete)))
                  for f in grupo]
        for forma, rs in formas:
            if (not rs or relacion.intersection(rs) or any(df.get(r, 0) for r in rs)
                    or not re.search(rf"(?<!\w){re.escape(forma)}(?!\w)", texto)):
                continue
            presentes = [f for f, otras in formas if otras and all(df.get(r, 0) for r in otras)]
            if presentes:
                salida[forma] = presentes
    return salida


def huella_lexica(paquete) -> str:
    """Versión de comportamiento + reglas efectivas + manifiestos de los diccionarios (con el hash de cada archivo)."""
    datos = paquete.model_dump(exclude={"nombre", "mensajes", "interfaz", "contracciones",
                                       "golden_instrucciones", "plantillas_legado"})
    # La primera intención coincidente gana: ordenar las claves al serializar
    # no debe ocultar un cambio de esa prioridad.
    datos["orden_intenciones"] = list(paquete.intenciones)
    h = hashlib.sha256(f"ipsis-lexical-runtime-v7-{VERSION}\n".encode())
    h.update(json.dumps(datos, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    if not paquete.respaldo:
        codigo, carpeta = paquete.codigo.split("-")[0], files("ipsis.recursos").joinpath("sinonimos")
        for recurso in (carpeta.joinpath(f"{codigo}.manifest.json"), carpeta.joinpath("diccionarios", f"{codigo}.manifest.json")):
            if recurso.is_file():
                h.update(recurso.read_bytes())
    return "sha256:" + h.hexdigest()
