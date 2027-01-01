"""Dónde están las figuras de una página de PDF: fotos y dibujos hechos con líneas (ADR 0016).

Un PDF no dice qué es una figura. Una foto viene como imagen; un diagrama o un gráfico, como cientos de trazos sueltos,
iguales a los que forman una tabla, un recuadro o un subrayado. Se juntan los objetos cercanos y se mira de qué está hecho
cada grupo: un dibujo tiene curvas y diagonales, y poco texto dentro; una tabla y un recuadro, solo líneas rectas y mucho.
Ante la duda no es una figura: la fuente se muestra sin imagen, como siempre.
"""
from __future__ import annotations

import ctypes
from collections import Counter, defaultdict
from dataclasses import dataclass, field

FONDO = 0.85          # parte de la página que cubre un fondo o un escaneo
LADO_MINIMO = 36      # puntos: media pulgada
FIJA = 3              # páginas con el mismo objeto en el mismo sitio: es la plantilla, no el contenido

_JUNTA = 10           # puntos entre dos partes de una misma figura
_JUNTA_FOTOS = 4      # las tiras en que algunos programas cortan una foto
_ROTULO = 8           # puntos entre un dibujo y el rótulo de un eje
_CERCA_PIE = 60
_ENTRE_PANELES = 24   # puntos entre los paneles de una figura, de izquierda a derecha
_PARRAFO = 40         # letras de un renglón de texto corrido; un rótulo es más corto
_MAX_OBJETOS = 200_000
_MUCHOS = 4000        # con más objetos, los diminutos se juntan por zona antes de comparar
_ZONA = 6
_MAX_SEGMENTOS = 400
_BLANCO = 250

IMAGEN, SOMBRA, TRAZO, CAJA, REGLA = range(5)
Caja = tuple[float, float, float, float]  # izquierda, abajo, derecha, arriba, en puntos de la página


@dataclass(slots=True)
class Objeto:
    caja: Caja
    clase: int
    curvas: int = 0       # segmentos que no son horizontales ni verticales
    relleno: bool = False

    @property
    def clave(self):
        return self.clase, *(round(v / 4) for v in self.caja)


@dataclass
class Renglon:
    caja: Caja
    letras: int
    es_pie: bool = False
    corrido: bool = False  # parte de un párrafo: largo y con palabras, no las cifras ni el rótulo vertical de un eje


@dataclass(eq=False)
class _Grupo:
    objetos: list[Objeto]
    caja: Caja = field(init=False)

    def __post_init__(self):
        self.caja = _abarcar(o.caja for o in self.objetos)


# ---------------------------------------------------------------------------
# Geometría
# ---------------------------------------------------------------------------
def area(c) -> float:
    return max(0.0, c[2] - c[0]) * max(0.0, c[3] - c[1])


def _cruce(a, b) -> Caja:
    return max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])


def _comun(a, b) -> float:
    return area(_cruce(a, b))


def _abarcar(cajas) -> Caja:
    izq, inf, der, sup = zip(*cajas)
    return min(izq), min(inf), max(der), max(sup)


def _ensanchar(c, x: float, y: float) -> Caja:
    return c[0] - x, c[1] - y, c[2] + x, c[3] + y


def _componer(m, n):
    """La matriz que aplica ``m`` y después ``n``."""
    if n is None:
        return m
    a, b, c, d, e, f = m
    g, h, i, j, k, l = n
    return a * g + b * i, a * h + b * j, c * g + d * i, c * h + d * j, e * g + f * i + k, e * h + f * j + l


def _llevar(c, m) -> Caja:
    """La caja ``c`` en las coordenadas a las que lleva ``m``."""
    if m is None:
        return c
    puntos = [(m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]) for x in (c[0], c[2]) for y in (c[1], c[3])]
    return _abarcar((x, y, x, y) for x, y in puntos)


