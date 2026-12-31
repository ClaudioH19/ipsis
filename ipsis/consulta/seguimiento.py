"""Memoria de la conversación: preguntas de seguimiento (ADR 0006 y 0019).

Cada pregunta se busca sola, y una de seguimiento casi no trae tema: «¿y si la
acepta?» no dice qué se acepta. Este módulo recuerda la conversación como una
sucesión de **temas**. Si la pregunta nueva es de seguimiento, se le suman las
palabras del tema en curso: «¿y si la acepta? proveedor rechaza orden». Es la
*pregunta interpretada*: el motor la busca junto con la propia, y lo que se
publica sigue siendo texto literal del documento.

Un tema guarda, siempre como raíces que existen en los documentos:

- su **núcleo**: los términos más específicos de la pregunta que lo abrió
  («viático diario»), que se heredan mientras el tema dure;
- los términos del **último seguimiento** («extranjero»), que se heredan en
  el turno siguiente y luego se pliegan (la compactación: lo de varios turnos
  atrás no se arrastra, el núcleo sí);
- la **unidad pedida** («¿cuántas horas…?»), que se hereda mientras el
  seguimiento no pregunte otra cosa: «¿y la II?» también quiere horas;
- el **vocabulario** de las fuentes que la persona abrió, para reconocer «¿y
  si la acepta?» como parte de él. No se hereda: solo ayuda a reconocer.

Un numeral reemplaza al anterior: «¿y la II?» deja atrás la «I».

Una pregunta es de seguimiento si la conversación tiene un tema y sus
términos de tema (los que existen en el corpus, sin las palabras genéricas
como «días» o «tiempo») cumplen:

- ninguno, y empieza con un marcador del idioma («¿y con 90?», «¿y cuántos
  días a la semana?») o tiene una sola palabra de contenido («¿por cuánto
  tiempo?»); una pregunta fuera de dominio («¿Cuál es la capital de
  Mongolia?») no hereda;
- con un marcador al comienzo, hasta tres, y a lo sumo uno fuera del
  vocabulario del tema («¿y la asignación?», «and how often is the agreement
  reviewed?»), que además aparezca en un documento que trate del tema: «¿y
  dónde queda la biblioteca?» no sigue hablando del viático;
- sin marcador, uno o dos, todos en el vocabulario del tema.

Ser de seguimiento no siempre suma palabras. Una pregunta que ya nombra el
núcleo («¿cuándo empieza la compra?»), o una sin marcador de más de cuatro
palabras, sigue el tema y se busca sola: se entiende sin ayuda.

Los marcadores son los ``seguimiento`` del paquete («y», «entonces», «and»,
«e»). Sin marcador no se relaja nada: «¿Qué es el teletrabajo?» después de
hablar de viáticos abre un tema nuevo.

Una pregunta con tema propio que no es del tema en curso:

- **retoma** un tema anterior si todos sus términos están en el vocabulario de
  ese tema («volviendo al viático, ¿y en el extranjero?» dos turnos después
  de hablar de la Mesa de Ayuda);
- si no, **abre un tema nuevo** y no hereda nada: un cambio de tema deliberado
  nunca arrastra el anterior, aunque empiece con «y».

Una pregunta sin tema en el corpus que no es de seguimiento («¿Cuál es la
capital de Mongolia?») no cambia el tema: el turno siguiente puede seguir
con el de antes.

La conversación la emite el servidor (``empezar``): un identificador opaco que
el cliente devuelve en la pregunta siguiente. Uno desconocido o vencido no
recupera nada y recibe otro. La memoria vive en el proceso: con varios workers,
cada uno recuerda lo suyo. Una conversación sin uso por ``vencimiento_s`` se
olvida, y hay un tope de ``max_sesiones``.
"""
from __future__ import annotations

import re
import threading
import time
from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass, field, replace
from secrets import token_urlsafe

VENCIMIENTO_S = 30 * 60
MAX_SESIONES = 1024
MAX_TEMAS_ANTERIORES = 4
RESPUESTAS_POR_TEMA = 3
MAX_NUCLEO = 3
MAX_PALABRAS_SIN_MARCADOR = 4  # «¿por cuánto tiempo?» no se sostiene sola; «¿desde cuándo se hace la compra?», sí


