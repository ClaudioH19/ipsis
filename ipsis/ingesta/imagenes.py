"""Las imágenes de un documento y el texto al que acompañan (ADR 0016).

Se leen aparte, sobre un documento ya preparado: el texto, sus offsets y lo que se busca no cambian. Cada imagen queda
anclada a un elemento del texto (su pie, el párrafo que la lleva o el más cercano) y se muestra con la fuente que lo
contenga. No se interpreta ni se describe ninguna imagen.

- **Word**: la posición es la del XML, así que es exacta.
- **Markdown**: la de su marca ``![…](archivo)``. Solo archivos de la carpeta de documentos, nunca de la red.
- **PDF**: una figura es un recorte de la página (``figuras_pdf.py`` la encuentra), y su lugar se deduce del texto que la rodea.

No se guardan las que decoran: íconos, fondos de página y las que se repiten (logotipos).
"""
from __future__ import annotations

import bisect
import hashlib
import io
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

from ipsis.configuracion import rutas
from ipsis.ingesta.figuras_pdf import (
    FONDO, LADO_MINIMO as PUNTOS_MINIMOS, encierran_texto, figuras_de, objetos_de, plantilla, renglones_de, renglones_en,
)
from ipsis.nucleo.documentos import DocumentoPreparado, ImagenDocumento

FORMATOS = {".docx", ".md", ".markdown", ".pdf"}
LADO_MAXIMO = 1600       # píxeles del lado mayor de lo que se guarda
LADO_MINIMO = 48         # píxeles: por debajo es un ícono
REPETIDA = 4             # veces que aparece una imagen de adorno en un documento
MAX_PIE = 300

# El número de una figura: «4», «2.1», «A.3» o, si algo lo separa del texto, en romanos.
_NUMERO = r"(?:n[.º°o]*\s*)?(?:(?:[A-Z][.-]?)?\d+(?:[.-]\d+)*|(?-i:[IVX]{1,5})(?=\s*(?:[.:)–—-]|$)))"
_PIE = re.compile(
    r"\s*(?:fig(?:ur[ae]s?)?|im[aá]gen(?:es)?|imagem|images?|ilustraci[oó]n|ilustração|illustration|gr[aá]fic[oa]|diagrama?|esquema|"
    r"fotograf[ií]a|foto|photo|picture|mapa?|chart)\b\s*\.?\s*" + _NUMERO, re.IGNORECASE)
# «Fig. 4. Primera frase.»: el rótulo con su número y lo que sigue hasta el punto.
_FRASE_PIE = re.compile(r"\s*[^\W\d]+\.?\s*" + _NUMERO + r"[.:)–—-]*\s*.*?[.](?=\s|$)", re.DOTALL | re.IGNORECASE)
_SOLO_ROTULO = re.compile(r"\s*[^\W\d]+\.?\s*" + _NUMERO + r"[.:]?\s*", re.IGNORECASE)
_PIE_DE_TABLA = re.compile(r"\s*(?:tablas?|table|tabela|cuadro|quadro)\b", re.IGNORECASE)
_ESTILOS_PIE = {"Caption", "Descripcin", "Descripcion", "Legenda"}  # el estilo de Word, según su idioma
# Texto alternativo que no escribió una persona: lo generó Word o es el nombre que puso el programa.
_ALT_GENERADO = re.compile(
    r"generad[ao] autom[aá]ticamente|automatically generated|gerad[ao] automaticamente|generado por IA|AI-generated|gerado por IA", re.IGNORECASE)
_ALT_VACIO = re.compile(
    r"(?:imagen|imagem|image|picture|gr[aá]fico|graphic|figura|figure|foto|photo)?\s*\d*|\S+\.(?:png|jpe?g|gif|bmp|tiff?|webp|emf|wmf|svg)",
    re.IGNORECASE)
_MARCA_MD = re.compile(r"""!\[(?P<alt>[^\]\n]*)\]\(\s*<?(?P<ruta>[^)\s>]+)>?(?:\s+["'(][^\n]*?["')])?\s*\)|<img\b(?P<attrs>[^>\n]*)>""", re.IGNORECASE)


@dataclass
class Extraccion:
    imagenes: list[ImagenDocumento] = field(default_factory=list)
    datos: dict[str, bytes] = field(default_factory=dict)          # imagen_id → WebP
    omitidas: list[str] = field(default_factory=list)              # las que el autor puso y no se pudieron leer
    archivos: dict[str, str | None] = field(default_factory=dict)  # imágenes sueltas que usa el documento → su huella