# ---------------------------------------------------------------------------
# Los objetos de la página
# ---------------------------------------------------------------------------
class _Lector:
    """Recorre los objetos que se ven. Lo anidado viene en las coordenadas de quien lo contiene, y un recorte puede tapar
    casi todo un objeto: aquí todo queda en puntos de la página y recortado a lo visible."""

    def __init__(self, pagina):
        import pypdfium2.raw as crudo

        self.pdf, self.pagina = crudo, pagina
        self.hoja = tuple(pagina.get_cropbox())
        self.objetos: list[Objeto] = []
        self._n = [ctypes.c_float() for _ in range(4)]
        self._rgba = [ctypes.c_uint() for _ in range(4)]

    def leer(self) -> list[Objeto]:
        pdf = self.pdf
        self._recorrer(self.pagina, pdf.FPDFPage_CountObjects, pdf.FPDFPage_GetObject, None, self.hoja, 0)
        return self.objetos

    def _recorrer(self, dueno, contar, tomar, matriz, visible, nivel):
        pdf = self.pdf
        for i in range(contar(dueno)):
            if len(self.objetos) >= _MAX_OBJETOS:
                return
            objeto = tomar(dueno, i)
            tipo = pdf.FPDFPageObj_GetType(objeto) if objeto else None
            if tipo in (None, pdf.FPDF_PAGEOBJ_TEXT, pdf.FPDF_PAGEOBJ_UNKNOWN):
                continue
            if not pdf.FPDFPageObj_GetBounds(objeto, *self._n):
                continue
            entera = _llevar(tuple(v.value for v in self._n), matriz)
            recorte = self._recorte(objeto)
            queda = visible if recorte is None else _cruce(visible, _llevar(recorte, matriz))
            caja = _cruce(entera, queda)
            if caja[2] < caja[0] or caja[3] < caja[1]:
                continue
            if tipo == pdf.FPDF_PAGEOBJ_FORM:
                if nivel < 6:
                    self._recorrer(objeto, pdf.FPDFFormObj_CountObjects, pdf.FPDFFormObj_GetObject,
                                   _componer(self._matriz(objeto), matriz), queda, nivel + 1)
            elif self._es_fondo(caja):
                continue
            elif tipo == pdf.FPDF_PAGEOBJ_IMAGE:
                if min(caja[2] - caja[0], caja[3] - caja[1]) > 1:
                    self.objetos.append(Objeto(caja, IMAGEN))
            elif tipo == pdf.FPDF_PAGEOBJ_SHADING:
                self.objetos.append(Objeto(caja, SOMBRA))
            elif tipo == pdf.FPDF_PAGEOBJ_PATH:
                trazo = self._trazo(objeto, matriz, caja)
                if trazo is not None:
                    self.objetos.append(trazo)

    def _es_fondo(self, caja) -> bool:
        return area(caja) >= FONDO * area(self.hoja)

    def _matriz(self, objeto):
        m = self.pdf.FS_MATRIX()
        self.pdf.FPDFPageObj_GetMatrix(objeto, m)
        return m.a, m.b, m.c, m.d, m.e, m.f

    def _recorte(self, objeto) -> Caja | None:
        pdf = self.pdf
        recorte = pdf.FPDFPageObj_GetClipPath(objeto)
        n = pdf.FPDFClipPath_CountPaths(recorte) if recorte else 0
        caja, (x, y, *_) = None, self._n
        for i in range(max(0, min(n, 20))):
            puntos = []
            for j in range(max(0, min(pdf.FPDFClipPath_CountPathSegments(recorte, i), _MAX_SEGMENTOS))):
                segmento = pdf.FPDFClipPath_GetPathSegment(recorte, i, j)
                if segmento and pdf.FPDFPathSegment_GetPoint(segmento, x, y):
                    puntos.append((x.value, y.value, x.value, y.value))
            if puntos:
                caja = _abarcar(puntos) if caja is None else _cruce(caja, _abarcar(puntos))
        return caja

    def _se_ve(self, color, objeto) -> bool:
        r, g, b, alfa = self._rgba
        return bool(color(objeto, r, g, b, alfa)) and alfa.value > 10 and min(r.value, g.value, b.value) < _BLANCO

    def _trazo(self, objeto, matriz, caja) -> Objeto | None:
        """Línea recta, caja (también con esquinas redondeadas) o trazo libre; ``None`` si no se ve."""
        pdf = self.pdf
        modo, borde = ctypes.c_int(), ctypes.c_int()
        pdf.FPDFPath_GetDrawMode(objeto, modo, borde)
        relleno = bool(modo.value) and self._se_ve(pdf.FPDFPageObj_GetFillColor, objeto)
        if not relleno and not (borde.value and self._se_ve(pdf.FPDFPageObj_GetStrokeColor, objeto)):
            return None
        lados = caja[2] - caja[0], caja[3] - caja[1]
        if min(lados) < 2.5 and max(lados) > 5:  # algo más pequeño puede ser un trocito de una curva
            return Objeto(caja, REGLA, relleno=relleno)
        m, (x, y, *_) = _componer(self._matriz(objeto), matriz), self._n
        n = min(pdf.FPDFPath_CountSegments(objeto), _MAX_SEGMENTOS)
        rectos = diagonales = curvos = 0
        largo_recto = largo_libre = 0.0
        inicio = previo = None
        for i in range(n):
            segmento = pdf.FPDFPath_GetPathSegment(objeto, i)
            tipo = pdf.FPDFPathSegment_GetType(segmento)
            pdf.FPDFPathSegment_GetPoint(segmento, x, y)
            punto = m[0] * x.value + m[2] * y.value, m[1] * x.value + m[3] * y.value
            lados_nuevos = []
            if tipo == pdf.FPDF_SEGMENT_BEZIERTO:
                curvos += 1
            elif tipo == pdf.FPDF_SEGMENT_LINETO and previo is not None:
                lados_nuevos.append((previo, punto))
            else:
                inicio = punto
            if inicio is not None and (relleno or pdf.FPDFPathSegment_GetClose(segmento)) and (
                    i == n - 1 or pdf.FPDFPathSegment_GetClose(segmento)):
                lados_nuevos.append((punto, inicio))  # el lado que cierra la forma: el tercero de una punta de flecha
            for (x0, y0), (x1, y1) in lados_nuevos:
                dx, dy = abs(x1 - x0), abs(y1 - y0)
                if max(dx, dy) < .01:
                    continue
                if min(dx, dy) > .05 * max(dx, dy):
                    diagonales += 1
                    largo_libre += dx + dy
                else:
                    rectos += 1
                    largo_recto += dx + dy
            previo = punto
        curvos = (curvos + 2) // 3  # cada curva son tres puntos
        if curvos > 8 or (curvos and rectos < 3) or largo_libre > max(1.0, .1 * largo_recto):
            return Objeto(caja, TRAZO, diagonales + curvos, relleno)
        return Objeto(caja, REGLA if min(lados) < 2.5 else CAJA, relleno=relleno)


