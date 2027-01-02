"""Los casos que una misma fuente distingue: «La práctica industrial deberá…» y «La práctica profesional deberá…».

En los documentos reales los casos casi nunca son secciones aparte: son frases, párrafos o filas seguidas que empiezan igual y
cambian en una o dos palabras. Solo compara cómo empiezan, con las palabras del idioma (``PaqueteIdioma``) y sin modelo. Da
posiciones sobre el texto literal; no cambia qué se publica, su orden ni su texto (ADR 0010).
"""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import islice

from ipsis.lenguaje.lexico_base import plano

PALABRAS_DISTINTAS = 2   # cuántas pueden cambiar entre los nombres de dos casos
PALABRAS_DEL_NOMBRE = 7  # «Familias numerosas de categoría especial»
PALABRAS_QUE_SIGUEN = 3  # las que dicen algo de cada caso; un nombre solo es un punto de una lista
LETRAS_EN_COMUN = 4      # lo que mide, al menos, la palabra que los une: «de» o «Art.» no dicen de qué son
GRUPOS_ABIERTOS = 6      # los casos de un grupo van seguidos
A_LA_VISTA = 400         # caracteres: a menos de eso, el extracto alcanza a mostrar cómo empieza un caso
MAX_RETROCESO = 250      # cuánto puede retroceder el extracto para mostrar el primero sin dejar fuera lo que coincidió
EXTRACTO = 500           # lo que muestran el widget y la consola de una fuente
POR_CASO = 110           # lo mínimo que se muestra de cada uno al repartir el extracto
PARA_TERMINAR = 60       # si le falta eso o menos, se muestra entero
CASOS_A_LA_VISTA = 6     # con más, repartirlo alarga demasiado la hoja

_VINETA = re.compile(r"\s*(?:[-*+•‣◦▪●○■□➢✓·–—]\s*|"
                     r"\(?(?:\d{1,3}|[a-zA-Z]|[ivxIVX]{1,5})(?:\.\d{1,3})*[.)º°-]{1,2}\s*|"
                     r"\d{1,3}(?:\.\d{1,3})*\s+(?=[^\W\d_a-zà-ÿ]))*")
_TOKEN = re.compile(r"\d+(?:[.,]\d+)+|\w+|[:.;(|–—,]")
_ROMANO = re.compile(r"[ivx]{1,5}")
_CIERRES = frozenset(":.;(|–—")
_FRASE = re.compile(r"(?:(?<=[^\W\d_][^\W\d_][^\W\d_][.;])|(?<=\)\.))\s+(?=[^\W\d_a-zà-ÿ])")


@dataclass(frozen=True)
class Caso:
    nombre: str  # lo que lo distingue: «industrial», «II»
    inicio: int
    fin: int
    rotulo: tuple[int, int]  # dónde se lee su nombre con el sustantivo: «práctica industrial»
    en_tabla: bool = False


@dataclass(frozen=True)
class Casos:
    de_que: str  # el sustantivo que comparten: «práctica»
    casos: tuple[Caso, ...]


@dataclass(frozen=True)
class _Palabras:
    vacias: frozenset[str]
    no_nombran: frozenset[str]  # «Artículo 8», «Decreto 250», «Miércoles 12», «Segunda»
    enlaces: frozenset[str]     # tras ellas sigue un complemento: «presenta el», «cumple el» no acaban un nombre
    precisan: frozenset[str]    # «práctica de verano»: lo que sigue también dice cuál
    de_apoyo: frozenset[str]    # «deberá», «tiene»: lo que se dice de algo, no cómo se llama
    cuentan: frozenset[str]     # «one», «dos», «segunda»
    al_final: bool

    def contenido(self, palabra: str) -> bool:
        return (len(palabra) >= LETRAS_EN_COMUN and palabra.isalpha() and palabra not in self.vacias
                and palabra not in self.no_nombran)

    def numera(self, palabra: str) -> bool:
        """«2», «II», «B», «two»."""
        return palabra in self.cuentan or palabra.isdigit() or _ROMANO.fullmatch(palabra) is not None or (
            len(palabra) == 1 and palabra.isalpha() and palabra not in self.vacias)

    def precisa(self, palabra: str) -> bool:
        """Si, junto a un sustantivo, dice de cuál se habla: «práctica clínica», «foot care», «YOLOv10 model»."""
        return self.numera(palabra) or any(c.isdigit() for c in palabra) or (
            self.contenido(palabra) and palabra not in self.de_apoyo)


