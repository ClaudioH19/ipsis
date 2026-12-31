"""La memoria de la conversación dentro del motor v2 y de ``/ask`` (ADR 0019)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ipsis.consulta.seguimiento import MemoriaConversacion
from ipsis.indice.estadisticas import EstadisticasLexicas
from ipsis.lenguaje.paquete import cargar_paquete
from ipsis.lenguaje.texto import terminos
from ipsis.servicio import api
from tests.consulta.test_motor_v2 import Recuperador, candidato, motor

PAQUETE = cargar_paquete("es")
VIATICO = "El viático diario es de 45.000 pesos dentro del país y de 150 dólares en el extranjero."
BIBLIOTECA = "La biblioteca abre de lunes a viernes. El préstamo de libros dura 14 días."
DOCUMENTOS = {"viaticos": VIATICO, "biblioteca": BIBLIOTECA}


class RecuperadorConDocumentos(Recuperador):
    estadisticas = EstadisticasLexicas.construir(DOCUMENTOS.values(), PAQUETE)
    falla = False

    def recuperar(self, consulta, limite, filtro=None):
        if self.falla:
            raise RuntimeError("índice caído")
        return super().recuperar(consulta, limite, filtro)

    def estadisticas_lexico(self):
        return self.estadisticas

    def documentos_con(self, raiz):
        return frozenset(d for d, texto in DOCUMENTOS.items() if raiz in terminos(texto, PAQUETE))

    @property
    def buscadas(self):
        return [c.contexto.get("pregunta_recuperacion", c.pregunta_original) for c, _ in self.consultas]


def _motor(memoria=True, **kwargs):
    m = motor(idioma=PAQUETE, memoria=MemoriaConversacion() if memoria else None, **kwargs)
    m.retriever = RecuperadorConDocumentos([candidato(VIATICO, "v"), candidato(BIBLIOTECA, "b", inicio=500)])
    return m


def _preguntar(m, pregunta, conversacion=None, **kw):
    m.retriever.consultas.clear()
    return m.consultar_con_presupuesto(pregunta, "s", conversacion=conversacion, **kw).contrato_http


TEMA = "¿Cuánto es el viático diario?"
SEGUIMIENTO = "¿y en el extranjero?"


def test_sin_memoria_nada_cambia_ni_aparece_en_el_contrato():
    m = _motor(memoria=False)
    _preguntar(m, TEMA)
    contrato = _preguntar(m, SEGUIMIENTO, "inventada", fuente_abierta="v")
    assert not {"conversacion", "heredado"} & set(contrato)
    assert m.retriever.buscadas == [SEGUIMIENTO]


def test_un_seguimiento_se_busca_con_el_tema_y_tambien_solo():
    m = _motor()
    charla = _preguntar(m, TEMA)["conversacion"]
    contrato = _preguntar(m, SEGUIMIENTO, charla)
    assert contrato["conversacion"] == charla and contrato["heredado"] == "viático diario"
    assert m.retriever.buscadas == ["¿y en el extranjero? viático diario", SEGUIMIENTO]


def test_un_tema_de_otro_documento_no_hereda_aunque_empiece_con_y():
    m = _motor()
    charla = _preguntar(m, TEMA)["conversacion"]
    assert "heredado" not in _preguntar(m, "¿y dónde queda la biblioteca?", charla)
    assert _preguntar(m, "¿y cuándo abre?", charla)["heredado"] == "biblioteca"  # el tema ya es otro


def test_las_conversaciones_intercaladas_no_se_mezclan_y_un_identificador_inventado_no_recupera_nada():
    m = _motor()
    a = _preguntar(m, TEMA)["conversacion"]
    b = _preguntar(m, "¿Cuánto dura el préstamo de libros?")["conversacion"]
    assert a != b and len(a) >= 32
    assert "viático" in _preguntar(m, SEGUIMIENTO, a)["heredado"]
    assert "viático" not in _preguntar(m, "¿y cuándo?", b)["heredado"]
    nueva = _preguntar(m, SEGUIMIENTO, "inventada")
    assert nueva["conversacion"] not in {a, b, "inventada"} and "heredado" not in nueva


def test_quitar_lo_heredado_busca_la_pregunta_sola_y_deja_la_conversacion_como_estaba():
    m = _motor()
    charla = _preguntar(m, TEMA)["conversacion"]
    _preguntar(m, "¿y con 90?", charla)
    contrato = _preguntar(m, "¿y con 90?", charla, heredar=False)
    assert "heredado" not in contrato and m.retriever.buscadas == ["¿y con 90?"]
    assert _preguntar(m, SEGUIMIENTO, charla)["heredado"] == "viático diario"  # ese mensaje no movió el tema


def test_un_saludo_pedir_mas_o_un_error_no_avanzan_la_conversacion():
    m = _motor(opciones={"resultados_n": 1})
    primera = _preguntar(m, TEMA)
    charla = primera["conversacion"]
    mas = m.continuar(TEMA, "s", primera["continuation"], conversacion=charla)
    assert "conversacion" not in mas.contrato_http
    m.retriever.falla = True
    with pytest.raises(RuntimeError):
        _preguntar(m, "¿Cuánto dura el préstamo de libros?", charla)
    m.retriever.falla = False
    assert _preguntar(m, SEGUIMIENTO, charla)["heredado"] == "viático diario"


def test_solo_cuenta_una_fuente_que_se_mostro_en_esa_conversacion():
    m = _motor()
    m.retriever.padres = {"b": SimpleNamespace(texto_fuente=BIBLIOTECA), "v": SimpleNamespace(texto_fuente=VIATICO)}
    pregunta = "¿cuántos dólares?"  # sin «y»: solo sigue el tema si la persona abrió la fuente que lo dice
    a = _preguntar(m, TEMA)["conversacion"]
    assert "heredado" not in _preguntar(m, pregunta, a)
    a = _preguntar(m, TEMA)["conversacion"]
    assert "heredado" not in _preguntar(m, pregunta, a, fuente_abierta="nunca-mostrada")
    a = _preguntar(m, TEMA)["conversacion"]
    assert _preguntar(m, pregunta, a, fuente_abierta="v")["heredado"] == "viático diario"


def test_varias_preguntas_en_un_mensaje_heredan_cada_una_lo_suyo():
    m = _motor()
    charla = _preguntar(m, TEMA)["conversacion"]
    contrato = _preguntar(m, "¿Y en el extranjero? ¿Cuánto dura el préstamo de libros?", charla)
    primera, segunda = contrato["grupos_preguntas"]
    assert primera["heredado"] == "viático diario" and "heredado" not in segunda


def test_quitar_lo_heredado_de_varias_preguntas_tambien_deshace_el_mensaje():
    m = _motor()
    charla = _preguntar(m, TEMA)["conversacion"]
    mensaje = "¿Y en el extranjero? ¿Cuánto dura el préstamo de libros?"
    _preguntar(m, mensaje, charla)
    grupos = _preguntar(m, mensaje, charla, heredar=False)["grupos_preguntas"]
    assert not any("heredado" in g for g in grupos)


def test_la_traza_distingue_la_busqueda_con_lo_heredado_de_la_propia():
    from ipsis.nucleo.traza import capturar_traza

    m = _motor()
    charla = _preguntar(m, TEMA)["conversacion"]
    with capturar_traza() as traza:
        _preguntar(m, SEGUIMIENTO, charla)
    origenes = [e["origen"] for e in traza.eventos if e["tipo"] == "recuperacion"]
    assert origenes[:2] == ["seguimiento", "principal"]


def test_el_registro_de_consultas_no_guarda_el_identificador_de_la_conversacion():
    import json

    from ipsis.aplicacion.registro import entrada_de_registro

    m = _motor()
    charla = _preguntar(m, TEMA)["conversacion"]
    entrada = entrada_de_registro(SEGUIMIENTO, m.consultar_con_presupuesto(SEGUIMIENTO, "s", conversacion=charla))
    assert charla not in json.dumps(entrada, ensure_ascii=False, default=str)
    assert entrada["salida"]["heredado"] == "viático diario"  # qué se buscó sí queda


# --- /ask ----------------------------------------------------------------------------------
def _ask(cliente, pregunta, **campos):
    r = cliente.post("/ask", json={"question": pregunta, "session_id": "s", **campos})
    assert r.status_code == 200, r.text
    return r.json()


def test_la_api_publica_la_conversacion_y_lo_heredado():
    cliente = TestClient(api.crear_app(_motor()))
    primera = _ask(cliente, TEMA)
    assert primera["conversation"] and "inherited" not in primera
    segunda = _ask(cliente, SEGUIMIENTO, conversation=primera["conversation"])
    assert segunda["conversation"] == primera["conversation"] and segunda["inherited"] == "viático diario"
    sola = _ask(cliente, SEGUIMIENTO, conversation=primera["conversation"], inherit=False)
    assert "inherited" not in sola


def test_con_la_opcion_apagada_la_api_ignora_esos_campos():
    cliente = TestClient(api.crear_app(_motor(memoria=False)))
    respuesta = _ask(cliente, SEGUIMIENTO, conversation="x", inherit=False, context_source="v")
    assert not {"conversation", "inherited"} & set(respuesta)


def test_viene_apagada_y_sus_limites_salen_de_engine_yaml():
    from ipsis.configuracion.esquemas import AsistenteConfig

    assert AsistenteConfig().memoria_conversacion is False