# Lo que numera un caso: «I» y «II», «3», «B». Dos no van juntos: «¿y la II?» deja atrás la «I».
_NUMERAL = re.compile(r"\d+|[a-z]|(?=[ivx])x{0,3}(?:ix|iv|v?i{0,3})")


@dataclass(frozen=True)
class Resolucion:
    pregunta: str  # la que se procesa (la interpretada, si es de seguimiento)
    seguimiento: bool = False
    heredado: str = ""  # las palabras que se sumaron
    # Qué hizo el turno con la conversación: «hereda» (sigue el tema), «retoma» (vuelve a
    # uno anterior), «tema_nuevo» o «sin_cambio» (sin tema en el corpus, o sin conversación).
    accion: str = "sin_cambio"
    tema: str = ""  # el núcleo del tema en curso, como lo escribió el usuario
    turno: int = 0  # permite asociar evidencia al turno que la produjo


@dataclass
class _Tema:
    nucleo: list[str]  # raíces de la pregunta que lo abrió
    ultimo: list[str] = field(default_factory=list)  # raíces propias del último seguimiento
    formas: dict[str, str] = field(default_factory=dict)  # raíz -> palabra como la escribió el usuario
    pedida: dict[str, str] = field(default_factory=dict)  # la unidad que se preguntó («horas»): raíz -> palabra
    respuestas: list[frozenset[str]] = field(default_factory=list)  # vocabulario de los últimos pasajes

    def vocabulario(self) -> set[str]:
        return set(self.nucleo) | set(self.ultimo) | set().union(*self.respuestas)


@dataclass
class _Conversacion:
    tema: _Tema | None = None
    anteriores: list[_Tema] = field(default_factory=list)  # el más reciente primero
    ultimo_uso: float = 0.0
    turno: int = 0
    # El último mensaje: cómo estaba la conversación antes, qué se preguntó (solo su huella) y qué fuentes se mostraron.
    previa: tuple[_Tema | None, list[_Tema]] | None = None
    preguntas: set[int] = field(default_factory=set)
    publicadas: set[str] = field(default_factory=set)


def _huella(pregunta: str) -> int:
    return hash(" ".join(pregunta.split()))


