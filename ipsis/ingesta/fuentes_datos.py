"""Lectores de fuentes con estructura propia: JSON y SQLite. Entregan ``Tabla``, igual que las planillas."""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from ipsis.ingesta.descubrir import Relacion, Tabla
from ipsis.recursos.mensajes import t as mensaje

EXTENSIONES_JSON = {".json", ".jsonl", ".ndjson"}
EXTENSIONES_BASE = {".db", ".sqlite", ".sqlite3"}


# --- JSON -----------------------------------------------------------------------------------------
def _texto_json(valor) -> str:
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "true" if valor else "false"
    return valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)


def _es_escalar(valor) -> bool:
    return not isinstance(valor, (dict, list))


def _son_objetos(valor) -> bool:
    return isinstance(valor, list) and bool(valor) and all(isinstance(v, dict) for v in valor)


def _es_mapa(valor) -> bool:
    """``{"0007": {…}, "0008": {…}}``: un objeto cuyas claves son identificadores y cuyos valores se parecen entre sí."""
    if not isinstance(valor, dict) or len(valor) < 2 or not all(isinstance(v, dict) and v for v in valor.values()):
        return False
    campos = [set(v) for v in valor.values()]
    return len(set.intersection(*campos)) >= .5 * len(set.union(*campos))


class _LectorJson:
    """Recorre el JSON: cada lista de objetos es una tabla y cada objeto que contiene otra lista queda relacionado con ella."""

    def __init__(self, max_celdas: int):
        self.tablas: dict[tuple, Tabla] = {}
        self.columnas: dict[tuple, dict[str, int]] = {}
        self.padres: dict[tuple, tuple] = {}
        self.celdas, self.max_celdas = 0, max_celdas

    def _tabla(self, ruta: tuple, nombre: str, padre: tuple | None) -> Tabla:
        if ruta not in self.tablas:
            usados = {t.nombre for t in self.tablas.values()}
            if nombre in usados:
                nombre = ".".join(ruta) or nombre
            self.tablas[ruta] = Tabla(nombre, nombre, [], [], encabezado_declarado=True)
            self.columnas[ruta] = {}
            if padre is not None:
                self.padres[ruta] = padre
                self.tablas[ruta].relaciones.append(Relacion((), self.tablas[padre], filas_destino=[]))
        return self.tablas[ruta]

    def registro(self, objeto: dict, ruta: tuple, nombre: str, lugar: str, padre=None, fila_padre=None, clave=None) -> None:
        tabla, columnas = self._tabla(ruta, nombre, padre), self.columnas[ruta]
        fila, celdas = len(tabla.filas), {}
        tabla.filas.append((fila + 1, []))
        if padre is not None:
            tabla.relaciones[0].filas_destino.append(fila_padre)

        def poner(campo, valor, donde):
            if campo not in columnas:
                columnas[campo] = len(columnas)
                tabla.encabezados.append({"text": campo, "locator": f"{'/'.join(ruta) or nombre}: {campo}"})
            celdas[columnas[campo]] = {"text": _texto_json(valor), "locator": donde}
            self.celdas += 1
            if self.celdas > self.max_celdas:
                raise ValueError(mensaje("data.too_large", name=nombre, limit=self.max_celdas))

        def campos(actual, prefijo, donde):
            for k, v in actual.items():
                campo, aqui = f"{prefijo}{k}", f"{donde}/{k}"
                if _es_escalar(v):
                    poner(campo, v, aqui)
                elif isinstance(v, list) and all(map(_es_escalar, v)):
                    poner(campo, ", ".join(map(_texto_json, v)), aqui)
                elif isinstance(v, dict) and not _es_mapa(v):
                    campos(v, f"{campo}.", aqui)
                else:
                    self.contenido(v, (*ruta, campo), str(k), aqui, ruta, fila)

        if clave is not None:
            poner(*clave, lugar)
        campos(objeto, "", lugar)
        tabla.filas[fila] = (fila + 1, celdas)

    def contenido(self, valor, ruta: tuple, nombre: str, lugar: str, padre=None, fila_padre=None) -> None:
        if _es_mapa(valor):
            # El identificador va en su propia columna, con un nombre que ningún registro use ya.
            columna = next((c for c in (nombre, "id", "key") if not any(c in v for v in valor.values())), f"{nombre} (id)")
            for k, v in valor.items():
                self.registro(v, ruta, nombre, f"{lugar}/{k}", padre, fila_padre, clave=(columna, k))
        elif isinstance(valor, dict):
            self.registro(valor, ruta, nombre, lugar, padre, fila_padre)
        elif isinstance(valor, list):
            for i, v in enumerate(valor):
                self.registro(v if isinstance(v, dict) else {nombre: v} if _es_escalar(v) else
                              {str(j + 1): x for j, x in enumerate(v)}, ruta, nombre, f"{lugar}/{i}", padre, fila_padre)

    def cerrar(self) -> list[Tabla]:
        salida = []
        for ruta, tabla in self.tablas.items():
            ancho = len(tabla.encabezados)
            tabla.filas = [(n, [celdas.get(c) or {"text": "", "locator": f"{tabla.nombre}[{n - 1}] (sin este campo)"}
                                for c in range(ancho)]) for n, celdas in tabla.filas]
            if ancho:
                salida.append(tabla)
        for tabla in salida:
            tabla.relaciones = [r for r in tabla.relaciones if r.destino in salida]
        return salida