@dataclass
class _Lugar:
    """Dónde va una imagen: su punto (o su marca) en el texto y el elemento al que acompaña."""

    inicio: int
    fin: int
    ancla: object
    pie: tuple[int, int] | None = None


def extraer_imagenes(ruta, documento: DocumentoPreparado) -> Extraccion:
    """Las imágenes de ``ruta`` ancladas al texto de ``documento``; vacío si el formato no las admite."""
    lector = {".docx": _de_docx, ".md": _de_markdown, ".markdown": _de_markdown, ".pdf": _de_pdf}.get(Path(ruta).suffix.lower())
    salida = Extraccion()
    if lector is None:
        return salida
    halladas = []
    for imagen, lugar, descripcion, pagina in lector(Path(ruta), documento, salida):
        guardada = _codificar(imagen)
        if guardada is not None and lugar is not None:
            halladas.append((*guardada, lugar, descripcion, pagina))
    veces = Counter(imagen_id for imagen_id, *_ in halladas)
    for imagen_id, contenido, (ancho, alto), lugar, descripcion, pagina in halladas:
        if veces[imagen_id] >= REPETIDA:
            continue
        salida.datos[imagen_id] = contenido
        salida.imagenes.append(ImagenDocumento(
            imagen_id=imagen_id, offset_inicio=lugar.inicio, offset_fin=lugar.fin, ancla_inicio=lugar.ancla.offset_inicio,
            ancla_fin=lugar.ancla.offset_fin, ancho=ancho, alto=alto, descripcion=_descripcion(descripcion), pagina=pagina,
            pie_inicio=lugar.pie[0] if lugar.pie else None, pie_fin=lugar.pie[1] if lugar.pie else None))
    salida.imagenes.sort(key=lambda i: (i.offset_inicio, i.offset_fin))
    return salida


@dataclass
class ResumenImagenes:
    total: int = 0
    omitidas: dict[str, list[str]] = field(default_factory=dict)  # doc_id → las que no se pudieron leer


def indexar_imagenes(coleccion: str, documentos, contextos_sha256: str, carpeta=rutas.DOCUMENTOS,
                     directorio=rutas.INDICE) -> ResumenImagenes:
    """Rehace el almacén de imágenes de una colección. Un documento que falla se queda sin imágenes; no detiene a los demás."""
    from ipsis.indice.imagenes import guardar_imagenes
    from ipsis.nucleo.progreso import informar

    informar("imagenes", total=len(documentos))
    resumen, extracciones = ResumenImagenes(), {}
    for doc in documentos:
        ruta = Path(carpeta) / str(doc.ruta_origen or "").replace("\\", "/").rsplit("/", 1)[-1]
        x = Extraccion()
        try:
            # Si el archivo cambió después de indexar, los lugares serían de otro texto.
            if ruta.is_file() and "sha256:" + hashlib.sha256(ruta.read_bytes()).hexdigest() == doc.source_hash:
                x = extraer_imagenes(ruta, doc)
        except Exception as error:  # noqa: BLE001
            x.omitidas.append(f"{type(error).__name__}: {error}"[:160])
        extracciones[doc.doc_id] = x
        resumen.total += len(x.imagenes)
        if x.omitidas:
            resumen.omitidas[doc.doc_id] = x.omitidas
    guardar_imagenes(coleccion, contextos_sha256, extracciones, directorio)
    return resumen


def imagenes_desactualizadas(coleccion: str, contextos_sha256: str, carpeta=rutas.DOCUMENTOS, directorio=rutas.INDICE) -> bool:
    """``True`` si el índice no tiene sus imágenes guardadas o cambió alguna de las que usa un Markdown."""
    from ipsis.indice.imagenes import leer_registro

    registro = leer_registro(coleccion, contextos_sha256, directorio)
    if registro is None:
        return True
    return any(huella != _huella(Path(carpeta) / nombre) for d in registro.values() for nombre, huella in d["archivos"].items())


def _huella(archivo: Path) -> str | None:
    return hashlib.sha256(archivo.read_bytes()).hexdigest() if archivo.is_file() else None


def _descripcion(texto: str | None) -> str | None:
    limpio = " ".join((texto or "").split())
    return limpio if limpio and not _ALT_GENERADO.search(limpio) and not _ALT_VACIO.fullmatch(limpio) else None


