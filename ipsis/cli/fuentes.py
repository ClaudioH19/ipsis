"""Las fuentes de una respuesta en la terminal (``ipsis chat`` e ``ipsis ask``).

Se leen como en el widget: una abierta, con su pasaje primero y su procedencia en una línea, y las demás por su nombre.
El texto es siempre un tramo literal de la fuente; las frases salen de plantillas fijas (ADR 0001). La primera se marca
«la más cercana», no como la respuesta (ADR 0010). No cambia qué se publica ni su orden.
"""
from __future__ import annotations

import re
import shutil
import sys
from dataclasses import dataclass, field

from ipsis.aplicacion.textos import Textos, plegar
from ipsis.recursos.mensajes import t

EXTRACTO = 500       # caracteres del pasaje, los mismos que muestra el widget
TABLA_ENTERA = 1600  # una tabla más larga muestra su encabezado y las filas que coincidieron
ANCHO_LECTURA = 92
ANCHO_MINIMO = 24
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")  # un documento no debe mover el cursor ni cambiar los colores

# Nombres públicos de ``POST /ask`` → los del contrato interno del motor.
_CAMPOS_API = {
    "doc_title": "doc_titulo", "section": "seccion", "text": "texto", "offset_start": "offset_inicio",
    "scope": "alcance", "match_start": "offset_coincidencia_inicio", "match_end": "offset_coincidencia_fin",
    "excerpt_start": "offset_extracto_inicio", "cases": "casos", "source_blocks": "bloques_fuente", "images": "imagenes",
    "matched_terms": "halladas", "missing_terms": "ausentes",
}
_FORMAS_API = {"variants": "variantes", "documents": "documentos", "clear": "clara", "neutral": "neutral"}

Trozo = tuple[str, str]  # (texto, estilo)


@dataclass
class Fuente:
    numero: int
    pagina: int
    nombre: str
    detalle: str
    procedencia: str
    documento: str
    datos: dict
    cercana: bool = False

    @property
    def clave(self) -> tuple:
        d = self.datos
        return d.get("doc_id") or self.documento, d.get("version"), d["offset_inicio"], len(d["texto"])


@dataclass
class Grupo:
    """Una pregunta del mensaje con sus fuentes; un mensaje normal tiene un solo grupo."""

    pregunta: str
    forma: str = "neutral"
    continuacion: str | None = None
    heredado: str = ""  # las palabras de preguntas anteriores que también se buscaron
    fuentes: list[Fuente] = field(default_factory=list)


# --- del contrato a las fuentes -------------------------------------------------------------
def _interno(fragmento: dict) -> dict:
    return {_CAMPOS_API.get(clave, clave): valor for clave, valor in fragmento.items()}


def _identidad(f: dict, forma: str) -> tuple[str, str, str, str]:
    """``(nombre, detalle, procedencia, documento)`` con las reglas del widget: el nombre es el caso que declara el
    documento o la sección propia, y no se repite en la procedencia."""
    documento = f.get("doc_titulo") or ""
    secciones = [s for s in re.split(r"\s*>\s*", f.get("seccion") or "") if s]
    encabezados = {" | ".join(c["text"] for c in b["rows"][0]["cells"] if c["text"])
                   for b in f.get("bloques_fuente") or [] if b.get("kind") == "table" and b.get("rows")}
    if secciones and secciones[-1] in encabezados:
        secciones.pop()  # ruta sintética de una tabla: sus columnas ya se leen en ella
    propia = secciones.pop() if secciones else documento
    contenedora = secciones[-1] if secciones else ""
    nombre = f.get("alcance") or propia
    lugar = propia if propia != nombre else contenedora
    procedencia = f"{lugar}, {documento}" if lugar and lugar != documento else documento
    detalle = documento if forma == "documentos" else propia if f.get("alcance") else contenedora or documento
    return nombre, detalle if detalle != nombre else "", procedencia, documento


