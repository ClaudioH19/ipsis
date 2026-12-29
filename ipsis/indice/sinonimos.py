"""Los sinónimos de diccionario que sirven para un índice, guardados junto a él (ADR 0017).

``.ipsis/index/<colección>.synonyms.json`` es una caché: se calcula al indexar, o al abrir un índice que no la tenga, y se
rehace si cambian los documentos, el idioma o los diccionarios. Sin ella (o sin poder escribirla) la búsqueda es la misma.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path

from ipsis.configuracion import rutas
from ipsis.lenguaje.sinonimos import DiccionarioCorpus, construir_diccionario, huella_lexica

_log = logging.getLogger(__name__)


def ruta_sinonimos(coleccion: str, directorio=rutas.INDICE) -> Path:
    return Path(directorio) / f"{coleccion}.synonyms.json"


def _huella(paquete, estadisticas) -> str:
    h = hashlib.sha256(huella_lexica(paquete).encode())
    h.update("\n".join(sorted(estadisticas.df)).encode("utf-8"))
    return "sha256:" + h.hexdigest()


def diccionario_del_indice(coleccion: str, paquete, estadisticas, directorio=rutas.INDICE) -> DiccionarioCorpus:
    if paquete is None or getattr(paquete, "respaldo", False) or not getattr(estadisticas, "df", None):
        return DiccionarioCorpus()
    ruta, huella = ruta_sinonimos(coleccion, directorio), _huella(paquete, estadisticas)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
        if datos["key"] == huella:
            return DiccionarioCorpus({p: [(f, r) for f, r in pares] for p, pares in datos["pairs"].items()},
                                     datos["by_stem"], frozenset(datos["known"]))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass  # no está, está a medias o es de otra versión: se calcula
    diccionario = construir_diccionario(paquete, estadisticas)
    temporal = ruta.with_name(ruta.name + ".tmp")
    try:
        temporal.write_text(json.dumps({"key": huella, "pairs": diccionario.pares, "by_stem": diccionario.por_raiz,
                                        "known": sorted(diccionario.conocidas)}, ensure_ascii=False), encoding="utf-8")
        os.replace(temporal, ruta)
    except OSError as error:
        _log.warning("no se pudo guardar %s: %s", ruta, error)
    return diccionario