def _palabras(paquete) -> _Palabras:
    def planas(*listas):
        return frozenset(p for lista in listas for palabra in lista for p in plano(palabra).split())

    return _Palabras(
        vacias=planas(paquete.stopwords),
        no_nombran=planas(paquete.partes_documento, paquete.ordinales, paquete.meses, *paquete.dias_semana.values()),
        enlaces=planas(paquete.enlaces_de_nombre), precisan=planas(paquete.enlaces_que_precisan),
        de_apoyo=planas(paquete.de_apoyo), cuentan=planas(paquete.numeros, paquete.ordinales),
        al_final=paquete.sustantivo_al_final)


def _comienzos(texto: str) -> Iterator[tuple[int, int, int, str, int]]:
    """``(inicio, fin, desde, texto, columna)``: las frases (columna 0) y, en una fila, sus dos primeras celdas con algo detrás.
    ``desde`` es dónde empieza ese texto."""
    inicio = 0
    for linea in texto.split("\n"):
        fin = inicio + len(linea)
        if " | " in linea:
            celdas = [c for c in re.finditer(r"[^|]+", linea) if c[0].strip()]
            for columna, celda in enumerate(celdas[:-1][:2], start=1):
                yield inicio, fin, inicio + celda.start(), celda[0], columna
        elif linea.strip():
            cortes = [0, *(m.end() for m in _FRASE.finditer(linea)), len(linea)]
            for a, b in zip(cortes, cortes[1:]):
                yield inicio + a, inicio + b, inicio + a, linea[a:b], 0
        inicio = fin + 1


def _cambia(a: list[str], b: list[str], celda: bool, p: _Palabras) -> tuple[int, int, int, str, int, int] | None:
    """``(desde, cuántas en a, cuántas en b, de qué, dónde empieza el nombre, palabras que lo cierran)`` si los dos comienzos
    nombran casos de lo mismo."""
    igual = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y or x in _CIERRES), min(len(a), len(b)))
    comun = a[:igual]
    comun = comun[len(comun) - comun[::-1].index(","):] if "," in comun else comun  # «Excepcionalmente, la práctica…»
    if any(x in p.no_nombran or x in p.de_apoyo or x.isdigit() for x in comun):
        return None
    tamanos = sorted(((i, j) for i in range(1, PALABRAS_DISTINTAS + 1) for j in range(1, PALABRAS_DISTINTAS + 1)), key=sum)
    for n, m in tamanos:
        x, y = a[igual:igual + n], b[igual:igual + m]
        despues_a, despues_b = a[igual + n:], b[igual + m:]
        if not despues_a or not despues_b or not _distinguen(x, y, p):
            continue
        cierran = despues_a[0] in _CIERRES and despues_b[0] in _CIERRES
        siguen_igual = despues_a[0] == despues_b[0] and despues_a[0] not in _CIERRES and despues_a[0] not in p.enlaces
        de_que = next((c for c in comun if c not in p.vacias), "")
        # Donde el sustantivo va al final, lo que sigue suele ser el verbo («Party B uses»), salvo un número o una letra.
        nombra = not p.al_final or n == m == 1 and p.numera(x[0]) and p.numera(y[0])
        if p.contenido(de_que) and (cierran or siguen_igual and nombra) and len(comun) + max(n, m) <= PALABRAS_DEL_NOMBRE:
            largo = 0
        elif p.al_final and len(comun) <= 1 and not p.contenido(de_que) and siguen_igual and p.contenido(despues_a[0]) and (
                not any(w in p.vacias or any(c.isdigit() for c in w) for w in (*x, *y))) and (
                despues_a[1:2] == despues_b[1:2] and despues_a[1] not in p.enlaces
                or {*despues_a[1:2], *despues_b[1:2]} <= _CIERRES):
            de_que, largo = despues_a[0], 1  # «Contract staff», «Permanent staff»
        else:
            continue
        if celda or all(len([w for w in resto[largo:] if w not in _CIERRES]) >= PALABRAS_QUE_SIGUEN
                        for resto in (despues_a, despues_b)):
            return igual, n, m, de_que, igual if largo else igual - len(comun) + comun.index(de_que), largo
    return None


def _distinguen(x: list[str], y: list[str], p: _Palabras) -> bool:
    """Si dos tramos pueden ser lo que distingue a dos casos: nada de cierres, verbos de apoyo ni números de una cita."""
    if {*x, *y} & {*_CIERRES, ","} or {*x} & {*y} - p.vacias or {x[-1], y[-1]} & p.enlaces:  # «presenta el», «recibe el»
        return False
    return all(any(w not in p.vacias for w in tramo) and not any(
        w in p.de_apoyo and w not in p.cuentan or w[0].isdigit() and len(w) > 2 for w in tramo) for tramo in (x, y))


