"""Descubre el esquema de cualquier fuente con tablas mirando solo sus nombres y sus valores (ADR 0018).

Da igual de dónde vengan las tablas (una planilla, un JSON, una base de datos): aquí llegan como ``Tabla`` y salen con su
clave, la columna que nombra cada registro y las relaciones entre ellas. Lo que la fuente declara manda; lo demás se deduce
y solo se acepta si el nombre y los valores calzan. No hay listas de tablas ni de campos por configurar.

``componer`` escribe cada registro con esas relaciones resueltas: donde la fuente guarda «ArtistId: 133» se lee
«Artist: Metallica». Todo valor sigue siendo un texto literal de la fuente y conserva de qué celda salió."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from ipsis.lenguaje.texto import sin_acentos

# Un registro puede llevar la lista de lo que cuelga de él («Album: …; …»), pero solo entera: si algún registro tiene más
# que esto, la lista se omite en toda la tabla, porque una lista cortada se leería como completa.
MAX_HIJOS = 30
MAX_CARACTERES_LISTA = 1500
MAX_CAMPOS_AJENOS = 12
UNA_POR_FILA = .9

_CODIGO = frozenset("id code no num number key cod codigo clave numero pk fk ref isbn sku uuid guid".split())
_CANTIDAD = frozenset("cantidad total count quantity qty stock quantidade monto amount valor precio price preco promedio "
                      "average suma sum maximo minimo max min percent porcentaje".split())
_FECHA = re.compile(r"\d{4}-\d\d?-\d\d?(?:[T ].*)?|\d\d?[/.-]\d\d?[/.-]\d{2,4}(?: .*)?|\d\d?:\d\d(?::\d\d.*)?")
_ENTERO = re.compile(r"-?(?:0|[1-9]\d{0,17})")
_DECIMAL = re.compile(r"-?(?:\d+[.,]\d+|0\d+)(?:e[+-]?\d+)?", re.IGNORECASE)

# Nombres de columna que no se publican (es, en, pt). Los secretos, nunca; los datos personales, solo en tablas de personas
# que vienen de una base de datos: ahí nadie eligió columna por columna qué mostrar, como sí ocurre en una planilla.
_SECRETO = frozenset("password passwd pwd pass passphrase contrasena contrasenia senha secret secreto segredo token salt "
                     "apikey cvv cvc pin otp credential credencial privatekey".split())
_SECRETO_JUNTO = ("password", "passwd", "contrasena", "passphrase", "apikey", "privatekey", "accesstoken", "secretkey",
                  "passwordhash", "refreshtoken")
_PERSONAL = frozenset("email mail correo phone telephone telefono telefone celular movil mobile cell fax address direccion "
                      "domicilio endereco street calle rua rut run dni cpf ssn nif curp passport pasaporte passaporte "
                      "birth birthday birthdate dob nacimiento nascimento salary sueldo salario wage iban card tarjeta "
                      "cartao postal zip zipcode postalcode latitude longitude".split())
_DE_PERSONA = frozenset("user customer client employee student patient person people member contact subscriber guest "
                        "usuario cliente empleado funcionario alumno estudiante aluno estudante paciente persona pessoa "
                        "socio miembro contacto contato trabajador apoderado profesor docente teacher staff".split())
_NOMBRE_PILA = frozenset("first firstname fname given forename nombre nombres nome pila".split())
_NOMBRE = _NOMBRE_PILA | frozenset("name names title titulo titulos descripcion description descricao label etiqueta producto "
                             "product articulo item asunto subject tema".split())
_APELLIDO = frozenset("last lastname lname surname family apellido apellidos sobrenome paterno materno".split())


@dataclass(eq=False)
class Relacion:
    """``columnas`` de una tabla apuntan a ``columnas_destino`` de otra. Si la fuente ya trae la fila de destino (los
    objetos anidados de un JSON) va en ``filas_destino``, sin columnas."""
    columnas: tuple[int, ...]
    destino: "Tabla"
    columnas_destino: tuple[int, ...] = ()
    declarada: bool = True
    filas_destino: list[int | None] | None = None


@dataclass(eq=False)
class Tabla:
    """Una tabla de cualquier fuente. Cada celda es ``{"text", "locator", …}``; ``fila`` es su número en la fuente."""
    grupo: str
    nombre: str
    encabezados: list[dict]
    filas: list[tuple[int, list[dict]]]
    fila_encabezado: int = 0
    encabezado_declarado: bool = False
    clave_declarada: tuple[int, ...] | None = None
    relaciones: list[Relacion] = field(default_factory=list)
    de_base: bool = False                       # viene de una base de datos: se cuidan los datos personales
    origen: str = ""                            # el documento, para nombrar valores que vienen de otro
    secciones: dict[int, str] = field(default_factory=dict)  # fila → título intermedio que la encabeza
    omitidas: dict[int, str] = field(default_factory=dict)   # columna → «secreto», «personal» o «excluida»
    # Lo que se descubre:
    clave: int | None = None
    etiqueta: tuple[int, ...] = ()
    nombres: list[str] = field(default_factory=list)  # si no hay etiqueta, cómo se nombra cada fila por lo que relaciona

    def texto(self, fila: int, columna: int) -> str:
        celdas = self.filas[fila][1]
        return celdas[columna]["text"] if columna < len(celdas) else ""

    def titulo_columna(self, columna: int) -> str:
        return self.encabezados[columna]["text"] if columna < len(self.encabezados) else ""


def _singular(palabra: str) -> str:
    for final, cambio in (("ies", "y"), ("sses", "ss"), ("ses", "s"), ("xes", "x"), ("ches", "ch"), ("shes", "sh"),
                          ("iones", "ion"), ("ciones", "cion"), ("ores", "or"), ("ades", "ad")):
        if palabra.endswith(final) and len(palabra) > len(final) + 1:
            return palabra[:-len(final)] + cambio
    return (palabra[:-1] if palabra.endswith("s") and not palabra.endswith(("ss", "us", "is")) and len(palabra) > 3
            else palabra)


def separar_nombre(nombre: str) -> str:
    """``ArtistId`` → ``Artist Id``; ``dept_name`` → ``dept name``."""
    nombre = re.sub(r"(?<=[a-z0-9áéíóúñ])(?=[A-ZÁÉÍÓÚÑ])|(?<=[A-Z])(?=[A-Z][a-z])", " ", nombre)
    return " ".join(re.split(r"[\s_./\\-]+", nombre)).strip()


@lru_cache(maxsize=8192)
def palabras(nombre: str) -> tuple[str, ...]:
    return tuple(_singular(p) for p in re.split(r"[^a-z0-9]+", sin_acentos(separar_nombre(nombre)).lower()) if p)


def _valor(texto: str):
    texto = texto.strip()
    return int(texto) if _ENTERO.fullmatch(texto) else texto.casefold()


class _Columna:
    """Perfil de una columna: qué valores tiene, si se repiten y de qué clase son."""

    def __init__(self, tabla: Tabla, indice: int):
        self.tabla, self.indice, self.nombre = tabla, indice, tabla.titulo_columna(indice)
        self.palabras = palabras(self.nombre)
        valores = [_valor(v) for f in range(len(tabla.filas)) if (v := tabla.texto(f, indice)).strip()]
        self.filas, self.valores = len(tabla.filas), set(valores)
        self.vacias = self.filas - len(valores)
        self.unica = bool(valores) and len(self.valores) == len(valores) and not self.vacias
        muestra = [v for v in self.valores if isinstance(v, str)][:200]
        enteros = len(self.valores) - sum(isinstance(v, str) for v in self.valores)
        self.fecha = bool(muestra) and sum(bool(_FECHA.fullmatch(v)) for v in muestra) >= .8 * len(muestra)
        if not self.valores:
            self.clase = ""
        elif enteros >= .9 * len(self.valores):
            self.clase = "entero"
        elif muestra and sum(bool(_DECIMAL.fullmatch(v)) for v in muestra) >= .8 * len(muestra) and not any(
                v.startswith("0") and v.isdigit() for v in muestra):
            self.clase = "decimal"
        else:
            self.clase = "texto" if len(self.valores) - enteros >= .9 * len(self.valores) else "mixta"

    @property
    def es_codigo(self) -> bool:
        ultima = self.palabras[-1] if self.palabras else ""
        return ultima in _CODIGO or (ultima.endswith("id") and len(ultima) > 2) or self.palabras[:1] == ("id",)

    @property
    def nucleo(self) -> set[str]:
        return {p for p in self.palabras if p not in _CODIGO}


def _junto(partes) -> str:
    return "".join(partes)


def _descubrir_clave(tabla: Tabla, columnas: list[_Columna], otras: list[tuple[str, ...]]) -> int | None:
    """La columna que identifica cada fila: sin vacíos ni repetidos, y que se llama como un código o como la tabla; si no
    hay ninguna así, vale la primera."""
    if tabla.clave_declarada:
        return tabla.clave_declarada[0] if len(tabla.clave_declarada) == 1 else None
    propia = palabras(tabla.nombre)

    def puntos(c: _Columna) -> float:
        codigo = c.es_codigo
        de_la_tabla = bool(set(c.palabras) & set(propia)) or bool(propia) and _junto(propia) in _junto(c.palabras)
        ajena = codigo and any(c.nucleo and c.nucleo == set(o) for o in otras if o != propia)
        return (2 * codigo + (codigo and de_la_tabla) + 2 * (c.indice == 0)
                + .5 * (c.clase == "entero" and (codigo or c.indice == 0)) - .1 * c.indice - 1.5 * ajena)

    candidatas = [c for c in columnas if c.unica and c.clase != "decimal" and not c.fecha and puntos(c) >= 1.4]
    return max(candidatas, key=puntos).indice if candidatas else None


def _descubrir_etiqueta(tabla: Tabla, columnas: list[_Columna], relacionadas: set[int]) -> tuple[int, ...]:
    """Cómo se nombra una fila: la primera columna de texto casi sin repetidos. Si es el nombre o el apellido de una
    persona, las dos; si no hay ninguna, dos seguidas que juntas la distingan."""
    candidatas = [c for c in columnas if c.clase in ("texto", "mixta") and not c.fecha and c.indice not in relacionadas
                  and c.indice not in tabla.omitidas and sum(map(len, map(str, c.valores))) / len(c.valores) < 80]
    legibles = [c for c in candidatas if c.indice != tabla.clave or not c.es_codigo]
    if not legibles:
        return (tabla.clave,) if tabla.clave is not None and columnas[tabla.clave].clase == "texto" else ()
    pilas = [c for c in legibles if set(c.palabras) & _NOMBRE_PILA]
    apellidos = [c for c in legibles if set(c.palabras) & _APELLIDO]
    if pilas and apellidos:
        return (pilas[0].indice, *(c.indice for c in apellidos[:2]))
    for c in legibles[:4]:
        if len(c.valores) >= .9 * max(1, c.filas - c.vacias) and c.vacias <= .2 * c.filas:
            return (c.indice,)
    for a, b in zip(legibles[:3], legibles[1:4]):
        if b.indice == a.indice + 1:
            pares = {(tabla.texto(f, a.indice), tabla.texto(f, b.indice)) for f in range(a.filas)}
            if len(pares) >= .95 * a.filas:
                return (a.indice, b.indice)
    # Con repetidos solo si la columna dice ser un nombre: el «estado» de un pedido no lo nombra.
    return next(((c.indice,) for c in legibles[:4] if set(c.palabras) & _NOMBRE and len(c.valores) >= .5 * c.filas), ())


def _afinidad(a: _Columna, k: _Columna) -> float:
    """Parecido entre el nombre de la columna que apunta y el de la clave apuntada con su tabla."""
    tabla = palabras(k.tabla.nombre)
    ja, jk, jt = _junto(a.palabras), _junto(k.palabras), _junto(tabla)
    nucleo = _junto(p for p in a.palabras if p not in _CODIGO)
    if not a.palabras or not tabla or not a.es_codigo and set(a.palabras) & _CANTIDAD:
        return 0  # «product_quantity» o «cantidad_productos» cuentan productos, no apuntan a uno
    if not a.es_codigo and ja not in (jk, jt) and a.palabras[-1] not in tabla and not jt.startswith(ja):
        return 0
    if ja == jk and k.nucleo:
        return 1.0
    if a.nucleo and a.nucleo == set(tabla) or nucleo == jt or ja in (jt, jt + "id", "id" + jt):
        return .95
    if set(tabla) <= a.nucleo or len(jt) > 3 and jt in ja:
        return .85
    if k.nucleo and k.nucleo <= a.nucleo or len(jk) > 4 and k.es_codigo and ja.endswith(jk):
        return .8
    if len(nucleo) >= 3 and (tabla[-1] == [p for p in a.palabras if p not in _CODIGO][-1]
                             or jt.startswith(nucleo) and len(tabla) == 1):
        return .75
    return 0


def _por_azar(a: _Columna, k: _Columna) -> bool:
    """Si los valores de ``a`` podrían estar todos en ``k`` por casualidad: 1, 2, 3 caben en cualquier tabla; 1934, no."""
    if a.clase == "texto":
        return len(a.valores) < 3 or max(len(str(v)) for v in k.valores) < 3
    claves = [v for v in k.valores if isinstance(v, int)]
    densidad = len(claves) / (max(claves) - min(claves) + 1)
    return densidad ** len(a.valores) > (1e-3 if a.es_codigo else 1e-9)


def _descubrir_relaciones(tablas: list[Tabla], perfiles: dict[int, list[_Columna]]) -> None:
    """Una columna apunta a la clave de otra tabla si se llama parecido y (casi) todos sus valores existen allá."""
    def es_clave(c):
        return c.tabla.clave == c.indice

    destinos = [c for t in tablas for c in perfiles[id(t)] if c.clase != "decimal" and not c.fecha
                and c.indice not in t.omitidas and (es_clave(c) or c.unica and c.es_codigo)]
    halladas = []
    for t in tablas:
        ya = {c for r in t.relaciones for c in r.columnas}
        for a in perfiles[id(t)]:
            if a.indice in ya or not a.valores or a.clase == "decimal" or a.fecha:
                continue
            mejor = None
            for k in destinos:
                if k is a or k.clase != a.clase:
                    continue
                parecido = _afinidad(a, k)
                if k.tabla is t:  # la misma tabla: «manager_id» apunta a otro empleado
                    parecido = .85 if (es_clave(k) and a.es_codigo and a.clase == "entero" and not a.unica
                                       and a.nucleo > k.nucleo) else 0
                if not parecido and not (es_clave(k) and k.tabla is not t and (a.clase == "texto" or a.clase == "entero")):
                    continue
                valores = a.valores - {0} if 0 not in k.valores and len(a.valores) > 1 else a.valores  # 0 = «ninguno»
                incluidos = len(valores & k.valores) / len(valores)
                if not parecido and incluidos == 1 and not _por_azar(a, k):
                    parecido = .72  # sin parecido de nombre: solo si los valores no pueden calzar todos por casualidad
                if incluidos < .95 or parecido < .7:
                    continue
                deducida_por_valores = parecido == .72 and a.clase == "entero" and a.indice > 0
                if es_clave(a) and not deducida_por_valores and (parecido < .95 or len(a.valores) > len(k.valores)
                                    or set(palabras(t.nombre)) <= set(a.palabras)
                                    and not set(palabras(k.tabla.nombre)) <= set(a.palabras)):
                    continue
                puntos = (parecido + .15 * es_clave(k) + .1 * (set(palabras(k.tabla.nombre)) <= set(a.palabras))
                          + .05 * (k.tabla.origen == t.origen) - .02 * len(palabras(k.tabla.nombre)))
                if mejor is None or puntos > mejor[0]:
                    mejor = puntos, k
            if mejor:
                halladas.append((a, mejor[1]))
    pares = {(id(a.tabla), a.indice, id(k.tabla), k.indice) for a, k in halladas}
    for a, k in halladas:
        vuelta = (id(k.tabla), k.indice, id(a.tabla), a.indice) in pares
        if vuelta and (len(a.valores), a.tabla.nombre) > (len(k.valores), k.tabla.nombre):
            continue  # dos claves que se apuntan entre sí: queda la de la tabla más chica
        a.tabla.relaciones.append(Relacion((a.indice,), k.tabla, (k.indice,), declarada=False))


def motivo_omision(columna: str, tabla: str, columnas_tabla: list[str], de_base: bool) -> str | None:
    """Por qué no se publica una columna según su nombre: ``secreto``, ``personal`` o nada."""
    p = palabras(columna)
    if set(p) & _SECRETO or any(s in _junto(p) for s in _SECRETO_JUNTO):
        return "secreto"
    if de_base and (set(p) & _PERSONAL):
        todas = {w for c in columnas_tabla for w in palabras(c)}
        if set(palabras(tabla)) & _DE_PERSONA or todas & _APELLIDO:
            return "personal"
    return None


def _coincide(regla: str, tabla: str, columna: str | None = None) -> bool:
    """``tabla`` o ``tabla.columna``, sin distinguir mayúsculas; ``*`` vale por cualquier tabla."""
    t, _, c = regla.partition(".")
    return t.casefold() in ("*", tabla.casefold()) and (not c if columna is None else c.casefold() == columna.casefold())


def aplicar_reglas(tablas: list[Tabla], incluir=(), excluir=()) -> list[Tabla]:
    """Quita las tablas excluidas y marca las columnas que no se publican; ``incluir`` devuelve lo que se apartó solo."""
    quedan = [t for t in tablas if not any(_coincide(r, t.nombre) for r in excluir)]
    for t in quedan:
        nombres = [c["text"] for c in t.encabezados]
        for i, nombre in enumerate(nombres):
            if any(_coincide(r, t.nombre, nombre) for r in excluir):
                t.omitidas[i] = "excluida"
            elif not any(_coincide(r, t.nombre, nombre) for r in incluir):
                if motivo := motivo_omision(nombre, t.nombre, nombres, t.de_base):
                    t.omitidas[i] = motivo
        t.relaciones = [r for r in t.relaciones if r.destino in quedan]
    return quedan


def descubrir(tablas: list[Tabla]) -> None:
    """Completa la clave, la etiqueta y las relaciones de cada tabla, todas juntas: una planilla puede apuntar a otra."""
    perfiles = {id(t): [_Columna(t, i) for i in range(len(t.encabezados))] for t in tablas}
    nombres = [palabras(t.nombre) for t in tablas]
    for t in tablas:
        t.clave = _descubrir_clave(t, perfiles[id(t)], nombres)
    if len(tablas) > 1 or any(t.clave is not None for t in tablas):
        _descubrir_relaciones(tablas, perfiles)
    for t in tablas:
        t.etiqueta = _descubrir_etiqueta(t, perfiles[id(t)], {c for r in t.relaciones for c in r.columnas})


# --- Registros legibles ---------------------------------------------------------------------------
def _nombrar(tabla: Tabla, fila: int) -> str:
    return " ".join(v for c in tabla.etiqueta if (v := tabla.texto(fila, c).strip()))


def nombre_registro(tabla: Tabla, fila: int) -> str:
    """Cómo titular una fila, en una línea y corto: su etiqueta o, si no tiene, los nombres de lo que relaciona
    («3 · Luis Soto» para un pedido). Vacío si no hay ninguno."""
    nombre = " ".join((_nombrar(tabla, fila) or (tabla.nombres[fila] if tabla.nombres else "")).split())
    return nombre if len(nombre) <= 100 else ""


def _filas_destino(tabla: Tabla, r: Relacion) -> list[int | None]:
    if r.filas_destino is not None:
        return r.filas_destino
    indice: dict[tuple, int] = {}
    for f in range(len(r.destino.filas)):
        indice.setdefault(tuple(_valor(r.destino.texto(f, c)) for c in r.columnas_destino), f)
    return [indice.get(tuple(_valor(tabla.texto(f, c)) for c in r.columnas)) for f in range(len(tabla.filas))]


def _sin_codigo(nombre: str) -> str:
    """``ArtistId`` → ``Artist``, ``id_cliente`` → ``cliente``: el nombre de la relación sin la marca de código."""
    corto = re.sub(r"(?i)^(?:id|cod|codigo|código)[_\s.-]+|[_\s.-]+(?:id|code|cod|codigo|código|key|fk|no|num)$", "", nombre)
    return re.sub(r"(?<=[a-z])(?:Id|ID|Code|Key)$", "", corto)


def _interno(tabla: Tabla, columna: int) -> bool:
    """Un número correlativo que solo sirve para unir tablas: se reemplaza por el nombre de lo que apunta."""
    valores = [int(v) for f in range(len(tabla.filas)) if _ENTERO.fullmatch(v := tabla.texto(f, columna).strip())]
    return (len(valores) == len(tabla.filas) and bool(valores) and max(valores) <= 20 * len(valores) + 1000
            and columna not in tabla.etiqueta)


@dataclass
class _Extra:
    """Una columna que se agrega al registro: el nombre de lo que apunta o la lista de lo que cuelga de él."""
    titulo: dict
    celdas: list[dict]
    reemplaza: int | None = None


def _celda_de(tabla: Tabla, fila: int, otra: Tabla) -> dict:
    lugar = tabla.filas[fila][1][tabla.etiqueta[0]]["locator"]
    return {"text": _nombrar(tabla, fila), "locator": f"{tabla.origen}: {lugar}" if tabla.origen != otra.origen else lugar}


_VACIA = {"text": "", "locator": ""}


def _titulo_relacion(t: Tabla, r: Relacion) -> str:
    return (_sin_codigo(t.titulo_columna(r.columnas[0])) if len(r.columnas) == 1 else "") or r.destino.nombre


def _ligadas(t: Tabla) -> set[int]:
    return {c for r in t.relaciones for c in r.columnas}


def _propias(t: Tabla) -> list[int]:
    """Las columnas con datos de la tabla: ni claves que solo unen, ni las que no se publican."""
    quita = _ligadas(t) | set(t.omitidas) | ({t.clave} if t.clave is not None and _interno(t, t.clave) else set())
    return [c for c in range(len(t.encabezados)) if c not in quita]


def _es_union(t: Tabla) -> bool:
    """Una tabla sin nombre propio que solo junta otras: matrícula = alumno + curso."""
    return not t.etiqueta and len(t.relaciones) >= 2


def _una_por_fila(filas: list[int | None]) -> bool:
    apuntan = [d for d in filas if d is not None]
    return bool(apuntan) and len(set(apuntan)) >= UNA_POR_FILA * len(apuntan)


def _nombre_por_relaciones(t: Tabla, fila: int, destinos: dict[int, list]) -> str:
    ajenos = [n for r in t.relaciones if (d := destinos[id(r)][fila]) is not None and (n := _nombrar(r.destino, d))]
    propio = [t.texto(fila, t.clave)] if t.clave is not None and t.clave not in _ligadas(t) and t.clave not in t.omitidas else []
    return " · ".join(dict.fromkeys(propio + ajenos[:3])) if ajenos else ""


def _apuntadas(t: Tabla, destinos: dict[int, list], saltos: int) -> list[_Extra]:
    extras, usados = [], {c["text"].casefold() for c in t.encabezados}
    for r in t.relaciones:
        otra, filas = r.destino, destinos[id(r)]
        titulo = _titulo_relacion(t, r)
        if titulo.casefold() in usados:
            titulo = otra.nombre
        lugar = t.encabezados[r.columnas[0]]["locator"] if r.columnas else otra.nombre
        # Si la etiqueta es la propia clave («CL» → «CL»), la celda ya se lee sola.
        if otra.etiqueta and not (len(r.columnas) == 1 and otra.etiqueta == r.columnas_destino):
            reemplaza = (r.columnas[0] if len(r.columnas) == 1 and _interno(otra, r.columnas_destino[0]) else None)
            extras.append(_Extra({"text": titulo, "locator": lugar},
                                 [_VACIA if d is None else _celda_de(otra, d, t) for d in filas], reemplaza))
        # Una fila que solo une otras no dice nada por sí sola, y una tabla que comparte su clave con otra es el mismo
        # registro partido en dos: en ambos casos se leen los datos del otro lado, no solo su nombre. Lo mismo si cada fila
        # apunta a una distinta (la dirección de cada persona).
        if otra is not t and (_es_union(t) or len(r.columnas) == 1 and r.columnas[0] == t.clave or _una_por_fila(filas)):
            for c in _propias(otra)[:MAX_CAMPOS_AJENOS]:
                if c not in otra.etiqueta:
                    extras.append(_campo_ajeno(otra, c, filas, f"{titulo} / {otra.titulo_columna(c)}", t))
        if saltos > 1:
            for r2 in otra.relaciones:
                if r2.destino in (t, otra) or not r2.destino.etiqueta:
                    continue
                filas2 = destinos[id(r2)]
                celdas = [_VACIA if d is None or filas2[d] is None else _celda_de(r2.destino, filas2[d], t) for d in filas]
                if any(c["text"] for c in celdas):
                    extras.append(_Extra({"text": f"{titulo} / {_titulo_relacion(otra, r2)}", "locator": r2.destino.nombre},
                                         celdas))
    return extras


def _campo_ajeno(otra: Tabla, columna: int, filas: list[int | None], titulo: str, t: Tabla) -> _Extra:
    antes = f"{otra.origen}: " if otra.origen != t.origen else ""
    return _Extra({"text": titulo, "locator": otra.encabezados[columna]["locator"]},
                  [_VACIA if d is None else {"text": otra.texto(d, columna),
                                             "locator": antes + otra.filas[d][1][columna]["locator"]}
                   for d in filas])


def _colgadas(t: Tabla, tablas: list[Tabla], destinos: dict[int, list]) -> list[_Extra]:
    extras, usados = [], {_titulo_relacion(t, r) for r in t.relaciones} | {t.titulo_columna(c) for c in _propias(t)}
    for hija in tablas:
        varias = sum(r.destino is t for r in hija.relaciones) > 1
        for r in hija.relaciones:
            if r.destino is not t or hija is t:
                continue
            filas = destinos[id(r)]
            hechas = [d for d in filas if d is not None]
            if not hija.etiqueta and len(set(hechas)) == len(hechas) and len(hija.relaciones) == 1:
                # Una fila por registro («saldo» de cada «cuenta»): sus datos se leen como propios.
                de_cada = {d: f for f, d in enumerate(filas) if d is not None}
                extras += [_campo_ajeno(hija, c, [de_cada.get(f) for f in range(len(t.filas))],
                                        f"{hija.nombre} / {hija.titulo_columna(c)}", t)
                           for c in _propias(hija)[:MAX_CAMPOS_AJENOS]]
                continue
            # (qué tabla da el nombre, fila de la hija → fila que nombra, título). Si la hija solo une, el otro lado.
            # Dos listas de la misma hija («partido» como local y como visita) llevan además por dónde llegan.
            propio = f"{hija.nombre} / {_titulo_relacion(hija, r)}" if varias or hija.nombre in usados else hija.nombre
            nombran = ([(hija, None, propio)] if hija.etiqueta else
                       [(o.destino, destinos[id(o)], f"{hija.nombre} / {_titulo_relacion(hija, o)}")
                        for o in hija.relaciones if o is not r and o.destino.etiqueta])
            for nombra, filas_nombra, titulo in nombran:
                if lista := _lista(t, hija, filas, nombra, filas_nombra, titulo):
                    extras.append(lista)
    return extras


def _lista(t: Tabla, hija: Tabla, filas, nombra: Tabla, filas_nombra, titulo: str) -> _Extra | None:
    grupos: dict[int, list[int]] = {}
    for f, d in enumerate(filas):
        g = f if filas_nombra is None else filas_nombra[f]
        if d is not None and g is not None and g not in grupos.setdefault(d, []):
            grupos[d].append(g)
    if not grupos or max(map(len, grupos.values())) > MAX_HIJOS:
        return None
    textos = {d: "; ".join(dict.fromkeys(n for g in gs if (n := _nombrar(nombra, g)))) for d, gs in grupos.items()}
    if max(map(len, textos.values())) > MAX_CARACTERES_LISTA or not any(textos.values()):
        return None
    lugar = f"{nombra.origen}: {nombra.nombre}" if nombra.origen != t.origen else nombra.nombre
    columna = nombra.titulo_columna(nombra.etiqueta[0])
    return _Extra({"text": titulo, "locator": lugar},
                  [{"text": textos.get(f, ""), "locator": f"{lugar}.{columna}"} for f in range(len(t.filas))])


def componer(tablas: list[Tabla], saltos: int = 2,
             listas: bool = True) -> dict[int, tuple[list[dict], list[tuple[int, list[dict]]]]]:
    """``id(tabla) → (encabezados, filas)`` con las relaciones resueltas y sin las columnas que no se publican."""
    destinos = {id(r): _filas_destino(t, r) for t in tablas for r in t.relaciones}
    salida = {}
    for t in tablas:
        extras = _apuntadas(t, destinos, saltos) + (_colgadas(t, tablas, destinos) if listas else [])
        extras = [e for e in extras if e.reemplaza is not None or any(c["text"] for c in e.celdas)]
        if not t.etiqueta:
            t.nombres = [_nombre_por_relaciones(t, f, destinos) for f in range(len(t.filas))]
        en_lugar = {}
        for e in extras:
            if e.reemplaza is not None:
                en_lugar.setdefault(e.reemplaza, e)
        ancho = max([len(t.encabezados), *(len(c) for _, c in t.filas)], default=0)
        orden = [en_lugar.get(i, i) for i in range(ancho) if i not in t.omitidas]
        orden += [e for e in extras if e not in en_lugar.values()]
        if not any(isinstance(o, _Extra) for o in orden) and not t.omitidas:
            salida[id(t)] = t.encabezados, t.filas
            continue

        def vacia(numero, columna):
            return {"text": "", "locator": f"{t.nombre}, fila {numero}, columna {columna + 1}"}

        encabezados = [o.titulo if isinstance(o, _Extra) else
                       t.encabezados[o] if o < len(t.encabezados) else vacia(t.fila_encabezado, o) for o in orden]
        filas = [(numero, [o.celdas[f] if isinstance(o, _Extra) else celdas[o] if o < len(celdas) else vacia(numero, o)
                           for o in orden]) for f, (numero, celdas) in enumerate(t.filas)]
        salida[id(t)] = encabezados, filas
    return salida


__all__ = ["Relacion", "Tabla", "aplicar_reglas", "componer", "descubrir", "motivo_omision", "nombre_registro", "palabras",
           "separar_nombre"]
