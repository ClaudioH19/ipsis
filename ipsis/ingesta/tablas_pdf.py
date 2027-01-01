"""Tablas que un PDF dibuja sin declararlas (ADR 0020).

Sin etiquetas, una tabla es texto separado por espacios anchos. Se reconoce porque varios renglones seguidos dejan libres las
mismas franjas verticales y porque lo que queda entre ellas son datos cortos, no renglones de texto. Ante la duda no es una
tabla: sus renglones siguen siendo texto.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median

MIN_FILAS = 3             # con dos celdas o más
PALABRAS_CELDA = 6        # lo normal en una celda; en dos columnas de texto son más
_SUELTOS = 2              # renglones seguidos de una sola celda que puede haber dentro
_FRANJA = 4.0             # ancho mínimo, en puntos, del espacio entre dos columnas

_GUIA = re.compile(r"\s*(?:\.\s?){4,}\s*|\s*…{2,}\s*")  # «Garantía ........ 12 meses»
_EMPIEZA_EN_CIFRA = re.compile(r"[^\w\s]*\s?\d")
# La viñeta o el número de un ítem, o quién habla («P:»).
_MARCA = re.compile(r"(?:\W{1,2}|[^\W\d_]{1,2}:|\(?(?:\d{1,2}|[a-zA-Z]|[ivxIVX]{1,4})[.)]{0,2}|(?:\d{1,2}\.)+\d{0,2})")
# «Art. 4.», «Título IV».
_ROTULO = re.compile(r"[^\W\d_]{2,14}\.?\s*(?:[Nn][.º°o]{1,2}\s*)?(?:\d{1,3}|[IVXLC]+)\s?[º°ª]?\s?[.:)\-–—]*")


@dataclass
class Celda:
    texto: str
    x0: float
    x1: float
    columna: int = 0
    columnas: int = 1


@dataclass
class Renglon:
    tramos: list
    celdas: list[Celda] = field(default_factory=list)

    @property
    def y(self) -> float:
        return self.tramos[0].y

    @property
    def tamano(self) -> float:
        return max(t.tamano for t in self.tramos)


@dataclass
class Tabla:
    filas: list[Renglon]
    encabezados: int       # las primeras filas que nombran las columnas, según parece: el PDF no lo dice

    @property
    def tramos(self) -> list:
        return [t for f in self.filas for t in f.tramos]


def _celdas(tramos) -> list[Celda]:
    salida = []
    for t in tramos:
        for x0, x1, texto in t.trozos or ((t.x0, t.x1, t.texto),):
            partes = [(m.start(), m.end()) for m in _GUIA.finditer(texto)]
            desde, ancho = 0, (x1 - x0) / max(1, len(texto))
            for a, b in [*partes, (len(texto), len(texto))]:
                if texto[desde:a].strip():
                    salida.append(Celda(texto[desde:a].strip(), x0 + ancho * desde, x0 + ancho * a if a < len(texto) else x1))
                desde = b
    if len(salida) == 2 and not _es_dato(salida[1].texto) and (_MARCA.fullmatch(salida[0].texto) or _ROTULO.fullmatch(salida[0].texto)):
        # «Art. 4.      El estudiante…» es un párrafo; «Nivel 4      12 horas», la fila de una tabla.
        salida = [Celda(f"{salida[0].texto} {salida[1].texto}", salida[0].x0, salida[1].x1)]
    return salida


def _es_dato(texto: str) -> bool:
    """«12 meses», «$ 200» o «US$ 1,50»; no «R@1» ni «Anexo 3»."""
    return bool(_EMPIEZA_EN_CIFRA.match(texto)) or sum(c.isdigit() for c in texto) > sum(c.isalpha() for c in texto)


def _renglones(tramos) -> list[Renglon]:
    salida: list[Renglon] = []
    for t in tramos:
        previo = salida[-1].tramos[-1] if salida else None
        if (previo is not None and previo.pagina == t.pagina and abs(previo.y - t.y) <= 0.3 * max(1.0, min(previo.tamano, t.tamano))
                and t.x0 >= previo.x1 - 1):
            salida[-1].tramos.append(t)
        else:
            salida.append(Renglon([t]))
    for r in salida:
        r.celdas = _celdas(r.tramos) or [Celda(r.tramos[0].texto, r.tramos[0].x0, r.tramos[-1].x1)]
    return salida


def _columnas(filas: list[Renglon]) -> list[tuple[float, float]]:
    """Las franjas con texto entre los espacios que casi todas las filas dejan libres."""
    desde = min(c.x0 for f in filas for c in f.celdas)
    hasta = max(c.x1 for f in filas for c in f.celdas)
    ocupan = [0] * (int(hasta - desde) + 2)
    for f in filas:
        for c in f.celdas:
            for x in range(int(c.x0 - desde), int(c.x1 - desde) + 1):
                ocupan[x] += 1
    libre, salida, inicio, vacio = 0.12 * len(filas), [], 0, 0
    for x, n in enumerate([*ocupan, *[0] * (int(_FRANJA) + 1)]):
        if n > libre:
            if vacio >= _FRANJA and x - vacio > inicio:
                salida.append((desde + inicio, desde + x - vacio))
                inicio = x
            elif vacio == x:
                inicio = x
            vacio = 0
        else:
            vacio += 1
    salida.append((desde + inicio, hasta))
    return salida


def _armar(renglones: list[Renglon]) -> Tabla | None:
    filas = [r for r in renglones if len(r.celdas) > 1]
    if len(filas) < MIN_FILAS:
        return None
    palabras = [len(c.texto.split()) for f in filas for c in f.celdas]
    if median(palabras) > PALABRAS_CELDA or sum(n <= PALABRAS_CELDA for n in palabras) < 0.6 * len(palabras):
        return None
    columnas = _columnas(filas)
    if len(columnas) < 2:
        return None
    for r in renglones:
        unidas: list[Celda] = []
        for c in r.celdas:
            toca = [k for k, (a, b) in enumerate(columnas) if min(b, c.x1) - max(a, c.x0) > 0.2 * min(b - a, max(1.0, c.x1 - c.x0))]
            toca = toca or [min(range(len(columnas)), key=lambda k: abs(sum(columnas[k]) - c.x0 - c.x1))]
            if unidas and toca[0] < unidas[-1].columna + unidas[-1].columnas:
                previa = unidas[-1]
                previa.texto += " " + c.texto
                previa.x1, previa.columnas = c.x1, max(previa.columnas, toca[-1] - previa.columna + 1)
                continue
            unidas.append(Celda(c.texto, c.x0, c.x1, toca[0], toca[-1] - toca[0] + 1))
        r.celdas = unidas
    if sum(len(r.celdas) > 1 for r in filas) < 0.7 * len(filas):
        return None
    filas = _filas(renglones, columnas)
    return Tabla(filas, _encabezados(filas)) if len(filas) > 1 else None


def _filas(renglones: list[Renglon], columnas) -> list[Renglon]:
    """Une los renglones de una misma fila: los que siguen sin más espacio y solo continúan celdas de la anterior."""
    saltos = [a.y - b.y for a, b in zip(renglones, renglones[1:])]
    junto = 1.2 * sorted(saltos)[len(saltos) // 10]
    anchos = [sorted((c.x1 for r in renglones for c in r.celdas if c.columna == k and c.columnas == 1), reverse=True)
              for k in range(len(columnas))]

    def llena(celda, sigue) -> bool:
        """Si la primera palabra de ``sigue`` no cabía al final de ``celda``, según la celda más ancha de las demás; si es
        ella misma, según dónde empieza la columna siguiente."""
        k = celda.columna + celda.columnas - 1
        otras = [x for x in anchos[k] if x > celda.x1]
        borde = otras[0] if otras else columnas[k + 1][0] - renglones[0].tamano if k + 1 < len(columnas) else columnas[k][1] + 1
        letra = (sigue.x1 - sigue.x0) / max(1, len(sigue.texto))
        return celda.x1 + letra * (1 + len(sigue.texto.split()[0])) > borde

    def a_medias(celda, sigue) -> bool:
        return sigue.texto[:1].islower() or celda.texto.endswith((",", "-", "/", "(", "&"))

    salida, antes = [renglones[0]], None  # ``antes``: el salto que hay sobre la fila que se está armando
    for salto, r in zip(saltos, renglones[1:]):
        fila = salida[-1]
        previas = {c.columna: c for c in fila.celdas}
        if salto > junto or any(c.columna in previas and _es_dato(c.texto) for c in r.celdas):
            continua = False
        elif r.celdas[0].columna:          # sin rótulo propio
            continua = True
        elif 0 not in previas:             # el rótulo va centrado al lado de una celda de varios renglones
            continua = antes is not None and antes > junto
        else:
            continua = llena(previas[0], r.celdas[0]) and (len(previas) == 1 or any(
                a_medias(previas[c.columna], c) for c in r.celdas if c.columna in previas))
        if not continua:
            salida.append(r)
            antes = salto
            continue
        for c in r.celdas:
            if (previa := previas.get(c.columna)) is None:
                fila.celdas.append(c)
            else:
                une = "" if previa.texto.endswith("-") and c.texto[:1].islower() else " "
                previa.texto = (previa.texto[:-1] if not une else previa.texto) + une + c.texto
                previa.x1, previa.columnas = c.x1, max(previa.columnas, c.columnas)
        fila.celdas.sort(key=lambda c: c.columna)
        fila.tramos = [*fila.tramos, *r.tramos]
    return salida


def _encabezados(filas: list[Renglon]) -> int:
    """Cuántas de las primeras filas nombran las columnas: no traen datos en una columna donde las demás sí, dejan vacía la
    primera («    | 2004 | 2005») o van en otra letra. Si nada lo muestra, ninguna."""
    def datos(f):
        return {c.columna for c in f.celdas if _es_dato(c.texto)}

    def letra(f):
        return {(t.negrita, t.letra) for t in f.tramos}

    n = 0
    for f in filas[:2]:
        resto = filas[n + 1:]
        if not resto or _MARCA.fullmatch(f.celdas[0].texto) and not f.celdas[0].columna:
            break
        if f.celdas[0].columna == 0 or len(f.celdas) == 1:
            suyos = [datos(g) for g in resto]
            sobre_datos = any(sum(k in d for d in suyos) >= 0.5 * len(resto) for k in range(filas[0].celdas[-1].columna + 1))
            distinta = len(resto) > 1 and all(letra(f).isdisjoint(letra(g)) for g in resto)
            if datos(f) or not (sobre_datos or distinta):
                break
        n += 1
    while n and len(filas[n - 1].celdas) == 1:  # un rótulo entre filas, no el nombre de una columna
        n -= 1
    return n


def _titula(renglones: list[Renglon], k: int, fila: int) -> bool:
    """Si el renglón ``k`` destaca sobre la última fila: letra mayor, o negrita y separado de lo de arriba más que de lo de abajo."""
    suyo, arriba = renglones[k], renglones[k - 1]
    if min(t.tamano for t in suyo.tramos) > 1.1 * renglones[fila].tamano:
        return True
    abajo = renglones[k + 1] if k + 1 < len(renglones) else None
    return (all(t.negrita for t in suyo.tramos) and not all(t.negrita for t in renglones[fila].tramos) and abajo is not None
            and abajo.tramos[0].pagina == suyo.tramos[0].pagina and arriba.y - suyo.y > 1.4 * (suyo.y - abajo.y))


def separar(tramos: list) -> list:
    """``tramos`` en su orden, con los de cada tabla reemplazados por una ``Tabla``."""
    salida, renglones, i = [], _renglones(tramos), 0
    while i < len(renglones):
        if len(renglones[i].celdas) < 2 or renglones[i].tramos[0].ruta and renglones[i].tramos[0].dentro_de("TD", "TH"):
            salida += renglones[i].tramos
            i += 1
            continue
        ultimo, j = i, i + 1
        while j < len(renglones) and j - ultimo <= _SUELTOS + 1:
            a, b = renglones[j - 1], renglones[j]
            if b.tramos[0].pagina != a.tramos[0].pagina or not 0 < a.y - b.y <= 3.5 * max(a.tamano, b.tamano):
                break
            if len(b.celdas) > 1:
                ultimo = j
            elif len(b.celdas[0].texto) > 60 or _titula(renglones, j, ultimo):
                break  # un párrafo o un título: lo que sigue es otra tabla
            j += 1
        tabla = _armar(renglones[i:ultimo + 1])
        if tabla is not None:
            salida.append(tabla)
        else:
            salida += [t for r in renglones[i:ultimo + 1] for t in r.tramos]
        i = ultimo + 1
    return salida