def _planas(escritas: list[str]) -> list[str]:
    """Sin tildes ni mayúsculas, salvo la letra que nombra: en «Grupo A» no es la preposición."""
    letra = {i for i, w in enumerate(escritas[1:], start=1) if len(w) == 1 and w.isupper() and not escritas[i - 1].isupper()}
    return [w if i in letra else plano(w) or w for i, w in enumerate(escritas)]


def casos_de(texto: str, paquete) -> list[Casos]:
    """Los grupos de casos de ``texto``, en orden. Vacío sin las palabras del idioma."""
    if not getattr(paquete, "enlaces_de_nombre", None):
        return []
    p = _palabras(paquete)
    grupos: list[dict] = []
    for inicio, fin, desde, comienzo, columna in _comienzos(texto):
        escritas = list(islice(_TOKEN.finditer(comienzo, _VINETA.match(comienzo).end()), 14))
        palabras = [*_planas([m[0] for m in escritas]), "|"]
        nuevo = {"palabras": palabras, "escritas": escritas, "inicio": inicio, "fin": fin, "desde": desde, "columna": columna, "casos": []}

        def caso(de: dict, igual: int, cuantas: int, nombre: int, cierran: int) -> Caso:
            lugares = [(de["desde"] + m.start(), de["desde"] + m.end()) for m in de["escritas"]]
            return Caso(" ".join(m[0] for m in de["escritas"][igual:igual + cuantas]), de["inicio"], de["fin"],
                        (lugares[nombre][0], lugares[igual + cuantas + cierran - 1][1]), de["columna"] > 0)

        for g in reversed(grupos[-GRUPOS_ABIERTOS:]):
            hallado = _cambia(g["palabras"], palabras, columna > 0, p) if g["columna"] == columna else None
            if hallado is None or g["casos"] and hallado[0::3] != g["clave"]:
                continue
            igual, n, m, de_que, nombre, cierran = hallado
            if not g["casos"]:
                g["clave"] = hallado[0::3]
                g["casos"].append(caso(g, igual, n, nombre, cierran))
            otro = caso(nuevo, igual, m, nombre, cierran)
            if plano(otro.nombre) not in {plano(c.nombre) for c in g["casos"]}:
                g["casos"].append(otro)
            break
        else:
            grupos.append(nuevo)
    return [Casos(g["clave"][1], tuple(g["casos"])) for g in grupos if len(g["casos"]) > 1]


def _sitios(escritas: list[str], de_que: str) -> list[int]:
    """Dónde habla la pregunta de ``de_que``, en singular o en plural."""
    return [i for i, w in enumerate(escritas) if w and {w, w + "s", w + "es"} & {de_que + s for s in ("", "s", "es")}]


def _sin_precisar(escritas: list[str], de_que: str, p: _Palabras) -> bool:
    """«La práctica», pero no «las prácticas» (todas), «la práctica clínica» ni «compras de alquiler» (otro caso)."""
    for i in _sitios(escritas, de_que):
        junto = [escritas[i + 2 if escritas[i + 1] in p.precisan else i + 1], *([escritas[i - 1]] if p.al_final else [])]
        if any(map(p.precisa, junto)) or escritas[i] != de_que and escritas[i].startswith(de_que):
            return False
    return True


def habla_sin_precisar(pregunta: str, de_que: str, paquete) -> bool:
    """Si la pregunta habla de ``de_que`` y no dice de cuál."""
    if not getattr(paquete, "enlaces_de_nombre", None):
        return False
    escritas = ["", *plano(pregunta).split(), ""]
    return bool(_sitios(escritas, de_que)) and _sin_precisar(escritas, de_que, _palabras(paquete))


@dataclass(frozen=True)
class PorDecir:
    """Los casos entre los que falta elegir y dónde conviene empezar a leer."""

    desde: int
    casos: tuple[Caso, ...]