class Pila:
    """Las fuentes que se han mostrado de una respuesta. Los números son del orden en que aparecieron y no cambian al
    pedir más, así que siempre abren la misma."""

    def __init__(self, contrato: dict, pregunta: str) -> None:
        self.grupos: list[Grupo] = []
        self.abierta: Fuente | None = None
        self.sin_buscar = list(contrato.get("preguntas_sin_buscar") or contrato.get("unsearched_questions") or [])
        partes = contrato.get("grupos_preguntas") or contrato.get("question_groups")
        for parte in partes or [contrato]:
            grupo = Grupo(parte.get("pregunta") or parte.get("question") or pregunta)
            grupo.heredado = parte.get("heredado") or parte.get("inherited") or ""
            self.grupos.append(grupo)
            self._sumar(grupo, parte, 0)
        self.abierta = next((g.fuentes[0] for g in self.grupos if g.fuentes), None)

    @property
    def fuentes(self) -> list[Fuente]:
        return [f for g in self.grupos for f in g.fuentes]

    @property
    def heredo(self) -> bool:
        return any(g.heredado for g in self.grupos)

    @property
    def varias(self) -> bool:
        return len(self.grupos) > 1

    def grupo_de(self, fuente: Fuente | None) -> Grupo | None:
        return next((g for g in self.grupos if any(f is fuente for f in g.fuentes)), None)

    def abrir(self, numero: int) -> Fuente | None:
        fuente = next((f for f in self.fuentes if f.numero == numero), None)
        if fuente is not None:
            self.abierta = fuente
        return fuente

    def agregar(self, contrato: dict, grupo: Grupo) -> list[Fuente]:
        """La página siguiente de un grupo: abre la primera fuente nueva y conserva las anteriores."""
        nuevas = self._sumar(grupo, contrato, 1 + max((f.pagina for f in grupo.fuentes), default=0))
        if nuevas:
            self.abierta = nuevas[0]
        return nuevas

    def _sumar(self, grupo: Grupo, contrato: dict, pagina: int) -> list[Fuente]:
        forma = contrato.get("forma_resultados") or _FORMAS_API.get(contrato.get("result_shape") or "", "neutral")
        if not pagina:
            grupo.forma = forma
        grupo.continuacion = contrato.get("continuation") if contrato.get("has_more") else None
        vistas, nuevas = {f.clave for f in grupo.fuentes}, []
        for crudo in contrato.get("fragmentos") or contrato.get("fragments") or []:
            datos = _interno(crudo)
            fuente = Fuente(len(self.fuentes) + 1, pagina, *_identidad(datos, grupo.forma), datos)
            if fuente.clave in vistas:
                continue
            vistas.add(fuente.clave)
            grupo.fuentes.append(fuente)
            nuevas.append(fuente)
        if not pagina and len(nuevas) > 1:
            nuevas[0].cercana = True
        return nuevas


def frase_de_resultados(pila: Pila, textos: Textos, turno: int = 0) -> str:
    if pila.varias:
        return textos.frase("results_multi", turno,
                            questions=textos["voice_count_questions"].format(n=len(pila.grupos)))
    grupo = pila.grupos[0]
    banco = {"variantes": "results_variants", "documentos": "results_documents"}.get(grupo.forma, "results")
    return textos.frase(banco, turno, n_docs=len({f.datos.get("doc_id") or f.documento for f in grupo.fuentes}))


# --- texto literal en líneas ----------------------------------------------------------------
def _tramos(texto: str, ancho: int | None) -> list[tuple[int, int]]:
    """Las líneas de ``texto`` como posiciones, cortadas en espacios para que quepan: nunca cambia una letra."""
    salida, posicion = [], 0
    for linea in texto.split("\n"):
        inicio, fin = posicion, posicion + len(linea)
        posicion = fin + 1
        while ancho and fin - inicio > ancho:
            corte = texto.rfind(" ", inicio + 1, inicio + ancho + 1)
            corte = corte if corte > inicio else inicio + ancho
            salida.append((inicio, corte))
            inicio = corte + (texto[corte:corte + 1] == " ")
        salida.append((inicio, fin))
    return salida


