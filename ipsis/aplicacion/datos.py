"""Casos de uso de las fuentes con tablas: conectar una base, mostrar el esquema que se reconoció y volver a leerla."""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import os
import sqlite3
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ipsis.configuracion import rutas
from ipsis.ingesta.conexiones import ErrorConexion


@dataclass
class TablaReconocida:
    nombre: str
    filas: int
    clave: str | None
    etiqueta: list[str]
    relaciones: list[tuple[str, str, bool]]                  # (columna, tabla a la que apunta, si la fuente la declara)
    ocultas: dict[str, list[str]] = field(default_factory=dict)  # motivo → columnas


@dataclass
class EstadoConexion:
    archivo: str
    variable: str
    cambio: bool = False
    error: str | None = None
    avisos: list[str] = field(default_factory=list)
    nuevas: list[str] = field(default_factory=list)    # tablas y columnas que antes no estaban, y se van a publicar
    quitadas: list[str] = field(default_factory=list)


def _copiar(variable: str, incluir, excluir, carpeta: Path):
    """``(ruta provisional, Copia)``: la base leída a un archivo aparte, todavía sin reemplazar nada."""
    from ipsis.ingesta.conexiones import copiar_base, url_de
    from ipsis.ingesta.tabulares import MAX_CELDAS_BASE

    direccion = url_de(variable)
    carpeta.mkdir(parents=True, exist_ok=True)
    descriptor, nombre = tempfile.mkstemp(prefix=".ipsis-", suffix=".tmp", dir=carpeta)
    os.close(descriptor)
    try:
        return Path(nombre), copiar_base(direccion, Path(nombre), MAX_CELDAS_BASE, incluir, excluir)
    except BaseException:
        Path(nombre).unlink(missing_ok=True)
        raise


def _poner(provisional: Path, destino: Path) -> None:
    """Deja la copia en su lugar de una vez, con los permisos de cualquier documento (``mkstemp`` la crea privada)."""
    mascara = os.umask(0)
    os.umask(mascara)
    provisional.chmod(0o666 & ~mascara)
    os.replace(provisional, destino)


def _columnas(ruta: Path) -> dict[str, set[str]]:
    """``{tabla: columnas}`` de una copia."""
    if not ruta.is_file():
        return {}
    with contextlib.closing(sqlite3.connect(f"{ruta.resolve().as_uri()}?mode=ro", uri=True)) as copia:
        filas = copia.execute("select m.name, c.name from sqlite_master m, pragma_table_info(m.name) c where m.type = 'table'")
        salida: dict[str, set[str]] = {}
        for tabla, columna in filas:
            salida.setdefault(tabla, set()).add(columna)
        return salida


def _agregado(antes: dict[str, set[str]], ahora: dict[str, set[str]]) -> list[str]:
    """Lo que está en ``ahora`` y no en ``antes``: tablas enteras, o ``tabla.columna``."""
    return [n for t in sorted(ahora) for n in ([t] if t not in antes else [f"{t}.{c}" for c in sorted(ahora[t] - antes[t])])]


