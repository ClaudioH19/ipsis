"""``ipsis help`` y ``ipsis chat``: el menú y el modo interactivo de la terminal.

En el modo interactivo lo que se escribe es una pregunta, y lo que empieza con
``/`` es un comando: los propios del modo (``/open``, ``/more``, ``/context``,
``/help``...) o cualquier comando de la CLI (``/doctor``, ``/index``, ``/load
./manuales``). El número de una fuente mostrada la abre. El motor se carga una vez
y se reutiliza. Antes de correr un comando de la CLI se cierra el motor (el
índice local de Qdrant no admite dos clientes); se vuelve a cargar con la
pregunta siguiente. Con ``conversation_memory``, una pregunta de seguimiento se
busca también con las palabras del tema, que siempre se muestran: ``/alone`` la
busca sin ellas y ``/new`` empieza otra conversación. La memoria vive en el
motor: cerrarlo también la olvida.
"""
from __future__ import annotations

import argparse
import shlex

from ipsis.cli.base import Comando
from ipsis.recursos.mensajes import t


class ComandoAyuda(Comando):
    nombre = "help"
    ayuda = "help.help"

    def registrar(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("ruta_comando", metavar="command", nargs="*", help=t("help.arg_command"))

    def ejecutar(self, args: argparse.Namespace) -> int:
        if not args.ruta_comando:
            from ipsis.cli.menu import imprimir_menu

            imprimir_menu()
            return 0
        from ipsis.cli import main

        try:
            return main([*args.ruta_comando, "--help"])
        except SystemExit as salida:  # argparse termina tras imprimir la ayuda
            return int(salida.code or 0)


# Comandos propios del modo interactivo: nombre → clave de su descripción.
PROPIOS = {
    "/open": "chat.cmd_open",
    "/more": "chat.cmd_more",
    "/context": "chat.cmd_context",
    "/alone": "chat.cmd_alone",
    "/new": "chat.cmd_new",
    "/help": "chat.cmd_help",
    "/diagnostics": "chat.cmd_diagnostics",
    "/reload": "chat.cmd_reload",
    "/exit": "chat.cmd_exit",
}


class ComandoChat(Comando):
    nombre = "chat"
    ayuda = "chat.help"

    def __init__(self, entrada=None, construir_motor=None) -> None:
        self.entrada = entrada  # se inyecta en las pruebas; si no, la terminal o input()
        self.construir_motor = construir_motor
        self.motor = None
        self.pila = None  # las fuentes de la última respuesta (ipsis.cli.fuentes.Pila)
        self.tramo = None  # la sección que se está leyendo con /context
        self.textos = None
        self.conversacion = None  # la que emitió el motor, si el proyecto las recuerda (ADR 0019)
        self.elegida = None  # el chunk_id de la última fuente que la persona abrió
        self.ultima = None
        self.turno = 0
        self.estado = {"diagnostico": False}  # lo lee la barra inferior de la terminal

    @property
    def diagnostico(self) -> bool:
        return self.estado["diagnostico"]

    @diagnostico.setter
    def diagnostico(self, valor: bool) -> None:
        self.estado["diagnostico"] = bool(valor)

    def registrar(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--diagnostics", dest="diagnostico", action="store_true", help=t("chat.opt_diagnostics"))

    # --- motor ---------------------------------------------------------------------------
    def _motor(self):
        if self.motor is None:
            from ipsis.cli.progreso import actividad

            with actividad("engine"):
                if self.construir_motor is not None:
                    self.motor = self.construir_motor()
                else:
                    from ipsis.aplicacion.consulta import construir_motor_del_proyecto

                    self.motor = construir_motor_del_proyecto()
                    self.motor.calentar()
        return self.motor

    def _cerrar_motor(self) -> None:
        if self.motor is not None:
            cerrar = getattr(self.motor, "cerrar", None)
            if callable(cerrar):
                cerrar()
            self.motor = None

    # --- bucle ---------------------------------------------------------------------------
    def ejecutar(self, args: argparse.Namespace) -> int:
        self.diagnostico = bool(getattr(args, "diagnostico", False))
        entrada = self.entrada
        if entrada is None:
            from ipsis.cli.terminal import crear_entrada, imprimir_banner

            entrada = crear_entrada(self.estado)
            if entrada is not None:
                imprimir_banner()  # Folio, el proyecto y cómo pedir ayuda
            else:
                entrada = input
        if entrada is input or self.entrada is not None:
            print(t("chat.welcome"))
        try:
            while True:
                try:
                    linea = entrada("> ").strip()
                except EOFError:
                    print()
                    break
                except KeyboardInterrupt:
                    print(t("chat.cancelled"))
                    continue
                if not linea:
                    continue
                if linea in ("/exit", "/quit"):
                    break
                if linea.startswith("/"):
                    if self._comando(linea):
                        break
                elif linea.isdecimal() and self.pila and self.pila.abrir(int(linea)):
                    self._mostrar_elegida()
                else:
                    self._preguntar(linea)
        finally:
            self._cerrar_motor()
        print(t("chat.bye"))
        return 0

    def _comando(self, linea: str) -> bool | None:
        try:
            partes = shlex.split(linea[1:], posix=True) if linea[1:].strip() else []
        except ValueError as e:
            print(t("chat.invalid_command", error=e))
            return
        from ipsis.cli import construir_parser
        from ipsis.cli.resolucion import ComandoAmbiguo, informar_ambiguedad, informar_cambios, resolver

        try:
            partes, cambios = resolver(partes, construir_parser(),
                propios=[n[1:] for n in PROPIOS] + ["quit"], excluir=["chat"])
        except ComandoAmbiguo as error:
            informar_ambiguedad(error)
            return
        informar_cambios(cambios)
        if partes and partes[0] in ("exit", "quit"):
            return True
        if not partes or partes[0] == "help":
            propio = "/" + partes[1] if len(partes) == 2 else ""
            if propio in PROPIOS or propio == "/quit":
                print(t(PROPIOS.get(propio, "chat.cmd_exit")))
            elif len(partes) > 1:
                ComandoAyuda().ejecutar(argparse.Namespace(ruta_comando=partes[1:]))
            else:
                self._ayuda()
            return
        nombre = partes[0]
        if nombre == "diagnostics":
            valor = partes[1].lower() if len(partes) > 1 else ""
            self.diagnostico = (not self.diagnostico) if valor not in ("on", "off") else valor == "on"
            print(t("chat.diagnostics_on") if self.diagnostico else t("chat.diagnostics_off"))
            return
        if nombre in ("open", "more", "context", "alone", "new"):
            {"open": self._abrir, "more": self._mas, "context": self._contexto, "alone": self._sola,
             "new": self._otra_conversacion}[nombre](partes[1:])
            return
        if nombre == "reload":
            self._cerrar_motor()
            print(t("chat.reloaded"))
            return
        from ipsis.cli import main
        from ipsis.cli.menu import descripciones

        if nombre not in descripciones() or nombre == "chat":
            print(t("chat.unknown", command=nombre))
            return
        self._cerrar_motor()  # el índice local admite un solo cliente
        self.textos = None  # el comando pudo cambiar los textos del proyecto
        try:
            codigo = main(partes)
            if codigo == 130:
                print(t("chat.cancelled"))
        except SystemExit:
            pass  # argparse: --help o argumentos inválidos ya se informaron

    def _ayuda(self) -> None:
        print(t("chat.commands"))
        for nombre, clave in PROPIOS.items():
            print(f"  {nombre:14} {t(clave)}")
        print(f"  {'/<command>':14} {t('chat.cmd_any')}")
        print(t("terminal.options_help"))
        print(t("terminal.partial_help"))
        from ipsis.recursos.instalacion import INSTALAR

        print(t("terminal.install", command=INSTALAR))
        print(t("terminal.update"))
        print(t("terminal.no_activation"))

    def _con_motor(self, accion):
        """``accion(motor)``, o ``None`` tras explicar por qué no se pudo: la conversación nunca se cierra por eso."""
        from ipsis.aplicacion.consulta import ContinuacionInvalida, MotorNoListo

        try:
            return accion(self._motor())
        except ContinuacionInvalida:
            raise
        except KeyboardInterrupt:
            print(t("chat.cancelled"))
        except MotorNoListo as e:
            print(t("ask.not_ready", error=e))
            print(t("cli.action", action="/doctor"))
            self.motor = None
            return None
        except Exception as e:  # noqa: BLE001 -- índice bloqueado, modelo faltante, configuración inválida...
            print(t("ask.engine_failed", error=e))
            print(t("cli.action", action="/doctor"))
        self._cerrar_motor()
        return None

    def _preguntar(self, pregunta: str, heredar: bool = True) -> None:
        from ipsis.aplicacion.consulta import diagnosticar_pregunta, recuerda_conversacion
        from ipsis.cli.comandos.consulta import imprimir_diagnostico
        from ipsis.cli.progreso import actividad

        def consultar(motor):
            charla = {"conversacion": self.conversacion, "heredar": heredar,
                      "fuente_abierta": self.elegida} if recuerda_conversacion(motor) else {}
            with actividad("query"):
                return diagnosticar_pregunta(pregunta, motor, **charla)

        d = self._con_motor(consultar)
        if d is None:
            return
        self.pila = self.tramo = self.elegida = None
        self.ultima, self.conversacion = pregunta, d.contrato.get("conversacion") or self.conversacion
        if d.contrato.get("fragmentos"):
            from ipsis.cli.fuentes import Pila

            self.pila = Pila(d.contrato, pregunta)
            self._mostrar_respuesta()
        else:
            self._decir(d.respuesta, "frase", aire=True)
        if self.diagnostico:
            imprimir_diagnostico(d, respuesta=False)

    def _sola(self, _partes: list[str]) -> None:
        """La última pregunta, sin lo que heredó."""
        if self.pila is None or not self.pila.heredo:
            print(t("sources.alone_nothing"))
        else:
            self._preguntar(self.ultima, heredar=False)

    def _otra_conversacion(self, _partes: list[str]) -> None:
        self.conversacion = self.elegida = self.pila = self.tramo = None
        print(t("chat.new_started"))

    # --- fuentes -------------------------------------------------------------------------
    @staticmethod
    def _pintar(lineas) -> None:
        from ipsis.cli.fuentes import pintar

        pintar(lineas)

    def _decir(self, frase: str, estilo: str = "tenue", *, aire: bool = False) -> None:
        from ipsis.cli.fuentes import ancho_de_lectura, lineas_frase

        lineas = lineas_frase(frase, ancho_de_lectura(), estilo)
        self._pintar([[], *lineas, []] if aire else lineas)

    def _textos(self):
        from ipsis.aplicacion.textos import Textos

        if self.textos is None:
            self.textos = Textos()
        return self.textos

    @staticmethod
    def _con_imagenes() -> bool:
        from ipsis.aplicacion.textos import proyecto_actual

        return bool(proyecto_actual().get("imagenes_documento"))

    def _mostrar_respuesta(self) -> None:
        from ipsis.cli.fuentes import ancho_de_lectura, lineas_respuesta

        lineas = lineas_respuesta(self.pila, self._textos(), ancho_de_lectura(), turno=self.turno,
                                  imagenes=self._con_imagenes())
        self.turno += 1  # la frase cambia de una respuesta a otra, sin azar
        self._pintar([[], *lineas, [], *self._pistas(), []])

    def _mostrar_abierta(self, frase: str | None = None) -> None:
        from ipsis.cli.fuentes import ancho_de_lectura, lineas_frase, lineas_grupo

        self.tramo, ancho = None, ancho_de_lectura()
        grupo = self.pila.grupo_de(self.pila.abierta)
        lineas = lineas_grupo(self.pila, grupo, self._textos(), ancho, imagenes=self._con_imagenes())
        encabezado = [*lineas_frase(frase, ancho), []] if frase else []
        if self.pila.varias:
            encabezado += [*lineas_frase(grupo.pregunta, ancho, "tenue"), []]
        self._pintar([[], *encabezado, *lineas, [], *self._pistas(), []])

    def _mostrar_elegida(self) -> None:
        self.elegida = self.pila.abierta.datos.get("chunk_id")
        self._mostrar_abierta()

    def _pistas(self) -> list:
        """Qué se puede hacer con lo que hay en pantalla."""
        from ipsis.cli.fuentes import ancho_de_lectura, lineas_pistas

        grupo = self.pila.grupo_de(self.pila.abierta)
        n = len(self.pila.fuentes)
        pistas = [t("sources.hint_open", n=n)] if n > 1 else []
        pistas.append(t("sources.hint_context"))
        if grupo.continuacion:
            pistas.append(t("sources.hint_more"))
        if self.pila.heredo:
            pistas.append(t("sources.hint_alone"))
        return lineas_pistas(pistas, ancho_de_lectura())

    def _abrir(self, partes: list[str]) -> None:
        if self.pila is None:
            print(t("sources.ask_first"))
        elif len(partes) == 1 and partes[0].isdecimal() and self.pila.abrir(int(partes[0])):
            self._mostrar_elegida()
        else:
            print(t("sources.open_which", n=len(self.pila.fuentes)))

    def _mas(self, _partes: list[str]) -> None:
        """La página siguiente del mismo ranking, para la pregunta de la fuente abierta («Ninguna es la mía»)."""
        from ipsis.aplicacion.consulta import SESION_LOCAL, ContinuacionInvalida, recuerda_conversacion
        from ipsis.cli.progreso import actividad

        if self.pila is None:
            print(t("sources.ask_first"))
            return
        grupo = self.pila.grupo_de(self.pila.abierta)
        textos = self._textos()
        if not grupo.continuacion:
            self._decir(textos["multi_group_exhausted" if self.pila.varias else "search_exhausted"])
            return

        def continuar(motor):
            charla = {"conversacion": self.conversacion} if recuerda_conversacion(motor) else {}
            with actividad("query"):
                return motor.continuar(grupo.pregunta, SESION_LOCAL, grupo.continuacion, **charla)

        try:
            if self.motor is None:  # se cerró para correr un comando: el ranking vivía en él
                raise ContinuacionInvalida
            resultado = self._con_motor(continuar)
        except ContinuacionInvalida:
            grupo.continuacion = None
            self._decir(textos["search_expired"])
            return
        if resultado is None:
            return
        if self.pila.agregar(resultado.contrato_http, grupo):
            self._mostrar_abierta(textos.frase("results_retry", self.turno))
            self.turno += 1
        else:
            self._decir(textos["search_exhausted"])

    def _contexto(self, partes: list[str]) -> None:
        """Lee la sección de la fuente abierta y sus vecinas. Es la terminal de quien tiene los documentos, así que no
        depende de ``document_reading``, que decide qué ven los visitantes del widget."""
        from ipsis.cli.fuentes import ancho_de_lectura, lineas_contexto, lineas_pistas, tramo_mostrado

        if self.pila is None:
            print(t("sources.ask_first"))
            return
        if partes and partes[0] not in ("next", "previous"):
            print(t("sources.context_usage"))
            return
        fuente, textos = self.pila.abierta, self._textos()
        self.elegida = fuente.datos.get("chunk_id")
        f, pasaje, ancho = fuente.datos, tramo_mostrado(fuente), ancho_de_lectura()
        offset = pasaje[0]
        if partes and self.tramo is not None:
            vecino = self.tramo["siguiente" if partes[0] == "next" else "anterior"]
            if vecino is None:
                self._decir(textos["reader_end" if partes[0] == "next" else "reader_start"])
                return
            offset = vecino["offset_inicio"]
        def leer(motor):
            lector = getattr(motor, "lector_documentos", None)
            return (lector.leer(f.get("doc_id"), f.get("version"), offset) if lector is not None else None) or {}

        tramo = self._con_motor(leer)
        if tramo is None:
            return
        if not tramo:  # un índice que no guarda el texto del documento: lo que llegó con la fuente
            tramo = {"seccion": fuente.nombre, "texto": f["texto"], "offset_inicio": f["offset_inicio"],
                     "bloques": f.get("bloques_fuente")}
        self.tramo = {"anterior": None, "siguiente": None, **tramo}
        lineas = lineas_contexto(self.tramo, fuente.documento, pasaje, textos, ancho)
        pistas = [t(f"sources.hint_{p}") for p, v in (("previous", "anterior"), ("next", "siguiente")) if self.tramo[v]]
        self._pintar([[], *lineas, *([[], *lineas_pistas(pistas, ancho)] if pistas else []), []])


__all__ = ["ComandoAyuda", "ComandoChat", "PROPIOS"]