def _abrir(contenido: bytes):
    """La imagen, o ``None`` si Pillow no la entiende (EMF, WMF, SVG) o es desmesurada."""
    from PIL import Image

    try:
        imagen = Image.open(io.BytesIO(contenido))
        if imagen.width * imagen.height > 80_000_000:
            return None
        imagen.load()
        return imagen
    except Exception:  # noqa: BLE001 -- una imagen dañada no impide indexar el documento
        return None


def _codificar(imagen) -> tuple[str, bytes, tuple[int, int]] | None:
    """WebP sobre fondo blanco y sin metadatos (una foto puede traer el lugar donde se tomó). ``None`` si es adorno."""
    from PIL import Image

    if min(imagen.size) < LADO_MINIMO:
        return None
    if imagen.mode in ("RGBA", "LA", "PA") or "transparency" in imagen.info:
        frente = imagen.convert("RGBA")
        imagen = Image.new("RGB", frente.size, "white")
        imagen.paste(frente, mask=frente.getchannel("A"))
    else:
        imagen = imagen.convert("RGB")
    imagen.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
    if all(alto - bajo < 8 for bajo, alto in imagen.getextrema()):
        return None  # de un solo color
    limpia = Image.new("RGB", imagen.size)
    limpia.paste(imagen)
    versiones = []
    for opciones in ({"quality": 84}, *([{"lossless": True}] if limpia.getcolors(8192) else [])):
        salida = io.BytesIO()
        limpia.save(salida, "WEBP", method=4, **opciones)
        versiones.append(salida.getvalue())
    contenido = min(versiones, key=len)
    return hashlib.sha256(contenido).hexdigest()[:32], contenido, limpia.size


class _Texto:
    """Los elementos con texto, en orden, y cómo ubicar una imagen entre ellos."""

    def __init__(self, documento: DocumentoPreparado):
        self.fuente = documento.texto_completo
        filas_de = {fila: t.table_id for t in documento.tablas for fila in t.filas_ids}
        self.elementos = [e for e in documento.elementos if e.texto.strip() and (e.tipo != "tabla" or e.element_id in filas_de)]
        self._fines = [e.offset_fin for e in self.elementos]
        self.pies_encima = False

    def pie_en(self, elemento, desde: int | None = None) -> tuple[int, int] | None:
        """El pie, literal: el elemento entero o, desde un punto suyo (PDF), su primera frase, porque el párrafo de un PDF
        puede seguir con texto que no es del pie."""
        ini = elemento.offset_inicio if desde is None else desde
        texto = self.fuente[ini:elemento.offset_fin]
        if desde is not None:
            frase = _FRASE_PIE.match(texto)
            texto = frase.group() if frase else texto
        if len(texto) > MAX_PIE:
            corte = max(texto.rfind(". ", 0, MAX_PIE) + 1, 0) or texto.rfind(" ", 0, MAX_PIE)
            texto = texto[:max(corte, 1)]
        return (ini, ini + len(texto.rstrip())) if texto.strip() else None

    def es_pie(self, elemento) -> bool:
        return elemento.tipo != "titulo" and not _PIE_DE_TABLA.match(elemento.texto) and (
            elemento.metadata.get("estilo") in _ESTILOS_PIE or bool(_PIE.match(elemento.texto)))

    def _vecinos(self, offset: int, fin: int):
        """``(i, dentro)``: la imagen va antes del elemento ``i``, o dentro de él."""
        i = bisect.bisect_left(self._fines, offset)
        dentro = i < len(self.elementos) and (self.elementos[i].offset_inicio < offset or self.elementos[i].offset_inicio < fin)
        return i, dentro

    def _pie_debajo(self, i: int, dentro: bool):
        j = i + dentro
        if j < len(self.elementos) and self.es_pie(self.elementos[j]) and (
                j == 0 or self.elementos[j - 1].tipo == "titulo" or self._misma_seccion(self.elementos[j - 1], self.elementos[j])):
            return self.elementos[j], self.pie_en(self.elementos[j])
        return None

    def _pie_encima(self, i: int):
        """El pie que precede a la figura; en el estilo APA son dos líneas: «Figura 1» y su título."""
        previo = self.elementos[i - 1] if i else None
        if previo is None or previo.tipo == "titulo":
            return None
        if self.es_pie(previo):
            return previo, self.pie_en(previo)
        rotulo = self.elementos[i - 2] if i > 1 else None
        if (rotulo is not None and self.es_pie(rotulo) and _SOLO_ROTULO.fullmatch(rotulo.texto)
                and self._misma_seccion(rotulo, previo) and previo.offset_fin - rotulo.offset_inicio <= MAX_PIE):
            return previo, (rotulo.offset_inicio, previo.offset_fin)
        return None

    def decidir_pies(self, puntos: list[tuple[int, int]]) -> None:
        """Si este documento pone los pies encima o debajo. Entre dos figuras seguidas hay dos pies, y no se sabe cuál es
        de cada una sin mirar las que tienen uno solo."""
        encima = debajo = 0
        for offset, fin in puntos:
            i, dentro = self._vecinos(offset, fin)
            arriba, abajo = self._pie_encima(i) is not None, self._pie_debajo(i, dentro) is not None
            encima += arriba and not abajo
            debajo += abajo and not arriba
        self.pies_encima = encima > debajo

    def lugar(self, offset: int, fin: int | None = None) -> _Lugar | None:
        """Una imagen en ``offset``, entre dos elementos o dentro de uno. Acompaña a su pie; si no tiene, al texto que la
        lleva o que la precede en su sección, y si abre la sección, al que sigue."""
        fin = offset if fin is None else fin
        i, dentro = self._vecinos(offset, fin)
        encima, debajo = self._pie_encima(i), self._pie_debajo(i, dentro)
        pie = encima or debajo if self.pies_encima else debajo or encima
        if pie is not None:
            return _Lugar(offset, fin, *pie)
        antes = self.elementos[i] if dentro else self.elementos[i - 1] if i else None
        despues = self.elementos[i + dentro] if i + dentro < len(self.elementos) else None
        if antes is None or antes.tipo == "titulo":
            antes = despues if despues is not None and despues.tipo != "titulo" else antes or despues
        return _Lugar(offset, fin, antes) if antes is not None else None

    @staticmethod
    def _misma_seccion(a, b) -> bool:
        return list(a.seccion_path) == list(b.seccion_path)