class MemoriaConversacion:
    def __init__(self, max_sesiones: int = MAX_SESIONES, vencimiento_s: float = VENCIMIENTO_S, reloj=time.monotonic) -> None:
        self.max_sesiones = max_sesiones
        self.vencimiento_s = vencimiento_s
        self._reloj = reloj
        self._sesiones: OrderedDict[str, _Conversacion] = OrderedDict()  # la menos usada primero
        self._candado = threading.Lock()
        self._turno = 0

    # --- ciclo de vida -------------------------------------------------------------------
    def _purgar(self, ahora: float) -> None:
        while self._sesiones:
            primera = next(iter(self._sesiones.values()))
            if ahora - primera.ultimo_uso < self.vencimiento_s and len(self._sesiones) <= self.max_sesiones:
                return
            self._sesiones.popitem(last=False)

    def _conversacion(self, id_sesion: str) -> _Conversacion:
        ahora = self._reloj()
        self._purgar(ahora)
        conversacion = self._sesiones.pop(id_sesion, None) or _Conversacion()
        conversacion.ultimo_uso = ahora
        self._sesiones[id_sesion] = conversacion
        self._purgar(ahora)
        return conversacion

    def olvidar(self, id_sesion: str) -> None:
        with self._candado:
            self._sesiones.pop(id_sesion, None)

    def __len__(self) -> int:
        with self._candado:
            self._purgar(self._reloj())
            return len(self._sesiones)

    # --- mensajes ------------------------------------------------------------------------
    def empezar(self, conversacion: str | None = None, mensaje: str = "") -> str:
        """Comienza un mensaje: la misma conversación si la emitió este proceso y sigue viva; si no, una nueva."""
        with self._candado:
            self._purgar(self._reloj())
            id_ = conversacion if conversacion in self._sesiones else token_urlsafe(24)
            actual = self._conversacion(id_)
            actual.previa = deepcopy((actual.tema, actual.anteriores))
            actual.preguntas, actual.publicadas = {_huella(mensaje)}, set()
            return id_

    def deshacer(self, id_sesion: str | None, pregunta: str | None = None) -> bool:
        """Deja la conversación como antes del último mensaje: falló, o la persona no quería lo heredado.

        Con ``pregunta``, solo si ese mensaje la traía."""
        with self._candado:
            actual = self._sesiones.get(id_sesion)
            if actual is None or actual.previa is None or (pregunta is not None and _huella(pregunta) not in actual.preguntas):
                return False
            (actual.tema, actual.anteriores), actual.previa = actual.previa, None
            actual.preguntas, actual.publicadas = set(), set()
            return True

    def anotar_fuentes(self, id_sesion: str | None, pregunta: str, fuentes) -> None:
        """Las fuentes que se mostraron para una pregunta del último mensaje: las únicas que se pueden abrir."""
        with self._candado:
            actual = self._sesiones.get(id_sesion)
            if actual is not None and _huella(pregunta) in actual.preguntas:
                actual.publicadas.update(fuentes)

    def se_mostro(self, id_sesion: str | None, fuente: str) -> bool:
        with self._candado:
            self._purgar(self._reloj())
            actual = self._sesiones.get(id_sesion)
            return actual is not None and fuente in actual.publicadas

    # --- turnos --------------------------------------------------------------------------
    def recordar_evidencia(self, id_sesion: str, raices: set[str], *, turno: int | None = None) -> None:
        """El vocabulario de una fuente de este tema: lo suma al tema en curso."""
        with self._candado:
            self._purgar(self._reloj())
            conversacion = self._sesiones.get(id_sesion)
            if conversacion is None or conversacion.tema is None:
                return
            if not raices or (turno is not None and turno != conversacion.turno):
                return  # una respuesta tardía no contamina otro turno o una sesión recreada
            respuestas = conversacion.tema.respuestas
            respuestas.append(frozenset(raices))
            del respuestas[:-RESPUESTAS_POR_TEMA]

    def resolver(self, pregunta: str, id_sesion: str, paquete, estadisticas, *, heredar: bool = True,
                 escrita: str | None = None, documentos_con=None) -> Resolucion:
        """La pregunta a procesar y, si es de seguimiento, lo que heredó. Actualiza
        el tema de la conversación para el turno siguiente.

        ``heredar=False``: la persona la quiere sola. ``escrita``: como la escribió, si ``pregunta`` ya viene corregida.
        ``documentos_con``: los documentos que contienen una raíz; sin ella, una palabra nueva se da por relacionada."""
        with self._candado:
            conversacion = self._conversacion(id_sesion)
            self._turno += 1
            conversacion.turno = self._turno
            conversacion.preguntas.add(_huella(escrita or pregunta))
            turno = conversacion.turno
            if paquete is None or estadisticas is None:
                return Resolucion(pregunta, turno=turno)
            copia = _Conversacion(*deepcopy((conversacion.tema, conversacion.anteriores)))
        # Consulta el índice: fuera del candado, para no frenar a las demás conversaciones.
        resolucion = _resolver(pregunta, copia, paquete, estadisticas, heredar, documentos_con)
        with self._candado:
            if conversacion.turno == turno:  # si entretanto llegó otro mensaje, manda ese
                conversacion.tema, conversacion.anteriores = copia.tema, copia.anteriores
        return replace(resolucion, turno=turno)