def _en_lineas(trozos: list[Trozo], ancho: int | None, sangria: str) -> list[list[Trozo]]:
    """Los trozos seguidos, cortados para que quepan en ``ancho``; las líneas siguientes empiezan con ``sangria``."""
    texto, salida = "".join(contenido for contenido, _ in trozos), []
    for i, (a, b) in enumerate(_tramos(texto, ancho)):
        linea, posicion = [(sangria, "")] if i else [], 0
        for contenido, estilo in trozos:
            parte = contenido[max(0, a - posicion):max(0, b - posicion)]
            linea += [(parte, estilo)] if parte else []
            posicion += len(contenido)
        salida.append(linea)
    return salida


def lineas_frase(texto: str, ancho: int | None = None, estilo: str = "frase") -> list[list[Trozo]]:
    """Una frase del asistente, con la sangría de la respuesta."""
    return [[("  ", ""), *linea] if linea else [] for linea in
            _en_lineas([(texto, estilo)], max(ANCHO_MINIMO, ancho - 2) if ancho else None, "")]


def _formas(hallada: dict) -> list[str]:
    return hallada.get("formas") or hallada.get("forms") or []


def _claves(f: dict, pregunta: str) -> frozenset[str]:
    """Las palabras que se resaltan: las que hicieron coincidir la fuente o, si el motor no las dio, las de la pregunta."""
    if f.get("halladas") is None:
        return frozenset(p for p in re.findall(r"\w+", plegar(pregunta)) if len(p) > 3)
    return frozenset(plegar(forma) for h in f["halladas"] for forma in _formas(h))


def _por_que(f: dict, textos: Textos) -> str:
    """En qué coincide la fuente y qué no menciona, en un renglón (ADR 0021)."""
    partes = (("result_matches", [_formas(h)[0] for h in f.get("halladas") or []]), ("result_missing", f.get("ausentes") or []))
    return " · ".join(textos[clave].format(terms=", ".join(dict.fromkeys(palabras))) for clave, palabras in partes if palabras)


def _resaltar(texto: str, claves: frozenset[str], estilo: str = "pasaje", nombre: tuple[int, int] = (0, 0)) -> list[Trozo]:
    """Esas palabras y las de ``nombre``, en negrita, tal como aparecen en el texto."""
    partes, posicion = [], 0
    for m in re.finditer(r"\w+", plegar(texto)) if claves or nombre[1] > 0 else ():
        if m.group() not in claves and not nombre[0] <= m.start() < nombre[1]:
            continue
        partes += [(texto[posicion:m.start()], estilo), (texto[m.start():m.end()], "clave")]
        posicion = m.end()
    return [p for p in [*partes, (texto[posicion:], estilo)] if p[0]]


def _lineas_texto(texto: str, ancho: int | None, claves: frozenset[str] = frozenset(),
                  nombre: tuple[int, int] = (0, 0)) -> list[list[Trozo]]:
    lineas: list[list[Trozo]] = []
    for a, b in _tramos(texto, ancho):
        if texto[a:b].strip():
            lineas.append(_resaltar(texto[a:b], claves, nombre=(nombre[0] - a, nombre[1] - a)))
        elif lineas and lineas[-1]:
            lineas.append([])  # un solo renglón en blanco entre párrafos
    while lineas and not lineas[-1]:
        lineas.pop()
    return lineas


def _limpio(texto: str) -> str:
    return " ".join(texto.split())


