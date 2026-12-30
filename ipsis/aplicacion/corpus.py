"""Casos de uso del corpus: cargar documentos e indexarlos."""
from __future__ import annotations

import re
from pathlib import Path

from ipsis.configuracion import rutas
from ipsis.recursos.mensajes import t


class ErrorConfiguracion(Exception):
    """La configuración del proyecto no permite indexar (ver ``ipsis doctor``)."""


def archivos_de_ruta(ruta: Path) -> list[Path]:
    """Archivos soportados de ``ruta`` (un archivo o una carpeta recorrida)."""
    from ipsis.ingesta.parsear import EXTENSIONES_SOPORTADAS

    if ruta.is_file():
        return [ruta]
    if ruta.is_dir():
        return sorted(
            p for p in ruta.rglob("*")
            if p.is_file()
            and p.suffix.lower() in EXTENSIONES_SOPORTADAS
            and ".ipsis-project" not in p.relative_to(ruta).parts
        )
    raise FileNotFoundError(t("app.path_missing", path=ruta))


def avisos_de_ocr(avisar):
    """Mientras dure, el OCR de PDF escaneados cuenta con ``avisar`` qué página lee y
    con qué confianza (``ipsis load`` e ``ipsis index`` le pasan ``print``)."""
    from ipsis.ingesta.ocr import con_progreso

    return con_progreso(avisar)


def cargar_documentos(archivos: list[Path], incluir=(), excluir=()):
    """Copia los archivos al corpus y los registra en el catálogo. ``incluir`` y ``excluir`` (``tabla`` o ``tabla.columna``)
    valen para las fuentes con tablas."""
    from ipsis.ingesta.catalogo import agregar_documentos_al_catalogo

    return agregar_documentos_al_catalogo([str(a) for a in archivos], incluir=incluir, excluir=excluir)


def indexar_proyecto(carpeta_corpus: str):
    """Configura idioma y perfil de dominio del proyecto y construye el índice.

    Un problema de configuración se informa como ``ErrorConfiguracion``; un
    fallo de la ingesta se propaga tal cual.

    Con la preparación estructural un índice existente no se sobrescribe: el nuevo se
    construye en la siguiente versión libre y ``config/engine.yaml`` pasa a usarla solo
    cuando está completo. Si algo falla a mitad, el proyecto sigue con el anterior.
    """
    from ipsis.configuracion.carga import cargar_dominio, cargar_proyecto, config_recuperacion
    from ipsis.ingesta.ingesta import ejecutar_ingesta
    from ipsis.lenguaje.dominio import cargar_perfil
    from ipsis.lenguaje.entidades import configurar_idioma, configurar_perfil
    from ipsis.lenguaje.paquete import cargar_paquete
    from ipsis.nucleo.progreso import informar

    try:
        dominio = cargar_dominio()
        configurar_perfil(cargar_perfil())
        configurar_idioma(cargar_paquete(dominio.get("idioma", "es"), proyecto=Path.cwd()))
        cfg_rec = config_recuperacion(cargar_proyecto())
    except Exception as e:  # noqa: BLE001 -- se informa como error de configuración
        raise ErrorConfiguracion(str(e)) from e
    vigente, version = cfg_rec["version_coleccion"], version_para_indexar(cfg_rec)
    if version != vigente:
        _con_version(Path(rutas.MOTOR).read_text(encoding="utf-8"), version)  # que se pueda escribir se comprueba antes
    resumen = ejecutar_ingesta(carpeta_corpus=carpeta_corpus, cfg_rec=cfg_rec, version_coleccion=version,
                               con_imagenes=bool(dominio.get("imagenes_documento")))
    if version != vigente:
        fijar_version_coleccion(version)
        resumen.version_anterior, resumen.version_nueva = vigente, version
    if (cargar_proyecto().get("v2") or {}).get("expandir_sinonimos", True):
        from ipsis.indice.qdrant import cargar_estadisticas
        from ipsis.indice.sinonimos import diccionario_del_indice
        from ipsis.lenguaje.entidades import idioma_activo

        informar("lexico")  # aquí y no en la primera pregunta: recorrer los diccionarios toma unos segundos
        diccionario_del_indice(resumen.nombre_coleccion, idioma_activo(), cargar_estadisticas(resumen.nombre_coleccion))
    return resumen


def version_para_indexar(cfg_rec: dict) -> int:
    """La versión de la colección donde construir: la vigente si está libre y, si no, la siguiente a la mayor que haya.

    Una versión ocupada puede ser también un índice que quedó a medias. En el modo ``legacy`` el índice se rehace en su sitio."""
    from ipsis.indice.qdrant import crear_cliente_qdrant, nombre_coleccion_versionada

    vigente = cfg_rec["version_coleccion"]
    if cfg_rec.get("preparacion", {}).get("modo") != "estructural_v1" or not Path(cfg_rec["qdrant_path"]).is_dir():
        return vigente
    cliente = crear_cliente_qdrant(qdrant_path=cfg_rec["qdrant_path"], modo="local")
    try:
        nombres = [c.name for c in cliente.get_collections().collections]
    finally:
        cliente.close()
    serie = nombre_coleccion_versionada(cfg_rec["coleccion_base"], cfg_rec["modelo"], 0).removesuffix("0")
    patron = re.compile(re.escape(serie) + r"(\d+)(?:__.+)?")
    ocupadas = {int(m[1]) for nombre in nombres if (m := patron.fullmatch(nombre))}
    return max(ocupadas) + 1 if vigente in ocupadas else vigente


