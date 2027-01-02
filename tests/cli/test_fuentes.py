"""La respuesta en la terminal: una fuente abierta, las demás por su nombre, y el texto siempre literal."""
from __future__ import annotations

import argparse
from types import SimpleNamespace

import pytest

from ipsis.cli.comandos.chat import ComandoChat
from ipsis.cli.fuentes import (EXTRACTO, Pila, lineas_contexto, lineas_pasaje, lineas_pistas, lineas_respuesta, pintar,
                               tramo_mostrado)

RELLENO = "La inscripción se realiza en la secretaría durante las dos primeras semanas del semestre. " * 6
DATO = "La {0} dura {1} horas cronológicas."


@pytest.fixture(autouse=True)
def _proyecto(monkeypatch, tmp_path):
    """Consola en inglés y proyecto en español: cada texto va en el idioma que le toca."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config/assistant.yaml").write_text(
        "assistant_name: Folio\nlanguage: es\nprofile: light\ndocument_images: true\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("IPSIS_LANG", "en")


def fuente(nombre, horas, *, base=0, seccion="Artículo 1", **extra):
    texto = RELLENO + DATO.format(nombre, horas)
    return {"doc_id": "reglamento", "version": "1", "doc_titulo": "Reglamento", "seccion": f"Reglamento > {seccion}",
            "alcance": nombre, "texto": texto, "offset_inicio": base,
            "offset_extracto_inicio": base + len(RELLENO), **extra}


def contrato(*fuentes, forma="variantes", mas="cursor-1", **extra):
    return {"fragmentos": list(fuentes), "forma_resultados": forma, "has_more": bool(mas), "continuation": mas, **extra}


CASOS = (fuente("Práctica I", 160), fuente("Práctica II", 320, base=5000, seccion="Artículo 2"),
         fuente("Práctica inicial", 80, base=9000, seccion="Artículo 3"))


def texto(lineas) -> str:
    return "\n".join("".join(trozo for trozo, _ in linea) for linea in lineas)


def textos():
    from ipsis.aplicacion.textos import Textos

    return Textos()


# --- vista ----------------------------------------------------------------------------------
def test_una_fuente_abierta_empieza_donde_coincidio_y_las_demas_quedan_en_una_linea():
    salida = texto(lineas_respuesta(Pila(contrato(*CASOS), "¿cuántas horas dura?"), textos(), 80))
    assert salida.startswith("  Puede cambiar según tu caso. ¿Cuál es el tuyo?\n\n  1  Práctica I · La más cercana\n")
    assert "     … La Práctica I dura 160 horas cronológicas.\n     Artículo 1, Reglamento\n" in salida
    assert "\n  2  Práctica II\n  3  Práctica inicial" in salida
    assert "320" not in salida and salida.count("La más cercana") == 1 and "%" not in salida


def test_ask_muestra_todas_con_su_pasaje_y_en_el_mismo_orden():
    salida = texto(lineas_respuesta(Pila(contrato(*CASOS), "horas"), textos(), todas=True))
    assert [salida.index(h) for h in ("160 horas", "320 horas", "80 horas")] == sorted(
        salida.index(h) for h in ("160 horas", "320 horas", "80 horas"))


def test_el_pasaje_es_literal_y_no_pasa_del_extracto():
    largo = {**CASOS[0], "texto": "palabra literal " * 200, "offset_extracto_inicio": None}
    pila = Pila(contrato(largo), "algo")
    lineas = texto(lineas_pasaje(pila.abierta, 60)).split("\n")
    pasaje = " ".join(lineas)
    assert pasaje.endswith("…") and pasaje[:-1] in largo["texto"] and EXTRACTO - 20 < len(pasaje) <= EXTRACTO + 1
    assert max(map(len, lineas)) <= 60
    assert max(map(len, texto(lineas_respuesta(pila, textos(), 40)).split("\n"))) <= 40


def test_varias_preguntas_numeran_las_fuentes_de_corrido_y_avisan_lo_no_buscado():
    pila = Pila(contrato(*CASOS[:2], grupos_preguntas=[
        {"pregunta": "¿Cuánto dura?", **contrato(CASOS[0])}, {"pregunta": "¿Y el casino?", **contrato()},
        {"pregunta": "¿Y la otra?", **contrato(CASOS[1])}], preguntas_sin_buscar=["¿Y la quinta?"]), "todo junto")
    salida = texto(lineas_respuesta(pila, textos(), 80))
    assert "Pregunta 1 de 3: ¿Cuánto dura?" in salida and "Pregunta 2 de 3: ¿Y el casino?" in salida
    assert "\n  2  Práctica II" in salida and "- ¿Y la quinta?" in salida
    assert pila.abrir(2).nombre == "Práctica II" and pila.abrir(3) is None


def test_una_fila_de_datos_se_lee_campo_por_campo():
    def celdas(fila, valores):
        return [{"column": i, "text": v, "offset_start": fila * 40 + i * 10, "offset_end": fila * 40 + i * 10 + 9}
                for i, v in enumerate(valores)]

    tabla = {"kind": "table", "offset_start": 0, "offset_end": 90, "text": "producto | precio | nota\nTaladro | 59990 |",
             "rows": [{"header": True, "cells": celdas(0, ("producto", "precio", "nota"))},
                      {"cells": celdas(1, ("Taladro", "59990", ""))}]}
    f = {"doc_id": "inv", "version": "1", "doc_titulo": "Inventario", "seccion": "Taladro", "texto": "x" * 90,
         "offset_inicio": 0, "bloques_fuente": [tabla]}
    salida = texto(lineas_respuesta(Pila(contrato(f, forma="neutral"), "precio"), textos(), 80))
    assert "     producto  Taladro\n     precio    59990\n     Inventario" in salida and "nota" not in salida


def _con_tabla(antes, n, despues=""):
    texto, filas = antes, []
    for i, valores in enumerate([("Cuenta", "2023"), *((f"Cuenta número {k:03}", f"{k}.100") for k in range(n))]):
        texto += "\n" if i else ""
        celdas = []
        for j, v in enumerate(valores):
            texto += " | " if j else ""
            celdas.append({"column": j, "text": v, "offset_start": len(texto), "offset_end": len(texto) + len(v)})
            texto += v
        filas.append({"header": i == 0, "cells": celdas})
    tabla = {"kind": "table", "offset_start": len(antes), "offset_end": len(texto), "text": texto[len(antes):], "rows": filas}
    return {"doc_id": "d", "version": "1", "doc_titulo": "Informe", "seccion": "Cuentas", "texto": texto + despues,
            "offset_inicio": 0, "bloques_fuente": [tabla]}


def _pasaje(f, desde):
    f["offset_extracto_inicio"] = f["texto"].index(desde)
    return texto(lineas_pasaje(Pila(contrato(f, forma="neutral"), "x").fuentes[0], 80))


def test_una_tabla_no_se_corta_y_conserva_el_texto_de_al_lado():
    f = _con_tabla(RELLENO + "\n\nLas cuentas son estas:\n\n", 4, "\n\n" + RELLENO)
    salida = _pasaje(f, "Las cuentas")
    assert salida.startswith("… Las cuentas son estas:\n\nCuenta") and "Cuenta número 003   3.100" in salida
    assert _pasaje(f, "Cuenta número 002").startswith("Cuenta              2023\nCuenta número 000")


def test_de_una_tabla_larga_salen_sus_columnas_y_las_filas_que_coincidieron():
    salida = _pasaje(_con_tabla("", 90), "Cuenta número 050").split("\n")
    assert salida[0].split() == ["Cuenta", "2023"] and salida[1].startswith("Cuenta número 050") and salida[-1] == "…"
    assert 10 <= len(salida) <= 30


def test_acepta_la_respuesta_publica_de_ask():
    publica = {"result_shape": "documents", "fragments": [
        {"doc_id": d, "doc_title": d, "section": "Plazos", "version": "1", "offset_start": 0, "offset_end": 9,
         "text": "Diez días"} for d in ("Manual", "Guía")]}
    salida = texto(lineas_respuesta(Pila(publica, "plazo"), textos(), 80))
    assert "1  Plazos · Manual · La más cercana" in salida and "2  Plazos · Guía" in salida


def test_un_documento_no_puede_mover_el_cursor_ni_dar_formato(capsys):
    f = {**CASOS[0], "texto": "[bold]cita\x1b[2J literal[/bold]", "offset_extracto_inicio": None}
    pintar(lineas_respuesta(Pila(contrato(f), "x"), textos()))
    salida = capsys.readouterr().out
    assert "[bold]cita[2J literal[/bold]" in salida and "\x1b" not in salida


def test_el_contexto_marca_el_pasaje_y_nombra_las_vecinas():
    cuerpo = "Artículo 1\nPrimera frase.\nLa clave dura 90 días.\nÚltima frase."
    a = 100 + cuerpo.index("La clave")
    tramo = {"seccion": "Artículo 1", "texto": cuerpo, "offset_inicio": 100, "bloques": [], "anterior": None,
             "siguiente": {"seccion": "Artículo 2", "offset_inicio": 200}}
    salida = texto(lineas_contexto(tramo, "Manual", (a, a + 22), textos(), 60)).split("\n")
    assert [linea for linea in salida if "│" in linea] == ["  │ La clave dura 90 días."]
    assert salida[0] == "  Manual" and salida[-1] == "  ↓ Siguiente: Artículo 2" and "Comienzo" in salida[-2]


def test_marca_palabras_enteras_de_la_pregunta():
    f = {**CASOS[0], "texto": "La DURACIÓN es de 160 horas; ahora no.", "offset_extracto_inicio": None}
    lineas = lineas_pasaje(Pila(contrato(f), "x").abierta, 80, "¿cuántas horas, qué duracion?")
    assert [trozo for trozo, estilo in lineas[0] if estilo == "clave"] == ["DURACIÓN", "horas"]


@pytest.mark.parametrize("publica", [False, True])
def test_dice_en_un_renglon_por_que_aparecio_y_resalta_eso(publica):
    """Sirve el contrato del motor (``ipsis chat``) y la respuesta pública (``ipsis ask``)."""
    hallada = {"term": "mandar", "forms": ["envío", "envíos"]} if publica else {"palabra": "mandar", "formas": ["envío", "envíos"]}
    campos = ("matched_terms", "missing_terms") if publica else ("halladas", "ausentes")
    f = {**CASOS[0], "texto": "El envío del plan con mandarinas.", "offset_extracto_inicio": None, campos[0]: [hallada], campos[1]: ["online"]}
    pila = Pila(contrato(f, CASOS[1]), "mandar online")
    salida = texto(lineas_respuesta(pila, textos(), 80))
    assert "Práctica I · La más cercana\n     Coincide en: envío · No menciona: online\n     El envío" in salida
    assert salida.count("Coincide en") == 1                                       # solo en la fuente abierta
    assert [trozo for trozo, estilo in lineas_pasaje(pila.abierta, 80, "mandar online")[0] if estilo == "clave"] == ["envío"]


def test_las_pistas_no_se_parten():
    assert texto(lineas_pistas(["uno dos", "tres cuatro", "cinco"], 24)) == "  uno dos · tres cuatro\n  cinco"


# --- conversación ---------------------------------------------------------------------------
class Motor:
    def __init__(self, paginas):
        self.paginas, self.pedidas = list(paginas), []
        self.lector_documentos = SimpleNamespace(leer=self._leer)

    def _leer(self, doc_id, version, offset):
        n = offset // 5000
        return {"seccion": f"Artículo {n + 1}", "texto": f"Texto completo {n + 1}.", "offset_inicio": n * 5000,
                "bloques": [], "anterior": {"seccion": "Antes", "offset_inicio": 0} if n else None,
                "siguiente": None if n else {"seccion": "Artículo 2", "offset_inicio": 5000}}

    def continuar(self, pregunta, sesion, cursor):
        from ipsis.aplicacion.consulta import ContinuacionInvalida

        self.pedidas.append((pregunta, cursor))
        if not self.paginas:
            raise ContinuacionInvalida
        return SimpleNamespace(contrato_http=self.paginas.pop(0))


def conversar(monkeypatch, capsys, lineas, *, paginas=(), primera=None, construir=None):
    motor, pendientes = Motor(paginas), iter(lineas)
    monkeypatch.setattr("ipsis.aplicacion.consulta.diagnosticar_pregunta", lambda pregunta, _motor: SimpleNamespace(
        estado="ok", respuesta="Sin resultados.", evidencias=[], contrato=primera or contrato(*CASOS)))

    def entrada(_prompt):
        try:
            return next(pendientes)
        except StopIteration:
            raise EOFError from None

    chat = ComandoChat(entrada=entrada, construir_motor=construir or (lambda: motor))
    assert chat.ejecutar(argparse.Namespace(diagnostico=False)) == 0
    return capsys.readouterr().out, motor


def test_un_numero_o_open_abren_otra_fuente_sin_volver_a_buscar(monkeypatch, capsys):
    salida, _ = conversar(monkeypatch, capsys, ["¿cuánto dura?", "2", "/open 3", "/open 9", "/open"])
    primera, segunda, tercera = salida.split("160 horas")[0], salida.split("160 horas")[1], salida.split("320 horas")[1]
    assert "Práctica II" in primera + segunda and "80 horas" in tercera
    assert salida.count("Type a number from 1 to 3") == 2
    assert "A number from 1 to 3 opens that source · /context reads around it · /more finds others" in salida


def test_more_agrega_fuentes_con_numeros_nuevos_y_conserva_las_anteriores(monkeypatch, capsys):
    otra = fuente("Convalidación", 40, base=20000, seccion="Artículo 9")
    salida, motor = conversar(monkeypatch, capsys, ["¿cuánto dura?", "/more", "1", "4", "/more"],
                              paginas=[contrato(CASOS[2], otra, mas=None)])
    assert motor.pedidas == [("¿cuánto dura?", "cursor-1")]  # sin más páginas no se vuelve a pedir
    assert "  4  Convalidación" in salida and salida.count("160 horas") == 2 and salida.count("40 horas") == 2
    assert textos()["search_exhausted"] in salida


def test_more_vencido_lo_explica(monkeypatch, capsys):
    salida, _ = conversar(monkeypatch, capsys, ["¿cuánto dura?", "/more"])
    assert textos()["search_expired"] in salida


def test_context_lee_la_seccion_y_avanza_por_el_documento(monkeypatch, capsys):
    salida, _ = conversar(monkeypatch, capsys, ["¿cuánto dura?", "/context", "/context next", "/context next", "/context x"])
    assert salida.index("Texto completo 1.") < salida.index("Texto completo 2.") and salida.count("Texto completo") == 2
    assert "/context next goes on" in salida and textos()["reader_end"] in salida and "Use /context," in salida


def test_sin_una_pregunta_previa_se_explica_que_falta(monkeypatch, capsys):
    salida, _ = conversar(monkeypatch, capsys, ["/open 1", "/more", "/context"])
    assert salida.count("Ask a question first.") == 3


def test_un_numero_sin_fuentes_es_una_pregunta(monkeypatch, capsys):
    salida, _ = conversar(monkeypatch, capsys, ["1492"], primera={"fragmentos": []})
    assert "Sin resultados." in salida


def test_un_motor_que_no_abre_no_cierra_la_conversacion(monkeypatch, capsys):
    motores = iter([Motor([])])

    def construir():
        try:
            return next(motores)
        except StopIteration:
            raise RuntimeError("índice ocupado") from None

    salida, _ = conversar(monkeypatch, capsys, ["¿cuánto dura?", "/reload", "/context", "/help"], construir=construir)
    assert "índice ocupado" in salida and "/doctor" in salida and salida.count("Commands:") == 1


def _con_casos(primero, segundo, **corte):
    cuerpo = f"La práctica industrial {primero}\nLa práctica profesional {segundo}"
    b = cuerpo.index("\n") + 1
    lugares = [(0, b - 1, cuerpo.index("práctica industrial"), len("práctica industrial")),
               (b, len(cuerpo), cuerpo.index("práctica profesional"), len("práctica profesional"))]
    casos = [{"offset_start": 100 + i, "offset_end": 100 + f, "name_start": 100 + n, "name_end": 100 + n + m,
              **({"excerpt_end": 100 + min(f, i + corte["hasta"])} if corte else {})} for i, f, n, m in lugares]
    return {"doc_id": "d", "version": "1", "doc_titulo": "Reglamento", "seccion": "Art. 3", "texto": cuerpo, "offset_inicio": 100, "casos": casos}


@pytest.mark.parametrize("publica", [False, True])
def test_cada_caso_va_en_su_parrafo_con_su_nombre_en_negrita(publica):
    f = _con_casos("dura ocho semanas.", "dura diez semanas.")
    if publica:  # ``ipsis ask`` recibe los nombres de la API
        f = {"doc_id": "d", "version": "1", "doc_title": "Reglamento", "section": "Art. 3", "text": f["texto"], "offset_start": 100, "cases": f["casos"]}
    lineas = lineas_pasaje(Pila({"fragments" if publica else "fragmentos": [f]}, "x").abierta, 80, "")
    assert texto(lineas) == "La práctica industrial dura ocho semanas.\n\nLa práctica profesional dura diez semanas."
    assert [" ".join(t for t, estilo in linea if estilo == "clave") for linea in lineas if linea] == ["práctica industrial", "práctica profesional"]


def test_si_no_caben_se_lee_el_comienzo_de_cada_caso():
    f = _con_casos("dura ocho semanas. " + "Más detalles. " * 40, "dura diez semanas.", hasta=42)
    pila = Pila(contrato(f), "x")
    assert texto(lineas_pasaje(pila.abierta, 80)) == ("La práctica industrial dura ocho semanas. …\n\nLa práctica profesional dura diez semanas.")
    assert tramo_mostrado(pila.abierta) == (100, 100 + len(f["texto"]))            # /context marca desde el primero hasta el último
