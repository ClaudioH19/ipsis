"""Las tablas que un PDF dibuja con líneas (ADR 0020).

Las líneas dicen qué es una celda sin tener que deducirlo del espacio: un texto de varios renglones, una celda combinada o dos
columnas muy juntas quedan donde se ven. Una reja son líneas horizontales y verticales que se cruzan; lo demás —un subrayado, un
recuadro, el marco de la hoja— no lo es, y su texto sigue el camino de siempre.
"""
from __future__ import annotations

import ctypes
import re
from bisect import bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from statistics import median

from ipsis.ingesta import tablas_pdf
from ipsis.ingesta.figuras_pdf import Caja, _componer, _Lector

_JUNTO = 3.0            # puntos entre dos líneas que son la misma: una doble, o un borde dibujado celda por celda
_CUBRE = 0.7            # parte del lado de una celda que debe estar dibujada
_MAX_OBJETOS = 20_000   # más trazos son un plano o un gráfico
_MAX_LINEAS = 1500
_LARGO_PAUTA = 100      # lo que mide, al menos, una línea que separa filas
_NUMERADO = re.compile(r"\(?\d{1,2}[.)]\s+[^\W\d]")  # «1. Informe»: un punto de una lista
_MAX_TRAZOS = 4000      # segmentos de un mismo objeto: hay programas que dibujan toda la tabla de una vez


class _Lineas(_Lector):
    """Los segmentos horizontales y verticales que se ven y los rectángulos de color, como ``(x0, y0, x1, y1)``."""

    def leer(self) -> tuple[list[Caja], list[Caja]]:
        self.segmentos: list[Caja] = []
        self.fondos: list[Caja] = []
        if self.pdf.FPDFPage_CountObjects(self.pagina) <= _MAX_OBJETOS:
            super().leer()
        return self.segmentos, self.fondos

    def _es_fondo(self, caja) -> bool:
        return False  # una tabla dibujada de una vez puede cubrir la hoja entera

    def _trazo(self, objeto, matriz, caja):
        pdf = self.pdf
        modo, borde = ctypes.c_int(), ctypes.c_int()
        pdf.FPDFPath_GetDrawMode(objeto, modo, borde)
        linea = bool(borde.value) and self._se_ve(pdf.FPDFPageObj_GetStrokeColor, objeto)
        relleno = bool(modo.value) and self._se_ve(pdf.FPDFPageObj_GetFillColor, objeto)
        if not linea and not relleno:
            return
        if relleno and caja[3] - caja[1] > 2 * _JUNTO and pdf.FPDFPath_CountSegments(objeto) <= 6:
            self.fondos.append(caja)
        m, (x, y, *_) = _componer(self._matriz(objeto), matriz), self._n
        figura: list[tuple[float, float]] = []

        def cerrar(cierra: bool):
            if linea:
                self._lados(figura + figura[:1] if cierra else figura, caja)
            elif len(figura) > 1:  # una raya dibujada como un rectángulo muy delgado
                xs, ys = [p[0] for p in figura], [p[1] for p in figura]
                ancho, alto = max(xs) - min(xs), max(ys) - min(ys)
                if min(ancho, alto) <= _JUNTO < max(ancho, alto):
                    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
                    self._lados([(min(xs), cy), (max(xs), cy)] if ancho > alto else [(cx, min(ys)), (cx, max(ys))], caja)
            figura.clear()

        for i in range(min(pdf.FPDFPath_CountSegments(objeto), _MAX_TRAZOS)):
            segmento = pdf.FPDFPath_GetPathSegment(objeto, i)
            pdf.FPDFPathSegment_GetPoint(segmento, x, y)
            punto = m[0] * x.value + m[2] * y.value + m[4], m[1] * x.value + m[3] * y.value + m[5]
            if pdf.FPDFPathSegment_GetType(segmento) != pdf.FPDF_SEGMENT_LINETO and figura and (
                    pdf.FPDFPathSegment_GetType(segmento) == pdf.FPDF_SEGMENT_MOVETO):
                cerrar(False)
            figura.append(punto)
            if pdf.FPDFPathSegment_GetClose(segmento):
                cerrar(True)
        cerrar(False)

    def _lados(self, puntos, caja):
        for (x0, y0), (x1, y1) in zip(puntos, puntos[1:]):
            if min(abs(x1 - x0), abs(y1 - y0)) > 1 or max(abs(x1 - x0), abs(y1 - y0)) < 1:
                continue
            x0, x1 = max(min(x0, x1), caja[0] - 1), min(max(x0, x1), caja[2] + 1)
            y0, y1 = max(min(y0, y1), caja[1] - 1), min(max(y0, y1), caja[3] + 1)
            if x1 >= x0 and y1 >= y0:
                self.segmentos.append((x0, y0, x1, y1))


