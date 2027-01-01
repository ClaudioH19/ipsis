"""El extracto empieza en el trozo que hizo coincidir la búsqueda, sin cambiar fuentes, orden ni texto."""
from types import SimpleNamespace

import pytest

from ipsis.consulta.v2.resultados import inicio_extracto
from ipsis.indice.contextos import RecuperadorConContextos
from ipsis.ingesta.preparacion import preparar_documento
from ipsis.ingesta.unidades import unidades_documento
from ipsis.lenguaje.paquete import cargar_paquete
from ipsis.nucleo.esquemas import RetrievalCandidate, RetrievalSignals
from ipsis.servicio.api import RespuestaConsulta, respuesta_publica
from tests.consulta.test_motor_v2 import Recuperador, motor

DATO = "La defensa oral dura 45 minutos."


def _consultar(tmp_path, documentos, elegir, **opciones):
    """Índice estructural real; ``elegir`` dice qué trozos recupera la búsqueda, en orden."""
    hijos, padres, docs = [], {}, {}
    for nombre, texto in documentos.items():
        ruta = tmp_path / f"{nombre}.md"
        ruta.write_text(texto, encoding="utf-8")
        doc = preparar_documento(ruta, doc_id=nombre, doc_titulo=nombre)
        h, p = unidades_documento(doc)
        hijos += h
        padres.update(p)
        docs[nombre] = doc
    recuperados = [RetrievalCandidate(chunk=h, signals=RetrievalSignals(fusion_rank=i + 1, fusion_score=1 / (60 + i)))
                   for i, h in enumerate(x for t in elegir for x in hijos if t in x.texto_fuente)]
    m = motor(candidatos=[], opciones=opciones)
    m.retriever = RecuperadorConContextos(Recuperador(recuperados), padres, docs)
    return m, m.consultar("cuánto dura la defensa", "s")


def _seccion(titulo, dato=DATO):
    relleno = "\n\n".join(f"Regla {i}: el informe se entrega impreso y firmado por la jefatura." for i in range(12))
    return f"# {titulo}\n\n{relleno}\n\n{dato}\n\nCierre de la sección.\n"


def test_publica_donde_empieza_el_trozo_y_el_texto_no_cambia(tmp_path):
    _, resultado = _consultar(tmp_path, {"a": _seccion("Evaluación")}, [DATO])
    publica = respuesta_publica(resultado.contrato_http)
    RespuestaConsulta.model_validate(publica)
    f, = publica["fragments"]
    assert f["text"][f["excerpt_start"] - f["offset_start"]:].startswith(DATO)
    assert f["match_start"] < f["excerpt_start"] < f["match_end"]
    assert f["text"].startswith("Regla 0") and f["match_start"] == f["offset_start"]     # la fuente sigue entera


def test_explica_por_que_aparecio_cada_fuente_tambien_al_pedir_mas(tmp_path):
    """Las palabras se buscan en la fuente publicada, no solo en el extracto, y no cambian fuentes, orden ni texto (ADR 0021)."""
    m, resultado = _consultar(tmp_path, {n: _seccion(n) for n in "abcd"}, [DATO])
    m.idioma = cargar_paquete("es")
    resultado = m.consultar("¿cuánto dura la defensa online?", "s")
    primera = respuesta_publica(resultado.contrato_http)
    segunda = respuesta_publica(m.continuar("¿cuánto dura la defensa online?", "s", primera["continuation"]).contrato_http)
    for publica in (primera, segunda):
        RespuestaConsulta.model_validate(publica)
        for f in publica["fragments"]:
            assert f["matched_terms"] == [{"term": "defensa", "forms": ["defensa"]}] and f["missing_terms"] == ["online"]


def test_sin_idioma_no_explica(tmp_path):
    _, resultado = _consultar(tmp_path, {"a": _seccion("Evaluación")}, [DATO])
    assert "matched_terms" not in respuesta_publica(resultado.contrato_http)["fragments"][0]


def test_con_varios_trozos_vale_el_primero_que_se_recupero(tmp_path):
    _, resultado = _consultar(tmp_path, {"a": _seccion("Evaluación")}, ["Regla 9", "Regla 2"])
    f, = respuesta_publica(resultado.contrato_http)["fragments"]
    assert f["text"][f["excerpt_start"] - f["offset_start"]:].startswith("Regla 9")


def test_la_continuacion_tambien_lo_publica(tmp_path):
    documentos = {n: _seccion(n) for n in "abcd"}
    m, resultado = _consultar(tmp_path, documentos, [DATO])
    primera = respuesta_publica(resultado.contrato_http)
    assert len(primera["fragments"]) == 3 and primera["has_more"]
    segunda = respuesta_publica(m.continuar("cuánto dura la defensa", "s", resultado.contrato_http["continuation"]).contrato_http)
    assert all("excerpt_start" in f for f in primera["fragments"] + segunda["fragments"])


def test_un_parrafo_partido_retrocede_al_inicio_de_la_frase(tmp_path):
    corta = "Esta regla vale para toda persona inscrita en el programa. "
    larga = corta * 7 + "La defensa oral se realiza ante una comisión de tres personas designadas por la jefatura y dura 45 minutos."
    _, resultado = _consultar(tmp_path, {"a": f"# T\n\n{larga}\n"}, ["45 minutos"])
    f, = respuesta_publica(resultado.contrato_http)["fragments"]
    assert f["text"][f["excerpt_start"] - f["offset_start"]:].startswith("La defensa oral se realiza")


def test_sin_trozo_o_al_comienzo_no_hay_campo(tmp_path):
    _, resultado = _consultar(tmp_path, {"a": _seccion("Evaluación")}, ["Regla 0:"])
    assert "excerpt_start" not in respuesta_publica(resultado.contrato_http)["fragments"][0]
    from tests.consulta.test_motor_v2 import candidato

    legado = motor(candidatos=[candidato("Producto: stock 10.")]).consultar("stock", "s")     # sin unidades estructurales
    assert "excerpt_start" not in respuesta_publica(legado.contrato_http)["fragments"][0]


@pytest.mark.parametrize("inicio, esperado", [(100, None), (90, None), (400, None), (160, 160)])
def test_fuera_de_la_coincidencia_publicada_no_se_usa(inicio, esperado):
    chunk = SimpleNamespace(texto_fuente="x" * 300, offset_inicio=100, metadata={
        "vista_reranking": {"origen": "hijo_recuperado", "offset_inicio": inicio},
        "ventana_resultado": {"coincidencia_inicio": 100, "coincidencia_fin": 400}})
    if esperado:
        chunk.texto_fuente = "x" * 58 + ". " + "y" * 240
    assert inicio_extracto(chunk) == esperado