def _cargar_json(ruta: Path):
    def cargar(texto):  # los decimales quedan como están escritos: «1.10» no es «1.1»
        return json.loads(texto, parse_float=str, parse_constant=str)

    def malo(detalle):
        return ValueError(mensaje("data.bad_json", name=ruta.name, detail=detalle))

    try:
        texto = ruta.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise malo("UTF-8") from e
    primero = None
    if ruta.suffix.lower() == ".json":
        try:
            return cargar(texto)
        except json.JSONDecodeError as e:
            primero = e  # algunos «.json» traen un objeto por línea
    registros = []
    for numero, linea in enumerate(texto.split("\n"), 1):
        if linea.strip():
            try:
                registros.append(cargar(linea))
            except json.JSONDecodeError as e:
                raise malo(str(primero or f"{e.msg}: line {numero} column {e.colno}")) from e
    return registros


def leer_json(ruta: Path, max_celdas: int) -> list[Tabla]:
    """Las tablas de un JSON cualquiera. La raíz puede ser una lista, un objeto con varias listas o un solo registro."""
    try:
        return _leer_json(ruta, max_celdas)
    except RecursionError as e:
        raise ValueError(mensaje("data.bad_json", name=ruta.name, detail="nesting")) from e


def _leer_json(ruta: Path, max_celdas: int) -> list[Tabla]:
    datos = _cargar_json(ruta)
    lector = _LectorJson(max_celdas)
    if isinstance(datos, dict) and not _es_mapa(datos):
        # Los contenedores de la raíz son tablas independientes; lo suelto queda en un registro con el nombre del archivo.
        propios = {}
        for k, v in datos.items():
            if _es_escalar(v) or isinstance(v, list) and all(map(_es_escalar, v)):
                propios[k] = v
            else:
                lector.contenido(v, (k,), k, f"/{k}")
        if propios:
            lector.registro(propios, (), ruta.stem, "")
    else:
        lector.contenido(datos, (), ruta.stem, "")
    return lector.cerrar()


# --- SQLite ---------------------------------------------------------------------------------------
def _cita(nombre: str) -> str:
    return '"' + nombre.replace('"', '""') + '"'


def texto_celda(valor) -> str | None:
    """Un valor de base de datos como texto literal; ``None`` si es binario y no se puede leer."""
    if valor is None:
        return ""
    if isinstance(valor, (bytes, bytearray, memoryview)):
        return None
    if isinstance(valor, float) and valor.is_integer() and abs(valor) < 1e15:
        return str(int(valor))
    return str(valor)


def las_que_caben(medidas: dict[str, tuple[int, int]], max_celdas: int, avisos: list[str]) -> set[str]:
    """De ``{tabla: (filas, columnas)}``, las que se leen sin pasar de ``max_celdas`` entre todas, empezando por las chicas:
    en una base grande, lo que sobra suele ser el historial."""
    total, caben = 0, set()
    for nombre, (filas, columnas) in sorted(medidas.items(), key=lambda m: (m[1][0] * m[1][1], m[0])):
        total += filas * columnas
        if total > max_celdas:
            avisos.append(mensaje("data.table_skipped", table=nombre, rows=filas, limit=max_celdas))
        else:
            caben.add(nombre)
    return caben


def leer_sqlite(ruta: Path, max_celdas: int, excluir=()) -> tuple[list[Tabla], list[str]]:
    """Las tablas de una base SQLite, abierta solo para leer, con las claves y relaciones que declare."""
    pendiente = ruta.with_name(f"{ruta.name}-wal")
    if pendiente.is_file() and pendiente.stat().st_size:
        raise ValueError(mensaje("data.database_in_use", name=ruta.name))  # leerla así daría datos viejos sin decirlo
    try:
        return _leer_sqlite(ruta, max_celdas, excluir)
    except sqlite3.DatabaseError as e:
        raise ValueError(mensaje("data.bad_database", name=ruta.name, detail=str(e))) from e


