"""El texto de un PDF con la estructura que trae: títulos, párrafos, listas y tablas (ADR 0020).

Un PDF dibuja letras en una página. Muchos, sin embargo, declaran por dentro qué es cada cosa: Word y LibreOffice etiquetan
los títulos, las filas de una tabla y los encabezados de página, y otros traen marcadores o un índice impreso. Primero se
lee lo declarado. Lo demás se deduce de lo que se ve, sin palabras de ningún tema ni idioma: la letra, la negrita, la
numeración («II.4.1.») y las series («Art. 1», «Art. 2», «Art. 3»…).

El texto siempre es el del documento. Solo se dejan fuera los números de página, los encabezados que se repiten en cada hoja
(queda el primero) y las líneas del índice, que repiten los títulos.
"""
from __future__ import annotations

import ctypes
import math
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import groupby
from statistics import median

from ipsis.ingesta import rejas_pdf, tablas_pdf

FACTOR_TITULO = 1.15      # un título usa letra al menos así de grande frente al cuerpo
LARGO_TITULO = 120
_MARGEN = 0.14            # parte de la hoja, arriba y abajo, donde van los encabezados y los pies
_PALABRAS_SECCION = 15     # lo mínimo que suele haber bajo los títulos de un mismo estilo
_REPETIDA = 3             # páginas con la misma línea en el mismo sitio

_ROL_TITULO = re.compile(r"H([1-6])$")
_BLOQUES = {"P", "H", "LI", "TD", "TH", "TOCI", "Caption", "Note", "BlockQuote", "Title", "Formula", "Code"}
_ROMANO = r"[IVXLC]+"
_NUMERACION = re.compile(rf"(?:(?:{_ROMANO}|[A-Z]|\d{{1,3}})(?:\s?\.\s?\d{{1,3}})+|(?:{_ROMANO}|\d{{1,3}})(?=\s?[.)\-–]))"
                         r"\s?[.)\-–]*\s+(?=\S)")
_SERIE = re.compile(rf"([^\W\d_]{{2,14}})\.?\s*(?:[Nn][.º°o]{{1,2}}\s*)?(\d{{1,3}}|{_ROMANO})(?:\s?[º°ª])?(?![\w])"
                    r"\s*[.:)\-–—]*\s*")
_ITEM = re.compile(r"(?:[-*+•‣◦▪●○■□➢✓·–—]|\(?\d{1,3}[.)]|\(?[a-zA-Z][)]|[ivx]{1,4}[.)])\s*\S")
_VINETAS = str.maketrans("\uf0b7\uf0a7\uf0d8", "•▪➢")
_CIFRAS = re.compile(r"(?<!\d)\d{1,4}(?!\d)")
_DE_CUANTAS = re.compile(r"#(\s*(?:[^\W\d_]{1,3}|/|\|)\s*)\d{1,4}(?!\d)")
_SOLO_NUMERO = re.compile(r"\W*(?:[^\W\d_]{1,8}\.?\s*)?#(?:\s*(?:[^\W\d_]{1,3}|/|\|)\s*[\d#]{1,4})?\W*")  # «Página # de 12»
_PUNTEADO = re.compile(r"(.*[^\W\d_].*?)\s*(?:[.·_]\s?){4,}\s*([\w.\-]{0,8})\s*")  # «Alcance ........ 139-D»
_DE_INDICE = re.compile(r"(.*[^\W\d_].*?)[\s.…_·]*[\s.…_·](\d{1,4})\s*")
_PARA_LLENAR = re.compile(r"_{3,}|(?:\.\s?){4,}|…{2,}")  # «Firma: ________»
_NO_ES_LETRA = re.compile(r"[\\~_^{}<>\ufffd\x00-\x1f]")
_MONTO = re.compile(r"\d[.,]\d|\d\s?%")
_CIERRA = (".", ":", ";", "!", "?", "…")
_NEGRITA = re.compile(r"bold|black|heavy|demi|negri|cmbx", re.IGNORECASE)
_GUIONES = {0x02, 0xFFFE, 0xAD}


@dataclass(slots=True)
class Tramo:
    """Texto seguido de un mismo renglón y un mismo elemento."""
    texto: str
    pagina: int
    x0: float
    x1: float
    y: float              # línea base, en puntos desde abajo
    tamano: float
    grosor: int           # 400 es la letra normal y 700, la negrita
    letra: str = ""       # la fuente
    ruta: tuple = ()      # ((rol, identidad), …) que declara el PDF, de afuera hacia adentro
    adorno: bool = False  # el PDF lo marca como encabezado, pie o decoración
    corte: bool = False   # termina en una palabra partida con guion
    columnas: bool = False  # un espacio ancho lo divide: es la fila de una tabla que el PDF no declara
    trozos: tuple = ()      # si tiene espacios anchos, ((x0, x1, texto), …) de cada parte
    negrita: bool = False   # más gruesa que el cuerpo del documento
    reja: tuple | None = None   # (reja, fila, columna), si está en una celda dibujada con líneas
    banda: tuple | None = None  # (pauta, cuál), si solo hay líneas horizontales entre las filas

    def dentro_de(self, *roles):
        return next((x for x in reversed(self.ruta) if x[0] in roles), None)


@dataclass
class Parrafo:
    tramos: list[Tramo]
    nivel: tuple | None = None    # clase de título; ``None`` si no lo es
    celda: tuple | None = None    # (tabla, fila, celda)
    columna: tuple | None = None  # (columna, cuántas abarca, cuántas filas), si la tabla se reconoció por su dibujo
    ocr: tuple | None = None      # el evento que leyó el OCR, ya clasificado
    abre: bool = False            # «ANEXO 1» al comienzo de una hoja: no cuelga de lo anterior
    texto: str = field(init=False)

    def __post_init__(self):
        self.texto = _unir(self.tramos)

    @property
    def tamano(self) -> float:
        return max(t.tamano for t in self.tramos)

    @property
    def negrita(self) -> bool:
        return all(t.negrita for t in self.tramos)

    @property
    def letra(self) -> str:
        return self.tramos[0].letra

    @property
    def mayusculas(self) -> bool:
        return _en_mayusculas(self.texto)

    @property
    def es_item(self) -> bool:
        return bool(self.tramos[0].dentro_de("LI")) or bool(_ITEM.match(self.texto))


def _en_mayusculas(texto: str) -> bool:
    return texto == texto.upper() and sum(c.isalpha() and c != c.lower() for c in texto) >= 4


def _unir(tramos) -> str:
    salida = ""
    for t in tramos:
        if salida.endswith("\u00ad"):
            # Una palabra cortada al final del renglón; «X-» seguido de mayúscula o de un número no lo es.
            salida = salida[:-1] + ("" if t.texto[:1].islower() else "-")
        elif salida:
            salida += " "
        salida += t.texto + ("\u00ad" if t.corte else "")
    return " ".join(salida.replace("\u00ad", "-").split())


