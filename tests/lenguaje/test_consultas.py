"""Comprensión determinista de la consulta (ipsis.lenguaje.consultas)."""
from __future__ import annotations

import pytest

from ipsis.lenguaje.consultas import comprender, plano, terminos_de_contenido
from ipsis.lenguaje.paquete import cargar_paquete


@pytest.fixture(scope="module")
def es():
    return cargar_paquete()


@pytest.mark.parametrize(("pregunta", "intencion"), [
    ("cuando empieza la compra?", "inicio"),
    ("¿Cuándo parte la compra?", "inicio"),
    ("¿Desde cuándo se hace la compra?", "inicio"),
    ("¿En qué momento se realiza la compra?", "inicio"),
    ("¿Cuándo vence la garantía?", "fin"),
    ("¿Qué pasa si el proveedor rechaza la orden?", "consecuencia"),
    ("¿Quién firma la Resolución?", "responsable"),
    ("¿Qué documentos se necesitan?", "requisito"),
    ("¿Cómo se pide un reembolso?", "procedimiento"),
    ("¿Desde qué monto se necesita una Resolución?", "umbral"),
    ("¿Cuánto dura la garantía?", "duracion"),
    ("¿Cuál es el horario de la biblioteca?", None),  # sin intención: todo sigue como antes
])
def test_reconoce_la_relacion_que_se_pregunta(es, pregunta, intencion):
    assert comprender(pregunta, es).intencion == intencion


def test_las_palabras_de_la_relacion_no_son_tema(es):
    """«empieza» no está en la oración que responde: no debe contar como término ausente."""
    assert terminos_de_contenido("cuando empieza la compra?", es) == ["compr"]
    assert "garanti" in terminos_de_contenido("¿Cuánto dura la garantía?", es)
    # Si la pregunta fuera solo la relación, se dejan sus términos.
    assert terminos_de_contenido("¿cuándo empieza?", es)


def test_un_paquete_sin_intenciones_no_cambia_nada(es):
    sin = es.model_copy(update={"intenciones": {}})
    assert comprender("¿cuándo empieza la compra?", sin).intencion is None


def test_plano_quita_tildes_y_signos():
    assert plano("¿Cuándo EMPIEZA   la compra?") == "cuando empieza la compra"


def test_una_palabra_de_la_relacion_que_esta_en_el_corpus_se_queda(es):
    """«demora» está en la respuesta («el reembolso demora 10 días»): suma cobertura."""
    from types import SimpleNamespace

    con_demora = SimpleNamespace(df={"demor": 3, "reembols": 2})
    assert "demor" in terminos_de_contenido("¿Cuánto demora el reembolso?", es, con_demora)
    assert "demor" not in terminos_de_contenido("¿Cuánto demora el reembolso?", es, SimpleNamespace(df={}))


def test_un_sinonimo_reemplaza_solo_la_palabra_que_falta_en_el_corpus(es):
    """«necesita» no está y «requieren» sí: se busca y se mide con «requieren»."""
    from types import SimpleNamespace

    from ipsis.lenguaje.consultas import sinonimos_presentes
    from ipsis.lenguaje.texto import terminos

    df = {t: 1 for t in terminos("Las compras superiores a 100 UTM requieren una Resolución.", es)}
    est = SimpleNamespace(df=df)
    pregunta = "¿Desde qué monto se necesita una Resolución?"
    assert list(sinonimos_presentes(pregunta, es, est)) == ["necesita"]
    assert "requieren" in sinonimos_presentes(pregunta, es, est)["necesita"]
    # La relación no se expande: «empieza» no trae «inicia».
    df.update({t: 1 for t in terminos("se inicia una nueva compra", es)})
    assert sinonimos_presentes("cuando empieza la compra?", es, est) == {}
    tq = terminos_de_contenido(pregunta, es, est)
    assert set(terminos("requieren", es)) <= set(tq) and not set(terminos("necesita", es)) & set(tq)
    # Si la palabra ya está en el corpus, no se toca.
    df.update({t: 1 for t in terminos("necesita", es)})
    assert sinonimos_presentes(pregunta, es, est) == {}