def _lineas_tabla(filas: list[dict], ancho: int | None, claves: frozenset[str] = frozenset(),
                  vacios: bool = True) -> list[list[Trozo]]:
    """Una tabla del documento: un registro solo se lee «campo  valor»; varias filas, en columnas si caben."""
    encabezado = next((f for f in filas if f.get("header")), None)
    datos = [f for f in filas if not f.get("header")]
    nombres = {c["column"]: _limpio(c["text"]) for c in encabezado["cells"]} if encabezado else {}
    celdas = [{c["column"]: _limpio(c["text"]) for c in f["cells"]} for f in datos]
    if not celdas:
        return [[(" | ".join(nombres.values()), "campo")]]
    columnas = sorted(set(nombres) | {k for fila in celdas for k in fila})
    medidas = {k: max(len(v) for v in [nombres.get(k, ""), *(fila.get(k, "") for fila in celdas)]) for k in columnas}
    if len(celdas) > 1 or not nombres:
        if ancho is None or sum(medidas.values()) + 3 * (len(columnas) - 1) <= ancho:
            def fila(valores: dict) -> str:
                return "   ".join(valores.get(k, "").ljust(medidas[k]) for k in columnas).rstrip()

            return ([[(fila(nombres), "campo")]] if nombres else []) + [_resaltar(fila(v), claves) for v in celdas]
    salida: list[list[Trozo]] = []
    margen = min(max((len(n) for n in nombres.values()), default=0), 28)
    for i, valores in enumerate(celdas):
        if i:
            salida.append([])
        for k in columnas:
            valor, nombre = valores.get(k, ""), nombres.get(k, "")
            if not valor and not vacios:
                continue
            tramos = _tramos(valor, max(ANCHO_MINIMO, ancho - margen - 2) if ancho else None)
            for j, (a, b) in enumerate(tramos):
                rotulo = (nombre if not j else "").ljust(margen)
                salida.append([(rotulo + "  " if nombres else "", "campo"), *_resaltar(valor[a:b], claves)])
    return salida


def _tablas(f: dict) -> list[dict]:
    return [b for b in f.get("bloques_fuente") or [] if b.get("kind") == "table"]


def _coincidencia(f: dict) -> tuple[int, int]:
    """Desde dónde y hasta dónde coincide la fuente publicada, en posiciones del documento."""
    base, final = f["offset_inicio"], f["offset_inicio"] + len(f["texto"])
    desde = max(base, f.get("offset_coincidencia_inicio") or base)
    hasta = min(final, f.get("offset_coincidencia_fin") or final)
    return (desde, hasta) if desde < hasta else (base, final)


def _desde_donde_coincidio(f: dict) -> int:
    """Dónde empieza lo que se ve: en el trozo que hizo coincidir la búsqueda o, si la coincidencia cabe entera, en su comienzo."""
    desde, hasta = _coincidencia(f)
    extracto = f.get("offset_extracto_inicio")
    return extracto if hasta - desde > EXTRACTO and extracto is not None and desde < extracto < hasta else desde


def tramo_mostrado(fuente: Fuente) -> tuple[int, int]:
    """Qué parte del documento se ve en la fuente abierta, como en el widget. Una tabla no se corta a lo ancho: si empieza
    en ella, se ve con sus columnas; si la alcanza, se ve hasta su final."""
    f = fuente.datos
    casos = f.get("casos") or []
    if casos and casos[0].get("excerpt_end"):
        return casos[0]["offset_start"], casos[-1]["excerpt_end"]
    hasta, trozo = _coincidencia(f)[1], _desde_donde_coincidio(f)
    inicio, fin = trozo, min(hasta, trozo + EXTRACTO)
    for tabla in _tablas(f):
        if tabla["offset_start"] <= trozo < tabla["offset_end"]:
            inicio = tabla["offset_start"]
        if tabla["offset_start"] < fin < tabla["offset_end"]:
            return inicio, tabla["offset_end"]
    if fin < hasta:  # no deja una palabra a medias
        texto, base = f["texto"], f["offset_inicio"]
        fin = max(fin - 40, base + texto.rfind(" ", 0, fin - base + 1)) if texto[fin - base] != " " else fin
    return inicio, fin