# ---------------------------------------------------------------------------
# Word
# ---------------------------------------------------------------------------
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
_V = "{urn:schemas-microsoft-com:vml}"
_MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"
_EMU_POR_PUNTO = 12700


def _de_docx(ruta: Path, preparado: DocumentoPreparado, salida: Extraccion):
    import docx

    documento = docx.Document(str(ruta))
    texto = _Texto(preparado)
    por_lugar = {e.metadata["localizador"]: e for e in preparado.elementos if "localizador" in e.metadata}
    celdas = {c.referencia.localizador: c for t in preparado.tablas for c in t.celdas}
    seccion = documento.sections[0] if len(documento.sections) else None
    pagina = ((seccion.page_width or 0) * (seccion.page_height or 0)) if seccion is not None else 0
    offset, sueltas = 0, []
    for n, hijo in enumerate(documento.element.body.iterchildren(), 1):
        localizador = f"word/document.xml/body/*[{n}]"
        elemento = por_lugar.get(localizador)
        if elemento is not None:
            offset = elemento.offset_fin
        if not isinstance(hijo.tag, str):
            continue
        for nodo in hijo.iter(_A + "blip", _V + "imagedata"):
            ascendientes = [a for a in nodo.iterancestors() if isinstance(a.tag, str)]
            if not _visible(nodo, ascendientes):
                continue
            relacion = documento.part.rels.get(nodo.get(_R + "embed") or nodo.get(_R + "id") or "")
            marco = next((a for a in ascendientes if a.tag in (_WP + "inline", _WP + "anchor")), None)
            if marco is not None and _de_adorno(marco, pagina):
                continue
            imagen = _abrir(relacion.target_part.blob) if relacion is not None and not relacion.is_external else None
            imagen = _como_se_ve(imagen, nodo, ascendientes) if imagen is not None else None
            if imagen is None:
                salida.omitidas.append(Path(str(relacion.target_ref)).name if relacion is not None else "?")
                continue
            propiedades = marco.find(_WP + "docPr") if marco is not None else None
            descripcion = propiedades.get("descr") if propiedades is not None else None
            celda = _celda(hijo, ascendientes, localizador, celdas) if hijo.tag == _W + "tbl" else None
            if celda is not None:  # dentro de una tabla: en su celda, con su fila
                fila = next(e for e in preparado.elementos if e.element_id == celda.referencia.element_id)
                punto = celda.referencia.offset_fin
                yield imagen, _Lugar(punto, punto, fila), descripcion, None
            else:
                sueltas.append((imagen, offset, descripcion))
    texto.decidir_pies([(punto, punto) for _, punto, _ in sueltas])
    for imagen, punto, descripcion in sueltas:
        yield imagen, texto.lugar(punto), descripcion, None