@dataclass
class _Linea:
    """Una línea recta entera: ``en`` es su altura, o su distancia a la izquierda si es vertical."""
    en: float
    partes: list[tuple[float, float]]

    @property
    def desde(self) -> float:
        return self.partes[0][0]

    @property
    def hasta(self) -> float:
        return self.partes[-1][1]

    def cubre(self, a: float, b: float) -> bool:
        return sum(max(0.0, min(b, y) - max(a, x)) for x, y in self.partes) >= _CUBRE * (b - a)


@dataclass(eq=False)
class Reja:
    xs: list[float]                                   # de izquierda a derecha
    ys: list[float]                                   # de arriba abajo
    celdas: dict[tuple[int, int], tuple[int, int, int, int]] = field(default_factory=dict)  # → fila, columna, filas, columnas

    def lugar(self, x: float, y: float) -> tuple[int, int, int, int] | None:
        if not (self.xs[0] - 1 <= x <= self.xs[-1] + 1 and self.ys[-1] - 1 <= y <= self.ys[0] + 1):
            return None
        columna = min(max(bisect_right(self.xs, x) - 1, 0), len(self.xs) - 2)
        fila = min(max(bisect_right([-v for v in self.ys], -y) - 1, 0), len(self.ys) - 2)
        return self.celdas[fila, columna]


def _unir(segmentos: list[tuple[float, float, float]]) -> list[_Linea]:
    """Los ``(en, desde, hasta)`` que forman una misma línea, juntos."""
    grupos: list[list[tuple[float, float, float]]] = []
    for s in sorted(segmentos):
        if grupos and s[0] - grupos[-1][0][0] <= _JUNTO:
            grupos[-1].append(s)
        else:
            grupos.append([s])
    salida = []
    for g in grupos:
        partes: list[list[float]] = []
        for _, a, b in sorted(g, key=lambda s: s[1]):
            if partes and a <= partes[-1][1] + _JUNTO:
                partes[-1][1] = max(partes[-1][1], b)
            else:
                partes.append([a, b])
        en = sum(s[0] * (s[2] - s[1]) for s in g) / (sum(s[2] - s[1] for s in g) or 1)
        salida += [_Linea(en, [(a, b)]) for a, b in partes if b - a > 2 * _JUNTO]
    return salida


def _conjuntos(horizontales: list[_Linea], verticales: list[_Linea]) -> list[tuple[list[_Linea], list[_Linea]]]:
    """Las líneas que se cruzan, juntas: cada tabla de la hoja por su lado."""
    padre = list(range(len(horizontales) + len(verticales)))

    def raiz(i: int) -> int:
        while padre[i] != i:
            padre[i] = i = padre[padre[i]]
        return i

    for i, h in enumerate(horizontales):
        for j, v in enumerate(verticales, len(horizontales)):
            if h.desde - _JUNTO <= v.en <= h.hasta + _JUNTO and v.desde - _JUNTO <= h.en <= v.hasta + _JUNTO:
                padre[raiz(i)] = raiz(j)
    grupos = defaultdict(lambda: ([], []))
    for i, h in enumerate(horizontales):
        grupos[raiz(i)][0].append(h)
    for j, v in enumerate(verticales, len(horizontales)):
        grupos[raiz(j)][1].append(v)
    return [g for g in grupos.values() if len(g[0]) > 1 and g[1]]