def _resolver(pregunta: str, conversacion: _Conversacion, paquete, estadisticas, heredar: bool = True,
              documentos_con=None) -> Resolucion:
    from ipsis.lenguaje.consultas import plano, terminos_de_contenido, terminos_genericos
    from ipsis.lenguaje.texto import terminos

    df = getattr(estadisticas, "df", {})
    solo_memoria = set(terminos(" ".join(getattr(paquete, "genericas_memoria", None) or []), paquete))
    propios = [t for t in terminos_de_contenido(pregunta, paquete, estadisticas) if t not in solo_memoria]
    genericos = terminos_genericos(paquete) | solo_memoria
    con_tema = [t for t in propios if df.get(t, 0) > 0 and t not in genericos]
    texto = plano(pregunta)
    marcadores = [plano(m) for m in getattr(paquete, "seguimiento", None) or []]
    # «volviendo al viático, ¿y en el extranjero?» también lleva marcador, aunque no al comienzo.
    empieza_con_marcador, *otras = [any(c == m or c.startswith(m + " ") for m in marcadores)
                                    for c in (texto, *map(plano, re.split(r"[¿?¡!,;:.]+", pregunta)))]
    con_marcador = empieza_con_marcador or any(otras)
    breve = len(texto.split()) <= MAX_PALABRAS_SIN_MARCADOR
    tema = conversacion.tema

    if tema is not None and heredar:
        if not con_tema:
            # Sin tema del corpus: «¿y con 90?» sigue el tema; «¿Cuál es la capital de
            # Mongolia?» no, y tampoco lo cambia.
            if (empieza_con_marcador and len(propios) <= 3) or (len(propios) <= 1 and breve):
                return _heredar(pregunta, tema, propios, paquete, estadisticas)
            return Resolucion(pregunta, tema=_texto_nucleo(tema))
        vocabulario = tema.vocabulario()
        en_tema = sum(t in vocabulario for t in con_tema)
        corta = len(propios) <= 2
        ajenos = [t for t in con_tema if t not in vocabulario]
        if (empieza_con_marcador and len(con_tema) <= 3 and len(ajenos) <= 1
                and all(_del_mismo_documento(t, tema, documentos_con) for t in ajenos)):
            return _heredar(pregunta, tema, propios, paquete, estadisticas)
        if len(con_tema) <= 2 and en_tema == len(con_tema) and corta:
            # «¿Cuándo empieza la compra?» ya nombra el tema: sigue en él y no necesita nada más.
            completa = not breve or any(t in tema.nucleo for t in con_tema)
            return _heredar(pregunta, tema, propios, paquete, estadisticas, sumar=not completa)
        for i, anterior in enumerate(conversacion.anteriores):
            if len(con_tema) <= 3 and all(t in anterior.vocabulario() for t in con_tema):
                # Retoma un tema anterior: vuelve a ser el tema en curso.
                conversacion.anteriores.pop(i)
                conversacion.anteriores.insert(0, tema)
                conversacion.tema = anterior
                return _heredar(pregunta, anterior, propios, paquete, estadisticas, retoma=True,
                                sumar=breve or con_marcador)
    if con_tema:
        # Tema nuevo: el anterior queda para poder retomarlo.
        if tema is not None:
            conversacion.anteriores.insert(0, tema)
            del conversacion.anteriores[MAX_TEMAS_ANTERIORES:]
        conversacion.tema = _abrir(pregunta, con_tema, paquete, estadisticas)
        return Resolucion(pregunta, accion="tema_nuevo", tema=_texto_nucleo(conversacion.tema))
    return Resolucion(pregunta)


def _del_mismo_documento(raiz: str, tema: _Tema, documentos_con) -> bool:
    """«¿Y en el extranjero?» sigue hablando del viático; «¿y dónde queda la biblioteca?», no: ningún documento trata las
    dos cosas. Trata del tema el que contiene más de la mitad de su núcleo («dura» sola está en todas partes)."""
    if documentos_con is None:
        return True
    del_nucleo = [documentos_con(t) for t in tema.nucleo]
    return any(2 * sum(d in docs for docs in del_nucleo) > len(del_nucleo) for d in documentos_con(raiz))


def _texto_nucleo(tema: _Tema) -> str:
    return " ".join(dict.fromkeys(tema.formas[t] for t in tema.nucleo if t in tema.formas))


def _formas(pregunta: str, raices: list[str], paquete, estadisticas) -> dict[str, str]:
    """La palabra que escribió la persona para cada raíz, en el orden de la pregunta: es lo que se muestra y se busca."""
    from ipsis.lenguaje.consultas import plano, sinonimos_presentes
    from ipsis.lenguaje.texto import terminos

    # «gym» no está en los documentos y «gimnasio» sí: la raíz es la de gimnasio, y la palabra sigue siendo la suya.
    sinonimos = sinonimos_presentes(pregunta, paquete, estadisticas)
    formas: dict[str, str] = {}
    for palabra in re.findall(r"[\w'’-]+", pregunta):
        propias = [*terminos(palabra, paquete), *(r for f in sinonimos.get(plano(palabra), ()) for r in terminos(f, paquete))]
        for r in propias:
            if r in raices and r not in formas:
                formas[r] = palabra
    return formas