def caso_por_decir(texto: str, pregunta: str, actual: int, paquete, dice: Callable[[str], bool]) -> PorDecir | None:
    """Los casos de los que depende la respuesta, si la pregunta no dice cuál; si no, ``None``.

    ``actual`` es donde empieza lo que hizo coincidir la búsqueda: retrocede al primer caso solo si está cerca, para que se
    vean juntos sin dejar fuera lo que coincidió. ``dice`` responde si la pregunta nombra algo. Calla si nombra un caso, si
    habla de todos («¿cuántas prácticas hay?») o de otro («práctica clínica»), y si los casos quedan lejos del extracto."""
    grupos = casos_de(texto, paquete)
    if not grupos:
        return None
    p, escritas = _palabras(paquete), ["", *plano(pregunta).split(), ""]
    for grupo in grupos:
        desde = grupo.casos[0].inicio if 0 < actual - grupo.casos[0].inicio <= MAX_RETROCESO else actual
        if not _sitios(escritas, grupo.de_que) or not any(desde <= c.inicio < desde + A_LA_VISTA for c in grupo.casos):
            continue
        calla = not _sin_precisar(escritas, grupo.de_que, p) or any(dice(c.nombre) for c in grupo.casos)
        return None if calla else PorDecir(desde, grupo.casos)
    return None


def _tramos(texto: str, casos: tuple[Caso, ...]) -> list[tuple[int, int]]:
    """Cada caso hasta el siguiente; el último, hasta el final de su línea o, si abre una lista («:»), hasta el final."""
    ultimo = texto.find("\n", casos[-1].fin - 1)
    if ultimo < 0 or texto[:ultimo].rstrip().endswith(":"):
        ultimo = len(texto)
    fines = [*(c.inicio for c in casos[1:]), ultimo]
    return [(c.inicio, c.inicio + len(texto[c.inicio:fin].rstrip())) for c, fin in zip(casos, fines)]


def _cuotas(largos: list[int]) -> list[int]:
    """Cuánto se ve de cada uno: el extracto a partes iguales, y lo que no usa un caso corto queda para los demás."""
    cuotas, quedan = [0] * len(largos), EXTRACTO
    for i, k in enumerate(sorted(range(len(largos)), key=largos.__getitem__)):
        cuotas[k] = min(largos[k], max(POR_CASO, quedan // (len(largos) - i)))
        quedan -= cuotas[k]
    return cuotas


def _hasta_una_palabra(texto: str, inicio: int, fin: int) -> int:
    """El final más cercano, hacia atrás, que no deja una palabra a medias."""
    corte = fin
    while corte > max(inicio, fin - 40) and not (texto[corte:corte + 1].isspace() or not texto[corte:corte + 1]):
        corte -= 1
    return inicio + len(texto[inicio:corte].rstrip()) if corte > max(inicio, fin - 40) else fin


def casos_a_la_vista(texto: str, casos: tuple[Caso, ...], visible: tuple[int, int], tablas: list[tuple[int, int]] = ()) -> list[dict]:
    """Dónde está cada caso en ``texto``, para distinguirlos al mostrar la fuente, con las claves de ``cases`` en la API.

    ``visible`` es lo que se ve sin repartir: empieza en lo que hizo coincidir la búsqueda. Si no alcanza para todos, cada uno
    lleva además hasta dónde mostrarlo (``excerpt_end``), para que se vea cómo empieza. No se reparte una tabla (``tablas``), cuyas
    filas ya los separan, ni más de ``CASOS_A_LA_VISTA``, ni cuando eso escondería lo que coincidió. Vacío si lo que coincidió
    queda lejos de ellos: el grupo puede estar incompleto y marcaría solo algunos."""
    tramos, (desde, hasta) = _tramos(texto, casos), visible
    if desde < tramos[0][0] - MAX_RETROCESO or desde >= tramos[-1][1]:
        return []
    salida = [{"offset_start": a, "offset_end": b, "name_start": c.rotulo[0], "name_end": c.rotulo[1]} for c, (a, b) in zip(casos, tramos)]
    if (desde <= tramos[0][0] and tramos[-1][1] <= hasta or len(casos) > CASOS_A_LA_VISTA or any(c.en_tabla for c in casos)
            or any(a < tramos[-1][1] and tramos[0][0] < b for a, b in tablas)):
        return salida
    cortes = [b if a + n + PARA_TERMINAR >= b else _hasta_una_palabra(texto, a, a + n)
              for (a, b), n in zip(tramos, _cuotas([b - a for a, b in tramos]))]
    if any(a <= desde < corte for (a, _), corte in zip(tramos, cortes)):
        for caso, corte in zip(salida, cortes):
            caso["excerpt_end"] = corte
    return salida


__all__ = ["Caso", "Casos", "PorDecir", "caso_por_decir", "casos_a_la_vista", "casos_de", "habla_sin_precisar"]