def _cortes(valores) -> list[float]:
    salida: list[float] = []
    for v in sorted(valores):
        if not salida or v - salida[-1] > _JUNTO:
            salida.append(v)
    return salida


def _reja(horizontales: list[_Linea], verticales: list[_Linea], fondos: list[Caja]) -> Reja | None:
    """La reja que forman esas líneas; ``None`` si no llega a dos filas y dos columnas. Los lados de afuera pueden faltar, y una
    fila pintada de lado a lado también separa."""
    x0, x1 = min(o.desde for o in horizontales), max(o.hasta for o in horizontales)
    y0, y1 = min(v.desde for v in verticales) - _JUNTO, max(v.hasta for v in verticales) + _JUNTO
    horizontales = horizontales + [_Linea(y, [(x0, x1)]) for a, b, c, d in fondos if abs(a - x0) <= _JUNTO and abs(c - x1) <= _JUNTO
                                   for y in (b, d) if y0 <= y <= y1]
    xs = _cortes([x0, x1, *(v.en for v in verticales)])
    ys = _cortes([h.en for h in horizontales] + [min(v.desde for v in verticales), max(v.hasta for v in verticales)])

    def dibujado(lineas: list[_Linea], en: float, a: float, b: float) -> bool:
        return any(abs(x.en - en) <= _JUNTO and x.cubre(a, b) for x in lineas)

    while True:  # un subrayado no llega de una columna a otra: no separa filas
        x2 = [x for k, x in enumerate(xs) if k in (0, len(xs) - 1) or any(dibujado(verticales, x, a, b) for a, b in zip(ys, ys[1:]))]
        y2 = [y for k, y in enumerate(ys) if k in (0, len(ys) - 1) or any(dibujado(horizontales, y, a, b) for a, b in zip(x2, x2[1:]))]
        if (len(x2), len(y2)) == (len(xs), len(ys)):
            break
        xs, ys = x2, y2
    if len(xs) < 3 or len(ys) < 3:
        return None
    ys = ys[::-1]
    filas, columnas = len(ys) - 1, len(xs) - 1
    lado = {(f, c): dibujado(verticales, xs[c + 1], ys[f + 1], ys[f]) for f in range(filas) for c in range(columnas - 1)}
    piso = {(f, c): dibujado(horizontales, ys[f + 1], xs[c], xs[c + 1]) for f in range(filas - 1) for c in range(columnas)}
    reja, vistas = Reja(xs, ys), set()
    for f in range(filas):
        for c in range(columnas):
            if (f, c) in vistas:
                continue
            grupo, pendientes = {(f, c)}, [(f, c)]
            while pendientes:
                a, b = pendientes.pop()
                for vecina, separada in (((a, b + 1), lado.get((a, b), True)), ((a, b - 1), lado.get((a, b - 1), True)),
                                         ((a + 1, b), piso.get((a, b), True)), ((a - 1, b), piso.get((a - 1, b), True))):
                    if not separada and vecina not in grupo:
                        grupo.add(vecina)
                        pendientes.append(vecina)
            vistas |= grupo
            fs, cs = [x[0] for x in grupo], [x[1] for x in grupo]
            f0, c0, alto, ancho = min(fs), min(cs), max(fs) - min(fs) + 1, max(cs) - min(cs) + 1
            if len(grupo) == alto * ancho:
                reja.celdas |= {x: (f0, c0, alto, ancho) for x in grupo}
                continue
            for a in sorted(set(fs)):  # le falta una línea: cada fila por su lado
                b = 0
                while b < columnas:
                    fin = b
                    while fin < columnas - 1 and not lado[a, fin]:
                        fin += 1
                    reja.celdas |= {(a, k): (a, b, 1, fin - b + 1) for k in range(b, fin + 1) if (a, k) in grupo}
                    b = fin + 1
    return reja


