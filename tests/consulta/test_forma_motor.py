"""La forma de la página en el motor v2 y en la API pública (P1.2): se describe, no se cambia lo publicado."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from ipsis.aplicacion.registro_base import LiteralOffsetsVerifier
from ipsis.consulta.v2 import MotorV2
from ipsis.nucleo.esquemas import ChunkRecord, RetrievalCandidate, RetrievalSignals
from ipsis.servicio.api import Fragmento, RespuestaConsulta, respuesta_publica

PREGUNTA = "¿Cuántas horas dura la práctica?"


def _candidato(cid, doc_id, ruta, alcance=None, rango=1):
    texto = f"Texto del fragmento {cid} sobre la práctica."
    metadata = {"alcance": alcance} if alcance else {}
    return RetrievalCandidate(chunk=ChunkRecord(chunk_id=cid, doc_id=doc_id, doc_titulo=doc_id.title(), version="1",
        texto_fuente=texto, texto_embedding=texto, offset_inicio=100 * rango, offset_fin=100 * rango + len(texto),
        seccion_path=ruta, tipo_contenido="parrafo", metadata=metadata),
        signals=RetrievalSignals(fusion_rank=rango, fusion_score=.04))


class Recuperador:
    def __init__(self, candidatos):
        self.candidatos = candidatos

    def recuperar(self, consulta, limite, filtro=None):
        return [c.model_copy(deep=True) for c in self.candidatos[:limite]]

    def calentar(self):
        pass

    def n_chunks(self):
        return len(self.candidatos)

    def inventario_entidades(self):
        return set()

    def estadisticas_lexico(self):
        return SimpleNamespace()


def _motor(candidatos, presentacion=None, **kwargs):
    opciones = {"presentacion": presentacion} if presentacion is not None else {}
    return MotorV2(retriever=Recuperador(candidatos), verificador=LiteralOffsetsVerifier(), opciones=opciones,
                   plantillas={"abstencion": {"generico": ["No hay evidencia."], "zona_gris_intro": ["Pasajes:"]}}, **kwargs)


CASOS = [_candidato("c1", "reglamento", ["Prácticas", "Práctica Inicial"], rango=1),
         _candidato("c2", "reglamento", ["Prácticas", "Práctica Profesional II"], rango=2)]
VECINAS = [_candidato("c1", "reglamento", ["Prácticas", "Duración"], rango=1),
           _candidato("c2", "reglamento", ["Prácticas", "Horario"], rango=2)]
DOS_DOCUMENTOS = [_candidato("c1", "reglamento", ["Prácticas"], rango=1),
                  _candidato("c2", "rubrica", ["Evaluación"], rango=2)]
OTRA_SECCION = [_candidato("c1", "reglamento", ["Prácticas"], rango=1),
                _candidato("c2", "reglamento", ["Titulación"], rango=2)]
ALCANCES = [_candidato("c1", "reglamento", ["Tabla"], alcance="Práctica I", rango=1),
            _candidato("c2", "reglamento", ["Tabla"], alcance="Práctica II", rango=2)]


def _forma(candidatos, **kwargs):
    resultado = _motor(candidatos, presentacion={"activo": True}, **kwargs).consultar(PREGUNTA, "s")
    return resultado.contrato_http.get("forma_resultados")


def test_sin_opciones_la_forma_se_publica_porque_esta_encendida_por_defecto():
    assert _motor(CASOS).consultar(PREGUNTA, "s").contrato_http["forma_resultados"] == "variantes"


@pytest.mark.parametrize("candidatos, esperada", [
    (CASOS, "variantes"), (ALCANCES, "variantes"), (VECINAS, "neutral"), (DOS_DOCUMENTOS, "documentos"), (OTRA_SECCION, "neutral")])
def test_la_forma_sale_de_lo_publicado(candidatos, esperada):
    assert _forma(candidatos) == esperada


@pytest.mark.parametrize("pregunta, esperada", [
    ("¿Cuántas horas dura la práctica?", "variantes"),
    ("¿Cuántas horas dura la práctica inicial?", "neutral"),              # ya dijo cuál, y es la primera
    ("¿Cuántas horas dura la práctica profesional?", "variantes"),        # dijo otro
    ("¿Cuántas horas dura la inicial y cuántas la 2?", "variantes"),      # los dos: «2» es «II»
])
def test_con_el_caso_en_la_pregunta_no_se_vuelve_a_preguntar(pregunta, esperada):
    from ipsis.lenguaje.paquete import cargar_paquete

    resultado = _motor(CASOS, presentacion={"activo": True}, idioma=cargar_paquete("es")).consultar(pregunta, "s")
    assert resultado.contrato_http["forma_resultados"] == esperada


def test_las_partes_de_un_documento_no_son_casos():
    from ipsis.lenguaje.paquete import cargar_paquete

    articulos = [_candidato(f"c{n}", "reglamento", ["Prácticas", f"Artículo {n}"], rango=n) for n in (1, 2)]
    resultado = _motor(articulos, presentacion={"activo": True}, idioma=cargar_paquete("es")).consultar(PREGUNTA, "s")
    assert resultado.contrato_http["forma_resultados"] == "neutral"


def test_una_sola_fuente_es_neutral():
    assert _forma(CASOS[:1]) == "neutral"


APAGADA = {"activo": False}


def test_apagada_no_deja_ninguna_clave():
    resultado = _motor(CASOS, presentacion=APAGADA).consultar(PREGUNTA, "s")
    assert "forma_resultados" not in resultado.contrato_http and "forma_resultados" not in resultado.diagnostico
    assert "result_shape" not in respuesta_publica(resultado.contrato_http)


@pytest.mark.parametrize("candidatos", [CASOS, DOS_DOCUMENTOS, OTRA_SECCION, ALCANCES])
def test_encenderla_no_cambia_ni_el_contenido_ni_el_orden(candidatos):
    def publicado(resultado):
        return ([e.model_dump(mode="json") for e in resultado.evidencias],
                [{k: v for k, v in f.items()} for f in resultado.contrato_http["fragmentos"]],
                resultado.contrato_http.get("bloques"))

    apagado = _motor(candidatos, presentacion=APAGADA).consultar(PREGUNTA, "s")
    encendido = _motor(candidatos, presentacion={"activo": True}).consultar(PREGUNTA, "s")
    assert publicado(encendido) == publicado(apagado)


def test_el_diagnostico_guarda_la_forma_el_margen_y_la_relacion():
    resultado = _motor(DOS_DOCUMENTOS, presentacion={"activo": True}).consultar(PREGUNTA, "s")
    diag = resultado.diagnostico["forma_resultados"]
    assert diag["forma"] == "documentos" and diag["relacion"] == "documentos"
    assert diag["margen"] is None or isinstance(diag["margen"], float)


def test_sin_resultados_no_hay_forma():
    resultado = _motor([], presentacion={"activo": True}).consultar(PREGUNTA, "s")
    assert not resultado.evidencias and "forma_resultados" not in resultado.contrato_http


def test_clara_solo_con_un_margen_explicito():
    # sin margen configurado jamás sale «clara»; con uno inalcanzable tampoco
    assert _forma(DOS_DOCUMENTOS) == "documentos"
    inalcanzable = _motor(DOS_DOCUMENTOS, presentacion={"activo": True, "margen_claro": 1e9}).consultar(PREGUNTA, "s")
    assert inalcanzable.contrato_http["forma_resultados"] == "documentos"
    # los dobles dan a las dos fuentes el mismo puntaje (margen 0): con margen 0 se alcanza
    alcanzable = _motor(DOS_DOCUMENTOS, presentacion={"activo": True, "margen_claro": 0.0}).consultar(PREGUNTA, "s")
    assert alcanzable.contrato_http["forma_resultados"] == "clara"
    assert alcanzable.diagnostico["forma_resultados"]["margen"] == 0.0


def test_el_margen_por_perfil_gana_al_general():
    perfil = SimpleNamespace(perfil="medium")
    presentacion = {"activo": True, "margen_claro": 1e9, "margen_claro_por_perfil": {"medium": 0.0}}
    resultado = _motor(DOS_DOCUMENTOS, presentacion=presentacion, perfil=perfil).consultar(PREGUNTA, "s")
    assert resultado.contrato_http["forma_resultados"] == "clara"
    otro = _motor(DOS_DOCUMENTOS, presentacion=presentacion, perfil=SimpleNamespace(perfil="light")).consultar(PREGUNTA, "s")
    assert otro.contrato_http["forma_resultados"] == "documentos"


def test_pedir_mas_resultados_no_trae_forma():
    candidatos = [_candidato(f"c{i}", "reglamento" if i % 2 else "rubrica", ["S", str(i)], rango=i + 1) for i in range(6)]
    motor = _motor(candidatos, presentacion={"activo": True})
    primera = motor.consultar(PREGUNTA, "s")
    cursor = primera.contrato_http["continuation"]
    assert "forma_resultados" in primera.contrato_http and cursor
    segunda = motor.continuar(PREGUNTA, "s", cursor)
    assert "forma_resultados" not in segunda.contrato_http
    assert "result_shape" not in respuesta_publica(segunda.contrato_http)


@pytest.mark.parametrize("candidatos, publica", [
    (CASOS, "variants"), (DOS_DOCUMENTOS, "documents"), (OTRA_SECCION, "neutral")])
def test_la_api_publica_result_shape(candidatos, publica):
    contrato = _motor(candidatos, presentacion={"activo": True}).consultar(PREGUNTA, "s").contrato_http
    salida = respuesta_publica(contrato)
    assert salida["result_shape"] == publica
    assert RespuestaConsulta.model_validate(salida).result_shape == publica


def test_la_api_traduce_las_cuatro_formas():
    base = _motor(CASOS).consultar(PREGUNTA, "s").contrato_http
    for interna, publica in {"clara": "clear", "variantes": "variants", "documentos": "documents",
                             "neutral": "neutral"}.items():
        assert respuesta_publica({**base, "forma_resultados": interna})["result_shape"] == publica


# --- casos dentro de la primera fuente -------------------------------------------

def _con_texto(texto):
    candidato = _candidato("c1", "reglamento", ["Presencialidad"])
    chunk = candidato.chunk.model_copy(update={"texto_fuente": texto, "offset_fin": candidato.chunk.offset_inicio + len(texto)})
    return candidato.model_copy(update={"chunk": chunk})


@pytest.fixture(scope="module")
def es():
    from ipsis.lenguaje.paquete import cargar_paquete

    return cargar_paquete("es")


DENTRO = ("La práctica industrial deberá realizarse de forma presencial.\n"
          "La práctica profesional deberá realizarse de forma presencial, con un 20% de dedicación remota.")


@pytest.mark.parametrize("pregunta, esperada", [
    ("¿Puedo hacer la práctica desde mi casa?", "variantes"),
    ("¿La práctica industrial es presencial?", "neutral"),
    ("¿Cuántas prácticas hay?", "neutral")])
def test_la_primera_fuente_puede_distinguir_casos_en_su_propio_texto(es, pregunta, esperada):
    for candidatos in ([_con_texto(DENTRO)], [_con_texto(DENTRO), OTRA_SECCION[1]]):
        contrato = _motor(candidatos, presentacion={"activo": True}, idioma=es).consultar(pregunta, "s").contrato_http
        assert contrato["forma_resultados"] == esperada
        assert contrato["fragmentos"][0]["texto"] == DENTRO


def test_el_extracto_deja_ver_los_dos_casos_y_no_se_mueve_si_ya_se_dijo_cual(es, monkeypatch):
    segundo = DENTRO.index("La práctica profesional")
    monkeypatch.setattr("ipsis.consulta.v2.motor.inicio_extracto",  # el trozo que hizo coincidir la búsqueda
                        lambda chunk: chunk.offset_inicio + segundo if chunk.chunk_id == "c1" else None)
    motor = _motor([_con_texto(DENTRO), OTRA_SECCION[1]], presentacion={"activo": True}, idioma=es)
    sin_decir = motor.consultar("¿Puedo hacer la práctica desde mi casa?", "s").contrato_http["fragmentos"]
    dicho = motor.consultar("¿La práctica profesional es presencial?", "s").contrato_http["fragmentos"]
    assert "offset_extracto_inicio" not in sin_decir[0]                       # empieza en el primer caso
    assert dicho[0]["offset_extracto_inicio"] == dicho[0]["offset_inicio"] + segundo
    assert [f["chunk_id"] for f in sin_decir] == [f["chunk_id"] for f in dicho] == ["c1", "c2"]


def test_la_api_dice_donde_esta_cada_caso_solo_si_falta_decir_cual(es):
    largo = "\n".join(f"La práctica {n} deberá durar " + "ocho semanas seguidas " * 20 + "en total." for n in ("industrial", "profesional"))
    for texto, reparte in ((DENTRO, False), (largo, True)):
        motor = _motor([_con_texto(texto), OTRA_SECCION[1]], presentacion={"activo": True}, idioma=es)
        sin_decir, dicho = (respuesta_publica(motor.consultar(p, "s").contrato_http)["fragments"]
                            for p in ("¿Cuánto dura la práctica?", "¿Cuánto dura la práctica profesional?"))
        casos = [Fragmento(**f).cases for f in sin_decir]
        base = sin_decir[0]["offset_start"]
        assert base and [texto[c.name_start - base:c.name_end - base] for c in casos[0]] == ["práctica industrial", "práctica profesional"]
        assert all((c.excerpt_end is not None) is reparte and texto[c.offset_start - base:].startswith("La práctica") for c in casos[0])
        assert casos[1] is None and not any("cases" in f for f in dicho)
        assert sin_decir[0]["text"] == dicho[0]["text"] == texto


@pytest.mark.parametrize("pregunta, esperada", [
    ("¿Qué labores puedo hacer en la práctica?", "variantes"),
    ("¿Qué labores puedo hacer en la práctica inicial?", "neutral"),
    ("¿Qué labores puedo hacer en la práctica clínica?", "neutral"),       # otro caso, que el documento no tiene
    ("¿Quién firma el informe?", "neutral")])                              # no habla de prácticas
def test_el_otro_caso_puede_ser_la_tercera_fuente_si_la_pregunta_habla_de_eso(es, pregunta, esperada):
    tercera = _candidato("c3", "reglamento", ["Prácticas", "Práctica Profesional II"], rango=3)
    motor = _motor([CASOS[0], OTRA_SECCION[1], tercera], presentacion={"activo": True}, idioma=es)
    assert motor.consultar(pregunta, "s").contrato_http["forma_resultados"] == esperada
