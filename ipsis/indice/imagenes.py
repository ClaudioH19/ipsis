"""Almacén de las imágenes de los documentos de un índice (ADR 0016).

Un solo archivo junto al índice, ``.ipsis/index/<colección>.images.zip``: ``images.json`` dice qué imágenes hay y dónde van,
y el resto son las imágenes. No forma parte de lo que se busca: se puede crear, rehacer o borrar sin tocar el índice.
"""
from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

from ipsis.configuracion import rutas
from ipsis.nucleo.documentos import ImagenDocumento

VERSION = 1


def ruta_imagenes(coleccion: str, directorio=rutas.INDICE) -> Path:
    return Path(directorio) / f"{coleccion}.images.zip"


def guardar_imagenes(coleccion: str, contextos_sha256: str, extracciones: dict, directorio=rutas.INDICE) -> None:
    """Escribe el almacén de una vez: nunca queda a medias. ``extracciones``: ``doc_id`` → lo que se halló en él.

    ``contextos_sha256`` identifica el texto al que pertenecen estos lugares: con otro texto no sirven."""
    contenidos = {imagen_id: c for x in extracciones.values() for imagen_id, c in x.datos.items()}
    datos = {"version": VERSION, "contextos_sha256": contextos_sha256, "documentos": {
        doc_id: {"archivos": x.archivos, "imagenes": [i.model_dump(mode="json") for i in x.imagenes]}
        for doc_id, x in extracciones.items()}}
    destino = ruta_imagenes(coleccion, directorio)
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(".zip.tmp")
    with zipfile.ZipFile(temporal, "w", zipfile.ZIP_STORED) as z:  # el WebP ya viene comprimido
        z.writestr("images.json", json.dumps(datos, ensure_ascii=False, sort_keys=True))
        for imagen_id, contenido in sorted(contenidos.items()):
            z.writestr(f"{imagen_id}.webp", contenido)
    os.replace(temporal, destino)


def leer_registro(coleccion: str, contextos_sha256: str, directorio=rutas.INDICE) -> dict | None:
    """Los ``documentos`` de ``images.json``; ``None`` si no hay almacén, no se entiende o es de otro texto."""
    try:
        with zipfile.ZipFile(ruta_imagenes(coleccion, directorio)) as z:
            datos = json.loads(z.read("images.json"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        return None
    vigente = datos.get("version") == VERSION and datos.get("contextos_sha256") == contextos_sha256
    return datos["documentos"] if vigente else None


class AlmacenImagenes:
    def __init__(self, archivo: Path, registro: dict):
        self._archivo = archivo
        self._por_documento = {doc_id: [ImagenDocumento.model_validate(i) for i in datos["imagenes"]]
                               for doc_id, datos in registro.items()}
        self._ids = {i.imagen_id for lista in self._por_documento.values() for i in lista}

    def en(self, documento, inicio: int, fin: int) -> list[dict]:
        """Las que están en ``[inicio, fin)`` o acompañan a algo suyo, en el orden del documento y con su lugar dentro de ese tramo."""
        salida = []
        for i in self._por_documento.get(documento.doc_id, []):
            if not (i.ancla_inicio < fin and inicio < i.ancla_fin or inicio < i.offset_inicio < fin):
                continue
            desde = min(max(i.offset_inicio, inicio), fin)
            salida.append({"imagen_id": i.imagen_id, "ancho": i.ancho, "alto": i.alto, "pagina": i.pagina,
                           "offset_inicio": desde, "offset_fin": max(desde, min(i.offset_fin, fin)),
                           "descripcion": i.descripcion,
                           "rotulos": " ".join(documento.texto_completo[i.offset_inicio:i.offset_fin].split()) or None
                           if i.pagina is not None else None,  # en Markdown el tramo es la marca, no un texto
                           "pie": documento.texto_completo[i.pie_inicio:i.pie_fin] if i.pie_inicio is not None else None})
        return salida

    def leer(self, imagen_id: str) -> bytes | None:
        """El WebP; ``None`` si esa imagen no es de este índice."""
        if imagen_id not in self._ids:
            return None
        try:
            with zipfile.ZipFile(self._archivo) as z:
                return z.read(f"{imagen_id}.webp")
        except (OSError, KeyError, zipfile.BadZipFile):
            return None


def cargar_imagenes(coleccion: str, contextos_sha256: str, directorio=rutas.INDICE) -> AlmacenImagenes | None:
    registro = leer_registro(coleccion, contextos_sha256, directorio)
    return AlmacenImagenes(ruta_imagenes(coleccion, directorio), registro) if registro is not None else None
