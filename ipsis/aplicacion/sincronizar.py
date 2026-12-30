"""``ipsis sync``: pone al día el catálogo y el índice cuando cambia la carpeta de documentos."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from ipsis.configuracion import rutas


@dataclass
class ResultadoSync:
    plan: object
    agregados: list = field(default_factory=list)
    resumen_indice: object | None = None
    version_anterior: int | None = None
    version_nueva: int | None = None
    podadas: list[str] = field(default_factory=list)
    indexado: bool = False
    media_cambio: bool = False  # las fichas de media/ cambiaron desde el último índice
    indice_desactualizado: bool = False  # el catálogo está al día, pero el índice falta o no incluye sus documentos
    imagenes_pendientes: bool = False  # faltan las imágenes de los documentos, o cambió alguna de un Markdown
    resumen_imagenes: object | None = None  # si solo hubo que guardar las imágenes, sin reindexar
    conexiones: list = field(default_factory=list)  # EstadoConexion de cada base conectada


def podar_versiones_antiguas(nombre_vigente: str, cfg_rec: dict, directorio: str = rutas.INDICE) -> list[str]:
    """Borra las colecciones de la misma serie con versión menor que la vigente (y sus archivos auxiliares)."""
    m = re.fullmatch(r"(?P<base>.+)_v(?P<n>\d+)(?P<sufijo>__.+)?", nombre_vigente)
    if m is None:
        return []
    carpeta = Path(directorio)
    antiguas = []
    for manifiesto in carpeta.glob("*.manifest.json"):
        nombre = manifiesto.name[:-len(".manifest.json")]
        o = re.fullmatch(r"(?P<base>.+)_v(?P<n>\d+)(?P<sufijo>__.+)?", nombre)
        if o and o["base"] == m["base"] and (o["sufijo"] or "") == (m["sufijo"] or "") and int(o["n"]) < int(m["n"]):
            antiguas.append(nombre)
    if not antiguas:
        return []
    from ipsis.indice.qdrant import crear_cliente_qdrant

    cliente = crear_cliente_qdrant(qdrant_path=cfg_rec["qdrant_path"], modo=None, url_servidor=None)
    try:
        for nombre in antiguas:
            if cliente.collection_exists(nombre):
                cliente.delete_collection(nombre)
            for archivo in carpeta.glob(f"{nombre}.*"):
                archivo.unlink()
    finally:
        cliente.close()
    return sorted(antiguas)


def sincronizar(*, solo_plan: bool = False, indexar: bool = True, forzar: bool = False, podar: bool = False,
                carpeta: str = rutas.DOCUMENTOS) -> ResultadoSync:
    """Compara la carpeta con el catálogo, actualiza el catálogo y reindexa si hizo falta.

    También reindexa si el catálogo ya estaba al día pero el índice no: un documento agregado con ``ipsis load`` o desde el
    panel, o un índice que no se terminó de construir. Con ``podar`` se borran las versiones anteriores a la vigente."""
    from ipsis.aplicacion.corpus import (
        imagenes_pendientes, indexar_imagenes_del_proyecto, indexar_proyecto, indice_desactualizado)
    from ipsis.configuracion.carga import config_recuperacion
    from ipsis.ingesta import sincronizar as nucleo
    from ipsis.ingesta.indice_media import huella_fichas, media_desactualizado

    from ipsis.aplicacion.datos import actualizar_conexiones

    conexiones = actualizar_conexiones(carpeta, solo_ver=solo_plan)  # antes de comparar: sus copias también son archivos
    plan = nucleo.planificar(carpeta)
    resultado = ResultadoSync(plan=plan, conexiones=conexiones)
    # Sin media/ no se lee configuración alguna: ``sync`` sigue funcionando como antes en un proyecto mínimo.
    resultado.media_cambio = huella_fichas() is not None and media_desactualizado(config_recuperacion())
    resultado.imagenes_pendientes = imagenes_pendientes(carpeta)
    # Con cambios en la carpeta se reindexa de todos modos: no hace falta mirar el índice.
    resultado.indice_desactualizado = indexar and not plan.hay_cambios and indice_desactualizado(carpeta)
    if solo_plan:
        return resultado
    if plan.hay_cambios:
        resultado.agregados = nucleo.aplicar(plan, carpeta).agregados
    if not indexar:
        return resultado
    if plan.hay_cambios or forzar or resultado.media_cambio or resultado.indice_desactualizado:
        resumen = resultado.resumen_indice = indexar_proyecto(carpeta)
        resultado.version_anterior, resultado.version_nueva = resumen.version_anterior, resumen.version_nueva
        resultado.indexado = True
    elif resultado.imagenes_pendientes:
        resultado.resumen_imagenes = indexar_imagenes_del_proyecto(carpeta)
    if podar:
        resultado.podadas = _podar_las_dos_series(config_recuperacion())
    return resultado


def _podar_las_dos_series(cfg: dict) -> list[str]:
    """Poda la serie de documentos y la del carril multimedia, cada una solo si su versión vigente está completa."""
    from ipsis.indice.manifiesto import ruta_manifiesto
    from ipsis.indice.qdrant import nombre_coleccion_versionada
    from ipsis.ingesta.indice_media import nombre_coleccion_media

    serie = cfg["coleccion_base"], cfg["modelo"], cfg["version_coleccion"]
    vigentes = [n for n in (nombre_coleccion_versionada(*serie), nombre_coleccion_media(*serie)) if ruta_manifiesto(n).is_file()]
    return sorted(podada for nombre in vigentes for podada in podar_versiones_antiguas(nombre, cfg))


__all__ = ["ResultadoSync", "podar_versiones_antiguas", "sincronizar"]
