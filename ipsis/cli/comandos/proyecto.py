"""Grupo proyecto: crear y configurar el proyecto del cliente."""
from __future__ import annotations

import argparse

from ipsis.aplicacion.proyecto import (
    ProyectoExistente,
    configurar,
    idioma_con_respaldo,
    inicializar_proyecto,
)
from ipsis.cli.base import Comando, aceptar_perfil_retirado
from ipsis.recursos.mensajes import t


class ComandoInit(Comando):
    nombre = "init"
    ayuda = "init.help"

    def registrar(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--assistant-name", dest="nombre_asistente", default=None, help=t("init.opt_name"))
        parser.add_argument("--domain-description", dest="descripcion_dominio", default=None,
                            help=t("init.opt_description"))
        parser.add_argument("--language", dest="idioma", default=None, help=t("init.opt_language"))
        parser.add_argument("--force", action="store_true", help=t("init.opt_force"))
        aceptar_perfil_retirado(parser)

    def ejecutar(self, args: argparse.Namespace) -> int:
        try:
            inicio = inicializar_proyecto(args.nombre_asistente, args.descripcion_dominio, args.idioma,
                                          forzar=args.force)
        except ProyectoExistente as e:
            print(t("init.exists", path=e))
            return 1
        except ValueError as e:
            print(t("cli.error", error=e))
            return 1

        nuevo = inicio.nuevo
        if inicio.creo_estilos:
            print(t("init.styles_created"))
        print(t("init.done", path=inicio.ruta_asistente))
        print(t("init.name", value=nuevo["nombre_asistente"]))
        print(t("init.description", value=nuevo["descripcion_dominio"]))
        print(t("init.language", value=nuevo["idioma"]))
        if idioma_con_respaldo(nuevo["idioma"]):
            print(t("init.fallback_note", language=nuevo["idioma"]))
        print(t("init.visitors"))
        print(t("init.corpus_ready", path=inicio.ruta_catalogo))
        print(t("init.engine_created" if inicio.creo_motor else "init.engine_kept"))
        print(t("init.domain_created" if inicio.creo_dominio else "init.domain_kept"))
        print(t("init.next"))
        return 0


class ComandoConfigurar(Comando):
    nombre = "configure"
    ayuda = "configure.help"

    def registrar(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("pares", nargs="+", metavar="key=value", help=t("configure.arg_pairs"))

    def ejecutar(self, args: argparse.Namespace) -> int:
        pares: dict[str, str] = {}
        for par in args.pares:
            if "=" not in par:
                print(t("configure.bad_pair", pair=par))
                return 1
            clave, _, valor = par.partition("=")
            pares[clave.strip()] = valor.strip()

        try:
            nuevo = configurar(pares)
        except ValueError as e:
            print(t("cli.error", error=e))
            return 1

        print(t("configure.done"))
        for clave in pares:
            valor = nuevo
            for parte in clave.split("."):  # claves anidadas: query_log.enabled
                valor = valor[parte]
            print(t("configure.value", key=clave, value=valor))
        if "language" in pares and idioma_con_respaldo(nuevo["language"]):
            print(t("init.fallback_note", language=nuevo["language"]))
        return 0


__all__ = ["ComandoConfigurar", "ComandoInit"]
