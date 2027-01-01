"""Tablas que un PDF dibuja sin declararlas (ADR 0020).

Sin etiquetas, una tabla es texto separado por espacios anchos. Se reconoce porque varios renglones seguidos dejan libres las
mismas franjas verticales y porque lo que queda entre ellas son datos cortos, no renglones de texto. Ante la duda no es una
tabla: sus renglones siguen siendo texto.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from statistics import median

MIN_FILAS = 3             # con dos celdas o más
PALABRAS_FILA = 120       # una fila más larga es una página armada con una tabla, no un dato
PALABRAS_CELDA = 6        # lo normal en una celda; en dos columnas de texto son más
PALABRAS_ROTULO = 12      # lo más largo que puede ser el nombre de una fila
_ALTO_NOMBRES = 7.0       # hasta dónde, en letras, puede llegar lo que nombra las columnas por encima de la primera fila
_ENTRE_NOMBRES = 2.4      # y cuánto puede separarse un renglón del siguiente
_SUELTOS = 2              # renglones seguidos de una sola celda que puede haber dentro
_FRANJA = 4.0             # ancho mínimo, en puntos, del espacio entre dos columnas

_GUIA = re.compile(r"\s*(?:\.\s?){4,}\s*|\s*…{2,}\s*")  # «Garantía ........ 12 meses»
_EMPIEZA_EN_CIFRA = re.compile(r"[^\w\s]*\s?\d")
_SIN_CIFRA = re.compile(r"[-–—−]{1,3}|[$€£¥%]")  # lo que ocupa el lugar de una cifra
# La viñeta o el número de un ítem, o quién habla («P:»).
_MARCA = re.compile(r"(?:\W{1,2}|[^\W\d_]{1,2}:|\(?(?:\d{1,2}|[a-zA-Z]|[ivxIVX]{1,4})[.)]{0,2}|(?:\d{1,2}\.)+\d{0,2})")
# «Art. 4.», «Título IV».
_ROTULO = re.compile(r"[^\W\d_]{2,14}\.?\s*(?:[Nn][.º°o]{1,2}\s*)?(?:\d{1,3}|[IVXLC]+)\s?[º°ª]?\s?[.:)\-–—]*")


_MONEDA = re.compile(r"[$€£¥]|US\$|R\$")
_CON_MONEDA = re.compile(r"(?:[$€£¥]|US\$|R\$)\s*(?=[\d(—])")
_CIERRE = re.compile(r"\)?\s?%|\)|pts|bps")           # lo que termina una cifra dibujado aparte
_COLA_MONEDA = re.compile(r"(.*\S)\s+([$€£¥]|US\$|R\$)")
# Un año, con lo que lo acompañe: «2021», «2021 (a)», «Jun 30, 2023», «31.3.2005», «FY2022», «1991-1992», «1Q22».
PERIODO = re.compile(r"(?:[^\d|]{0,12}(?:\d{1,2}\W{1,2}){0,2}(?:19|20)\d\d(?!\d)[^\d]{0,16}){1,2}|\d[A-Z]\d\d")
# «15.108», «(69)», «2024», «3,5 %»; «12 345,6» no se parte: el espacio puede separar los miles.
_IMPORTE = r"(?:[$€£¥]\s?)?\(?-?(?:[$€£¥]\s?)?(?:\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+[.,]\d+|\d{4,}|\d+(?=\)|\s?%))\)?(?:\s?%)?|—"
_IMPORTES = re.compile(rf"(?:{_IMPORTE})(?:\s+(?:{_IMPORTE}))+(?:\s+[$€£¥])?")
_UN_IMPORTE = re.compile(_IMPORTE)


@dataclass
class Celda:
    texto: str
    x0: float
    x1: float
    columna: int = 0
    columnas: int = 1
    filas: int = 1


@dataclass
class Renglon:
    tramos: list
    celdas: list[Celda] = field(default_factory=list)

    @property
    def y(self) -> float:
        return self.tramos[0].y

    @property
    def x0(self) -> float:
        return self.tramos[0].x0

    @property
    def x1(self) -> float:
        return self.tramos[-1].x1

    @property
    def tamano(self) -> float:
        return max(t.tamano for t in self.tramos)


@dataclass
class Tabla:
    filas: list[Renglon]
    encabezados: int       # las primeras filas que nombran las columnas, según parece: el PDF no lo dice
    columnas: list[tuple[float, float]] = field(default_factory=list)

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
    salida = _cifras_enteras(salida)
    if len(salida) == 2 and not _es_dato(salida[1].texto) and (_MARCA.fullmatch(salida[0].texto) or _ROTULO.fullmatch(salida[0].texto)):
        # «Art. 4.      El estudiante…» es un párrafo; «Nivel 4      12 horas», la fila de una tabla.
        salida = [Celda(f"{salida[0].texto} {salida[1].texto}", salida[0].x0, salida[1].x1)]
    return salida


def _cifras_enteras(celdas: list[Celda]) -> list[Celda]:
    """Cada cifra en su celda y con su signo: en un informe financiero, «$» va al comienzo de la columna y la cifra al final."""
    salida: list[Celda] = []
    signo = None  # el que quedó al final de la celda anterior
    for c in celdas:
        partes = [c]
        if _IMPORTES.fullmatch(c.texto):
            ancho = (c.x1 - c.x0) / len(c.texto)
            sitios = [m.span() for m in _UN_IMPORTE.finditer(c.texto)]
            partes = [Celda(c.texto[a:b], c.x0 + ancho * a, c.x0 + ancho * b) for a, b in sitios]
            partes[-1].x1 = c.x1
            if resto := c.texto[sitios[-1][1]:].strip():
                partes.append(Celda(resto, c.x1 - ancho, c.x1))
        for p in partes:
            if signo is not None:
                if _EMPIEZA_EN_CIFRA.match(p.texto) or p.texto == "—":
                    p = Celda(f"{signo.texto} {p.texto}", signo.x0, p.x1)
                else:
                    salida.append(signo)
                signo = None
            if _MONEDA.fullmatch(p.texto):
                signo = p
                continue
            if salida and _CIERRE.fullmatch(p.texto) and salida[-1].texto[-1:].isdigit():
                salida[-1].texto += p.texto if p.texto.startswith(")") else " " + p.texto
                salida[-1].x1 = p.x1
                continue
            if (m := _COLA_MONEDA.fullmatch(p.texto)) and p is not celdas[-1] and _es_dato(m[1]):
                signo = Celda(m[2], p.x1, p.x1)
                p = Celda(m[1], p.x0, p.x1 - (p.x1 - p.x0) * (len(p.texto) - len(m[1])) / len(p.texto))
            salida.append(p)
    return salida + ([signo] if signo is not None else [])


def _es_dato(texto: str) -> bool:
    """«12 meses», «$ 200» o «US$ 1,50»; no «R@1» ni «Anexo 3»."""
    return bool(_EMPIEZA_EN_CIFRA.match(texto)) or sum(c.isdigit() for c in texto) > sum(c.isalpha() for c in texto)


def _es_cifra(texto: str) -> bool:
    """Un dato que no puede ser el nombre de una fila: «80 % de los casos» sí puede; «12 meses» o «—», no."""
    cifras, letras = sum(c.isdigit() for c in texto), sum(c.isalpha() for c in texto)
    return (cifras > 0 and cifras >= letras or bool(_SIN_CIFRA.fullmatch(texto))
            or bool(_EMPIEZA_EN_CIFRA.match(texto)) and len(texto.split()) <= 2)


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


def por_filas(tramos: list) -> list:
    """``tramos`` con cada cifra en el renglón de su fila. Hay programas que dibujan una tabla por columnas: todos los nombres y
    después todas las cifras. Solo se mueve lo que está a la altura de un nombre que tiene a su izquierda."""
    salida, i = [], 0
    while i < len(tramos):
        j = i
        while j < len(tramos) and tramos[j].pagina == tramos[i].pagina:
            j += 1
        salida += _pagina_por_filas(tramos[i:j])
        i = j
    return salida


def _pagina_por_filas(tramos: list) -> list:
    renglones = _renglones(tramos)
    libres = [k for k, r in enumerate(renglones) if not r.tramos[0].dentro_de("TD", "TH")]
    cifras = {k for k in libres if all(_es_cifra(c.texto) for c in renglones[k].celdas)}
    por_altura: dict[int, list[int]] = {}
    for k in libres:
        por_altura.setdefault(int(renglones[k].y // 8), []).append(k)

    def vecino(k: int) -> int | None:
        """El renglón a la altura de ``k`` que tiene algo justo a su izquierda y nada en su lugar."""
        r, mejor = renglones[k], (0.0, None)
        for q in (q for d in (-1, 0, 1) for q in por_altura.get(int(r.y // 8) + d, ())):
            otro = renglones[q]
            if (otro.x0 < r.x0 and abs(otro.y - r.y) <= 0.3 * max(1.0, min(otro.tamano, r.tamano))
                    and not any(a.x0 < b.x1 - 1 and b.x0 < a.x1 - 1 for a in otro.celdas for b in r.celdas)):
                mejor = max(mejor, (max(c.x1 for c in otro.celdas if c.x0 < r.x0), q), key=lambda x: x[0])
        return mejor[1]

    def nombre(k: int) -> int | None:
        q = vecino(k)
        while q is not None and q in cifras:
            q = vecino(q)
        return q if q is not None and len(renglones[q].celdas[0].texto.split()) <= PALABRAS_ROTULO else None

    filas: dict[int, list[int]] = {}   # renglón → los que van en su misma fila
    sueltos: list[tuple[int, list[int]]] = []  # los que no tienen fila y entre qué nombres van, por su altura
    suyos = {k: q for k in cifras if (q := nombre(k)) is not None}
    grupos: list[list[int]] = []  # los nombres de una misma tabla forman una columna
    for q in sorted(set(suyos.values()), key=lambda q: renglones[q].x0):
        if grupos and renglones[q].x0 <= max(renglones[x].celdas[0].x1 for x in grupos[-1]):
            grupos[-1].append(q)
        else:
            grupos.append([q])
    grupos = [g for g in grupos if len(g) >= MIN_FILAS
              and median(len(renglones[q].celdas[0].texto.split()) for q in g) <= PALABRAS_CELDA]
    nombres = {q for g in grupos for q in g}
    for grupo in grupos:
        datos = [k for k, q in suyos.items() if q in grupo]
        for k in datos:
            filas.setdefault(suyos[k], []).append(k)
        desde, hasta = min(renglones[k].x0 for k in datos), max(renglones[k].x1 for k in datos)
        letra = median(renglones[k].tamano for k in datos)
        arriba, abajo = max(renglones[k].y for k in datos) + 4 * letra, min(renglones[k].y for k in datos) - 2 * letra
        izquierda = median(renglones[q].celdas[0].x1 for q in grupo)
        suyas = set(datos)
        for k in reversed(libres):  # el nombre de una columna, un «n/a», un total sin nombre
            r = renglones[k]
            encabeza = k + 1 in suyas and r.y > renglones[k + 1].y
            if (k in suyos or k in nombres or r.x1 < desde or not izquierda <= r.x0 <= hasta or not (abajo <= r.y <= arriba or encabeza)
                    or any(len(c.texto.split()) > PALABRAS_CELDA for c in r.celdas)):
                continue
            suyas.add(k)
            q = vecino(k)
            while q is not None and q not in nombres and (q in cifras or renglones[q].x0 >= desde - 3 * letra) and vecino(q) is not None:
                q = vecino(q)
            if q is not None and len(renglones[q].celdas[0].texto.split()) <= PALABRAS_ROTULO:
                filas.setdefault(q, []).append(k)
            else:
                sueltos.append((k, grupo))
    for k, q in _rotulos_altos(renglones, libres, vecino).items():
        if k not in nombres and not any(k in x for x in filas.values()) and k not in filas:
            filas.setdefault(q, []).append(k)
    if not filas:
        return tramos
    movidos = {k for x in filas.values() for k in x} | {k for k, _ in sueltos}
    antes: dict[int, list[int]] = {}
    despues: dict[int, list[int]] = {}
    for k, grupo in sueltos:
        fijos = [q for q in grupo if q not in movidos]
        encima = [q for q in fijos if renglones[q].y > renglones[k].y]
        if encima:
            despues.setdefault(min(encima, key=lambda q: renglones[q].y), []).append(k)
        elif fijos:
            antes.setdefault(max(fijos, key=lambda q: renglones[q].y), []).append(k)
        else:
            movidos.discard(k)
    salida = []

    def por_altura_y_orden(ks) -> list[int]:
        return sorted(ks, key=lambda k: (-round(renglones[k].y / (0.5 * renglones[k].tamano or 1)), renglones[k].x0))

    def fila(k: int) -> list:
        """Los tramos de ``k`` y de los que van en su fila, que pueden caer entre dos de sus celdas."""
        otros = [t for x in filas.get(k, ()) if x != k for t in fila(x)]
        propios = renglones[k].tramos
        if otros and any(t.x0 < propios[-1].x1 for t in otros):
            propios = [p for t in propios for p in _partido(t)]
        return sorted([*propios, *otros], key=lambda t: t.x0) if otros else propios

    for k in range(len(renglones)):
        if k not in movidos:
            for x in [*por_altura_y_orden(antes.get(k, ())), k, *por_altura_y_orden(despues.get(k, ()))]:
                salida += fila(x)
    return salida if len(salida) >= len(tramos) else tramos


def _rotulos_altos(renglones: list[Renglon], libres: list[int], vecino) -> dict[int, int]:
    """El resto de una fila cuyo nombre ocupa varios renglones: se dibuja después de todos ellos y empieza más arriba."""
    salida, permitidos = {}, set(libres)
    for k in libres:
        r, previo = renglones[k], renglones[k - 1] if k else None
        if previo is None or not 0 < r.y - previo.y <= 4 * r.tamano or len(r.celdas) < 2 or not any(_es_cifra(c.texto) for c in r.celdas):
            continue
        nombre = [q for q in range(max(0, k - 4), k) if q in permitidos and renglones[q].x1 <= r.x0 + 1 and len(renglones[q].celdas) == 1]
        j = k
        while j in permitidos and vecino(j) in nombre and len(renglones[j].celdas) >= 2:
            salida[j] = vecino(j)
            j += 1
    return salida


def _partido(tramo) -> list:
    return [replace(tramo, x0=x0, x1=x1, texto=texto, trozos=()) for x0, x1, texto in tramo.trozos] or [tramo]


def _columnas(filas: list[Renglon]) -> list[tuple[float, float]]:
    """Las franjas con texto entre los espacios que casi todas las filas dejan libres. Si hay filas con datos mandan ellas: los
    nombres de las columnas suelen ser más anchos, y el signo de una moneda va pegado a la columna anterior."""
    con_datos = [f for f in filas if any(_es_dato(c.texto) for c in f.celdas[1:])]
    filas = con_datos if len(con_datos) >= MIN_FILAS else filas
    desde = min(c.x0 for f in filas for c in f.celdas)
    hasta = max(c.x1 for f in filas for c in f.celdas)
    ocupan = [0] * (int(hasta - desde) + 2)
    for f in filas:
        for c in f.celdas:
            signo = _CON_MONEDA.match(c.texto)
            x0 = c.x0 + (c.x1 - c.x0) * signo.end() / len(c.texto) if signo else c.x0
            for x in range(int(x0 - desde), int(c.x1 - desde) + 1):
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


def _ocupa(c: Celda, columnas) -> list[int]:
    """Las columnas sobre las que cae la celda."""
    toca = [k for k, (a, b) in enumerate(columnas) if min(b, c.x1) - max(a, c.x0) > 0.2 * min(b - a, max(1.0, c.x1 - c.x0))]
    return toca or [min(range(len(columnas)), key=lambda k: abs(sum(columnas[k]) - c.x0 - c.x1))]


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
            toca = _ocupa(c, columnas)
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
    return Tabla(filas, _encabezados(filas), columnas) if len(filas) > 1 else None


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
            sangrada = r.celdas[0].x0 > previas[0].x0 + 2 and not r.celdas[0].texto[:1].islower()
            continua = not sangrada and llena(previas[0], r.celdas[0]) and (len(previas) == 1 or any(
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
        for a, b in zip(fila.celdas, fila.celdas[1:]):  # un renglón puede abarcar dos columnas y el siguiente, solo una
            a.columnas = min(a.columnas, b.columna - a.columna)
        fila.tramos = [*fila.tramos, *r.tramos]
    return salida


def _son_periodos(f: Renglon, resto: list[Renglon]) -> bool:
    """«(en millones) | 2022 | 2021»: los años nombran las columnas, salvo que las filas que siguen también traigan años."""
    def periodos(g):
        return {c.columna for c in g.celdas if c.columna and PERIODO.fullmatch(c.texto)}

    suyos = periodos(f)
    return len(suyos) > 1 and all(c.columna in suyos or not c.columna for c in f.celdas) and (
        sum(bool(periodos(g)) for g in resto) < 0.5 * len(resto))


def _encabezados(filas: list[Renglon]) -> int:
    """Cuántas de las primeras filas nombran las columnas: no traen datos en una columna donde las demás sí, dejan vacía la
    primera («    | 2004 | 2005»), son años o van en otra letra. Si nada lo muestra, ninguna."""
    def datos(f):
        return {c.columna for c in f.celdas if _es_dato(c.texto)}

    def letra(f):
        return {(t.negrita, t.letra) for t in f.tramos}

    n = 0
    for f in filas[:3]:
        resto = filas[n + 1:]
        if not resto or _MARCA.fullmatch(f.celdas[0].texto) and not f.celdas[0].columna:
            break
        periodos = _son_periodos(f, resto)
        if n == 2 and not periodos:
            break
        if not periodos and (f.celdas[0].columna == 0 or len(f.celdas) == 1):
            suyos = [datos(g) for g in resto]
            sobre_datos = any(sum(k in d for d in suyos) >= 0.5 * len(resto) for k in range(filas[0].celdas[-1].columna + 1))
            distinta = len(resto) > 1 and all(letra(f).isdisjoint(letra(g)) for g in resto)
            # «    | 26/2/2015», encima de «Sede | Cupos | Rebaja»
            fecha = f.celdas[0].columna > 0 and not resto[0].celdas[0].columna and len(resto[0].celdas) > len(f.celdas) and not suyos[0]
            if datos(f) and not fecha or not (sobre_datos or distinta):
                break
        n += 1
    while n and len(filas[n - 1].celdas) == 1:  # un rótulo entre filas, no el nombre de una columna
        n -= 1
    return n


def _con_nombres(tabla: Tabla, antes: list[Renglon]) -> int:
    """Suma a ``tabla`` los renglones de arriba que nombran sus columnas y devuelve cuántos eran. Un informe los escribe en
    varios renglones de distinta altura («Prior to / 2016», «Within the / revolving / period»), a veces en desorden."""
    columnas, propias, datos = tabla.columnas, tabla.filas[:tabla.encabezados], tabla.filas[tabla.encabezados:]
    if len(columnas) < 2 or not datos:
        return 0
    techo, letra, pagina = datos[0].y, datos[0].tamano, datos[0].tramos[0].pagina
    cerca: list[Renglon] = []  # del más próximo a la tabla al más lejano
    for r in reversed(antes):
        if (r.tramos[0].pagina != pagina or not 0 < r.y - techo <= _ALTO_NOMBRES * letra or r.tamano > 1.15 * letra
                or r.tramos[0].dentro_de("TD", "TH") or r.x0 < columnas[0][0] - 2 * letra or r.x1 > columnas[-1][1] + 3 * letra
                or any(len(c.texto.split()) > PALABRAS_CELDA or c.texto.endswith((".", ";")) for c in r.celdas)):
            break
        cerca.append(r)
    rotulos: list[Renglon] = []
    if not propias:
        # «Current taxes:», entre los nombres de las columnas y la primera fila, es el rótulo de un grupo de filas.
        for r in list(cerca):
            if (len(r.celdas) > 1 or r.x0 >= columnas[0][1] or r.x1 > columnas[1][0] or r.y - techo > _ENTRE_NOMBRES * letra
                    or any(abs(o.y - r.y) <= 0.3 * letra for o in cerca if o is not r)):
                break
            rotulos.insert(0, cerca.pop(0))
            techo = r.y
    alturas = _por_altura([*cerca, *propias], techo, letra)
    suyos = {id(r) for r in propias}
    # Un texto solo, arriba del todo y sobre los nombres de las filas, ya no es de la tabla.
    while alturas and len(alturas[-1]) == 1 and (r := alturas[-1][0]) and id(r) not in suyos and (
            len(r.celdas) == 1 and r.x0 < columnas[0][1]):
        alturas.pop()
    usados = {id(r) for fila in alturas for r in fila}
    cuantos = sum(id(r) in usados for r in cerca)
    # Solo se sacan del texto los que están justo antes de la tabla: si en medio queda uno ajeno, sigue como estaba.
    if not cuantos or any(id(r) not in usados for r in cerca[:cuantos]) or not (filas := _filas_de_nombres(alturas, columnas)):
        return 0
    for r in rotulos:
        r.celdas[0].columna, r.celdas[0].columnas = 0, 1
    tabla.filas, tabla.encabezados = [*filas, *rotulos, *datos], len(filas)
    return cuantos + len(rotulos)


def con_nombres_de_arriba(partes: list, dibujadas: list[Tabla]) -> list:
    """``partes`` con los nombres de columna que quedaron encima de cada tabla de ``dibujadas`` dentro de ella."""
    salida: list = []
    for p in partes:
        if any(p is t for t in dibujadas) and salida and not isinstance(salida[-1], Tabla):
            desde = len(salida)
            while desde and not isinstance(salida[desde - 1], Tabla) and salida[desde - 1].pagina == p.filas[0].tramos[0].pagina:
                desde -= 1
            antes = _renglones(salida[desde:])
            if sobra := sum(len(r.tramos) for r in antes[len(antes) - _con_nombres(p, antes):]):
                del salida[-sobra:]
        salida.append(p)
    return salida


def _por_altura(renglones: list[Renglon], techo: float, letra: float) -> list[list[Renglon]]:
    """Los renglones a la misma altura juntos, de abajo hacia arriba, hasta el primer espacio que los separa."""
    alturas: list[list[Renglon]] = []
    for r in sorted(renglones, key=lambda r: r.y):
        if alturas and abs(alturas[-1][0].y - r.y) <= 0.3 * letra:
            alturas[-1].append(r)
        elif r.y - (alturas[-1][0].y if alturas else techo) <= _ENTRE_NOMBRES * letra:
            alturas.append([r])
        else:
            break
    return alturas


def _filas_de_nombres(alturas: list[list[Renglon]], columnas: list[tuple[float, float]]) -> list[Renglon]:
    """Una fila con el nombre de cada columna y, encima, las que abarcan varias. Vacía si no parecen nombres de columna."""
    cada_una: dict[int, list[Celda]] = {}
    arriba: list[Renglon] = []
    centro, ancho = (columnas[1][0] + columnas[-1][1]) / 2, columnas[-1][1] - columnas[1][0]
    for fila in reversed(alturas):
        celdas, anchas = sorted((c for r in fila for c in r.celdas), key=lambda c: c.x0), []
        for c in celdas:
            toca = _ocupa(c, columnas)
            if (len(columnas) > 2 and len(celdas) == 1 and not cada_una and fila is not alturas[0] and toca[0]
                    and abs((c.x0 + c.x1) / 2 - centro) <= 0.15 * ancho):  # «Year Ended December 31,», centrado sobre los años
                toca = [1, len(columnas) - 1]
            c = Celda(c.texto, c.x0, c.x1, toca[0], toca[-1] - toca[0] + 1)
            if c.columnas == 1:
                cada_una.setdefault(c.columna, []).append(c)
            else:
                anchas.append(c)
        if any(a.columna + a.columnas > b.columna for a, b in zip(anchas, anchas[1:])):
            return []
        if anchas:
            arriba.append(Renglon([t for r in fila for t in r.tramos], anchas))
    nombres = [Celda(" ".join(c.texto for c in v), min(c.x0 for c in v), max(c.x1 for c in v), k) for k, v in sorted(cada_una.items())]
    if (sum(k > 0 for k in cada_una) < max(2, 0.5 * (len(columnas) - 1)) or len(arriba) > 2
            or any(len(c.texto.split()) > 2 * PALABRAS_CELDA for c in nombres)):
        return []
    return [*arriba, Renglon([t for fila in reversed(alturas) for r in fila for t in r.tramos], nombres)]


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
    salida, renglones, i, texto = [], _renglones(tramos), 0, 0  # ``texto``: desde qué renglón no hay otra tabla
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
        bloque = renglones[i:ultimo + 1]
        if (tabla := _armar(bloque)) is not None:
            if sobra := sum(len(r.tramos) for r in renglones[i - _con_nombres(tabla, renglones[texto:i]):i]):
                del salida[-sobra:]
            salida.append(tabla)
            texto = ultimo + 1
        else:
            salida += _por_partes(bloque)
        i = ultimo + 1
    return salida


def _por_partes(bloque: list[Renglon]) -> list:
    """Un bloque que entero no es una tabla puede traer una entre renglones de texto."""
    largas = [k for k, r in enumerate(bloque) if any(len(c.texto.split()) > PALABRAS_CELDA for c in r.celdas)]
    salida, desde = [], 0
    for k in [*largas, len(bloque)]:
        parte = bloque[desde:k]
        while parte and len(parte[0].celdas) < 2:
            salida += parte.pop(0).tramos
        cola = []
        while parte and len(parte[-1].celdas) < 2:
            cola = parte.pop().tramos + cola
        tabla = _armar(parte) if largas and parte else None
        salida += [tabla] if tabla is not None else [t for r in parte for t in r.tramos]
        salida += cola + (bloque[k].tramos if k < len(bloque) else [])
        desde = k + 1
    return salida