def _filas_mostradas(tabla: dict, trozo: int) -> list[dict]:
    """De una tabla larga, los nombres de sus columnas y las filas desde la que coincidió; el resto está en el contexto."""
    if len(tabla["text"]) <= TABLA_ENTERA:
        return tabla["rows"]
    filas, letras = [], 0
    for fila in tabla["rows"]:
        if fila.get("header"):
            filas.append(fila)
        elif fila["cells"] and fila["cells"][-1]["offset_end"] > trozo and letras <= EXTRACTO:
            filas.append(fila)
            letras += fila["cells"][-1]["offset_end"] - fila["cells"][0]["offset_start"] + 1
    return filas


def _por_casos(casos: list[dict], inicio: int, fin: int, hasta: int) -> list[tuple[int, int, tuple[int, int], bool]]:
    """``(desde, hasta, nombre, sigue)`` de cada párrafo: uno por caso y lo que se ve antes del primero. Si no caben todos, el
    motor ya dijo hasta dónde mostrar cada uno."""
    if casos[0].get("excerpt_end"):
        return [(c["offset_start"], c["excerpt_end"], (c["name_start"], c["name_end"]), c["excerpt_end"] < c["offset_end"])
                for c in casos]
    nombres = {c["offset_start"]: (c["name_start"], c["name_end"]) for c in casos if inicio <= c["offset_start"] < fin}
    cortes = sorted({inicio, *nombres})
    return [(a, b, nombres.get(a, (0, 0)), b == fin < hasta) for a, b in zip(cortes, [*cortes[1:], fin])]


def lineas_pasaje(fuente: Fuente, ancho: int | None, pregunta: str = "") -> list[list[Trozo]]:
    """El extracto literal de la fuente, con sus tablas en columnas."""
    f, texto, base = fuente.datos, fuente.datos["texto"], fuente.datos["offset_inicio"]
    claves = _claves(f, pregunta)
    (desde, hasta), trozo, (inicio, fin) = _coincidencia(f), _desde_donde_coincidio(f), tramo_mostrado(fuente)
    tablas = [t for t in _tablas(f) if inicio <= t["offset_start"] and t["offset_end"] <= fin]
    lineas: list[list[Trozo]] = []
    posicion, recortada = inicio, False

    def agregar(parte: list[list[Trozo]]) -> None:
        if parte:
            lineas.extend([[], *parte] if lineas else parte)

    if f.get("casos") and not tablas:
        for a, b, nombre, sigue in _por_casos(f["casos"], inicio, fin, hasta):
            parte = texto[a - base:b - base]
            a, parte = a + len(parte) - len(parte.lstrip()), parte.strip()
            antes = "… " if not lineas and a > desde else ""
            final = (" …" if parte.endswith(".") else "…") if sigue else ""
            lugar = len(antes) - a
            agregar(_lineas_texto(antes + parte + final, ancho, claves, (nombre[0] + lugar, nombre[1] + lugar)))
        return lineas
    for tabla in tablas:
        antes = texto[posicion - base:tabla["offset_start"] - base].strip()
        agregar(_lineas_texto(("… " if antes and posicion == inicio > desde else "") + antes, ancho, claves))
        filas = _filas_mostradas(tabla, trozo)
        recortada = recortada or len(filas) < len(tabla["rows"])
        agregar(_lineas_tabla(filas, ancho, claves, vacios=False))
        posicion = tabla["offset_end"]
    resto = texto[posicion - base:fin - base].strip()
    if tablas and not resto:
        return lineas + [[("…", "tenue")]] if recortada or fin < hasta else lineas
    if recortada or fin < hasta:
        resto += " …" if resto.endswith(".") else "…"
    agregar(_lineas_texto(("… " if not tablas and inicio > desde else "") + resto, ancho, claves))
    return lineas