def _visible(nodo, ascendientes) -> bool:
    """Sin lo borrado con control de cambios ni la copia de compatibilidad de una imagen que ya está."""
    for a in ascendientes:
        if a.tag in (_W + "del", _W + "moveFrom"):
            return False
        if a.tag == _MC + "Fallback":
            opciones = [c for c in a.getparent() if c.tag == _MC + "Choice"]
            if any(next(c.iter(_A + "blip"), None) is not None for c in opciones):
                return False
    return True


def _de_adorno(marco, pagina: float) -> bool:
    extension = marco.find(_WP + "extent")
    if extension is None:
        return False
    ancho, alto = int(extension.get("cx") or 0), int(extension.get("cy") or 0)
    return min(ancho, alto) < PUNTOS_MINIMOS * _EMU_POR_PUNTO or bool(pagina and ancho * alto >= FONDO * pagina)


def _como_se_ve(imagen, nodo, ascendientes):
    """Con el recorte y el giro que tiene en el documento: lo recortado en Word sigue en el archivo, pero el autor lo quitó."""
    ancho, alto = imagen.size
    if nodo.tag == _V + "imagedata":
        try:
            izq, sup, der, inf = (_fraccion_vml(nodo.get(k)) for k in ("cropleft", "croptop", "cropright", "cropbottom"))
        except ValueError:
            return None
    else:
        recorte = nodo.getparent().find(_A + "srcRect")
        izq, sup, der, inf = (int((recorte.get(k) if recorte is not None else None) or 0) / 100_000 for k in "ltrb")
    if any((izq, sup, der, inf)):
        # Un valor negativo agrega margen: no hay nada que quitar por ese lado.
        caja = [round(max(0, izq) * ancho), round(max(0, sup) * alto), round((1 - max(0, der)) * ancho), round((1 - max(0, inf)) * alto)]
        if caja[2] <= caja[0] or caja[3] <= caja[1]:
            return None
        imagen = imagen.crop(caja)
    figura = next((a for a in ascendientes if a.tag.endswith("}pic")), None)
    forma = next(figura.iter(_A + "xfrm"), None) if figura is not None else None
    giro = int(forma.get("rot") or 0) / 60_000 % 360 if forma is not None else 0
    if giro and giro % 90 == 0:
        imagen = imagen.rotate(-giro, expand=True)
    return imagen


def _fraccion_vml(valor: str | None) -> float:
    if not valor:
        return 0.0
    return float(valor[:-1]) / 65536 if valor.endswith("f") else float(valor[:-1]) / 100 if valor.endswith("%") else float(valor)


def _celda(tabla, ascendientes, localizador, celdas):
    """La celda de la tabla de afuera que contiene la imagen."""
    tc = next((a for a in reversed(ascendientes) if a.tag == _W + "tc" and a.getparent().getparent() is tabla), None)
    if tc is None:
        return None
    tr = tc.getparent()
    fila = list(tabla.tr_lst).index(tr) + 1
    return celdas.get(f"{localizador}/tr[{fila}]/tc[{list(tr.tc_lst).index(tc) + 1}]")


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------
def referencias_markdown(texto: str):
    """``(inicio, fin, destino, texto alternativo)`` de cada imagen que nombra un texto en Markdown."""
    for m in _MARCA_MD.finditer(texto):
        if m.group("ruta"):
            yield m.start(), m.end(), m.group("ruta"), m.group("alt")
            continue
        attrs = {k.lower(): v for k, _, v in re.findall(r"""(src|alt)\s*=\s*(["'])(.*?)\2""", m.group("attrs"), re.IGNORECASE)}
        if attrs.get("src"):
            yield m.start(), m.end(), attrs["src"], attrs.get("alt")


def archivo_local(carpeta: Path, destino: str) -> Path | None:
    """El archivo que nombra ``destino`` dentro de ``carpeta``; ``None`` si es de la red, está fuera o es una ruta absoluta."""
    if re.match(r"[a-z][a-z0-9+.-]*:|//", destino, re.IGNORECASE):
        return None
    limpio = unquote(re.split(r"[?#]", destino, maxsplit=1)[0]).replace("\\", "/")
    if not limpio or limpio.startswith("/"):
        return None
    base, archivo = carpeta.resolve(), (carpeta / limpio).resolve()
    return archivo if archivo.is_relative_to(base) else None