def _hash(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def conectar_base(variable: str, incluir=(), excluir=(), carpeta: str = rutas.DOCUMENTOS):
    """Copia la base cuya dirección está en la variable de entorno ``variable`` y la agrega al catálogo.

    Si esa conexión ya estaba, reemplaza su copia y sus reglas. Devuelve ``(DocumentoCargado, avisos)``."""
    from ipsis.ingesta.catalogo import (
        CATALOGO_PATH, actualizar_entrada_catalogo, agregar_documentos_al_catalogo, entradas_vigentes)

    raiz = Path(carpeta)
    vigentes = entradas_vigentes()
    actual = next((e for e in vigentes if e.get("conexion") == variable), None)
    if actual is not None:
        incluir, excluir = incluir or actual.get("incluir") or (), excluir or actual.get("excluir") or ()
    provisional, copia = _copiar(variable, incluir, excluir, raiz)
    try:
        if actual is not None:
            destino = raiz / actual["archivo"]
        else:
            destino = raiz / f"{copia.nombre}.sqlite"
            if destino.exists():
                destino = raiz / f"{copia.nombre}-{variable.lower()}.sqlite"
        _poner(provisional, destino)
    finally:
        provisional.unlink(missing_ok=True)
    hoy = datetime.date.today().isoformat()
    if actual is None:
        (cargado,) = agregar_documentos_al_catalogo([str(destino)], carpeta, incluir=incluir, excluir=excluir,
                                                    conexion=variable, version=hoy)
    else:
        from ipsis.ingesta.catalogo import DocumentoCargado

        cambios = {"hash_contenido": _hash(destino), "incluir": list(incluir), "excluir": list(excluir)}
        if cambios["hash_contenido"] != actual.get("hash_contenido"):
            cambios["version"] = hoy
        actualizar_entrada_catalogo(CATALOGO_PATH, actual["doc_id"], **cambios)
        cargado = DocumentoCargado(archivo=destino.name, doc_id=actual["doc_id"], doc_titulo=actual["doc_titulo"],
                                   version=cambios.get("version", str(actual.get("version"))), vigente=True,
                                   hash_contenido=cambios["hash_contenido"], actualizado=True)
    return cargado, copia.avisos


def actualizar_conexiones(carpeta: str = rutas.DOCUMENTOS, solo_ver: bool = False) -> list[EstadoConexion]:
    """Vuelve a leer las bases conectadas. Si una no responde, su copia anterior queda como estaba."""
    from ipsis.ingesta.catalogo import CATALOGO_PATH, actualizar_entrada_catalogo, entradas_vigentes

    salida = []
    for entrada in entradas_vigentes():
        if not (variable := entrada.get("conexion")):
            continue
        estado = EstadoConexion(entrada["archivo"], variable)
        salida.append(estado)
        try:
            provisional, copia = _copiar(variable, entrada.get("incluir") or (), entrada.get("excluir") or (), Path(carpeta))
        except ErrorConexion as e:
            estado.error = str(e)
            continue
        try:
            estado.avisos, nuevo = copia.avisos, _hash(provisional)
            destino = Path(carpeta) / entrada["archivo"]
            estado.cambio = not destino.is_file() or nuevo != _hash(destino)
            if estado.cambio:
                antes, ahora = _columnas(destino), _columnas(provisional)
                estado.nuevas, estado.quitadas = _agregado(antes, ahora), _agregado(ahora, antes)
            if estado.cambio and not solo_ver:
                _poner(provisional, destino)
                actualizar_entrada_catalogo(CATALOGO_PATH, entrada["doc_id"], hash_contenido=nuevo,
                                            version=datetime.date.today().isoformat())
        finally:
            provisional.unlink(missing_ok=True)
    return salida


def esquema_reconocido(doc_ids, carpeta: str = rutas.DOCUMENTOS) -> dict[str, list[TablaReconocida]]:
    """Lo que se reconoció en cada fuente con tablas de ``doc_ids``, leída junto con las demás del catálogo."""
    from ipsis.ingesta.catalogo import entradas_vigentes
    from ipsis.ingesta.ingesta import esquema_del_corpus

    entradas = entradas_vigentes()
    esquemas = esquema_del_corpus(carpeta, entradas)
    salida = {}
    for entrada in entradas:
        leido = esquemas.get(str(Path(carpeta) / entrada["archivo"]))
        if leido is None or entrada["doc_id"] not in doc_ids:
            continue
        salida[entrada["doc_id"]] = tablas = []
        for tabla in leido[0]:
            ocultas: dict[str, list[str]] = {}
            for columna, motivo in sorted(tabla.omitidas.items()):
                ocultas.setdefault(motivo, []).append(f"{tabla.nombre}.{tabla.titulo_columna(columna)}")
            tablas.append(TablaReconocida(
                nombre=tabla.nombre, filas=len(tabla.filas),
                clave=tabla.titulo_columna(tabla.clave) if tabla.clave is not None else None,
                etiqueta=[tabla.titulo_columna(c) for c in tabla.etiqueta],
                relaciones=[(" + ".join(tabla.titulo_columna(c) for c in r.columnas), r.destino.nombre, r.declarada)
                            for r in tabla.relaciones],
                ocultas=ocultas))
    return salida


__all__ = ["ErrorConexion", "EstadoConexion", "TablaReconocida", "actualizar_conexiones", "conectar_base",
           "esquema_reconocido"]