# --- la respuesta ---------------------------------------------------------------------------
def _lineas_fuente(fuente: Fuente, abierta: bool, textos: Textos, ancho: int | None, pregunta: str, margen: int,
                   detalle: bool, imagenes: bool) -> list[list[Trozo]]:
    titulo: list[Trozo] = [(fuente.nombre, "abierta" if abierta else "otra")]
    if detalle and fuente.detalle:
        titulo.append((f" · {fuente.detalle}", "tenue"))
    if fuente.cercana:
        titulo.append((f" · {textos['result_closest']}", "tenue"))
    sangria = " " * (margen + 4)
    util = max(ANCHO_MINIMO, ancho - len(sangria)) if ancho else None
    lineas = _en_lineas(titulo, util, sangria)
    lineas[0].insert(0, (f"  {fuente.numero:<{margen}}  ", "numero"))
    if not abierta:
        return lineas
    por_que = _por_que(fuente.datos, textos)
    if por_que:
        lineas += [[(sangria, ""), *linea] for linea in _en_lineas([(por_que, "tenue")], util, "")]
    lineas += [[(sangria, ""), *linea] if linea else [] for linea in lineas_pasaje(fuente, util, pregunta)]
    lineas += [[(sangria, ""), *linea] for linea in _en_lineas([(fuente.procedencia, "origen")], util, "")]
    cuantas = len(fuente.datos.get("imagenes") or []) if imagenes else 0
    if cuantas:
        lineas.append([(sangria, ""), (t("sources.image" if cuantas == 1 else "sources.images", n=cuantas), "tenue")])
    return lineas


def lineas_grupo(pila: Pila, grupo: Grupo, textos: Textos, ancho: int | None = None, *, todas: bool = False,
                 imagenes: bool = False) -> list[list[Trozo]]:
    """Las fuentes de la página que se está leyendo de ese grupo: una abierta y las demás por su nombre."""
    abierta = pila.abierta if any(f is pila.abierta for f in grupo.fuentes) else grupo.fuentes[0]
    pagina = [f for f in grupo.fuentes if f.pagina == abierta.pagina]
    nombres = [f.nombre for f in pagina]
    margen = len(str(max(f.numero for f in pagina)))
    lineas: list[list[Trozo]] = []
    for i, fuente in enumerate(pagina):
        completa = todas or fuente is abierta
        if i and (completa or todas or pagina[i - 1] is abierta):
            lineas.append([])
        detalle = grupo.forma == "documentos" or nombres.count(fuente.nombre) > 1
        lineas += _lineas_fuente(fuente, completa, textos, ancho, grupo.pregunta, margen, detalle, imagenes)
    return lineas


def lineas_respuesta(pila: Pila, textos: Textos, ancho: int | None = None, *, turno: int = 0, todas: bool = False,
                     imagenes: bool = False) -> list[list[Trozo]]:
    lineas = lineas_frase(frase_de_resultados(pila, textos, turno), ancho)
    for i, grupo in enumerate(pila.grupos, start=1):
        if pila.varias:
            rotulo = textos["multi_question_n"].format(n=i, total=len(pila.grupos))
            util = max(ANCHO_MINIMO, ancho - 2) if ancho else None
            lineas += [[], *([("  ", ""), *linea] for linea in
                             _en_lineas([(f"{rotulo}: ", "tenue"), (grupo.pregunta, "frase")], util, ""))]
        if grupo.heredado:  # lo que se sumó de preguntas anteriores siempre se ve
            lineas += lineas_frase(f"{textos['inherited']} {grupo.heredado}", ancho, "tenue")
        lineas.append([])
        if grupo.fuentes:
            lineas += lineas_grupo(pila, grupo, textos, ancho, todas=todas, imagenes=imagenes)
        else:
            lineas += lineas_frase(textos["multi_group_empty"], ancho, "tenue")
    if pila.sin_buscar:
        aviso = textos["multi_unsearched"].format(n=len(pila.grupos))
        lineas += [[], *lineas_frase(aviso, ancho, "tenue")]
        for pregunta in pila.sin_buscar:
            lineas += lineas_frase(f"- {pregunta}", ancho, "otra")
    return lineas