def _abrir(pregunta: str, con_tema: list[str], paquete, estadisticas) -> _Tema:
    # El núcleo son los términos más específicos (mayor IDF) de la pregunta que lo abre.
    idf = getattr(estadisticas, "idf", None)
    nucleo = sorted(dict.fromkeys(con_tema), key=lambda t: -(idf(t) if callable(idf) else 0))[:MAX_NUCLEO]
    # Los términos fuera del núcleo sobreviven al primer seguimiento, igual
    # que los de cualquier otro turno. Compactar no debe perder contenido
    # de la pregunta inicial antes de que se use una sola vez.
    ultimo = [t for t in dict.fromkeys(con_tema) if t not in nucleo]
    return _Tema(nucleo=nucleo, ultimo=ultimo, formas=_formas(pregunta, nucleo + ultimo, paquete, estadisticas),
                 pedida=_unidades(pregunta, paquete, estadisticas))


def _unidades(pregunta: str, paquete, estadisticas) -> dict[str, str]:
    """Las unidades de tiempo de la pregunta («¿cuántas horas…?»): dicen qué dato se quiere, no de qué se habla."""
    from ipsis.lenguaje.texto import terminos

    nombres = " ".join(n for ns in (getattr(paquete, "unidades_tiempo", None) or {}).values() for n in ns)
    df = getattr(estadisticas, "df", {})
    unidades = {t for t in terminos(nombres, paquete) if df.get(t, 0) > 0}
    return {t: p for p in re.findall(r"\w+", pregunta) for t in terminos(p, paquete) if t in unidades}


def _pregunta_algo(pregunta: str, paquete) -> bool:
    """¿Trae su propia interrogativa? «¿Y la II?» no: pide lo mismo que la anterior, de otro caso."""
    from ipsis.lenguaje.consultas import plano

    texto = f" {plano(pregunta)} "
    return any(f" {i} " in texto for i in getattr(getattr(paquete, "varias_preguntas", None), "interrogativos", None) or [])


def _heredar(pregunta: str, tema: _Tema, propios: list[str], paquete, estadisticas, retoma: bool = False,
             sumar: bool = True) -> Resolucion:
    df = getattr(estadisticas, "df", {})
    numerales = [t for t in propios if _NUMERAL.fullmatch(t)]
    if numerales:
        nuevo = next((t for t in numerales if df.get(t, 0) > 0), None)
        tema.nucleo = list(dict.fromkeys(nuevo if _NUMERAL.fullmatch(t) else t for t in tema.nucleo
                                         if nuevo or not _NUMERAL.fullmatch(t)))
        tema.ultimo = [t for t in tema.ultimo if not _NUMERAL.fullmatch(t)]
    # El IDF decide qué guardar, no el orden lingüístico de la pregunta.
    vigentes = set(tema.nucleo + tema.ultimo)
    heredado = {t: f for t, f in tema.formas.items() if t in vigentes and t not in propios}
    if _pregunta_algo(pregunta, paquete):
        tema.pedida = _unidades(pregunta, paquete, estadisticas)
    elif heredado:
        heredado = {**tema.pedida, **heredado}
    # Compactación: lo propio de este turno pasa a ser «el último»; lo del anterior se pliega.
    nuevos = [t for t in propios if df.get(t, 0) > 0]
    tema.ultimo = [t for t in nuevos if t not in tema.nucleo]
    texto = " ".join(dict.fromkeys(heredado.values()))
    tema.formas.update(_formas(pregunta, nuevos, paquete, estadisticas))
    vigentes = set(tema.nucleo + tema.ultimo)
    tema.formas = {t: f for t, f in tema.formas.items() if t in vigentes}
    accion = "retoma" if retoma else "hereda"
    if not heredado or not sumar:
        return Resolucion(pregunta, accion=accion, tema=_texto_nucleo(tema))
    return Resolucion(f"{pregunta.rstrip()} {texto}", seguimiento=True, heredado=texto, accion=accion,
                      tema=_texto_nucleo(tema))


__all__ = ["MAX_SESIONES", "MemoriaConversacion", "Resolucion", "VENCIMIENTO_S"]
