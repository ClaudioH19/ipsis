"""Encuentra las tablas dentro de una hoja: dónde empiezan, cuál fila son los encabezados y qué es solo un título.

Una hoja real rara vez es una tabla limpia desde la celda A1: trae un título arriba, dos tablas separadas por una fila
vacía, encabezados en dos niveles o una ficha «campo | valor». Se decide solo por la forma: qué celdas están llenas y si
abajo hay números o fechas donde arriba hay texto. Nada se descarta: lo que queda fuera de las tablas se conserva aparte."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field

_NUMERO = re.compile(r"[-+(]?\s*(?:[$€£%]|[A-Z]{2,3}\$?)?\s*[-+]?\d[\d.,\s]*(?:e[+-]?\d+)?\s*(?:%|[$€£])?\)?", re.IGNORECASE)
_FECHA = re.compile(r"\d{4}-\d\d?-\d\d?(?:[T ].*)?|\d\d?[/.-]\d\d?[/.-]\d{2,4}(?: .*)?|\d\d?:\d\d(?::\d\d.*)?")
_ANIO = re.compile(r"(?:19|20)\d\d")
_FILAS_EXAMINADAS = 15


@dataclass
class Region:
    """Una tabla hallada en la hoja. ``encabezado`` es su fila; si no tiene, ``None`` (se rotula por columna)."""
    columnas: list[int]
    filas: list[tuple[int, list[dict]]]
    encabezado: tuple[int, list[dict]] | None
    titulo: str | None = None
    sueltas: list[tuple[int, list[dict]]] = field(default_factory=list)
    secciones: dict[int, str] = field(default_factory=dict)


def _clase(texto: str) -> str:
    texto = texto.strip()
    if not texto:
        return ""
    if _FECHA.fullmatch(texto):
        return "fecha"
    return "numero" if _NUMERO.fullmatch(texto) else "texto"


def _celda(celdas, c):
    return celdas[c] if c < len(celdas) else {"text": "", "locator": ""}


def _llenas(celdas, columnas):
    return [c for c in columnas if _celda(celdas, c)["text"].strip()]


def _separar_columnas(filas, columnas):
    """Dos tablas lado a lado: las separa una columna vacía y no empiezan o no terminan en la misma fila."""
    ocupadas = {c for _, celdas in filas for c in _llenas(celdas, columnas)}
    partes, actual = [], []
    for c in columnas:
        if c in ocupadas:
            actual.append(c)
        elif actual:
            partes.append(actual)
            actual = []
    if actual:
        partes.append(actual)
    if len(partes) < 2 or any(len(p) < 2 for p in partes):
        return [[c for c in columnas if c in ocupadas]]
    alcances = []
    for p in partes:
        con_datos = [n for n, celdas in filas if len(_llenas(celdas, p)) >= 2]
        alcances.append((con_datos[0], con_datos[-1]) if con_datos else None)
    if None in alcances or len(set(alcances)) == 1:
        return [[c for c in columnas if c in ocupadas]]
    return partes


def _es_encabezado(celdas, abajo, columnas) -> float:
    """Qué tan claro es que esta fila rotula a las de abajo: 0 si parece un dato, 1 si no hay señal y 2 si la hay."""
    llenas = _llenas(celdas, columnas)
    textos = [_celda(celdas, c)["text"].strip() for c in llenas]
    clases = [_clase(t) for t in textos]
    # Años y fechas también rotulan columnas («2022 | 2023»), si abajo hay otra clase de dato y no se repiten.
    def rotula(c, texto, clase):
        debajo = [k for _, f in abajo[:200] if (k := _clase(_celda(f, c)["text"]))]
        return _ANIO.fullmatch(texto) or clase == "fecha" and debajo and debajo.count("fecha") <= .2 * len(debajo)

    anios = [t for c, t, k in zip(llenas, textos, clases) if k != "texto" and rotula(c, t, k)]
    numericas = [t for t, k in zip(textos, clases) if k != "texto" and t not in anios]
    if numericas or len(anios) == len(textos) and len(textos) > 1 and len(llenas) == len(columnas):
        return 0
    if anios and len(set(anios)) != len(anios):
        return 0
    if max(map(len, textos), default=0) > 80 or 2 * len(set(map(str.casefold, textos))) < len(textos):
        return 0
    senal = 0
    for c, clase in zip(llenas, clases):
        debajo = [t for _, f in abajo[:200] if (t := _celda(f, c)["text"].strip())]
        if not debajo:
            continue
        propio = _celda(celdas, c)["text"].strip().casefold()
        if clase == "texto" and sum(_clase(t) != "texto" for t in debajo) >= .7 * len(debajo):
            senal += 1
        elif clase == "texto" and propio in {t.casefold() for t in debajo}:
            senal -= 1  # el rótulo de una columna no se repite como dato
    if senal < 0:
        return 0
    negrita = all(_celda(celdas, c).get("bold") for c in llenas) and not all(
        _celda(f, c).get("bold") for _, f in abajo[:5] for c in _llenas(f, columnas))
    return 2 if senal or negrita or anios else 1


def _es_ficha(filas, columnas) -> bool:
    """«campo | valor» hacia abajo: dos columnas, rótulos distintos y valores de clases mezcladas."""
    if len(columnas) != 2 or not 2 <= len(filas) <= 60:
        return False
    a, b = columnas
    rotulos = [_celda(f, a)["text"].strip() for _, f in filas]
    if any(_clase(r) != "texto" or len(r) > 60 for r in rotulos) or len(set(map(str.casefold, rotulos))) < len(rotulos):
        return False
    if sum(r.endswith(":") for r in rotulos) >= .6 * len(rotulos):
        return True
    # Sin los dos puntos: el primer valor es un texto y abajo se siguen mezclando textos con números o fechas. En una tabla
    # de dos columnas, en cambio, bajo el rótulo hay valores de una sola clase.
    clases = [_clase(_celda(f, b)["text"]) for _, f in filas]
    resto = [c for c in clases[1:] if c]
    textos = resto.count("texto")
    return clases[0] == "texto" and len(resto) >= 3 and .3 * len(resto) <= textos <= .8 * len(resto)


def _bloques(filas):
    """Corta donde hay filas vacías entre medio."""
    actual = []
    for numero, celdas in filas:
        if actual and numero > actual[-1][0] + 1:
            yield actual
            actual = []
        actual.append((numero, celdas))
    if actual:
        yield actual


def _dos_niveles(arriba, celdas, columnas, combinadas):
    """Une un encabezado de grupo combinado («2024» sobre «Ventas» y «Costos») con el de cada columna."""
    fila_arriba, superiores = arriba
    grupos = {c: (a, b) for f, a, b in combinadas if f == fila_arriba and b > a for c in range(a, b + 1)}
    if not any(c in grupos for c in columnas):
        return None
    nuevas = [dict(_celda(celdas, i)) for i in range(max(columnas) + 1)]
    for c in columnas:
        origen = _celda(superiores, grupos[c][0] if c in grupos else c)
        grupo, propio = origen["text"].strip(), nuevas[c]["text"].strip()
        if grupo and grupo != propio:
            nuevas[c] = {**nuevas[c], "text": f"{grupo} / {propio}" if propio else grupo,
                         "locator": f"{origen['locator']} / {nuevas[c]['locator']}" if propio else origen["locator"]}
    return nuevas


def _leer_bloque(filas, columnas, combinadas, anterior: Region | None):
    ancho_tipico = Counter(len(_llenas(f, columnas)) for _, f in filas).most_common()
    ancho = max(n for n, veces in ancho_tipico if veces == ancho_tipico[0][1])
    ancho = max(ancho, 2) if len(columnas) > 1 else 1
    # Una ficha «campo | valor» se lee como un solo registro.
    usadas = sorted({c for _, f in filas for c in _llenas(f, columnas)})
    if _es_ficha(filas, usadas):
        a, b = usadas
        rotulos = [{**_celda(f, a), "text": _celda(f, a)["text"].strip().rstrip(":")} for _, f in filas]
        return Region(list(range(len(filas))), [(filas[0][0], [_celda(f, b) for _, f in filas])], (filas[0][0], rotulos))
    if anterior is None and len(filas) == 1 and len(usadas) > 1 and _es_encabezado(filas[0][1], [], columnas):
        return Region(columnas, [], filas[0])  # solo encabezados: una tabla sin datos
    mejor = None
    for i, (_, celdas) in enumerate(filas[:min(_FILAS_EXAMINADAS, max(1, len(filas) - 1))]):
        if len(_llenas(celdas, columnas)) < max(1, .6 * ancho) or i + 1 >= len(filas):
            continue
        puntos = _es_encabezado(celdas, filas[i + 1:], columnas)
        if anterior is not None and puntos < 2:
            break  # después de otra tabla hace falta una señal clara para empezar una nueva
        # Un encabezado de grupo combinado a lo ancho no rotula columnas: lo hace la fila de abajo.
        if puntos and any(f == filas[i][0] and b > a for f, a, b in combinadas) and i + 2 < len(filas) \
                and _es_encabezado(filas[i + 1][1], filas[i + 2:], columnas):
            i += 1
        mejor = (i, puntos) if puntos else None
        break  # la primera fila ancha decide: más abajo ya son datos
    if anterior is not None and mejor is None:
        return None
    if mejor is None:
        return Region(columnas, filas, None)
    i = mejor[0]
    encabezado, sueltas = filas[i], filas[:i]
    if sueltas and (dobles := _dos_niveles(sueltas[-1], encabezado[1], columnas, combinadas)):
        encabezado, sueltas = (encabezado[0], dobles), sueltas[:-1]
    return Region(columnas, filas[i + 1:], encabezado, _titulo_de(sueltas, columnas), sueltas)


def _titulo_de(sueltas, columnas) -> str | None:
    """El título de una tabla: la primera línea suelta que tenga encima, si es corta y ocupa una sola celda."""
    for _, celdas in sueltas:
        if len(llenas := _llenas(celdas, columnas)) == 1:
            texto = " ".join(_celda(celdas, llenas[0])["text"].split())
            return texto if len(texto) <= 80 and _clase(texto) == "texto" else None
    return None


def _titulos_intermedios(region: Region, combinadas) -> None:
    """Una fila con una sola celda combinada o en negrita («HERRAMIENTAS») encabeza las que siguen."""
    if len(region.columnas) < 3:
        return
    anchas = {f for f, a, b in combinadas if b - a >= 1}
    normales = [f for _, f in region.filas if len(_llenas(f, region.columnas)) > 1]
    negrita_normal = sum(bool(_celda(f, _llenas(f, region.columnas)[0]).get("bold")) for f in normales) > .5 * len(normales)
    quedan, actual = [], None
    for k, (numero, celdas) in enumerate(region.filas):
        llenas = _llenas(celdas, region.columnas)
        if len(llenas) == 1 and k + 1 < len(region.filas):
            celda = _celda(celdas, llenas[0])
            texto = " ".join(celda["text"].split())
            if (numero in anchas or celda.get("bold") and not negrita_normal) and _clase(texto) == "texto" and len(texto) <= 80:
                actual = texto
                continue
        if actual:
            region.secciones[numero] = actual
        quedan.append((numero, celdas))
    region.filas = quedan


def hallar_tablas(filas, columnas_total: int, combinadas=()) -> list[Region]:
    """``filas`` son las no vacías con su número; ``combinadas``, ``(fila, primera, última columna)`` a lo ancho."""
    regiones: list[Region] = []
    for columnas in _separar_columnas(filas, list(range(columnas_total))):
        propias = [(n, f) for n, f in filas if _llenas(f, columnas)]
        anterior: Region | None = None
        pendientes: list = []
        for bloque in _bloques(propias):
            if anterior is not None and anterior.encabezado is not None:
                titulos = [_celda(anterior.encabezado[1], c)["text"].strip() for c in columnas]
                if [_celda(bloque[0][1], c)["text"].strip() for c in columnas] == titulos:
                    anterior.filas.extend(bloque[1:])  # el mismo encabezado repetido, como al imprimir por páginas
                    continue
            region = _leer_bloque(bloque, columnas, combinadas, anterior)
            if region is None:
                # Una nota al pie («Precios con IVA») ocupa una sola celda: no es un registro.
                nota = len(anterior.columnas) > 2 and all(len(_llenas(f, columnas)) <= 1 for _, f in bloque)
                (anterior.sueltas if nota else anterior.filas).extend(bloque)
                continue
            if region.encabezado is None and all(len(_llenas(f, columnas)) <= 1 for _, f in bloque) and len(columnas) > 1:
                pendientes += bloque  # un título o una nota, separados de su tabla por una fila vacía
                continue
            if pendientes and region.encabezado is not None:
                region.sueltas = pendientes + region.sueltas
                region.titulo = _titulo_de(region.sueltas, columnas)
                pendientes = []
            regiones.append(region)
            anterior = region
        if pendientes:
            regiones.append(Region(columnas, pendientes, None))
    for region in regiones:
        if region.encabezado is not None:
            _titulos_intermedios(region, combinadas)
    return regiones


__all__ = ["Region", "hallar_tablas"]
