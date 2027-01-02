"""Lo que dice el asistente en la terminal: las mismas frases fijas del widget."""
from __future__ import annotations

from pathlib import Path

from ipsis.configuracion import rutas
from ipsis.configuracion.carga import cargar_dominio
from ipsis.indice.lectura_documento import plegar


class Textos:
    """La interfaz y los bancos de frases del asistente. Las ayudas de la terminal van aparte, en el catálogo de mensajes."""

    def __init__(self) -> None:
        from ipsis.lenguaje.paquete import cargar_paquete
        from ipsis.lenguaje.voz import voz_del_widget

        self.interfaz = dict(cargar_paquete(proyecto=Path.cwd()).interfaz)
        self._bancos = voz_del_widget()["messages"]

    def frase(self, banco: str, turno: int = 0, **valores) -> str:
        frases = self._bancos[banco]
        return frases[turno % len(frases)].format(**valores)

    def __getitem__(self, clave: str) -> str:
        return self.interfaz[clave]


def proyecto_actual() -> dict:
    """La configuración del proyecto de esta carpeta, o ``{}`` si no hay o no se puede leer."""
    if not Path(rutas.ASISTENTE).is_file():
        return {}
    try:
        return cargar_dominio()
    except Exception:  # noqa: BLE001 -- una configuración inválida la explica ipsis doctor
        return {}


__all__ = ["Textos", "plegar", "proyecto_actual"]
