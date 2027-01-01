"""Casos dentro de una misma fuente: qué se reconoce, cuándo la pregunta deja abierto cuál es y cuándo se calla."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from ipsis.consulta.v2.casos import MAX_RETROCESO, caso_por_decir, casos_de, habla_sin_precisar
from ipsis.consulta.v2.coincidencias import menciona, palabras_de
from ipsis.lenguaje.paquete import cargar_paquete

PAQUETES = {idioma: cargar_paquete(idioma) for idioma in ("es", "en", "pt")}

# Como están escritos en dos reglamentos reales de prácticas.
PARRAFOS = ("La práctica industrial deberá realizarse de forma presencial durante toda su duración.\n"
            "La práctica profesional deberá realizarse de forma presencial, con un máximo de un 20% de dedicación remota.")
FILAS = ("Código | Curso | Créditos\nME4901 | Práctica profesional I debería ser inscrita en IV año. | 7 créditos\n"
         "ME5901 | Práctica profesional II debería ser inscrita en V año. | 7 créditos\n"
         "ME6901 | Práctica profesional III debería ser inscrita en VI año. | 7 créditos")
RECURSOS = ("a) El recurso de reposición tendrá que interponerse en el plazo de un mes.\n"
            "b) El recurso contencioso-administrativo tendrá que plantearse en el plazo de dos meses.")


def _nombres(texto, idioma="es"):
    return [(g.de_que, [c.nombre for c in g.casos]) for g in casos_de(texto, PAQUETES[idioma])]


def _por_decir(texto, pregunta, actual=0, idioma="es"):
    paquete = PAQUETES[idioma]
    palabras = palabras_de(pregunta, paquete)
    return caso_por_decir(texto, pregunta, actual, paquete, lambda nombre: menciona(palabras, pregunta, nombre, paquete))


# --- qué son casos ---------------------------------------------------------------

@pytest.mark.parametrize("idioma, texto, esperado", [
    ("es", PARRAFOS, [("practica", ["industrial", "profesional"])]),
    ("es", FILAS, [("practica", ["I", "II", "III"])]),
    ("es", RECURSOS, [("recurso", ["de reposición", "contencioso administrativo"])]),
    ("es", "- Categoría infantil: de 10 a 13 años.\n- Categoría juvenil: de 14 a 17 años.", [("categoria", ["infantil", "juvenil"])]),
    ("es", "Grupo A: entra a las ocho horas.\nGrupo B: entra a las nueve horas.", [("grupo", ["A", "B"])]),
    ("es", "Excepcionalmente, la beca interna podrá durar un año. Excepcionalmente, la beca externa podrá durar dos años.",
     [("beca", ["interna", "externa"])]),
    ("en", "Full-time staff must file a form each month.\nPart-time staff must file a form each year.", [("time", ["Full", "Part"])]),
    ("en", "Contract staff are paid monthly by transfer.\nPermanent staff are paid weekly by cheque.",
     [("staff", ["Contract", "Permanent"])]),
    ("en", "Plan A: covers two people at home.\nPlan B: covers four people at home.", [("plan", ["A", "B"])]),
    ("pt", "O estágio obrigatório deverá durar oito semanas.\nO estágio opcional deverá durar dez semanas.",
     [("estagio", ["obrigatório", "opcional"])]),
])
def test_reconoce_los_casos_de_frases_parrafos_y_filas(idioma, texto, esperado):
    assert _nombres(texto, idioma) == esperado


@pytest.mark.parametrize("idioma, texto", [
    ("es", "Artículo 8: el informe se entrega en mayo.\nArtículo 9: el informe se corrige en junio."),      # solo cuentan
    ("es", "Decreto 250 | vigente\nDecreto 251 | derogado"),
    ("es", "El estudiante presenta el informe en mayo.\nEl estudiante recibe el informe en junio."),        # cambia el verbo
    ("es", "El estudiante deberá presentar su informe.\nEl estudiante podrá presentar una carta."),
    ("es", "Para personal de planta, el reembolso se paga en diez días.\nPara personal de planta, el pago se realiza por transferencia."),
    ("es", "- Estructura legal\n- Estructura organizacional"),                                               # una lista de nombres
    ("es", "El monto de la compra es de 20 UF.\nEl plazo de la compra es de 20 días."),
    ("en", "Supplier shall notify Bank of any change.\nSupplier shall permit Bank to test the network."),    # cláusulas
    ("en", "4.18 Party B shall establish a list.\n4.19 Party B shall not provide any service."),
    ("en", "Party B discloses any information.\nParty B uses any information."),
    ("en", "Dense 68.7 78.0 79.1 56.4\nDense 60.5 71.0 72.5 47.6"),                                          # cifras
    ("en", "Sub Total | 2,430,553 | 23.37\nGrand Total | 10,398,784 | 100.00"),
])
def test_lo_que_solo_empieza_parecido_no_son_casos(idioma, texto):
    assert _nombres(texto, idioma) == []


def test_las_posiciones_son_las_del_texto_literal():
    casos = casos_de(FILAS, PAQUETES["es"])[0].casos
    assert [FILAS[c.inicio:c.fin].split(" | ")[0] for c in casos] == ["ME4901", "ME5901", "ME6901"]


@pytest.mark.parametrize("paquete", [None, SimpleNamespace(), SimpleNamespace(enlaces_de_nombre=[])])
def test_sin_las_palabras_del_idioma_no_hay_casos(paquete):
    assert casos_de(PARRAFOS, paquete) == []
    assert caso_por_decir(PARRAFOS, "¿dura la práctica?", 0, paquete, lambda nombre: False) is None


# --- cuándo falta decir cuál ----------------------------------------------------

@pytest.mark.parametrize("texto, pregunta", [
    (PARRAFOS, "¿Puedo hacer la práctica desde mi casa?"), (FILAS, "¿Cuántos créditos tiene la práctica?"),
    (RECURSOS, "¿En qué plazo se presenta el recurso?")])
def test_la_respuesta_depende_de_un_caso_que_no_se_dijo(texto, pregunta):
    assert _por_decir(texto, pregunta) == 0


@pytest.mark.parametrize("idioma, texto, pregunta", [
    ("es", PARRAFOS, "¿La práctica industrial es presencial?"),           # dice cuál
    ("es", FILAS, "¿Cuántos créditos tiene la práctica 2?"),
    ("es", "Grupo A: entra a las ocho.\nGrupo B: entra a las nueve.", "¿A qué hora entra el grupo B?"),
    ("es", PARRAFOS, "¿Qué diferencia hay entre la industrial y la profesional?"),
    ("es", PARRAFOS, "¿Cuántas prácticas hay?"),                          # habla de todas
    ("es", PARRAFOS, "¿Cuánto dura la práctica clínica?"),                # otro caso, que el documento no tiene
    ("es", PARRAFOS, "¿Quién firma el informe?"),                         # no habla de eso
    ("en", "Urgent care clinics treat severe injuries.\nConvenience care clinics treat minor illnesses.", "Do you cover foot care?"),
])
def test_calla_si_no_hay_nada_que_elegir(idioma, texto, pregunta):
    assert _por_decir(texto, pregunta, idioma=idioma) is None


@pytest.mark.parametrize("idioma, pregunta, de_que, esperado", [
    ("es", "¿Qué labores puedo hacer en la práctica?", "practica", True),
    ("es", "¿Puedo hacer la práctica en modo remoto?", "practica", True),
    ("es", "¿Cuál es el monto máximo para compras?", "compras", True),
    ("es", "¿Cuántas prácticas hay?", "practica", False),
    ("es", "¿Qué labores hay en la práctica II?", "practica", False),
    ("es", "¿Ante quién se presenta el recurso de alzada?", "recurso", False),
    ("es", "¿Quién firma el informe?", "practica", False),
    ("en", "How long is the internship?", "internship", True),
    ("en", "What is the maximum amount for property rental purchases?", "purchases", False),
    ("pt", "Qual é o valor máximo para compras de aluguel de imóveis?", "compras", False),
    ("pt", "Quantos dias são concedidos para a licença por mudança de residência?", "licenca", False),
])
def test_habla_de_algo_sin_decir_de_cual(idioma, pregunta, de_que, esperado):
    assert habla_sin_precisar(pregunta, de_que, PAQUETES[idioma]) is esperado


def test_el_extracto_retrocede_al_primer_caso_solo_si_esta_cerca():
    segundo = PARRAFOS.index("La práctica profesional")
    assert segundo <= MAX_RETROCESO and _por_decir(PARRAFOS, "¿Puedo hacer la práctica desde mi casa?", segundo) == 0
    largo = PARRAFOS.replace("duración.", "duración, " + "en las dependencias de la empresa, " * 9 + "sin excepción.")
    lejos = largo.index("La práctica profesional")
    assert lejos > MAX_RETROCESO and _por_decir(largo, "¿Puedo hacer la práctica desde mi casa?", lejos) == lejos


def test_si_los_casos_quedan_lejos_de_lo_que_coincidio_no_se_anuncian():
    texto = PARRAFOS + "\n" + "El informe se entrega al terminar la práctica. " * 20
    assert _por_decir(texto, "¿Cuándo se entrega el informe de la práctica?", len(texto) - 200) is None