def _letras_validas(texto: str) -> str:
    """Pdfium entrega en dos mitades las letras que no caben en 16 bits; una mitad suelta no se puede guardar. Las viñetas de
    Word vienen con el código interno de su fuente, que fuera del PDF se ve como un cuadro."""
    return texto.encode("utf-16", "surrogatepass").decode("utf-16", "replace").translate(_VINETAS)


def plegar(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", texto).casefold() if c.isalnum())


# ---------------------------------------------------------------------------
# Lo que trae cada página
# ---------------------------------------------------------------------------
class _Pagina:
    def __init__(self, pagina, numero: int):
        import pypdfium2.raw as crudo

        self.pdf, self.numero, self.vistos = crudo, numero, {}
        self.hoja = pagina.get_textpage()
        # Un PDF recortado conserva las posiciones de la hoja entera, y una hoja apaisada suele traer su texto de lado.
        self.borde, self.giro = pagina.get_cropbox(), self._giro()
        esquinas = self._derecho(*self.borde[:2]), self._derecho(*self.borde[2:])
        (self.izquierda, self.derecha), (self.pie, self.cima) = (sorted(lados) for lados in zip(*esquinas))
        self.rutas = self._etiquetas(pagina)
        self.rejas, self.pautas = rejas_pdf.lineas_de(pagina, self._derecho)

    def _giro(self) -> int:
        """Cuántos cuartos de vuelta tiene el texto de la hoja, si casi todo está girado igual."""
        total = self.hoja.count_chars()
        angulos = (self.pdf.FPDFText_GetCharAngle(self.hoja, i) for i in range(0, total, total // 200 + 1)
                   if not chr(self.pdf.FPDFText_GetUnicode(self.hoja, i)).isspace())
        giros = Counter(round(a / (math.pi / 2)) % 4 for a in angulos if a >= 0)
        giro, veces = giros.most_common(1)[0] if giros else (0, 0)
        return giro if veces > 0.8 * sum(giros.values()) else 0

    def _derecho(self, x: float, y: float) -> tuple[float, float]:
        """El punto con el texto al derecho."""
        izquierda, pie, derecha, cima = self.borde
        return ((x, y), (cima - y, x - izquierda), (derecha - x, cima - y), (y - pie, derecha - x))[self.giro]

    def _se_ve(self, i: int) -> bool:
        """Si la letra ``i`` cae en la parte visible de la hoja: las marcas de la imprenta quedan fuera."""
        x0, x1, y0, y1 = self._caja(i)
        return self.izquierda <= (x0 + x1) / 2 <= self.derecha and self.pie <= (y0 + y1) / 2 <= self.cima

    def _caja(self, i: int) -> tuple[float, float, float, float]:
        """Lo que ocupa la letra ``i``: izquierda, derecha, abajo y arriba."""
        x0, x1, y0, y1 = (ctypes.c_double() for _ in range(4))
        self.pdf.FPDFText_GetCharBox(self.hoja, i, x0, x1, y0, y1)
        if not self.giro:
            return x0.value, x1.value, y0.value, y1.value
        (a, b), (c, d) = self._derecho(x0.value, y0.value), self._derecho(x1.value, y1.value)
        return min(a, c), max(a, c), min(b, d), max(b, d)

    def _etiquetas(self, pagina) -> dict[int, tuple]:
        """El elemento declarado de cada tramo marcado de la página."""
        pdf, rutas = self.pdf, {}
        arbol = pdf.FPDF_StructTree_GetForPage(pagina)
        if not arbol:
            return rutas
        nombre = ctypes.create_string_buffer(128)
        pendientes = [(pdf.FPDF_StructTree_GetChildAtIndex(arbol, i), ()) for i in range(pdf.FPDF_StructTree_CountChildren(arbol))]
        vistos = 0
        while pendientes and vistos < 50_000:
            elemento, ruta = pendientes.pop()
            vistos += 1
            if not elemento or len(ruta) > 40:
                continue
            largo = pdf.FPDF_StructElement_GetType(elemento, nombre, 128)
            rol = nombre.raw[:max(0, min(largo, 128) - 2)].decode("utf-16-le", "ignore")
            ruta = (*ruta, (rol, (self.numero, ctypes.cast(elemento, ctypes.c_void_p).value)))
            for i in range(pdf.FPDF_StructElement_CountChildren(elemento)):
                marca = pdf.FPDF_StructElement_GetChildMarkedContentID(elemento, i)
                if marca >= 0:
                    rutas[marca] = ruta
                elif hijo := pdf.FPDF_StructElement_GetChildAtIndex(elemento, i):
                    pendientes.append((hijo, ruta))
        pdf.FPDF_StructTree_Close(arbol)
        return rutas

    def _objeto(self, i: int) -> tuple:
        """``(tamaño, grosor, fuente, ruta, adorno)`` del texto al que pertenece la letra ``i``."""
        pdf = self.pdf
        objeto = pdf.FPDFText_GetTextObject(self.hoja, i)
        if not objeto:
            return 0.0, 400, "", (), False
        clave = ctypes.cast(objeto, ctypes.c_void_p).value
        if clave not in self.vistos:
            tamano, matriz = ctypes.c_float(), pdf.FS_MATRIX()
            pdf.FPDFTextObj_GetFontSize(objeto, tamano)
            escala = (matriz.c ** 2 + matriz.d ** 2) ** 0.5 if pdf.FPDFPageObj_GetMatrix(objeto, matriz) else 1.0
            fuente = pdf.FPDFTextObj_GetFont(objeto)
            nombre = ctypes.create_string_buffer(128)
            pdf.FPDFFont_GetBaseFontName(fuente, nombre, 128)
            grosor = pdf.FPDFFont_GetWeight(fuente)
            if pdf.FPDFTextObj_GetTextRenderMode(objeto) == 2 or _NEGRITA.search(nombre.value.decode("latin-1")):
                grosor = max(grosor, 700)
            marca = pdf.FPDFPageObj_GetMarkedContentID(objeto)
            self.vistos[clave] = (round(self._en_la_hoja(i, tamano.value * escala), 1), grosor, nombre.value.decode("latin-1"),
                                  self.rutas.get(marca, ()), bool(self.rutas) and marca < 0 and self._es_adorno(objeto))
        return self.vistos[clave]

    def _en_la_hoja(self, i: int, tamano: float) -> float:
        """El tamaño con que se ve la letra ``i``: un dibujo insertado puede achicar o agrandar todo lo que trae."""
        caja = self.pdf.FS_RECTF()
        if not self.pdf.FPDFText_GetLooseCharBox(self.hoja, i, caja):
            return tamano
        medida = max(abs(caja.top - caja.bottom), abs(caja.right - caja.left))
        return medida / 1.15 if medida > 3 * tamano or 0 < medida < 0.2 * tamano else tamano

    def _es_adorno(self, objeto) -> bool:
        nombre, largo = (ctypes.c_ushort * 32)(), ctypes.c_ulong()
        for i in range(self.pdf.FPDFPageObj_CountMarks(objeto)):
            marca = self.pdf.FPDFPageObj_GetMark(objeto, i)
            self.pdf.FPDFPageObjMark_GetName(marca, nombre, 64, largo)
            if bytes(nombre)[:max(0, largo.value - 2)].decode("utf-16-le", "ignore") == "Artifact":
                return True
        return False

    def _otro_renglon(self, a: int, b: int, tamano: float) -> bool:
        """Si la letra ``b`` queda a la izquierda y a otra altura que ``a``: el PDF no siempre separa dos renglones de cifras."""
        (_, x1, y0, _), (x0, _, y1, _) = self._caja(a), self._caja(b)
        return x0 < x1 - tamano and abs(y0 - y1) > 0.6 * tamano

    def _reja(self, i: int) -> tuple | None:
        """La celda dibujada en la que cae la letra ``i``."""
        x0, x1, y0, y1 = self._caja(i)
        for r in self.rejas:
            if lugar := r.lugar((x0 + x1) / 2, (y0 + y1) / 2):
                return r, *lugar[:2]
        return None

    def tramos(self) -> list[Tramo]:
        pdf, hoja, salida = self.pdf, self.hoja, []
        letras, desde, datos, ancho, huecos, lugar = [], None, None, False, [], None
        x, y, iguales = ctypes.c_double(), ctypes.c_double(), defaultdict(list)

        def cerrar(corte=False):
            nonlocal letras, desde, ancho, huecos
            texto = _letras_validas("".join(letras))
            if re.search(r"[^\W\d_]-\s*$", texto):  # al final de la hoja, el guion llega como una letra más
                texto, corte = texto.rstrip()[:-1], True
            if texto.strip() and desde is not None and any(map(self._se_ve, desde)):
                pdf.FPDFText_GetCharOrigin(hoja, desde[0], x, y)
                (x0, y0), x1 = self._derecho(x.value, y.value), self._caja(desde[1])[1]
                if self.rejas and self._objeto(desde[0])[0] < datos[0]:  # «ᴿ 6.895»: la altura es la de la cifra, no la de su nota
                    propia = next(i for i in range(desde[0], desde[1] + 1) if self._objeto(i)[0] == datos[0])
                    pdf.FPDFText_GetCharOrigin(hoja, propia, x, y)
                    y0 = self._derecho(x.value, y.value)[1]
                limites = [(0, None, x0), *huecos, (len(letras), x1, None)]
                trozos = tuple((a[2], b[1], " ".join(_letras_validas("".join(letras[a[0]:b[0]])).split()))
                               for a, b in zip(limites, limites[1:]))
                texto = " ".join(texto.split())
                # Una sombra o una negrita hecha a mano dibuja dos veces lo mismo.
                encima = any(abs(t.x0 - x0) + abs(t.y - y0) < 0.1 * datos[0] for t in iguales[texto])
                if not encima:
                    banda = next(((p, k) for p in self.pautas if (k := p.banda((x0 + x1) / 2, y0)) is not None), None)
                    salida.append(Tramo(texto, self.numero, x0, x1, y0, *datos, corte, ancho, trozos if huecos else (),
                                        reja=lugar, banda=banda))
                    iguales[texto].append(salida[-1])
            letras, desde, ancho, huecos = [], None, False, []

        for i in range(hoja.count_chars()):
            c = pdf.FPDFText_GetUnicode(hoja, i)
            if c in _GUIONES:
                cerrar(corte=bool(letras) and letras[-1].isalpha())
                continue
            letra = chr(c) if 0 < c < 0x110000 else " "
            if letra in "\r\n":
                cerrar()
                continue
            if letra.isspace():
                letras.append(" ")
                continue
            suyo, celda = self._objeto(i), self._reja(i) if self.rejas else None
            # Una palabra que se pasa de su celda sigue siendo suya: la línea solo corta donde hay un espacio.
            if desde is not None and celda != lugar and (letras[-1] == " " or self._caja(i)[0] - self._caja(desde[1])[1] > 0.15 * datos[0]):
                cerrar()
            # En una celda, el signo de la moneda puede venir después de su cifra y estar antes.
            if desde is not None and lugar and letras[-1] == " " and self._caja(i)[1] < self._caja(desde[0])[0]:
                cerrar()
            if desde is not None and (suyo[3:] != datos[3:] or letras[-1] == " " and self._otro_renglon(desde[1], i, datos[0])):
                cerrar()
            if desde is None:
                letras, desde, datos, pesos, lugar = [], [i, i], suyo, Counter(), celda
            elif letras[-1] == " ":
                fin, comienzo = self._caja(desde[1])[1], self._caja(i)[0]
                hueco = comienzo - fin
                if hueco > 1.2 * max(datos[0], 4):
                    huecos.append((len(letras), fin, comienzo))
                    # Después de la primera palabra: lo que sigue a un número o a una viñeta siempre queda separado.
                    ancho = ancho or hueco > 2.5 * max(datos[0], 4) and " " in "".join(letras).strip()
            letras.append(letra)
            desde[1] = i
            pesos[suyo[:3]] += 1
            (tamano, grosor, fuente), _ = pesos.most_common(1)[0]
            # Un renglón es negrita si casi todo lo es: un título puede llevar una palabra en otra letra, y un párrafo también.
            if grosor >= 600 and sum(n for (_, g, _), n in pesos.items() if g >= 600) < 0.9 * sum(pesos.values()):
                grosor = 400
            datos = (tamano, grosor, fuente, *suyo[3:])
        cerrar()
        return salida


# ---------------------------------------------------------------------------
# Lo que no es contenido: encabezados repetidos, números de página e índice
# ---------------------------------------------------------------------------
def _sin_adornos(paginas: list[list[Tramo]], visibles: list[tuple[float, float]]) -> list[list[Tramo]]:
    """Quita los números de página y deja solo la primera vez de cada encabezado o pie que se repite."""
    total = sum(len(t.texto) for p in paginas for t in p) or 1
    declarados = sum(len(t.texto) for p in paginas for t in p if t.adorno) < 0.4 * total
    margenes = [(pie + _MARGEN * (cima - pie), cima - _MARGEN * (cima - pie)) for pie, cima in visibles]
    orillas = [[t for t in p if not margenes[n][0] < t.y < margenes[n][1]] for n, p in enumerate(paginas)]
    # Un número es de página si avanza con ellas: «Capítulo 1», «Capítulo 2» encabezan hojas, pero no las cuentan. En un informe
    # largo, las cifras de sus tablas coinciden con unas cuantas por azar.
    avances, en_su_sitio = defaultdict(set), defaultdict(set)  # lo segundo, cuando cada capítulo vuelve a contar
    for n, orilla in enumerate(orillas):
        for t in orilla:
            for x in _CIFRAS.findall(t.texto):
                avances[int(x) - n].add(n)
                for cerca in (-1, 0, 1):
                    en_su_sitio[int(x) - n, round(t.y / 8) + cerca].add(n)
    bastan = max(2, min(_REPETIDA, len(paginas)))
    avances = {a for a, hojas in avances.items() if len(hojas) >= max(bastan, 0.1 * len(paginas))}
    en_su_sitio = {a for a, hojas in en_su_sitio.items() if len(hojas) >= max(bastan, 0.04 * len(paginas))}

    def clave(t):
        def es_pagina(numero):
            avance = int(numero) - t.pagina
            return avance in avances or (avance, round(t.y / 8)) in en_su_sitio

        texto = _CIFRAS.sub(lambda m: "#" if es_pagina(m[0]) else m[0], " ".join(t.texto.split()).casefold())
        return _DE_CUANTAS.sub(r"#\1#", texto)  # «página 4 de 4» es el mismo pie que «página 3 de 4»

    sitios, hojas = defaultdict(set), defaultdict(set)
    for n, orilla in enumerate(orillas):
        for t in orilla:
            hojas[clave(t)].add(n)
            for cerca in (-1, 0, 1):
                sitios[clave(t), round(t.y / 8) + cerca].add(n)
    muchas = max(_REPETIDA, 0.25 * len(paginas))

    def renglon(t):
        return [u for u in paginas[t.pagina] if abs(u.y - t.y) < 2]

    def celdas(t):
        return [x for u in renglon(t) for x in ([c for *_, c in u.trozos] or [u.texto])]

    def en_tabla(t):
        """Si está en una tabla del cuerpo de la hoja. El recuadro de un encabezado o un pie cabe entero en el margen."""
        return t.reja is not None and sum(margenes[t.pagina][0] < y < margenes[t.pagina][1] for y in t.reja[0].ys) > 1

    def cuenta_hojas(t):
        texto = clave(t)
        return not en_tabla(t) and ("#" in texto and _SOLO_NUMERO.fullmatch(texto) and len(hojas[texto]) >= bastan
                or bool(re.fullmatch(r"[ivxl]{1,6}", t.texto)) and len(renglon(t)) < 4)  # no las letras sueltas de una palabra

    vistos, salida = set(), []
    for n, pagina in enumerate(paginas):
        quita = {id(t) for t in orillas[n] if cuenta_hojas(t)}
        repetidas = {id(t) for t in pagina if t.adorno and declarados}
        # Lo que se repite solo es un encabezado o un pie si no queda contenido entre él y el borde: los nombres de las columnas
        # («2023  2024», «en millones») también se repiten a la misma altura.
        for arriba in (True, False):
            fuera = sorted((t for t in orillas[n] if (t.y > sum(visibles[n]) / 2) == arriba), key=lambda t: -t.y if arriba else t.y)
            for t in fuera:
                if id(t) not in quita | repetidas:
                    if en_tabla(t) or sum(bool(tablas_pdf.PERIODO.fullmatch(x)) for x in celdas(t)) > 1:  # «31.3.2005  31.3.2006»
                        break
                    bastantes = muchas if t.dentro_de("TD", "TH") else _REPETIDA
                    if len(sitios[clave(t), round(t.y / 8)]) < bastantes and len(hojas[clave(t)]) < muchas:
                        break
                    repetidas.add(id(t))
        limpia = []
        for t in pagina:
            if id(t) in quita:
                continue
            if id(t) in repetidas:
                texto = clave(t)
                if texto in vistos or _SOLO_NUMERO.fullmatch(texto) and "#" in texto or not any(c.isalpha() for c in texto):
                    continue
                vistos.add(texto)
            limpia.append(t)
        salida.append(limpia)
    return salida


def _sin_indice(paginas: list[list[Tramo]]) -> tuple[list[list[Tramo]], set[str]]:
    """Quita el índice impreso y devuelve los títulos que nombra. Si el PDF no lo declara, lo delatan varias líneas seguidas
    que terminan en un número que nunca baja y cuyos textos vuelven a aparecer después: así no se toma por uno una lista de
    precios."""
    lineas: list[list[Tramo]] = []  # el título y su página pueden ser dos elementos de un mismo renglón
    for t in (t for p in paginas for t in p):
        if lineas and lineas[-1][-1].pagina == t.pagina and abs(lineas[-1][-1].y - t.y) < 2 and lineas[-1][-1].x1 <= t.x0 + 2:
            lineas[-1].append(t)
        else:
            lineas.append([t])
    textos = [" ".join(t.texto for t in linea) for linea in lineas]
    comienzos = [plegar(x) for x in textos]
    fuera = {k for k, linea in enumerate(lineas) if linea[0].dentro_de("TOC", "TOCI")}
    titulos = {plegar(m[1]) for k in fuera if (m := _DE_INDICE.fullmatch(textos[k]))}
    punteadas = {k: m for k, x in enumerate(textos) if (m := _PUNTEADO.fullmatch(x)) and m[2]}
    for k, m in punteadas.items():
        if any(k + d in punteadas for d in (-2, -1, 1, 2)):
            fuera.add(k)
            titulos.add(plegar(m[1]))
    i = 0
    while i < len(lineas):
        entradas, j, previo = [], i, 0
        while j < len(lineas) and j - (entradas[-1][0] if entradas else i) <= 2:
            m = _DE_INDICE.fullmatch(textos[j])
            if m and previo <= int(m[2]) <= len(paginas) + 40 and not m[1].rstrip().endswith(","):
                entradas.append((j, plegar(m[1])))
                previo = int(m[2])
            j += 1
        if len(entradas) >= 4:
            fin = entradas[-1][0]
            despues = comienzos[fin + 1:]
            hallados = {x for _, x in entradas if len(x) >= 4 and any(
                d.startswith(x) or (len(d) > 12 and x.startswith(d)) for d in despues)}
            if len(hallados) >= 0.5 * len(entradas):
                titulos |= hallados
                fuera.update(range(entradas[0][0], fin + 1))
                i = fin + 1
                continue
        i += 1
    quitados = {id(t) for k in fuera for t in lineas[k]}
    return [[t for t in p if id(t) not in quitados] for p in paginas], titulos - {""}


# ---------------------------------------------------------------------------
# De renglones a párrafos
# ---------------------------------------------------------------------------
def _identidad(t: Tramo):
    """El elemento de bloque que contiene el tramo: la viñeta y el texto de un ítem son uno solo."""
    if t.dentro_de("LI") and not _mas_adentro(t, "LI"):
        return t.dentro_de("LI")
    return t.dentro_de(*_BLOQUES, *(f"H{n}" for n in range(1, 7)))


def _mas_adentro(t: Tramo, rol: str) -> bool:
    """Si dentro del último ``rol`` hay una tabla."""
    i = max(k for k, x in enumerate(t.ruta) if x[0] == rol)
    return any(x[0] in ("TD", "TH") for x in t.ruta[i:])


def _celda(t: Tramo) -> tuple | None:
    celda = t.dentro_de("TD", "TH")
    return (t.dentro_de("Table"), t.dentro_de("TR"), celda) if celda and t.dentro_de("TR") and t.dentro_de("Table") else None


def _parrafos(tramos: list[Tramo]) -> list[Parrafo]:
    """Junta los renglones de cada párrafo. Manda el elemento declarado; sin él, el espacio, la letra y la puntuación. Las
    tablas que se reconocen por su dibujo salen celda por celda, como las declaradas."""
    partes, libres, dibujadas = [], [], []
    for con_reja, suyos in groupby(_con_rejas(tramos), lambda t: isinstance(t, tablas_pdf.Tabla)):
        if con_reja:
            dibujadas += (suyas := list(suyos))
            partes += suyas
        else:
            sueltos = tablas_pdf.por_filas(list(suyos))
            libres += sueltos
            partes += tablas_pdf.separar(sueltos)
    partes = tablas_pdf.con_nombres_de_arriba(partes, dibujadas)
    tramos = libres
    saltos = [a.y - b.y for a, b in zip(tramos, tramos[1:]) if a.pagina == b.pagina and 0.5 * a.tamano < a.y - b.y < 2.2 * a.tamano]
    interlinea = median(saltos) if saltos else 14.0
    derecha = defaultdict(list)
    for t in tramos:
        derecha[t.pagina].append(t.x1)
    borde = {p: sorted(x)[int(0.9 * (len(x) - 1))] for p, x in derecha.items()}
    salida: list[Parrafo] = []
    actual: list[Tramo] = []

    def cerrar():
        if actual:
            salida.append(Parrafo(list(actual), celda=_celda(actual[0])))
            actual.clear()

    for n, t in enumerate(partes):
        if isinstance(t, tablas_pdf.Tabla):
            cerrar()
            for f, fila in enumerate(t.filas):
                for celda in fila.celdas:
                    tipo = "TH" if f < t.encabezados else "TD"
                    p = Parrafo(fila.tramos, celda=(("Table", n), ("TR", (n, f)), (tipo, (n, f, celda.columna))),
                                columna=(celda.columna, celda.columnas, celda.filas))
                    p.texto = celda.texto
                    salida.append(p)
            continue
        if actual and not _sigue(actual, t, interlinea, borde):
            cerrar()
        actual.append(t)
    cerrar()
    return salida


def _con_rejas(tramos: list[Tramo]) -> list:
    """``tramos`` con los de cada tabla dibujada con líneas reemplazados por ella, en el lugar del primero."""
    def dibujo(t):
        return None if _celda(t) else id(t.reja[0]) if t.reja else id(t.banda[0]) if t.banda else None

    suyos, hojas = defaultdict(list), defaultdict(list)
    for t in tramos:
        suyos[dibujo(t)].append(t)
        hojas[t.pagina].append(t)
    tablas = {}  # id del dibujo → sus tramos y su tabla
    for k, v in suyos.items():
        if k is None:
            continue
        titulo = rejas_pdf.titulo_de(v)
        filas = [t for t in v if t not in titulo]
        if v[0].reja:
            tabla = filas and rejas_pdf.tabla_de(v[0].reja[0], filas, _unir)
        elif not (tabla := filas and rejas_pdf.tabla_de_pauta(filas, _unir)):
            filas = [t for t in filas if not t.banda[0].es_ultima(t.banda[1])]
            tabla = filas and rejas_pdf.tabla_de_pauta(filas, _unir)
        if tabla:
            tablas[k] = [*titulo, *filas], titulo, tabla

    def ajenos(k, tabla):
        """Lo que hay en la hoja fuera de ``tabla``. Otra tabla dibujada al lado solo cuenta si a esta le faltan los nombres."""
        hoja, todos = hojas[tabla.filas[0].tramos[0].pagina], rejas_pdf.sin_nombres(tabla)
        return [t for t in hoja if (d := dibujo(t)) != k and (todos or d not in tablas)]

    while sueltas := [k for k, (_, _, tabla) in tablas.items() if rejas_pdf.le_faltan_celdas(tabla, ajenos(k, tabla))]:
        for k in sueltas:
            del tablas[k]
    reemplazo = {}  # id del tramo → lo que va en su lugar
    for v, titulo, tabla in tablas.values():
        propios = {id(t): [] for t in v}
        reemplazo |= propios
        reemplazo[next(id(t) for t in tramos if id(t) in propios)] = [*titulo, tabla]
    return [x for t in tramos for x in reemplazo.get(id(t), [t])]


def _es_el_siguiente(a: str, b: str) -> bool:
    """«Art. 2…» después de «Art. 1…»."""
    a, b = _SERIE.match(a), _SERIE.match(b)
    return bool(a and b and plegar(a[1]) == plegar(b[1]) and _valor(b[2]) == _valor(a[2]) + 1)


def _sigue(actual: list[Tramo], t: Tramo, interlinea: float, borde) -> bool:
    previo = actual[-1]
    a, b = _identidad(previo), _identidad(t)
    abierto = previo.corte or not previo.texto.endswith(_CIERRA)
    minuscula = t.texto[:1].islower()
    if _celda(previo) != _celda(t):
        return False
    titulo = lambda x: bool(x and (_ROL_TITULO.match(x[0]) or x[0] in ("H", "Title")))  # noqa: E731
    if titulo(a) != titulo(b):
        return False
    misma = previo.pagina == t.pagina
    salto = previo.y - t.y
    if a and b:
        if a == b:
            return True
        # Hay programas que declaran cada renglón como un párrafo, y uno que cruza de hoja siempre llega en dos.
        return abierto and minuscula and not _ITEM.match(t.texto) and (not misma or 0 <= salto <= 1.6 * interlinea)
    if _ITEM.match(t.texto) and abs(salto) > 1 or _es_el_siguiente(actual[0].texto, t.texto):
        return False
    if not misma:
        return abierto and minuscula and t.pagina == previo.pagina + 1
    if abs(salto) <= 0.4 * interlinea:  # el mismo renglón, partido por un espacio ancho
        return previo.negrita == t.negrita or minuscula
    parecidos = abs(previo.tamano - t.tamano) <= 0.08 * max(previo.tamano, t.tamano)
    if salto < 0:  # empieza otra columna
        return abierto and minuscula and parecidos
    if not parecidos or salto > 1.45 * max(interlinea, 1.1 * t.tamano):
        return False
    if all(x.negrita for x in actual) != t.negrita:
        return False
    if all(_en_mayusculas(x.texto) for x in actual) and not _en_mayusculas(t.texto) and any(c.islower() for c in t.texto):
        return False
    corto = previo.x1 < borde[previo.pagina] - 0.12 * (borde[previo.pagina] - min(x.x0 for x in actual))
    if corto and previo.letra != t.letra and not minuscula and len(actual) <= 3 and len({x.letra for x in actual}) == 1:
        return False
    return not (corto and (not abierto or not minuscula and len(actual) > 1 and not previo.negrita))


# ---------------------------------------------------------------------------
# Qué párrafos son títulos
# ---------------------------------------------------------------------------
def _valor(numero: str) -> int:
    if numero.isdigit():
        return int(numero)
    cifras = [{"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}[c] for c in numero]
    return sum(-a if a < b else a for a, b in zip(cifras, [*cifras[1:], 0]))


def _numera_su_pagina(p: Parrafo) -> bool:
    """«Página 4 de 4 · Informe anual»: un pie que no se repitió lo suficiente para reconocerlo por eso."""
    m = re.match(r"[^\W\d_]{2,8}\.?\s(\d{1,4})\s(?:[^\W\d_]{1,3}|/)\s\d{1,4}\b", p.texto)
    return bool(m) and int(m[1]) == p.tramos[0].pagina + 1


def _series(parrafos: list[Parrafo], no_es_titulo) -> dict[int, tuple[str, int]]:
    """Los párrafos que empiezan con la misma palabra y un número que avanza de a uno: «Art. 1», «Art. 2», «Art. 3». Devuelve,
    por posición, la palabra y dónde termina el rótulo. Los pies («Figura 1», «Tabla 2») no son títulos."""
    casos = defaultdict(list)
    for i, p in enumerate(parrafos):
        m = _SERIE.match(p.texto)
        if m and p.celda is None and not no_es_titulo(p.texto) and not _numera_su_pagina(p):
            casos[plegar(m[1])].append((i, _valor(m[2]), m.end()))
    salida = {}
    for palabra, vistos in casos.items():
        cadena, mejor = [], []
        for i, n, fin in vistos:
            if cadena and n == cadena[-1][1] + 1:
                cadena.append((i, n, fin))
            elif n == 1:  # la cuenta puede volver a empezar en cada capítulo
                mejor += cadena if len(cadena) >= 2 else []
                cadena = [(i, n, fin)]
        mejor += cadena if len(cadena) >= 2 else []
        if len(mejor) >= 3 and len(mejor) >= 0.6 * len(vistos):
            salida.update({i: (palabra, fin) for i, _, fin in mejor})
    return salida


def _legible(texto: str) -> bool:
    """Si son palabras: un sello o una firma que pasó por un OCR deja «\\e Jal a6 45», y el total de un balance en negrita,
    «Neto 19.232,79 2.774,59»."""
    visibles = [c for c in texto if not c.isspace()]
    letras, cifras = sum(c.isalpha() for c in texto), sum(c.isdigit() for c in texto)
    numerado = _NUMERACION.match(texto)
    return (bool(re.search(r"[^\W\d_]{3}", texto) or numerado and letras > 1) and not _NO_ES_LETRA.search(texto)
            and sum(c.isalnum() for c in visibles) >= 0.6 * len(visibles) and 1.5 * letras >= cifras
            and len(_MONTO.findall(texto[numerado.end() if numerado else 0:])) < 2)


def _declarado(p: Parrafo) -> tuple | None:
    for rol, _ in reversed(p.tramos[0].ruta):
        if m := _ROL_TITULO.match(rol):
            return ("declarado", int(m[1]))
        if rol in ("H", "Title"):
            return ("declarado", 0 if rol == "Title" else 1)
    return None


def _marcar_titulos(parrafos: list[Parrafo], marcadores: list[tuple[int, int, str]], indice: set[str], no_es_titulo) -> list[Parrafo]:
    cuerpo = Counter()
    for p in parrafos:
        if p.ocr and p.ocr[1] is not None and not marcadores:
            p.nivel = ("declarado", p.ocr[1])
        for t in p.tramos:
            cuerpo[round(t.tamano, 1), t.negrita, t.letra] += len(t.texto)
    (tamano_cuerpo, cuerpo_negrita, letra_cuerpo), _ = cuerpo.most_common(1)[0] if cuerpo else ((0, False, ""), 0)

    def posible(p, largo=LARGO_TITULO):
        return (p.celda is None and p.ocr is None and len(p.texto) <= largo and len(p.texto.split()) <= 0.15 * largo
                and _legible(p.texto) and not _PARA_LLENAR.search(p.texto) and not no_es_titulo(p.texto)
                and not _numera_su_pagina(p))

    declarados = [(p, clase) for p in parrafos if posible(p, 2 * LARGO_TITULO) and (clase := _declarado(p))]
    un_solo_nivel = len({clase[1] for _, clase in declarados if clase[1]}) < 2
    for p, clase in declarados:
        # Quien declara todos sus títulos con el mismo nivel suele haberlos ordenado con la numeración.
        p.nivel = _clase(p) if un_solo_nivel and _NUMERACION.match(p.texto) else clase
    _usar_marcadores(parrafos, marcadores)
    for p in parrafos:
        if p.nivel is None and indice and posible(p) and plegar(p.texto) in indice:
            p.nivel = _clase(p)
    series = _series(parrafos, no_es_titulo)

    supuestos: dict[int, tuple] = {}  # posición → estilo
    for i, p in enumerate(parrafos):
        if p.nivel is not None or i in series or not posible(p) or i + 1 == len(parrafos) or any(t.columnas for t in p.tramos):
            continue
        limpio = p.texto.rstrip()
        inicial = next((c for c in limpio if c.isalnum()), "")
        if not (inicial.isupper() or inicial.isdigit()):
            continue
        grande = p.tamano >= tamano_cuerpo * FACTOR_TITULO
        resaltado = grande or (p.negrita and not cuerpo_negrita)
        # Más débil: el renglón va suelto en mayúsculas o en otra letra.
        distinto = resaltado or p.mayusculas or p.letra != letra_cuerpo and p.tamano >= 0.95 * tamano_cuerpo
        numerado = _NUMERACION.match(limpio)
        profundo = bool(numerado and re.search(r"\d\s?\.\s?\d", numerado[0]))
        if numerado and (distinto or (profundo and limpio[-1] not in ".;," and len(limpio) <= 80)):
            supuestos[i] = ("numero", distinto)
        elif distinto and not p.es_item and limpio[-1] not in ".,;:" and (grande or len(limpio) <= 90):
            supuestos[i] = (p.letra, round(p.tamano * 2) / 2, p.negrita, p.mayusculas)
    for i in _con_texto_debajo(parrafos, supuestos, series):
        parrafos[i].nivel = _clase(parrafos[i])
    parrafos, series = _en_varios_renglones(parrafos, series)
    return _separar_series(parrafos, series, lambda p: p.negrita and not cuerpo_negrita or p.tamano >= tamano_cuerpo * FACTOR_TITULO)


def _con_texto_debajo(parrafos: list[Parrafo], supuestos: dict[int, tuple], series) -> set[int]:
    """Un estilo es de título si lo que sigue suele ser texto. Los rótulos de una figura o las celdas de una tabla se parecen a
    un título, pero detrás de cada uno viene otro rótulo."""
    def es_texto(k):
        p = parrafos[k]
        return p.celda is not None or p.es_item or len(p.texto) > 60 or k in series

    titulan = set()
    for i in supuestos:
        k = i + 1
        while k < len(parrafos) and k <= i + 2 and (k in supuestos or parrafos[k].nivel is not None) and k not in series:
            k += 1
        if k < len(parrafos) and es_texto(k):
            titulan.add(i)
    usos, aciertos = Counter(supuestos.values()), Counter(supuestos[i] for i in titulan)
    buenos = {estilo for estilo, n in usos.items() if aciertos[estilo] >= 0.5 * n}
    buenos -= _casi_sin_texto(parrafos, supuestos, series, {i for i in supuestos if supuestos[i] in buenos})
    # El título del documento encabeza la primera hoja, aunque le sigan el autor y la fecha.
    empieza = next((k for k, p in enumerate(parrafos) if len(p.texto) > 90 and k not in supuestos), len(parrafos))
    portada = [i for i in supuestos if i < empieza and parrafos[i].tramos[0].pagina == 0]
    mayor = max(portada, key=lambda i: (parrafos[i].tamano, -i), default=None)
    # «ANEXO N°1: Formulario» al comienzo de una hoja titula lo que sigue, aunque sea un formulario.
    abren = {i for i in supuestos if i and parrafos[i - 1].tramos[0].pagina != parrafos[i].tramos[0].pagina
             and _SERIE.match(parrafos[i].texto)}
    for i in abren:
        parrafos[i].abre = True
    return {i for i, estilo in supuestos.items() if estilo in buenos or i == mayor or i in abren}


def _casi_sin_texto(parrafos: list[Parrafo], supuestos: dict[int, tuple], series, titulos: set[int]) -> set[tuple]:
    """Los estilos que casi nunca encabezan más que unas palabras: los botones de un aparato, los nombres de una tarjeta o las
    filas de un cuadro. Como títulos partirían el texto en pedazos que no dicen nada por sí solos."""
    bajo = defaultdict(list)
    for i in titulos:
        palabras, k = 0, i + 1
        while k < len(parrafos) and k not in titulos and k not in series and parrafos[k].nivel is None:
            palabras += len(parrafos[k].texto.split())
            k += 1
        # Un capítulo puede abrir con el título de su primera sección; uno igual a él, en cambio, es otro rótulo.
        if palabras or k in titulos and supuestos[k] == supuestos[i] and supuestos[i][0] != "numero":
            bajo[supuestos[i]].append(palabras)
    return {estilo for estilo, cuentas in bajo.items() if len(cuentas) >= 3 and median(cuentas) < _PALABRAS_SECCION}


def _en_varios_renglones(parrafos: list[Parrafo], series) -> tuple[list[Parrafo], dict]:
    """Un título centrado puede venir con cada renglón como un párrafo."""
    salida, nuevas = [], {}
    for i, p in enumerate(parrafos):
        previo = salida[-1] if salida else None
        if (previo is not None and p.nivel is not None and p.nivel == previo.nivel and p.nivel[0] in ("letra", "declarado")
                and i not in series and not _NUMERACION.match(p.texto) and p.letra == previo.letra and p.tamano == previo.tamano
                and p.tramos[0].pagina == previo.tramos[-1].pagina
                and 0 < previo.tramos[-1].y - p.tramos[0].y <= 1.5 * p.tamano
                and len(previo.texto) + len(p.texto) <= 1.5 * LARGO_TITULO):
            salida[-1] = Parrafo(previo.tramos + p.tramos, nivel=p.nivel)
            continue
        if i in series:
            nuevas[len(salida)] = series[i]
        salida.append(p)
    return salida, nuevas


def _clase(p: Parrafo) -> tuple:
    if m := _NUMERACION.match(p.texto):
        return ("numero", len(re.findall(rf"\d+|{_ROMANO}|[A-Z]", m[0])))
    return ("letra", -round(p.tamano * 2) / 2, not p.negrita, p.texto != p.texto.upper())


_ES_ARCHIVO = re.compile(r"\.(?:docx?|pdf|xlsx?|pptx?|odt|indd|tex|rtf)$", re.IGNORECASE)  # el marcador que deja quien une archivos


def _usar_marcadores(parrafos: list[Parrafo], marcadores):
    """Cada marcador es el título de la línea que nombra; si esa línea no está en su página, el título va al comienzo de ella."""
    desde = 0
    for pagina, nivel, titulo in marcadores:
        clave = plegar(titulo)
        if not clave or _ES_ARCHIVO.search(titulo):
            continue
        sitio = next((i for i, p in enumerate(parrafos) if i >= desde and pagina <= p.tramos[0].pagina <= pagina + 1
                      and len(p.texto) <= 2 * len(titulo) + 20 and _es_la_linea(clave, plegar(p.texto))), None)
        if sitio is None:
            sitio = next((i for i, p in enumerate(parrafos) if p.tramos[0].pagina >= pagina), None)
            if sitio is None or sitio < desde:
                continue
            ajeno = Tramo(titulo, pagina, 0, 0, 0, 0.1, 400)
            parrafos.insert(sitio, Parrafo([ajeno]))
        parrafos[sitio].nivel = ("marcador", nivel)
        desde = sitio + 1


def _es_la_linea(marcador: str, linea: str) -> bool:
    """La línea puede llevar además su número («3.2. Alcance») y el marcador también («Sección 3.2: Alcance»)."""
    return linea == marcador or min(len(linea), len(marcador)) > 5 and abs(len(linea) - len(marcador)) <= 12 and (
        linea.endswith(marcador) or linea.startswith(marcador) or marcador.endswith(linea))


def _separar_series(parrafos: list[Parrafo], series, resaltado) -> list[Parrafo]:
    """«Art. 8. El plan deberá…»: el rótulo es el título y lo que sigue, su texto. Si el nombre va en la línea de abajo
    («Artículo 1» / «Objeto»), los dos son un solo título."""
    salida: list[Parrafo] = []
    rotulo = False  # el último título es solo un rótulo
    for i, p in enumerate(parrafos):
        if i in series and p.nivel is None:
            palabra, fin = series[i]
            resto = p.texto[fin:]
            completo = not resto or resaltado(p) and len(p.texto) <= 2 * LARGO_TITULO or (
                len(p.texto) <= LARGO_TITULO and p.texto[-1] not in ".;,:" and resto == resto.upper())
            if not completo:
                titulo, cuerpo = Parrafo(p.tramos), Parrafo(p.tramos)
                titulo.texto, cuerpo.texto = p.texto[:fin].strip(), resto
                titulo.nivel = ("serie", palabra)
                salida += [titulo, cuerpo]
                rotulo = False
                continue
            p.nivel = ("serie", palabra)
            rotulo = not resto
        elif rotulo and p.nivel is not None and p.nivel[0] == "letra" and p.tramos[0].pagina == salida[-1].tramos[0].pagina:
            salida[-1].texto += " " + p.texto
            rotulo = False
            continue
        else:
            rotulo = False
        salida.append(p)
    return salida


def _niveles(parrafos: list[Parrafo]) -> list[int | None]:
    """La profundidad de cada título. Dos clases de la misma familia se ordenan solas («1» va sobre «1.2», la letra grande
    sobre la chica); entre familias, la que aparece dentro de otra va debajo de ella. El título del documento, en la primera
    hoja y único en su clase, no es una sección de la que cuelgue todo lo demás: ya se muestra como nombre de la fuente."""
    primero = next((k for k, p in enumerate(parrafos) if p.nivel is not None), None)
    usos = Counter(p.nivel for p in parrafos if p.nivel is not None)
    portada = (primero is not None and len(usos) > 1 and parrafos[primero].tramos[0].pagina == 0 and primero <= 3
               and usos[parrafos[primero].nivel] == 1 and parrafos[primero].nivel[0] in ("letra", "declarado"))
    pila, salida, talla = [], [], []
    for k, p in enumerate(parrafos):
        if p.nivel is None:
            salida.append(None)
            continue
        if portada and k == primero:
            salida.append(1)
            continue
        clase = p.nivel
        igual = next((k for k, x in enumerate(pila) if x == clase), None)
        if igual is None:
            igual = next((k for k, x in enumerate(pila) if x[0] == clase[0] and x[0] != "serie" and x[1:] > clase[1:]), None)
        if igual is None:
            igual = next((k for k, x in enumerate(pila) if p.tamano > 1.08 * talla[k] and x[0] not in ("serie", "declarado")), None)
        if p.abre:
            igual = 0
        if igual is not None:
            del pila[igual:], talla[igual:]
        pila.append(clase)
        talla.append(p.tamano)
        salida.append(min(len(pila), 6))
    return salida


# ---------------------------------------------------------------------------
# Tablas declaradas
# ---------------------------------------------------------------------------
def _filas(parrafos: list[Parrafo]) -> list[tuple[bool, list[dict]]] | None:
    """Las filas de una tabla, con si es de encabezado. ``None`` si sus celdas guardan páginas enteras."""
    filas, encabezados = {}, set()
    for p in parrafos:
        _, fila, celda = p.celda
        filas.setdefault(fila, {}).setdefault(celda, []).append(p)
        if celda[0] == "TH":
            encabezados.add(fila)
    salida = []
    for fila, celdas in filas.items():
        nueva = []
        for k, suyos in enumerate(celdas.values()):
            columna, abarca, alto = suyos[0].columna or (k, 1, 1)
            nueva.append({"column": columna, "column_span": abarca, "row_span": alto, "text": " ".join(p.texto for p in suyos)})
        salida.append((fila in encabezados, nueva))
    largas = max(sum(len(c["text"].split()) for c in celdas) for _, celdas in salida) > tablas_pdf.PALABRAS_FILA
    if len(salida) < 2 or max(len(c) for _, c in salida) < 2 or largas:
        return None
    return salida


@dataclass
class LecturaPDF:
    paginas: list[list[Tramo]]
    letras: list[int]                          # cuántas trae cada página, para reconocer las escaneadas
    marcadores: list[tuple[int, int, str]]     # (página, nivel, título)


def leer(pdf) -> LecturaPDF:
    paginas, visibles, letras = [], [], []
    for n in range(len(pdf)):
        pagina = pdf[n]
        lectura = _Pagina(pagina, n)
        paginas.append(lectura.tramos())
        visibles.append((lectura.pie, lectura.cima))
        letras.append(sum(len(t.texto) for t in paginas[-1]))
        lectura.hoja.close()
        pagina.close()
    _comparar_grosor([t for p in paginas for t in p])
    marcadores = []
    for m in pdf.get_toc():
        destino = m.get_dest()
        pagina = destino.get_index() if destino else None
        if pagina is not None and m.level < 6 and (titulo := " ".join(_letras_validas(m.get_title() or "").split())):
            marcadores.append((pagina, m.level, titulo))
    return LecturaPDF(_sin_adornos(paginas, visibles), letras, marcadores)


def _comparar_grosor(tramos: list[Tramo]):
    """Negrita es más gruesa que el cuerpo: hay letras que no lo dicen en su nombre ni llegan al grosor habitual."""
    cuerpo = Counter()
    for t in tramos:
        cuerpo[t.grosor] += len(t.texto)
    comun = cuerpo.most_common(1)[0][0] if cuerpo else 400
    for t in tramos:
        t.negrita = t.grosor >= 600 or bool(comun) and t.grosor >= comun + 150


def _paginas(p: Parrafo) -> dict:
    return {"paginas": [p.tramos[0].pagina + 1, p.tramos[-1].pagina + 1]}


def eventos_de(lectura: LecturaPDF, leidas_ocr=None, no_es_titulo=lambda texto: False) -> list[tuple]:
    """Los eventos ``(texto, nivel, tipo, encabezado, datos)`` que ordena ``parsear._ensamblar_bloques``. ``leidas_ocr`` trae,
    ya separadas en eventos, las páginas que no tenían texto."""
    paginas, indice = _sin_indice([[] if i in (leidas_ocr or {}) else p for i, p in enumerate(lectura.paginas)])
    parrafos = _parrafos([t for p in paginas for t in p])
    for i, eventos in sorted((leidas_ocr or {}).items()):
        sitio = next((k for k, p in enumerate(parrafos) if p.tramos[0].pagina > i), len(parrafos))
        parrafos[sitio:sitio] = [Parrafo([Tramo(e[0], i, 0, 0, 0, 0, 400)], ocr=e) for e in eventos]
    parrafos = _marcar_titulos(parrafos, lectura.marcadores, indice, no_es_titulo)
    niveles, salida, i, tabla = _niveles(parrafos), [], 0, 0
    while i < len(parrafos):
        p = parrafos[i]
        if p.celda is None:
            tipo = p.ocr[2] if p.ocr and len(p.ocr) > 2 else "lista" if p.ocr is None and p.es_item else "narrativo"
            salida.append((p.texto, niveles[i], tipo, None, _paginas(p)))
            i += 1
            continue
        j = i
        while j < len(parrafos) and parrafos[j].celda is not None and parrafos[j].celda[0] == p.celda[0]:
            j += 1
        if filas := _filas(parrafos[i:j]):
            tabla += 1
            for es_encabezado, celdas in filas:
                posicion = 0
                for c in celdas:
                    c["offset_start"], c["offset_end"] = posicion, posicion + len(c["text"])
                    posicion += len(c["text"]) + 3
                salida.append((" | ".join(c["text"] for c in celdas), None, "tabla", None, {
                    "cells": celdas, "columns": max(c["column"] + c["column_span"] for _, f in filas for c in f),
                    "header": es_encabezado, "declared": p.columna is None, "table_id": f"table[{tabla}]",
                    **_paginas(p)}))
        else:
            salida += [(q.texto, None, "lista" if q.es_item else "narrativo", None, _paginas(q)) for q in parrafos[i:j]]
        i = j
    return salida