def _de_markdown(ruta: Path, preparado: DocumentoPreparado, salida: Extraccion):
    from PIL import ImageOps

    texto, marcas = _Texto(preparado), list(referencias_markdown(preparado.texto_completo))
    texto.decidir_pies([(inicio, fin) for inicio, fin, _, _ in marcas])
    for inicio, fin, destino, alt in marcas:
        archivo = archivo_local(ruta.parent, destino)
        contenido = archivo.read_bytes() if archivo is not None and archivo.is_file() else None
        if archivo is not None:
            salida.archivos[archivo.relative_to(ruta.parent.resolve()).as_posix()] = _huella(archivo)
        imagen = _abrir(contenido) if contenido is not None else None
        if imagen is None:
            salida.omitidas.append(destino[:120])
            continue
        yield ImageOps.exif_transpose(imagen), texto.lugar(inicio, fin), alt, None


# ---------------------------------------------------------------------------
# PDF
# ---------------------------------------------------------------------------
_CERCA_PIE = 64       # puntos entre la figura y su pie
_CERCA_TEXTO = 160    # puntos entre la figura y el texto que la precede o la sigue


def _plegar(texto: str) -> tuple[str, list[int]]:
    """Solo letras y números, sin tildes ni mayúsculas, con el offset de cada uno: dos lectores del mismo PDF reparten
    distinto los espacios, los guiones y las ligaduras."""
    letras, offsets = [], []
    for i, c in enumerate(texto):
        for base in unicodedata.normalize("NFKD", c).lower():
            if base.isalnum():
                letras.append(base)
                offsets.append(i)
    return "".join(letras), offsets


class _TextoPDF(_Texto):
    """El texto del documento con el tramo que le toca a cada página."""

    def __init__(self, documento: DocumentoPreparado, paginas: list[str]):
        super().__init__(documento)
        self.plegado, self.offsets = _plegar(self.fuente)
        self.paginas, cursor = [], 0
        for pagina in paginas:
            lugares = []
            for linea in pagina.splitlines():
                clave = _plegar(linea)[0]
                if len(clave) >= 12:
                    p = self.plegado.find(clave, cursor)
                    if p >= 0:
                        lugares.append((p, p + len(clave)))
            # Una línea que se repite más adelante caería lejos: se queda lo que rodea a la mediana.
            alcance = 2 * len(_plegar(pagina)[0]) + 200
            centro = sorted(lugares)[len(lugares) // 2][0] if lugares else cursor
            propios = [x for x in lugares if abs(x[0] - centro) <= alcance]
            tramo = (min(a for a, _ in propios), max(b for _, b in propios)) if propios else (cursor, cursor)
            self.paginas.append(tramo)
            cursor = max(cursor, tramo[1])

    def buscar(self, linea: str, pagina: int) -> int | None:
        """Offset donde empieza ``linea`` dentro de su página; ``None`` si no está o si se repite por el documento."""
        clave = _plegar(linea)[0]
        ini, fin = self.paginas[pagina]
        if len(clave) < 6 or self.plegado.count(clave) >= REPETIDA:
            return None
        mejor, p = None, self.plegado.find(clave, max(0, ini - 80), fin + 80)
        while p >= 0:
            offset, hasta = self.offsets[p], self.offsets[p + len(clave) - 1] + 1
            rango = self.fuente[hasta:hasta + 1].isalnum(), self._es_mencion(offset)
            if mejor is None or rango < mejor[0]:
                mejor = rango, offset
            p = self.plegado.find(clave, p + 1, fin + 80)
        return mejor[1] if mejor else None

    def _es_mencion(self, offset: int) -> int:
        """Cuánto parece nombrar el pie («ver [Figura 3] Esquemas…») en vez de serlo: un pie empieza su párrafo, su renglón o
        al menos una frase."""
        elemento, antes = self.elemento_en(offset), self.fuente[max(0, offset - 2):offset]
        if offset == 0 or antes.endswith("\n") or (elemento is not None and elemento.offset_inicio == offset):
            return 0
        return 1 if antes.rstrip().endswith((".", ":", ";")) else 3 if antes.endswith(("(", "[")) else 2

    def elemento_en(self, offset: int):
        i = bisect.bisect_right(self._fines, offset)
        return self.elementos[i] if i < len(self.elementos) and self.elementos[i].offset_inicio <= offset else None

    def final_de(self, pagina: int) -> int:
        fin = self.paginas[pagina][1]
        return self.offsets[min(max(fin - 1, 0), len(self.offsets) - 1)] + 1 if self.offsets else 0


def _de_pdf(ruta: Path, preparado: DocumentoPreparado, salida: Extraccion):
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(ruta))
    try:
        objetos = [objetos_de(pagina) for pagina in pdf]
        if not any(objetos):
            return
        fijas = plantilla(objetos)
        textos = [pagina.get_textpage() for pagina in pdf]
        texto = _TextoPDF(preparado, [t.get_text_range() for t in textos])
        paginas = []
        for n, propios in enumerate(objetos):
            if propios and textos[n].count_chars():  # sin capa de texto la página entera es un escaneo
                renglones = renglones_de(textos[n], _PIE.match)
                if cajas := figuras_de(propios, renglones, tuple(pdf[n].get_cropbox()), fijas):
                    paginas.append((n, cajas, renglones))
        encima = _pies_encima(paginas)
        for n, cajas, renglones in paginas:
            pagina = pdf[n]
            figuras: list[tuple[list[float], _Lugar | None]] = []
            for caja in map(list, cajas):
                lugar = _lugar_pdf(caja, _pies_de(caja, cajas, renglones, encima), textos[n], texto, n)
                gemela = next((f for f in figuras if lugar and lugar.pie and f[1] and f[1].pie == lugar.pie
                               and not encierran_texto([f[0], caja], renglones)), None)
                if gemela is not None:  # partes de una figura con un solo pie
                    gemela[0][:] = _union(gemela[0], caja)
                else:
                    figuras.append((caja, lugar))
            cubierto = 0
            lugares = [(caja, _con_rotulos(lugar, caja, textos[n], renglones, texto, n)) for caja, lugar in figuras if lugar]
            for caja, lugar in sorted(lugares, key=lambda x: (x[1].inicio, -x[1].fin)):
                if lugar.inicio < cubierto:  # sus rótulos ya los cubre la figura anterior: va justo después
                    lugar = _Lugar(cubierto, cubierto, lugar.ancla, lugar.pie)
                cubierto = lugar.fin
                yield _recorte(pagina, caja), lugar, None, n + 1
    finally:
        pdf.close()