def test_las_palabras_genericas_no_son_tema_pero_cuentan_para_la_cobertura(es):
    """«hace» no es de qué se habla en «¿Desde cuándo se hace la compra?»."""
    from ipsis.lenguaje.consultas import terminos_genericos
    from ipsis.lenguaje.texto import terminos

    hac = terminos("hace", es)[0]
    assert hac in terminos_genericos(es)
    assert hac not in terminos_de_contenido("¿Desde cuándo se hace la compra?", es)
    assert hac in terminos_de_contenido("¿Desde cuándo se hace la compra?", es, sin_genericas=False)
    # Si no hubiera otra cosa, se dejan.
    assert terminos_de_contenido("¿Qué hace?", es)


@pytest.mark.parametrize(("pregunta", "abreviatura"), [
    ("a q hora se riega el invernadero", "q")
])
def test_abreviaturas_y_contracciones_no_cuentan_como_palabras_ausentes(pregunta, abreviatura):
    """«q» es una palabra funcional, no contenido ausente del corpus."""
    paquete = cargar_paquete()
    assert abreviatura not in terminos_de_contenido(pregunta, paquete, sin_genericas=False)


@pytest.mark.parametrize("unidad", ["tiempo"])
def test_el_tiempo_es_generico_como_las_demas_unidades(unidad):
    """«¿Cada cuánto tiempo…?» no habla del tiempo; «a tiempo» sí cuenta para la cobertura."""
    from ipsis.lenguaje.consultas import terminos_genericos
    from ipsis.lenguaje.texto import terminos

    paquete = cargar_paquete()
    assert terminos(unidad, paquete)[0] in terminos_genericos(paquete)


@pytest.mark.parametrize("indefinido", ["alguien"])
def test_los_pronombres_indefinidos_son_genericos(indefinido):
    """«¿Qué pasa si alguien estaciona sin permiso?» se responde con «Quien estacione…»."""
    from ipsis.lenguaje.consultas import terminos_genericos
    from ipsis.lenguaje.texto import terminos

    paquete = cargar_paquete()
    assert terminos(indefinido, paquete)[0] in terminos_genericos(paquete)


@pytest.mark.parametrize(("pregunta", "funcional"), [
    ("usted me puede decir el horario", "usted")
])
def test_los_pronombres_personales_no_cuentan_como_palabras_ausentes(pregunta, funcional):
    """«usted» es una palabra funcional, no contenido ausente del corpus."""
    paquete = cargar_paquete()
    assert funcional not in terminos_de_contenido(pregunta, paquete, sin_genericas=False)


@pytest.mark.parametrize("forma", ["viene"])
def test_las_formas_de_ir_tener_y_dar_son_genericas(forma):
    """«¿cuándo viene el técnico?»: el verbo no es el tema de la pregunta."""
    from ipsis.lenguaje.consultas import terminos_genericos
    from ipsis.lenguaje.texto import terminos

    paquete = cargar_paquete()
    assert terminos(forma, paquete)[0] in terminos_genericos(paquete)


@pytest.mark.parametrize(("pregunta", "apoyo"), [
    ("¿Qué requisitos debo cumplir para inscribir la práctica?", "cumplir"),
    ("Quisiera saber cuándo se inscribe la práctica", "saber")
])
def test_los_verbos_de_apoyo_no_son_tema(pregunta, apoyo):
    """«¿Qué requisitos debo cumplir…?» habla de la inscripción, no de cumplir: si «cumplir»
    fuera tema, la oración que responde (sin ese verbo) fallaría el foco."""
    from ipsis.lenguaje.consultas import terminos_genericos
    from ipsis.lenguaje.texto import terminos

    paquete = cargar_paquete()
    assert terminos(apoyo, paquete)[0] in terminos_genericos(paquete)