@dataclass(eq=False)
class Pauta:
    """Líneas horizontales del mismo largo, o filas pintadas, una debajo de otra y sin verticales: separan filas, si no es que
    solo las adornan. La última franja queda debajo de todas: una tabla no siempre lleva línea al final."""
    x0: float
    x1: float
    ys: list[float]  # de arriba abajo

    def banda(self, x: float, y: float) -> int | None:
        fin = self.ys[-1] - median(a - b for a, b in zip(self.ys, self.ys[1:]))
        if not (self.x0 - 1 <= x <= self.x1 + 1 and fin < y < self.ys[0]):
            return None
        return bisect_right([-v for v in self.ys], -y) - 1

    def es_ultima(self, banda: int) -> bool:
        return banda == len(self.ys) - 1


def lineas_de(pagina, derecho=lambda x, y: (x, y)) -> tuple[list[Reja], list[Pauta]]:
    """Las rejas y las pautas de una página. ``derecho`` lleva un punto a la hoja con el texto al derecho."""
    def al_derecho(c: Caja) -> Caja:
        (x0, y0), (x1, y1) = derecho(*c[:2]), derecho(*c[2:])
        return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)

    horizontales, verticales = [], []
    segmentos, fondos = ([al_derecho(c) for c in cajas] for cajas in _Lineas(pagina).leer())
    for x0, y0, x1, y1 in segmentos:
        if x1 - x0 >= y1 - y0:
            horizontales.append(((y0 + y1) / 2, x0, x1))
        else:
            verticales.append(((x0 + x1) / 2, y0, y1))
    h, v = _unir(horizontales), _unir(verticales)
    if len(h) + len(v) > _MAX_LINEAS:
        return [], []
    rejas = [r for g in _conjuntos(h, v) if (r := _reja(*g, fondos)) is not None]
    h += [_Linea(y, [(x0, x1)]) for x0, y0, x1, y1 in fondos for y in (y0, y1)]
    return rejas, _pautas([x for x in h if not any(r.lugar((x.desde + x.hasta) / 2, x.en) for r in rejas)])


def _pautas(horizontales: list[_Linea]) -> list[Pauta]:
    iguales: dict[tuple[float, float], list[float]] = defaultdict(list)
    for h in horizontales:
        if h.hasta - h.desde >= _LARGO_PAUTA:
            clave = next((k for k in iguales if abs(k[0] - h.desde) <= _JUNTO and abs(k[1] - h.hasta) <= _JUNTO), (h.desde, h.hasta))
            iguales[clave].append(h.en)
    cortes = {k: _cortes(ys)[::-1] for k, ys in iguales.items()}
    return [Pauta(*k, ys) for k, ys in cortes.items() if len(ys) > tablas_pdf.MIN_FILAS]


# ---------------------------------------------------------------------------
# De la reja a la tabla
# ---------------------------------------------------------------------------
def _alturas(tramos: list) -> list[list]:
    """Los tramos de cada renglón, de arriba abajo."""
    salida: list[list] = []
    for t in sorted(tramos, key=lambda t: -t.y):
        if salida and salida[-1][0].y - t.y <= 0.4 * max(1.0, min(salida[-1][0].tamano, t.tamano)):
            salida[-1].append(t)
        else:
            salida.append([t])
    return [sorted(r, key=lambda t: t.x0) for r in salida]


def _celda(lugar, tramos: list, unir) -> tablas_pdf.Celda:
    _, columna, filas, columnas = lugar
    texto = tablas_pdf._GUIA.sub(" ", unir([t for r in _alturas(tramos) for t in r])).strip()
    return tablas_pdf.Celda(texto, min(t.x0 for t in tramos), max(t.x1 for t in tramos), columna, columnas, filas)


def _fila(por_celda: dict, unir) -> tablas_pdf.Renglon:
    return tablas_pdf.Renglon([t for r in _alturas([t for suyos in por_celda.values() for t in suyos]) for t in r],
                              [_celda(lugar, suyos, unir) for lugar, suyos in por_celda.items()])