def _union(a, b) -> list[float]:
    return [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]


def _distancia(caja, pie) -> float:
    return max(caja[1] - pie[3], pie[1] - caja[3])


def _misma_columna(a, b) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0])


def _con_figura(pie, cajas, arriba: bool, salvo=None, cerca=2 * _CERCA_PIE) -> bool:
    """Si el pie tiene en su columna una figura justo arriba, o justo debajo. Entre los dos puede haber una tabla corta."""
    return any(_misma_columna(c, pie) and -4 <= (c[1] - pie[3] if arriba else pie[1] - c[3]) <= cerca
               for c in cajas if salvo is None or tuple(c) != tuple(salvo))


def _pies_encima(paginas) -> bool:
    """Si este documento pone los pies encima de sus figuras. Solo lo dicen los pies que tienen figura de un único lado, y
    encima tiene que estar cerca: un renglón que empieza «La figura 3 muestra…» también parece un pie."""
    lados = [(_con_figura(r.caja, cajas, True), _con_figura(r.caja, cajas, False, cerca=_CERCA_PIE))
             for _, cajas, renglones in paginas for r in renglones if r.es_pie]
    return lados.count((False, True)) > lados.count((True, False))


def _pies_de(caja, cajas, renglones, encima: bool) -> list[tuple[tuple, bool]]:
    """Los pies que pueden ser de esta figura, del más probable al menos, y si están debajo. El que ya acompaña a otra figura,
    en otra columna o del lado en que este documento pone los pies, no es de esta."""
    salida = []
    for pie in (r.caja for r in renglones if r.es_pie):
        lejos, suya, debajo = _distancia(caja, pie), _misma_columna(caja, pie), pie[1] < caja[1]
        if not -4 <= lejos <= _CERCA_PIE:
            continue
        if suya:
            ajeno = debajo == encima and _con_figura(pie, cajas, not encima, caja)
        else:
            ajeno = _con_figura(pie, cajas, True, caja) or _con_figura(pie, cajas, False, caja)
        if not ajeno:
            salida.append(((not suya, lejos > _CERCA_PIE / 2, debajo == encima, lejos), pie, debajo))
    return [(pie, debajo) for _, pie, debajo in sorted(salida)]