def lineas_contexto(tramo: dict, documento: str, pasaje: tuple[int, int], textos: Textos,
                    ancho: int | None = None) -> list[list[Trozo]]:
    """Una sección del documento, entera y literal, con el pasaje de la fuente marcado al margen (ADR 0015)."""
    base, texto = tramo["offset_inicio"], tramo["texto"]
    util = max(ANCHO_MINIMO, ancho - 4) if ancho else None
    comienzo = [_limpio(linea) for linea in texto.split("\n") if linea.strip()][:3]  # los títulos que ya trae el texto
    titulo = ", ".join(n for n in dict.fromkeys((tramo["seccion"], documento)) if n not in comienzo)
    lineas = [*lineas_frase(titulo, ancho, "abierta"), []] if titulo else []

    def margen(a: int, b: int) -> Trozo:
        return ("  │ " if a < pasaje[1] and pasaje[0] < b else "    ", "origen")

    def parrafos(a: int, b: int) -> None:
        for x, y in _tramos(texto[a:b], util):
            if texto[a + x:a + y].strip():
                lineas.append([margen(base + a + x, base + a + y), (texto[a + x:a + y], "pasaje")])
            elif lineas and lineas[-1]:
                lineas.append([])

    posicion = 0
    for bloque in tramo.get("bloques") or []:
        if bloque.get("kind") != "table":
            continue
        a, b = bloque["offset_start"] - base, bloque["offset_end"] - base
        parrafos(posicion, a)
        lineas += [[margen(base + a, base + b), *l] if l else [] for l in _lineas_tabla(bloque["rows"], util)]
        posicion = b
    parrafos(posicion, len(texto))
    while lineas and not lineas[-1]:
        lineas.pop()
    vecinos = [textos["reader_previous"].format(title=tramo["anterior"]["seccion"]) if tramo.get("anterior")
               else textos["reader_start"],
               textos["reader_next"].format(title=tramo["siguiente"]["seccion"]) if tramo.get("siguiente")
               else textos["reader_end"]]
    return [*lineas, [], *lineas_frase(f"↑ {vecinos[0]}", ancho, "tenue"), *lineas_frase(f"↓ {vecinos[1]}", ancho, "tenue")]


def lineas_pistas(pistas: list[str], ancho: int | None = None) -> list[list[Trozo]]:
    """Las ayudas en una línea, o en las que hagan falta, sin partir ninguna."""
    lineas: list[str] = []
    for pista in pistas:
        if lineas and (not ancho or len(lineas[-1]) + len(pista) + 3 <= ancho):
            lineas[-1] += f" · {pista}"
        else:
            lineas.append(f"  {pista}")
    return [[(linea, "tenue")] for linea in lineas]


# --- salida ---------------------------------------------------------------------------------
ESTILOS = {"frase": "bold", "numero": "cyan", "abierta": "bold cyan", "otra": "", "pasaje": "", "clave": "bold",
           "campo": "dim", "origen": "cyan", "tenue": "dim", "": ""}


def ancho_de_lectura() -> int | None:
    """Columnas útiles de la terminal; ``None`` si la salida no es una terminal (no se corta ninguna línea)."""
    if not sys.stdout.isatty():
        return None
    return max(ANCHO_MINIMO + 8, min(ANCHO_LECTURA, shutil.get_terminal_size((100, 24)).columns - 2))


def pintar(lineas: list[list[Trozo]]) -> None:
    """Imprime las líneas; con color solo en una terminal. ``Text`` no interpreta marcas del documento."""
    if not sys.stdout.isatty():
        for linea in lineas:
            print(_CONTROL.sub("", "".join(texto for texto, _ in linea)).rstrip())
        return
    from rich.console import Console
    from rich.text import Text

    consola = Console(highlight=False)
    for linea in lineas:
        salida = Text()
        for texto, estilo in linea:
            salida.append(_CONTROL.sub("", texto), style=ESTILOS[estilo])
        consola.print(salida, soft_wrap=True)


__all__ = ["Fuente", "Grupo", "Pila", "ancho_de_lectura", "frase_de_resultados", "lineas_contexto", "lineas_frase",
           "lineas_grupo", "lineas_pasaje", "lineas_pistas", "lineas_respuesta", "pintar",
           "tramo_mostrado"]