def _misma_altura(a, b) -> bool:
    return abs(a.y - b.y) <= 0.4 * max(1.0, a.tamano)


def _guarda_varias(por_celda: dict, filas: int) -> bool:
    """Si entre dos líneas hay varias filas y no una con celdas altas: muchas tablas solo separan los nombres de las columnas.
    Se nota en que una columna de cifras trae una por cada nombre, o en que dos columnas las traen a la misma altura."""
    renglones = {lugar[1]: _alturas(suyos) for lugar, suyos in por_celda.items()}
    if len(renglones) < 2 or max(map(len, renglones.values())) < 2:
        return False
    nombres, *resto = [renglones[c] for c in sorted(renglones)]

    def enfrentadas(una, otra) -> bool:
        return all(any(_misma_altura(o[0], r[0]) for o in otra) for r in una)

    cifras = [c for c in resto if len(c) > 1 and all(_cifra_entera(r) for r in c)]
    if any(enfrentadas(c, nombres) for c in cifras) or any(
            len(a) == len(b) and enfrentadas(a, b) for k, a in enumerate(cifras) for b in cifras[:k]):
        return True
    return filas < 4 and len(nombres) > 2 and all(len(c) >= 0.8 * len(nombres) and enfrentadas(c, nombres) for c in resto)


def _junta_filas(por_celda: dict, todas: dict) -> bool:
    """Si una celda trae varias cifras y otra, un nombre frente a cada una: el recuadro rodea la sección de un balance, no sus
    filas."""
    for lugar, suyos in por_celda.items():
        renglones = _alturas(suyos)
        cifras = [r for r in renglones if _cifra_entera(r) and not _dice_mas(r)]
        if len(cifras) < 2 or len(cifras) < 0.5 * len(renglones):
            continue
        for otro, nombres in todas.items():
            if otro[1] < lugar[1] and sum(any(_misma_altura(r[0], t) and any(x.isalpha() for x in t.texto) for t in nombres)
                                          for r in cifras) > 1:
                return True
    return False


def _dice_mas(renglon: list) -> bool:
    """«35 años o»: más letras que cifras."""
    texto = "".join(t.texto for t in renglon)
    return sum(x.isalpha() for x in texto) > sum(x.isdigit() for x in texto)


def _cifra_entera(renglon: list) -> bool:
    texto = " ".join(t.texto for t in renglon)
    # «$ 250.001 -» sigue en el renglón de abajo.
    return tablas_pdf._es_cifra(texto) and not texto.endswith(("-", "–")) and not _NUMERADO.match(texto)


def _sin_linea(reja: Reja, por_lugar: dict) -> dict:
    """Reparte en sus filas una celda alta que trae un texto frente a cada una: a la columna de los nombres a veces no le
    dibujan las líneas, y la de un total puede cruzar solo las cifras."""
    repartidas = {}
    for lugar, suyos in por_lugar.items():
        f, _, alto, _ = lugar
        if alto < 2:
            continue
        bandas = defaultdict(list)
        for r in _alturas(suyos):
            bandas[next((k for k in range(f, f + alto) if r[0].y > reja.ys[k + 1]), f + alto - 1)].append(r)
        vecinos = [t for (g, _, n, _), ts in por_lugar.items() if n == 1 and f <= g < f + alto for t in ts]
        if all(any(_misma_altura(v, rs[0][0]) for v in vecinos) for rs in bandas.values()):
            repartidas[lugar] = bandas
    enteras = {(lugar[0], lugar[2]) for lugar, bandas in repartidas.items() if len(bandas) == lugar[2]}
    salida = {}
    for lugar, suyos in por_lugar.items():
        if lugar in repartidas and (lugar[0], lugar[2]) in enteras:
            salida |= {(k, lugar[1], 1, lugar[3]): [t for r in rs for t in r] for k, rs in repartidas[lugar].items()}
        else:
            salida[lugar] = suyos
    return salida