def _tablas_sqlite(base: sqlite3.Connection, avisos: list[str]) -> list[str]:
    """Las tablas con datos propios. Una tabla virtual (un índice de texto, por ejemplo) y las internas que la sostienen no lo son."""
    todas = base.execute("select name, sql from sqlite_master where type='table' and name not like 'sqlite!_%' escape '!' "
                         "order by rowid").fetchall()
    virtuales = [n for n, sql in todas if (sql or "").lstrip()[:14].casefold() == "create virtual"]
    avisos.extend(mensaje("data.virtual_skipped", table=n) for n in virtuales)
    internas = {n for n, tipo in _tipos_sqlite(base) if tipo == "shadow"}
    return [n for n, _ in todas if n not in virtuales and n not in internas]


def _tipos_sqlite(base: sqlite3.Connection) -> list[tuple[str, str]]:
    return [(r[1], r[2]) for r in base.execute("pragma table_list")]  # vacío en un SQLite anterior a 3.37


def _leer_sqlite(ruta: Path, max_celdas: int, excluir) -> tuple[list[Tabla], list[str]]:
    base = sqlite3.connect(f"{ruta.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
    try:
        base.text_factory = lambda b: b.decode("utf-8", "replace")
        tablas, avisos, foraneas = {}, [], {}
        nombres = _tablas_sqlite(base, avisos)
        infos = {n: base.execute(f"pragma table_info({_cita(n)})").fetchall() for n in nombres
                 if n.casefold() not in {x.casefold() for x in excluir}}
        caben = las_que_caben({n: (base.execute(f"select count(*) from {_cita(n)}").fetchone()[0], len(info))
                               for n, info in infos.items()}, max_celdas, avisos)
        for nombre, info in infos.items():
            if nombre not in caben:
                continue
            columnas = [r[1] for r in info]
            clave = tuple(r[0] for r in sorted((r for r in info if r[5]), key=lambda r: r[5])) or None
            tabla = Tabla(nombre, nombre, [{"text": c, "locator": f"{nombre}.{c}"} for c in columnas], [],
                          encabezado_declarado=True, clave_declarada=clave, de_base=True)
            binarias = set()
            for i, fila in enumerate(base.execute(f"select {', '.join(map(_cita, columnas))} from {_cita(nombre)}"), 1):
                textos = [texto_celda(v) for v in fila]
                binarias.update(c for c, v in enumerate(textos) if v is None)
                quien = (", ".join(f"{columnas[c]}={textos[c]}" for c in clave) if clave else f"fila {i}")
                tabla.filas.append((i, [{"text": v or "", "locator": f"{nombre}.{columnas[c]} ({quien})"}
                                        for c, v in enumerate(textos)]))
            tabla.omitidas.update({c: "binaria" for c in binarias})
            tablas[nombre.casefold()] = tabla
            grupos = {}
            for r in base.execute(f"pragma foreign_key_list({_cita(nombre)})"):
                grupos.setdefault(r[0], []).append((r[1], r[2], r[3], r[4]))
            foraneas[nombre.casefold()] = [[c for c in sorted(g)] for _, g in sorted(grupos.items())]
        for nombre, grupos in foraneas.items():
            tabla = tablas[nombre]
            propias = {c["text"].casefold(): i for i, c in enumerate(tabla.encabezados)}
            for grupo in grupos:
                destino = tablas.get(grupo[0][1].casefold())
                if destino is None:
                    continue
                ajenas = {c["text"].casefold(): i for i, c in enumerate(destino.encabezados)}
                de = [propias.get(g[2].casefold()) for g in grupo]
                a = [ajenas.get((g[3] or "").casefold()) for g in grupo]
                if None in a and destino.clave_declarada and len(destino.clave_declarada) == len(grupo):
                    a = list(destino.clave_declarada)  # «references tabla» sin columna: es su clave
                if None not in de and None not in a:
                    tabla.relaciones.append(Relacion(tuple(de), destino, tuple(a)))
        return [t for t in tablas.values() if t.filas], avisos
    finally:
        base.close()


__all__ = ["EXTENSIONES_BASE", "EXTENSIONES_JSON", "las_que_caben", "leer_json", "leer_sqlite", "texto_celda"]