def objetos_de(pagina) -> list[Objeto]:
    """Lo que se ve en la página y no es texto ni fondo."""
    objetos = _Lector(pagina).leer()
    return objetos if len(objetos) <= _MUCHOS else _resumir(objetos)


def _resumir(objetos: list[Objeto]) -> list[Objeto]:
    """Un gráfico puede traer cien mil segmentos: los diminutos de una misma zona cuentan como un solo objeto."""
    salida, zonas = [], defaultdict(list)
    for o in objetos:
        if o.clase != IMAGEN and max(o.caja[2] - o.caja[0], o.caja[3] - o.caja[1]) <= _ZONA:
            zonas[o.clase, int(o.caja[0] // _ZONA), int(o.caja[1] // _ZONA)].append(o)
        else:
            salida.append(o)
    return salida + [Objeto(_abarcar(o.caja for o in grupo), clase, sum(o.curvas for o in grupo), any(o.relleno for o in grupo))
                     for (clase, _, _), grupo in zonas.items()]


def renglones_de(hoja, es_pie) -> list[Renglon]:
    """Los renglones de la capa de texto; ``es_pie`` dice si uno empieza como el pie de una figura."""
    if not hoja.count_chars():
        return []
    partes: list[tuple[Caja, str]] = []
    for i in range(hoja.count_rects()):
        caja = hoja.get_rect(i)
        texto = hoja.get_text_bounded(*caja).strip()
        if not texto:
            continue
        if partes:  # un renglón viene partido donde cambia la letra
            previa, antes = partes[-1]
            alto = min(previa[3] - previa[1], caja[3] - caja[1])
            if min(previa[3], caja[3]) - max(previa[1], caja[1]) > .5 * alto and -2 < caja[0] - previa[2] < alto:
                partes[-1] = _abarcar([previa, caja]), f"{antes} {texto}"
                continue
        partes.append((caja, texto))
    return [Renglon(caja, sum(not c.isspace() for c in texto), bool(es_pie(texto)),
                    sum(c.isalpha() for c in texto) >= _PARRAFO and caja[2] - caja[0] > 3 * (caja[3] - caja[1]))
            for caja, texto in partes]


def plantilla(paginas: list[list[Objeto]]) -> set:
    """Los objetos que se repiten en el mismo sitio de varias páginas: encabezados, marcos y marcas de agua."""
    veces = Counter(clave for objetos in paginas for clave in {o.clave for o in objetos})
    return {clave for clave, n in veces.items() if n >= FIJA}


# ---------------------------------------------------------------------------
# De objetos a figuras
# ---------------------------------------------------------------------------
def _agrupar(objetos: list[Objeto], junta: float) -> list[_Grupo]:
    """Une lo que está a menos de ``junta`` puntos: los trozos de una foto y los trazos de un dibujo."""
    padre = list(range(len(objetos)))

    def raiz(i: int) -> int:
        while padre[i] != i:
            padre[i] = padre[padre[i]]
            i = padre[i]
        return i

    # Cada objeto se anota en las celdas que toca y solo se compara con los de esas celdas; de un grupo al que ya pertenece
    # no hace falta mirar nada más, así que un gráfico con miles de puntos no se compara todo contra todo.
    celdas: dict[tuple[int, int], dict[int, list[Caja]]] = defaultdict(dict)
    lado = 24
    for i, objeto in enumerate(objetos):
        a, b, c, d = _ensanchar(objeto.caja, junta, junta)
        for x in range(int(a // lado), int(c // lado) + 1):
            for y in range(int(b // lado), int(d // lado) + 1):
                celda = celdas[x, y]
                for clave in list(celda):
                    actual = raiz(clave)
                    if actual != raiz(i) and any(a < r and p < c and b < s and q < d for p, q, r, s in celda[clave]):
                        padre[actual] = raiz(i)
                        actual = raiz(i)
                    if actual != clave:  # los grupos que ya se unieron comparten la lista
                        celda.setdefault(actual, []).extend(celda.pop(clave))
                celda.setdefault(raiz(i), []).append(objeto.caja)
    grupos = defaultdict(list)
    for i, objeto in enumerate(objetos):
        grupos[raiz(i)].append(objeto)
    return [_Grupo(g) for g in grupos.values()]


def renglones_en(renglones, caja) -> list[Renglon]:
    return [r for r in renglones if _comun(r.caja, caja) > .5 * max(area(r.caja), 1e-6)]


def _es_barras(objetos: list[Objeto]) -> bool:
    """Un gráfico de barras: cajas rellenas que parten de la misma línea y miden distinto. Las filas de una tabla miden igual."""
    for base, largo in ((1, 3), (0, 2)):
        desde = defaultdict(set)
        for o in objetos:
            if o.clase == CAJA and o.relleno:
                desde[round(o.caja[base])].add(round((o.caja[largo] - o.caja[base]) / 2))
        if any(len(medidas) >= 3 for medidas in desde.values()):
            return True
    return False


def _densidad(caja, renglones) -> float:
    """Letras por cada 1.000 puntos cuadrados; un párrafo tiene unas 12."""
    return 1000 * sum(r.letras for r in renglones_en(renglones, caja)) / max(area(caja), 1)


def _es_dibujo(objetos: list[Objeto], caja: Caja, renglones, con_pie: bool) -> bool:
    cuantos, curvas = Counter(o.clase for o in objetos), sum(o.curvas for o in objetos)
    densidad = _densidad(caja, renglones)
    if (cuantos[TRAZO] >= 2 and curvas >= 4) or curvas >= 12 or cuantos[SOMBRA] >= 2:
        return densidad < (16 if con_pie else 5)
    if con_pie:
        return len(objetos) >= 3 and densidad < 8
    return densidad < 2 and _es_barras(objetos)


def _tablas(objetos: list[Objeto], renglones) -> list[_Grupo]:
    """Líneas rectas y cajas llenas de texto, sin ningún trazo."""
    return [g for g in _agrupar(objetos, _JUNTA_FOTOS)
            if len(g.objetos) >= 4 and all(o.clase in (CAJA, REGLA) for o in g.objetos) and _densidad(g.caja, renglones) > 3]


def encierran_texto(cajas: list[Caja], renglones, pie: Caja | None = None) -> bool:
    """Unir dos figuras de columnas distintas deja dentro un párrafo o un pie que no era de ninguna."""
    union = _abarcar(cajas)
    return any(_comun(r.caja, union) > .5 * area(r.caja) and all(_comun(r.caja, c) < .5 * area(r.caja) for c in cajas)
               for r in renglones if (r.corrido or r.es_pie) and r.caja != pie)


def _de_otro_pie(g: _Grupo, pie: Caja, pies: list[Caja], corridos: list[Caja]) -> bool:
    """Si en la columna del grupo hay otro pie, sin texto entre los dos: es la figura de al lado, no un panel de esta."""
    def comparten(a: Caja, b: Caja) -> float:
        return min(a[2], b[2]) - max(a[0], b[0])

    def seguidos(p: Caja) -> bool:
        abajo, arriba = sorted((g.caja, p), key=lambda c: c[1])
        return not any(abajo[3] - 2 < (c[1] + c[3]) / 2 < arriba[1] + 2 and comparten(c, g.caja) > 0 for c in corridos if c != p)

    return any(comparten(g.caja, p) > max(0, comparten(g.caja, pie)) and seguidos(p) for p in pies if p != pie)


def _junto_al_pie(pie: Caja, grupos: list[_Grupo], tablas: list[_Grupo], renglones) -> list[_Grupo]:
    """Los grupos que van entre un pie y el párrafo o la tabla más cercanos, arriba o debajo: los paneles de su figura."""
    corridos = [r.caja for r in renglones if (r.corrido or r.es_pie) and r.caja != pie]
    barreras = corridos + [g.caja for g in tablas]
    pies = [r.caja for r in renglones if r.es_pie]
    grupos = [g for g in grupos if len(g.objetos) > 2 or any(o.clase != REGLA for o in g.objetos)]  # la raya de una fracción
    grupos = sorted((g for g in grupos if not _de_otro_pie(g, pie, pies, corridos)),
                    key=lambda g: max(g.caja[0] - pie[2], pie[0] - g.caja[2], 0))

    for arriba in (True, False):
        tope = 1e6
        for b in barreras:
            distancia = b[1] - pie[3] if arriba else pie[1] - b[3]
            if distancia >= -1 and b[0] < pie[2] and pie[0] < b[2]:
                tope = min(tope, distancia)
        zona = (pie[0], pie[3] - 2, pie[2], pie[3] + tope) if arriba else (pie[0], pie[1] - tope, pie[2], pie[1] + 2)
        propios, cambio = [], True
        while cambio:
            cambio = False
            for g in grupos:
                if g in propios or g.caja[1] < zona[1] or g.caja[3] > zona[3]:
                    continue
                if g.caja[0] < zona[2] + _ENTRE_PANELES and zona[0] - _ENTRE_PANELES < g.caja[2] and not encierran_texto([*(p.caja for p in propios), g.caja], renglones, pie):
                    propios.append(g)
                    zona, cambio = (min(zona[0], g.caja[0]), zona[1], max(zona[2], g.caja[2]), zona[3]), True
        if propios:
            borde = min(g.caja[1] for g in propios) - pie[3] if arriba else pie[1] - max(g.caja[3] for g in propios)
            if borde <= _CERCA_PIE:
                return propios
    return []


def _con_rotulos(caja: Caja, renglones, objetos) -> Caja:
    """Suma los rótulos que rodean al dibujo (los de un eje, una leyenda) y las partes que quedaron asomadas."""
    for _ in range(3):
        ancho, cerca = caja[2] - caja[0], _ensanchar(caja, _ROTULO, _ROTULO)
        nueva = [r.caja for r in renglones if not r.es_pie and r.letras <= 40 and r.caja[2] - r.caja[0] <= max(.6 * ancho, 60)
                 and _comun(r.caja, cerca) > 0]
        nueva += [o.caja for o in objetos if _comun(o.caja, cerca) > .7 * max(area(o.caja), 1e-6)]
        ampliada = _abarcar([caja, *nueva])
        if ampliada == caja:
            break
        caja = ampliada
    return _ensanchar(caja, 2, 2)  # el grosor de las líneas del borde


def figuras_de(objetos: list[Objeto], renglones: list[Renglon], hoja: Caja, fijas=frozenset()) -> list[Caja]:
    """Las cajas de las figuras de una página, de arriba abajo."""
    pies = [r.caja for r in renglones if r.es_pie]
    ancho, alto = hoja[2] - hoja[0], hoja[3] - hoja[1]

    def es_plantilla(o: Objeto) -> bool:
        """Un logotipo o una marca de agua. Lo pequeño que se repite puede ser el eje de un gráfico: se decide por grupo."""
        return o.clave in fijas and (o.clase == IMAGEN or o.caja[2] - o.caja[0] > .4 * ancho or o.caja[3] - o.caja[1] > .4 * alto)

    def es_marco(o: Objeto) -> bool:
        """Un recuadro con texto, un fondo o una línea que cruza la página: juntaría una figura con lo que la rodea."""
        if o.clase == REGLA:
            return o.caja[2] - o.caja[0] > .6 * ancho or o.caja[3] - o.caja[1] > .6 * alto
        if o.clase != CAJA:
            return False
        return area(o.caja) > .4 * area(hoja) or (
            area(o.caja) > 4000 and sum(r.letras for r in renglones_en(renglones, o.caja)) > 150)

    propios = [o for o in objetos if not es_plantilla(o)]
    # Las tablas se buscan antes de descartar las líneas largas, que son las suyas. Solo importan si hay un pie que asignar.
    tablas = _tablas([o for o in propios if o.clase != IMAGEN and area(o.caja) < .4 * area(hoja)], renglones) if pies else []
    de_tabla = {id(o) for g in tablas for o in g.objetos}
    fotos = _agrupar([o for o in propios if o.clase == IMAGEN], _JUNTA_FOTOS)
    trazos = [o for o in propios if o.clase != IMAGEN and id(o) not in de_tabla and not es_marco(o)]
    grupos = []
    if pies or any(o.clase in (TRAZO, SOMBRA) for o in trazos) or _es_barras(trazos):
        grupos = [g for g in _agrupar(trazos, _JUNTA)
                  if area(g.caja) > 0 and sum(o.clave in fijas for o in g.objetos) < .8 * len(g.objetos)]
    cajas = [g.caja for g in fotos]
    cajas += [_con_rotulos(g.caja, renglones, g.objetos) for g in grupos if _es_dibujo(g.objetos, g.caja, renglones, False)]
    for pie in pies:
        partes = _junto_al_pie(pie, fotos + grupos, tablas, renglones)
        if partes:
            todos, caja = [o for g in partes for o in g.objetos], _abarcar(g.caja for g in partes)
            if any(o.clase == IMAGEN for o in todos) and _densidad(caja, renglones) < 8 or _es_dibujo(todos, caja, renglones, True):
                cajas.append(_con_rotulos(caja, renglones, todos))
    return [_cruce(c, hoja) for c in _reunir(cajas) if area(c) < FONDO * area(hoja)]


def _reunir(cajas: list[Caja]) -> list[Caja]:
    """Una foto con flechas encima es una sola figura, y la que cubre los paneles de otras las reemplaza."""
    salida, cambio = list(cajas), True
    while cambio:
        cambio = False
        for i in range(len(salida)):
            for j in range(len(salida) - 1, i, -1):
                if _comun(salida[i], salida[j]) > .3 * min(area(salida[i]), area(salida[j])):
                    salida[i], cambio = _abarcar([salida[i], salida[j]]), True
                    del salida[j]
    grandes = [c for c in salida if min(c[2] - c[0], c[3] - c[1]) >= LADO_MINIMO]
    return sorted(grandes, key=lambda c: (-c[3], c[0]))


def figuras(pagina, es_pie=lambda texto: False) -> list[Caja]:
    """Las figuras de una página suelta."""
    objetos = objetos_de(pagina)
    return figuras_de(objetos, renglones_de(pagina.get_textpage(), es_pie), tuple(pagina.get_cropbox()))
