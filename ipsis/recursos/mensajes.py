"""Catálogo de mensajes de la interfaz (CLI y servicio).

Los textos viven en ``ipsis/recursos/mensajes/es.yaml``, nunca en el código.
Una clave que falte es un error de programación.
"""
from __future__ import annotations

from functools import lru_cache
from importlib.resources import files

import yaml


def _aplanar(datos: dict, prefijo: str = "") -> dict[str, str]:
    plano: dict[str, str] = {}
    for clave, valor in datos.items():
        ruta = f"{prefijo}{clave}"
        if isinstance(valor, dict):
            plano.update(_aplanar(valor, ruta + "."))
        else:
            plano[ruta] = str(valor)
    return plano


@lru_cache(maxsize=None)
def catalogo() -> dict[str, str]:
    """Todas las claves, aplanadas (``load.done``)."""
    texto = files(__package__).joinpath("mensajes", "es.yaml").read_text(encoding="utf-8")
    return _aplanar(yaml.safe_load(texto) or {})


def t(clave: str, **valores) -> str:
    """El mensaje ``clave``, con ``valores`` sustituidos (``str.format``)."""
    return catalogo()[clave].format(**valores)


__all__ = ["catalogo", "t"]