def _con_version(texto: str, version: int) -> str:
    """``engine.yaml`` con otra ``collection_version``: cambia solo esa línea o, si falta, la agrega a su bloque."""
    nuevo, n = re.subn(r"^([ \t]*(?:collection_version|version_coleccion):[ \t]*)\d+([ \t]*(?:#.*)?)$",
                       rf"\g<1>{version}\g<2>", texto, count=1, flags=re.MULTILINE)
    for bloque, clave in (("retrieval", "collection_version"), ("recuperacion", "version_coleccion")):
        if not n:
            nuevo, n = re.subn(rf"^({bloque}:[ \t]*(?:#.*)?\n(?:[ \t]*(?:#.*)?\n)*)([ \t]+)(?=\w)",
                               rf"\g<1>\g<2>{clave}: {version}\n\g<2>", texto, count=1, flags=re.MULTILINE)
    if not n:
        raise ErrorConfiguracion(t("app.no_collection_version", path=rutas.MOTOR, version=version))
    return nuevo


def fijar_version_coleccion(version: int, ruta_motor: str = rutas.MOTOR) -> None:
    """Escribe ``collection_version`` en ``config/engine.yaml`` y conserva el resto, comentarios incluidos."""
    ruta = Path(ruta_motor)
    ruta.write_text(_con_version(ruta.read_text(encoding="utf-8"), version), encoding="utf-8")


def corpus_cambio(indice, cfg_rec: dict, carpeta_corpus: str = rutas.DOCUMENTOS) -> bool:
    """Compara el corpus actual con el indexado. Si la huella de archivos coincide
    no hace falta parsear; si difiere o falta (manifiesto anterior), se recalcula
    el ``hash_corpus`` exacto, que es lo que decide."""
    from ipsis.ingesta.ingesta import huella_archivos, huella_corpus

    if indice.hash_archivos and huella_archivos(carpeta_corpus, cfg_rec) == indice.hash_archivos:
        return False
    return huella_corpus(carpeta_corpus, cfg_rec) != indice.hash_corpus


def indice_desactualizado(carpeta_corpus: str = rutas.DOCUMENTOS) -> bool:
    """``True`` si el proyecto tiene documentos y su índice falta, no le sirve a su perfil o no los incluye tal como están.

    Un catálogo al día no lo garantiza: ``ipsis load`` y el panel agregan documentos sin indexarlos."""
    from ipsis.aplicacion.proyecto import estado_indice
    from ipsis.configuracion.carga import cargar_dominio, config_recuperacion
    from ipsis.ingesta.catalogo import entradas_vigentes
    from ipsis.lenguaje.paquete import cargar_paquete

    if not Path(rutas.MOTOR).is_file() or not Path(rutas.CATALOGO).is_file() or not entradas_vigentes(rutas.CATALOGO):
        return False
    dominio = cargar_dominio()
    stemmer = cargar_paquete(dominio.get("idioma", "es"), proyecto=Path.cwd()).stemmer
    indice = estado_indice(dominio.get("perfil", "light"), stemmer=stemmer)
    return indice.estado != "compatible" or corpus_cambio(indice, config_recuperacion(), carpeta_corpus)


def _indice_con_texto():
    """``(colección, contextos_sha256)`` del índice vigente, o ``None`` si no hay o no guarda el texto de sus documentos."""
    from ipsis.configuracion.carga import config_recuperacion
    from ipsis.indice.manifiesto import cargar_manifiesto
    from ipsis.indice.qdrant import nombre_coleccion_versionada

    cfg = config_recuperacion()
    nombre = nombre_coleccion_versionada(cfg["coleccion_base"], cfg["modelo"], cfg["version_coleccion"])
    try:
        huella = (cargar_manifiesto(nombre).preparacion or {}).get("contextos_sha256")
    except FileNotFoundError:
        return None
    return (nombre, huella) if huella else None


def imagenes_pendientes(carpeta_corpus: str = "documents") -> bool:
    """``True`` si el proyecto muestra las imágenes y las de su índice faltan o cambiaron."""
    from ipsis.configuracion.carga import cargar_dominio
    from ipsis.ingesta.imagenes import imagenes_desactualizadas

    if not cargar_dominio().get("imagenes_documento"):
        return False
    indice = _indice_con_texto()
    return indice is not None and imagenes_desactualizadas(*indice, carpeta_corpus)


def indexar_imagenes_del_proyecto(carpeta_corpus: str = "documents"):
    """Guarda las imágenes de un índice que ya existe, sin volver a indexar el texto."""
    from ipsis.indice.contextos import cargar_contextos
    from ipsis.indice.manifiesto import cargar_manifiesto
    from ipsis.ingesta.imagenes import indexar_imagenes

    nombre, huella = _indice_con_texto()
    _, documentos = cargar_contextos(cargar_manifiesto(nombre), incluir_documentos=True)
    return indexar_imagenes(nombre, list(documentos.values()), huella, carpeta_corpus)


__all__ = ["ErrorConfiguracion", "archivos_de_ruta", "avisos_de_ocr", "cargar_documentos", "corpus_cambio",
           "fijar_version_coleccion", "imagenes_pendientes", "indexar_imagenes_del_proyecto", "indexar_proyecto",
           "indice_desactualizado", "version_para_indexar"]