def _sin_lado(reja: Reja, por_lugar: dict) -> dict:
    """Reparte en sus columnas una celda ancha que trae un texto sobre cada una: a los nombres de las columnas a veces no les
    dibujan las líneas de los lados."""
    salida = {}
    for lugar, suyos in por_lugar.items():
        f, c, alto, ancho = lugar
        lados = list(zip(reja.xs, reja.xs[1:]))[c:c + ancho]
        piezas = [(r, x) for r in _alturas(suyos) for x in tablas_pdf._celdas(r)] if ancho > 1 else []
        trozos = defaultdict(list)
        for r, x in piezas:
            k = next((k for k, (a, b) in enumerate(lados) if a - 1 <= x.x0 and x.x1 <= b + 1), None)
            trozos[k].append(replace(r[0], texto=x.texto, x0=x.x0, x1=x.x1, trozos=(), corte=r[-1].corte))
        if None in trozos or len(trozos) < 2 or len(trozos) < 0.6 * ancho or all(len(x.texto) == 1 for _, x in piezas):  # «U S O»
            salida[lugar] = suyos
        else:
            salida |= {(f, c + k, alto, 1): ps for k, ps in trozos.items()}
    return salida


def _subcolumnas(reja: Reja, por_lugar: dict) -> tuple[list[tuple[float, float]], dict]:
    """Las columnas de la reja, con las que solo separa el espacio dentro de una de ellas."""
    partes: dict[int, list[tuple[float, float]]] = {}
    renglones = {lugar: [(r, tablas_pdf._celdas(r)) for r in _alturas(suyos)] for lugar, suyos in por_lugar.items() if lugar[3] == 1}
    for c in range(len(reja.xs) - 1):
        suyos = [tablas_pdf.Renglon(r, celdas) for lugar, rs in renglones.items() if lugar[1] == c for r, celdas in rs if celdas]
        anchos = [r for r in suyos if len(r.celdas) > 1 and sum(tablas_pdf._es_cifra(x.texto) for x in r.celdas) >= len(r.celdas) - 1]
        if len(anchos) >= tablas_pdf.MIN_FILAS and len(anchos) >= 0.5 * len(suyos) and len(cs := tablas_pdf._columnas(anchos)) > 1:
            partes[c] = cs
    if not partes:
        return list(zip(reja.xs, reja.xs[1:])), por_lugar
    columnas, comienzo = [], []
    for c, lados in enumerate(zip(reja.xs, reja.xs[1:])):
        comienzo.append(len(columnas))
        columnas += partes.get(c, [lados])
    comienzo.append(len(columnas))
    salida = {}
    for lugar, suyos in por_lugar.items():
        f, c, alto, ancho = lugar
        entera = (f, comienzo[c], alto, comienzo[c + ancho] - comienzo[c])
        if ancho > 1 or c not in partes:
            salida[entera] = suyos
            continue
        trozos = defaultdict(list)
        for r, celdas in renglones[lugar]:
            for x in celdas:
                toca = tablas_pdf._ocupa(x, partes[c])
                pieza = replace(r[0], texto=x.texto, x0=x.x0, x1=x.x1, trozos=(), corte=x is celdas[-1] and r[-1].corte)
                trozos[comienzo[c] + toca[0] if len(toca) == 1 else None].append(pieza)
        salida |= {entera: suyos} if None in trozos else {(f, k, alto, 1): ps for k, ps in trozos.items()}
    return columnas, salida


def tabla_de(reja: Reja, tramos: list, unir) -> tablas_pdf.Tabla | None:
    """La tabla que forman esos tramos en su reja; ``None`` si no lo parece: un formulario vacío, una página entera con líneas."""
    por_lugar: dict[tuple, list] = defaultdict(list)
    for t in tramos:
        if not tablas_pdf._GUIA.fullmatch(t.texto):
            por_lugar[reja.celdas[t.reja[1:]]].append(t)
    por_lugar = _sin_linea(reja, por_lugar)
    if sum(n > 1 for n in Counter(lugar[0] for lugar in por_lugar).values()) > 1:  # sin eso, solo es el marco de un encabezado
        por_lugar = _sin_lado(reja, por_lugar)
    columnas, por_lugar = _subcolumnas(reja, por_lugar)
    return _armar(por_lugar, len(reja.ys) - 1, columnas, unir)


