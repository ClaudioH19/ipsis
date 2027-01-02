"""Patrón Command de la CLI.

Cada comando es una clase que registra sus opciones en ``argparse`` y, al
ejecutarse, llama a un caso de uso de ``ipsis.aplicacion`` y presenta el
resultado. No contiene lógica de negocio: si un comando necesita algo nuevo,
eso se escribe en ``ipsis/aplicacion/``. Los textos (``ayuda`` y mensajes)
son claves del catálogo de ``ipsis/recursos/mensajes``.
"""
from __future__ import annotations

import argparse
from abc import ABC, abstractmethod

from ipsis.recursos.mensajes import t


class Comando(ABC):
    """Una acción de la CLI: ``ipsis <nombre> …``."""

    nombre: str = ""
    ayuda: str = ""  # clave del catálogo de mensajes

    def registrar(self, parser: argparse.ArgumentParser) -> None:
        """Declara argumentos y opciones; todas con ``help``."""

    @abstractmethod
    def ejecutar(self, args: argparse.Namespace) -> int:
        """Corre el caso de uso y devuelve el código de salida."""


class Grupo:
    """Comando con subcomandos (``ipsis golden import``, ``ipsis widget theme …``)."""

    def __init__(self, nombre: str, ayuda: str, comandos: list) -> None:
        self.nombre = nombre
        self.ayuda = ayuda  # clave del catálogo de mensajes
        self.comandos = comandos


def registrar(subparsers, elemento: Comando | Grupo) -> None:
    """Agrega un comando o un grupo (recursivo) a ``subparsers``."""
    ayuda = t(elemento.ayuda)
    parser = subparsers.add_parser(elemento.nombre, help=ayuda, description=ayuda)
    if isinstance(elemento, Grupo):
        destino = f"{elemento.nombre.replace('-', '_')}_comando"
        hijos = parser.add_subparsers(dest=destino, required=True, metavar="<command>", help=t("cli.subcommand"))
        for comando in elemento.comandos:
            registrar(hijos, comando)
        return
    elemento.registrar(parser)
    parser.set_defaults(comando_cli=elemento)


def aceptar_perfil_retirado(parser: argparse.ArgumentParser) -> None:
    """``--profile`` se retiró (ADR 0003), pero los guiones y los Dockerfile ya generados lo pasan: se acepta sin efecto
    y no se ofrece en la ayuda."""
    parser.add_argument("--profile", dest="perfil", default=None, action=_PerfilRetirado, help=argparse.SUPPRESS)


class _PerfilRetirado(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None) -> None:
        setattr(namespace, self.dest, values)
        if values != "medium":  # pedía otra cosa de lo que va a obtener
            print(t("cli.profile_retired", profile=values))


def aceptar_idioma_retirado(parser: argparse.ArgumentParser) -> None:
    """ipsis trabaja solo en español (ADR 0022). ``--language`` se acepta sin efecto, fuera de la ayuda, para no romper
    los scripts que ya lo usan; si pide otro idioma, lo dice."""
    parser.add_argument("--language", action=_IdiomaRetirado, default=None, help=argparse.SUPPRESS)


class _IdiomaRetirado(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None) -> None:
        setattr(namespace, self.dest, values)
        if values.lower().replace("_", "-").split("-")[0] != "es":
            print(t("cli.language_retired", language=values))


__all__ = ["Comando", "Grupo", "aceptar_idioma_retirado", "aceptar_perfil_retirado", "registrar"]
