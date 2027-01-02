"""Casos dentro de una misma fuente: qué se reconoce, cuándo la pregunta deja abierto cuál es y qué se ve de cada uno."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from ipsis.consulta.v2.casos import (CASOS_A_LA_VISTA, EXTRACTO, MAX_RETROCESO, PARA_TERMINAR, POR_CASO, caso_por_decir,
                                     casos_a_la_vista, casos_de, habla_sin_precisar)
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
    hallado = caso_por_decir(texto, pregunta, actual, paquete, lambda nombre: menciona(palabras, pregunta, nombre, paquete))
    return hallado and hallado.desde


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


@pytest.mark.parametrize("idioma, texto, rotulos", [
    ("es", PARRAFOS, ["práctica industrial", "práctica profesional"]),
    ("es", FILAS, ["Práctica profesional I", "Práctica profesional II", "Práctica profesional III"]),
    ("es", RECURSOS, ["recurso de reposición", "recurso contencioso-administrativo"]),
    ("es", "Excepcionalmente, la beca interna podrá durar un año. Excepcionalmente, la beca externa podrá durar dos años.",
     ["beca interna", "beca externa"]),
    ("en", "Contract staff are paid monthly by transfer.\nPermanent staff are paid weekly by cheque.", ["Contract staff", "Permanent staff"]),
    ("pt", "- O estágio  obrigatório deverá durar oito semanas.\n- O estágio opcional deverá durar dez semanas.",
     ["estágio  obrigatório", "estágio opcional"])])
def test_el_nombre_de_cada_caso_se_lee_con_su_sustantivo_y_tal_como_esta_escrito(idioma, texto, rotulos):
    assert [texto[slice(*c.rotulo)] for c in casos_de(texto, PAQUETES[idioma])[0].casos] == rotulos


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


# --- qué se ve de cada uno ------------------------------------------------------

def _caso(nombre, largo):
    """Un párrafo de ``largo`` caracteres sobre la práctica de ese nombre."""
    return (f"La práctica {nombre} deberá durar " + "ocho semanas seguidas " * 60)[:largo - 1].rstrip().ljust(largo - 1, "s") + "."


def _ver(texto, visible=None, tablas=()):
    casos = casos_de(texto, PAQUETES["es"])[0].casos
    return casos_a_la_vista(texto, casos, visible or (0, min(len(texto), EXTRACTO)), tablas)


def test_si_caben_todos_solo_se_dice_donde_estan():
    industrial, profesional = PARRAFOS.split("\n")
    vistos = _ver(PARRAFOS)
    assert [PARRAFOS[c["offset_start"]:c["offset_end"]] for c in vistos] == [industrial, profesional]
    assert [PARRAFOS[c["name_start"]:c["name_end"]] for c in vistos] == ["práctica industrial", "práctica profesional"]
    assert not any("excerpt_end" in c for c in vistos)


def test_si_no_caben_se_ve_como_empieza_cada_uno_sin_cortar_palabras():
    texto = "\n".join([_caso("industrial", 420), _caso("profesional", 420)])
    vistos = _ver(texto)
    partes = [texto[c["offset_start"]:c["excerpt_end"]] for c in vistos]
    assert partes[0].startswith("La práctica industrial") and partes[1].startswith("La práctica profesional")
    assert all(EXTRACTO // 2 - 40 <= len(p) <= EXTRACTO // 2 for p in partes)
    assert all(texto[c["excerpt_end"]].isspace() and not p[-1].isspace() for c, p in zip(vistos, partes))


def test_lo_que_no_usa_un_caso_corto_queda_para_el_largo():
    texto = "\n".join([_caso("industrial", 90), _caso("profesional", 900)])
    corto, largo = _ver(texto)
    assert corto["excerpt_end"] == corto["offset_end"] and largo["excerpt_end"] - largo["offset_start"] > EXTRACTO - 90 - 40


def test_si_a_un_caso_le_falta_poco_se_ve_entero():
    texto = "\n".join([_caso("industrial", 400), _caso("profesional", EXTRACTO // 2 + PARA_TERMINAR)])
    largo, casi = _ver(texto)
    assert casi["excerpt_end"] == casi["offset_end"] and largo["excerpt_end"] < largo["offset_end"]


def test_con_varios_casos_cada_uno_conserva_un_minimo_y_con_muchos_no_se_reparte():
    def con(n):
        return "\n".join(_caso(nombre, 300) for nombre in ("I", "II", "III", "IV", "V", "VI", "VII", "VIII")[:n])

    vistos = _ver(con(CASOS_A_LA_VISTA))
    assert len(vistos) == CASOS_A_LA_VISTA and all(c["excerpt_end"] - c["offset_start"] > POR_CASO - 40 for c in vistos)
    demasiados = _ver(con(CASOS_A_LA_VISTA + 1))
    assert len(demasiados) == CASOS_A_LA_VISTA + 1 and not any("excerpt_end" in c for c in demasiados)


def test_repartir_nunca_esconde_lo_que_coincidio():
    texto = "\n".join([_caso("industrial", 420), _caso("profesional", 900)])
    segundo = texto.index("La práctica profesional")
    assert all("excerpt_end" in c for c in _ver(texto, (segundo, segundo + EXTRACTO)))         # el segundo se ve desde su comienzo
    hondo = _ver(texto, (segundo + 500, segundo + 1000))                                       # coincidió más adentro
    assert len(hondo) == 2 and not any("excerpt_end" in c for c in hondo)


def test_lejos_de_lo_que_coincidio_no_se_marca_a_medias():
    """«Bandera Verde…» coincidió y no se reconoció como caso: marcar solo la blanca y la azul confundiría."""
    texto = "Otra cosa que no es un caso. " * 20 + "\n" + PARRAFOS
    assert _ver(texto, (0, EXTRACTO)) == [] and _ver(texto + "\n" + "Y el final. " * 60, (len(texto) + 50, len(texto) + 550)) == []
    assert len(_ver(texto, (len(texto) - len(PARRAFOS) - 100, len(texto)))) == 2                # justo antes: su introducción


def test_una_tabla_no_se_reparte():
    filas = "\n".join(f"ME{n}901 | Práctica profesional {n} debería ser inscrita a tiempo. {'Detalle. ' * 40}| 7 créditos"
                      for n in ("I", "II", "III"))
    vistos = _ver(filas)
    assert len(vistos) == 3 and not any("excerpt_end" in c for c in vistos)
    texto = "\n".join([_caso("industrial", 420), _caso("profesional", 420)])
    assert not any("excerpt_end" in c for c in _ver(texto, tablas=[(300, 380)]))                # o si hay una entre los casos


def test_el_ultimo_caso_llega_al_final_de_su_linea_o_de_la_lista_que_abre():
    cola = "\nEl informe se entrega en mayo."
    assert _ver(PARRAFOS + cola)[-1]["offset_end"] == len(PARRAFOS)
    abre = "La práctica industrial exige estos documentos:\n- Carta\nLa práctica profesional exige estos documentos:\n- Seguro\n- Plan"
    assert [abre[c["offset_start"]:c["offset_end"]].count("\n- ") for c in _ver(abre)] == [1, 2]