def titulo_de(tramos: list) -> list:
    """Los de las primeras filas que son una sola celda de lado a lado: presentan la tabla, no son una fila suya."""
    reja, filas = tramos[0].reja or tramos[0].banda, defaultdict(list)
    for t in tramos:
        filas[(t.reja or t.banda)[1]].append(t)
    salida: list = []
    for f in sorted(filas):
        if tramos[0].reja:
            sola = all(reja[0].celdas[t.reja[1:]][3] == len(reja[0].xs) - 1 for t in filas[f])
        else:
            sola = all(len(tablas_pdf._celdas(r)) == 1 for r in _alturas(filas[f]))
        if not sola:
            break
        salida += filas[f]
    return salida


def tabla_de_pauta(tramos: list, unir) -> tablas_pdf.Tabla | None:
    """La tabla de unos tramos separados por líneas horizontales; ``None`` si entre dos líneas caben varias filas: un balance
    solo las pone sobre los totales. Las columnas se ven en el espacio que dejan; si cada fila tiene un solo renglón, las líneas
    no agregan nada a lo que se ve sin ellas."""
    bandas = defaultdict(list)
    for t in tramos:
        bandas[t.banda[1]].append(t)
    if all(len(_alturas(suyos)) == 1 for suyos in bandas.values()):
        return None
    renglones = [(k, tablas_pdf.Renglon(r, tablas_pdf._celdas(r))) for k in sorted(bandas) for r in _alturas(bandas[k])]
    anchos = [r for _, r in renglones if len(r.celdas) > 1]
    if len(anchos) < tablas_pdf.MIN_FILAS or len(columnas := tablas_pdf._columnas(anchos)) < 2:
        return None
    por_lugar: dict[tuple, list] = defaultdict(list)
    for k, r in renglones:
        for c in r.celdas:
            toca = tablas_pdf._ocupa(c, columnas)
            por_lugar[k, toca[0], 1, toca[-1] - toca[0] + 1].append(
                replace(r.tramos[0], texto=c.texto, x0=c.x0, x1=c.x1, trozos=(), corte=c is r.celdas[-1] and r.tramos[-1].corte))
    if sum(len({lugar[1] for lugar in por_lugar if lugar[0] == k}) > 1 for k in bandas) < 0.5 * len(bandas):
        return None
    ultima = max(bandas)
    if tramos[0].banda[0].es_ultima(ultima) and ((ultima, 0, 1, 1) not in por_lugar or len(_alturas(bandas[ultima])) > 1
                                                 or sum(lugar[0] == ultima for lugar in por_lugar) < len(columnas)):
        return None  # lo que sigue a la tabla no es otra fila
    for k in bandas:
        suyas = {lugar: x for lugar, x in por_lugar.items() if lugar[0] == k}
        if _guarda_varias(suyas, len(bandas)) or any(a[1] + a[3] > b[1] for a, b in zip(sorted(suyas), sorted(suyas)[1:])):
            return None
    return _armar(por_lugar, max(bandas) + 1, columnas, unir)


def sin_nombres(tabla: tablas_pdf.Tabla) -> bool:
    """Si casi todas sus filas son puras cifras."""
    filas = tabla.filas[tabla.encabezados:]
    return sum(any(x.isalpha() for c in f.celdas for x in c.texto) for f in filas) <= 0.3 * len(filas)