def _lugar_pdf(caja, pies, hoja, texto: _TextoPDF, n: int) -> _Lugar | None:
    izq, inf, der, sup = caja

    def lineas(a, b, c, d):
        return [x for x in hoja.get_text_bounded(a, b, c, d).splitlines() if x.strip()] if d > b else []

    for pie, debajo in pies:
        # El renglón entero: la caja del pie puede traer solo «FIG. 1:» si después cambia la letra.
        renglon = lineas(pie[0] - 1, pie[1], 1e5, pie[3])
        for linea in [*renglon, " ".join(renglon)]:  # justificado, puede venir una palabra por línea
            offset = texto.buscar(linea, n) if _PIE.match(linea) else None
            elemento = texto.elemento_en(offset) if offset is not None else None
            if elemento is not None:
                punto = elemento.offset_inicio if debajo and offset - elemento.offset_inicio < 4 else elemento.offset_fin
                return _Lugar(punto, punto, elemento, texto.pie_en(elemento, offset))
    # Sin pie: el texto de su columna, primero el que la precede.
    for candidatas, antes in ((lineas(izq - 20, sup - 2, der + 20, sup + _CERCA_TEXTO)[::-1], True),
                              (lineas(izq - 20, inf - _CERCA_TEXTO, der + 20, inf + 2), False)):
        for linea in candidatas:
            offset = texto.buscar(linea, n)
            elemento = texto.elemento_en(offset) if offset is not None else None
            if elemento is None:
                continue
            if elemento.tipo == "titulo":  # la figura abre la sección
                return texto.lugar(elemento.offset_fin + 1) if antes else texto.lugar(max(0, elemento.offset_inicio - 1))
            punto = elemento.offset_fin if antes else elemento.offset_inicio
            return _Lugar(punto, punto, elemento)
    return texto.lugar(texto.final_de(n))


def _con_rotulos(lugar: _Lugar, caja, hoja, renglones, texto: _TextoPDF, n: int) -> _Lugar:
    """El lugar de una figura cubre los rótulos que ya se leen en ella («Sí», «No», los números de un eje): sueltos en el
    texto no dicen nada. Solo si van seguidos, cerca de su lugar, y no hay un párrafo entre ellos."""
    if any(r.corrido for r in renglones_en(renglones, caja)):
        return lugar
    todo, tramos, abierto = hoja.get_text_range(), [], None
    for i in range(min(len(todo), hoja.count_chars())):
        if todo[i].isspace():
            continue
        a, b, c, d = hoja.get_charbox(i)
        if caja[0] <= (a + c) / 2 <= caja[2] and caja[1] <= (b + d) / 2 <= caja[3]:
            if abierto is None:
                tramos.append(abierto := [i, i + 1])
            abierto[1] = i + 1
        else:
            abierto = None
    clave = max((_plegar(todo[a:b])[0] for a, b in tramos), key=len, default="")
    ini, fin = texto.paginas[n]
    p = texto.plegado.find(clave, max(0, ini - 80), fin + 80) if len(clave) >= 6 else -1
    if p < 0:
        return lugar
    desde, hasta = texto.offsets[p], texto.offsets[p + len(clave) - 1] + 1
    while desde and not (texto.fuente[desde - 1].isspace() or texto.fuente[desde - 1].isalnum()):
        desde -= 1  # el «¿» o el paréntesis pegado al primer rótulo, y lo mismo al final
    while hasta < len(texto.fuente) and not (texto.fuente[hasta].isspace() or texto.fuente[hasta].isalnum()):
        hasta += 1
    lejos = max(desde - lugar.fin, lugar.inicio - hasta) > 400
    if lejos or (lugar.pie and desde < lugar.pie[1] and lugar.pie[0] < hasta):
        return lugar
    return _Lugar(desde, hasta, lugar.ancla, lugar.pie)


def _recorte(pagina, caja):
    """La figura tal como se ve en la página, con lo que lleve encima (flechas, rótulos)."""
    x0, y0, x1, y1 = pagina.get_cropbox()
    giro = pagina.get_rotation()
    if giro:
        pagina.set_rotation(0)
    ancho, alto = caja[2] - caja[0], caja[3] - caja[1]
    escala = min(3.0, LADO_MAXIMO / max(ancho, alto))
    imagen = pagina.render(scale=escala, crop=(max(0, caja[0] - x0), max(0, caja[1] - y0), max(0, x1 - caja[2]), max(0, y1 - caja[3]))).to_pil()
    if giro:
        pagina.set_rotation(giro)
        imagen = imagen.rotate(-giro, expand=True)
    return imagen
