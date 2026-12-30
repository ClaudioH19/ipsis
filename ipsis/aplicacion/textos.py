"""Lo que dice el asistente en la terminal, en el idioma del proyecto: las mismas frases fijas del widget."""
from __future__ import annotations

from pathlib import Path

from ipsis.configuracion import rutas
from ipsis.configuracion.carga import cargar_dominio
from ipsis.indice.lectura_documento import plegar
from ipsis.recursos.mensajes import idioma_interfaz


class Textos:
    """La interfaz y los bancos de frases del idioma del proyecto. Las ayudas de la terminal van aparte, en el idioma de
    la consola (``IPSIS_LANG``)."""

    def __init__(self) -> None:
        from ipsis.lenguaje.paquete import cargar_paquete
        from ipsis.lenguaje.voz import voz_del_widget

        idioma = proyecto_actual().get("idioma") or idioma_interfaz()
        self.interfaz = dict(cargar_paquete(idioma, proyecto=Path.cwd()).interfaz)
        self._bancos = voz_del_widget(idioma)["messages"]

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