def le_faltan_celdas(tabla: tablas_pdf.Tabla, otros: list) -> bool:
    """Si sus filas siguen fuera de las líneas, en ``otros``: a veces el recuadro solo rodea las cifras, o unas palabras de un
    párrafo. Un texto que solo está al lado no cae a la misma altura que cada fila."""
    dentro = [t for f in tabla.filas for t in f.tramos]
    alto, bajo = max(t.y for t in dentro), min(t.y for t in dentro)

    def al_lado(t, suyos) -> bool:
        return any(abs(t.y - u.y) < 0.15 * u.tamano for u in suyos)

    renglones = _alturas([t for t in otros if bajo - 1 <= t.y <= alto + 1])
    siguen = sum(any(al_lado(t, f.tramos) for r in renglones for t in r) for f in tabla.filas)
    return siguen >= 0.6 * len(tabla.filas) and (
        sin_nombres(tabla) or sum(any(al_lado(t, dentro) for t in r) for r in renglones) >= 0.7 * len(renglones))


def _armar(por_lugar: dict, cuantas: int, columnas, unir) -> tablas_pdf.Tabla | None:
    bandas: dict[int, dict[tuple, list]] = defaultdict(dict)
    for lugar in sorted(por_lugar):
        bandas[lugar[0]][lugar] = por_lugar[lugar]
    textos = [" ".join(t.texto for t in suyos) for suyos in por_lugar.values()]
    if (sum(len(b) > 1 for b in bandas.values()) < 2 or sum(any(x.isalnum() for x in t) for t in textos) < 0.5 * len(textos)
            or any(sum(len(t.texto.split()) for suyos in b.values() for t in suyos) > tablas_pdf.PALABRAS_FILA for b in bandas.values())):
        return None
    filas, sitio, altas = [], [], []   # ``sitio``: cuál es la primera fila que sale de cada banda
    for n in range(cuantas):
        sitio.append(len(filas))
        if n not in bandas:
            continue
        if all(lugar[2] == 1 for lugar in bandas[n]):
            if not filas and (nombres := _nombres_sin_linea(bandas[n])):
                aparte, resto = ({lugar: ts for lugar, suyos in bandas[n].items() if (ts := [t for t in suyos if (id(t) in nombres) == x])}
                                 for x in (True, False))
                filas.append(_fila(aparte, unir))
                bandas[n] = resto
            if _guarda_varias(bandas[n], len(bandas)):
                filas += _varias(bandas[n], columnas, unir)
                continue
        if _junta_filas(bandas[n], por_lugar):
            return None
        filas.append(fila := _fila(bandas[n], unir))
        altas += [(c, n, len(filas) - 1) for c in fila.celdas if c.filas > 1]
    sitio.append(len(filas))
    for c, n, fila in altas:
        c.filas = max(1, sitio[n + c.filas] - fila)
    return tablas_pdf.Tabla(filas, tablas_pdf._encabezados(filas), columnas)


def _nombres_sin_linea(por_celda: dict) -> set[int]:
    """Los tramos (sus ``id``) que nombran las columnas sin una línea debajo que los separe de la primera fila: los delata la
    letra, que no vuelve a aparecer."""
    def letras(renglones):
        return {(t.negrita, t.letra) for r in renglones for t in r}

    renglones = _alturas([t for suyos in por_celda.values() for t in suyos])
    hasta = next((k for k, r in enumerate(renglones) if letras([r]).isdisjoint(letras(renglones[:1]))), 0)
    if not hasta or min(len(renglones[0]), len(renglones[hasta])) < 2 or letras(renglones[:hasta]) & letras(renglones[hasta:]):
        return set()
    return {id(t) for r in renglones[:hasta] for t in r}


def _varias(por_celda: dict, columnas, unir) -> list:
    """Las filas que hay entre dos líneas, una por renglón salvo los que continúan el anterior."""
    suyo = {id(t): lugar for lugar, suyos in por_celda.items() for t in suyos}
    renglones = []
    for r in _alturas([t for x in por_celda.values() for t in x]):
        partes = defaultdict(list)
        for t in r:
            partes[suyo[id(t)]].append(t)
        renglones.append(tablas_pdf.Renglon(r, [_celda(lugar, partes[lugar], unir) for lugar in sorted(partes)]))
    return tablas_pdf._filas(renglones, columnas)
