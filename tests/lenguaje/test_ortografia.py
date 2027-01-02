"""Corrección de erratas contra el vocabulario del corpus (ipsis.lenguaje.ortografia)."""
from __future__ import annotations

import pytest

from ipsis.indice.estadisticas import EstadisticasLexicas
from ipsis.lenguaje.ortografia import correcciones, corregir, distancia
from ipsis.lenguaje.paquete import cargar_paquete

CORPUS = ["La contraseña vence cada 90 días.", "El teletrabajo puede abarcar hasta tres días por semana.",
          "El viático diario es de 150 dólares en el extranjero.", "Los pasajes aéreos los compra la Unidad de Viajes.",
          "Las muestras de sangre se guardan a 4 °C."]


@pytest.fixture(scope="module")
def entorno():
    paquete = cargar_paquete()
    return paquete, EstadisticasLexicas.construir(CORPUS, paquete)


@pytest.mark.parametrize(("pregunta", "esperado"), [
    ("como pido telatrabajo", {"telatrabajo": "teletrabajo"}),
    ("cuanto me dan de viatcio", {"viatcio": "viático"})
])
def test_una_errata_se_corrige_a_la_forma_del_corpus(entorno, pregunta, esperado):
    paquete, est = entorno
    assert correcciones(pregunta, paquete, est) == esperado


@pytest.mark.parametrize("pregunta", [
    "quien compra los pasajes de bus",        # «bus»: corta y real
    "cuanto aguanta la orina en el refri",     # «orina» existe en el léxico
    "a q hora abre la biblio los feriados",    # «feriados»: real, aunque no esté en el corpus
    "cada cuanto vence la contrasena",         # sin tilde no es errata: ya coincide
])
def test_una_palabra_real_o_ya_presente_no_se_toca(entorno, pregunta):
    """Corregir una palabra real ausente del corpus convertiría una trampa en un falso ok."""
    paquete, est = entorno
    assert correcciones(pregunta, paquete, est) == {}


def test_un_empate_entre_candidatas_no_se_resuelve():
    paquete = cargar_paquete()
    est = EstadisticasLexicas.construir(["El campo norte.", "El canto sur."], paquete)
    assert correcciones("donde queda el canpo", paquete, est) == {}


def test_distancia_cuenta_transposiciones_y_se_corta_en_el_tope():
    assert distancia("pasword", "password", 2) == 1
    assert distancia("viatcio", "viatico", 1) == 1
    assert distancia("teletrabajo", "telatrabajo", 2) == 1
    assert distancia("bus", "biblioteca", 2) == 3


def test_corregir_reemplaza_solo_palabras_completas():
    assert corregir("pasword y paswords", {"pasword": "password"}) == "password y paswords"


# --- capa de normalización: ideas de SymSpell Compound contra el corpus ----------------------
CORPUS_COMPUESTO = ["El estacionamiento abre a las 7:00 y cobra 1.500 pesos por hora.",
                    "La beca financia el 80 % del arancel.", "Cada funcionario registra dos patentes.",
                    "El computador se entrega con la garantía vigente."]


@pytest.fixture(scope="module")
def compuesto():
    paquete = cargar_paquete()
    return paquete, EstadisticasLexicas.construir(CORPUS_COMPUESTO, paquete)


@pytest.mark.parametrize(("pregunta", "esperado"), [
    ("cuanto covran por hora", {"covran": "cobra"}),                # por raíz: «cobran» no está, «cobra» sí
    ("a q hora abreel estacionamiento", {"abreel": "abre el"}),     # palabra funcional pegada
    ("cuanto cuesta el estacio namiento", {"estacio namiento": "estacionamiento"}),  # palabra separada
    ("a q hora avre", {"avre": "abre"}),                            # corta (4 letras), una sola candidata
])
def test_la_capa_corrige_raices_palabras_pegadas_separadas_y_cortas(compuesto, pregunta, esperado):
    paquete, est = compuesto
    assert correcciones(pregunta, paquete, est) == esperado


@pytest.mark.parametrize("pregunta", [
    "cuanto cuesta la sala Atacama",      # nombre propio: mayúscula fuera del inicio
    "se entrega con cable HDMI",          # sigla
    "de cuantas letras es la clave del compu",  # «compu» lo resuelve su grupo de sinónimos
    "si se muere un familiar",            # conjugación real: no se lleva a otra palabra
    "cuanto financia la veca",            # su raíz («vec») es la de una palabra real: no se arriesga
])
def test_la_capa_no_toca_nombres_siglas_ni_palabras_de_grupos(compuesto, pregunta):
    paquete, est = compuesto
    assert correcciones(pregunta, paquete, est) == {}


def test_corregir_aplica_uniones_y_separaciones():
    assert corregir("a q hora abreel el estacio namiento", {"abreel": "abre el", "estacio namiento": "estacionamiento"}) \
        == "a q hora abre el el estacionamiento"


# --- contexto: pares de palabras del corpus (presencia, no frecuencia) ----------------------
def test_los_pares_cuentan_presencia_y_un_titulo_repetido_no_pesa_mas():
    from ipsis.lenguaje.ortografia import pares_de_contexto

    paquete = cargar_paquete()
    una = pares_de_contexto(["Permiso de estacionamiento\nEl permiso lo entrega Seguridad."], paquete)
    repetida = pares_de_contexto(["Permiso de estacionamiento\n" * 50 + "El permiso lo entrega Seguridad."], paquete)
    assert una == repetida and len(una) == len(set(una))


def _con_contexto(textos):
    from ipsis.lenguaje.ortografia import Corrector, pares_de_contexto

    paquete = cargar_paquete()
    est = EstadisticasLexicas.construir(textos, paquete)
    pares = frozenset(tuple(p.split(" ", 1)) for p in pares_de_contexto(textos, paquete))
    return paquete, est, Corrector(paquete, est, pares=pares), Corrector(paquete, est, pares=frozenset())


def test_el_contexto_corrige_una_errata_que_forma_otra_palabra_con_las_dos_vecinas():
    """«corta» es una palabra real: solo cambia si el par existe con las dos vecinas."""
    textos = ["Secretaría emite cada carta oficial dentro de dos días.", "La carta oficial no tiene costo."]
    _, _, con, sin = _con_contexto(textos)
    assert sin.correcciones("quien emite la corta oficial") == {}
    # «emite carta» y «carta oficial» están en el corpus: las dos vecinas lo apoyan.
    assert con.correcciones("quien emite la corta oficial") == {"corta": "carta"}
    # Sin vecina de contenido a la izquierda, una sola no basta para una palabra real.
    assert con.correcciones("donde esta la corta oficial") == {}


def test_el_contexto_no_cambia_una_palabra_real_con_una_sola_vecina():
    """«deben pasar» frente a un corpus que dice «deben pesar»: la palabra real se respeta."""
    _, _, con, _ = _con_contexto(["Las hojas deben pesar entre 70 y 120 gramos."])
    assert con.correcciones("las hojas deben pasar por secretaria") == {}


def test_la_autoprueba_decide_y_un_indice_viejo_sigue_sin_contexto(tmp_path):
    from ipsis.lenguaje.ortografia import Corrector

    paquete = cargar_paquete()
    textos = ["El estacionamiento funciona de lunes a viernes entre las siete y las veintiuna horas.",
              "Cada funcionario registra como máximo dos patentes en el sistema de estacionamiento."] * 3
    est = EstadisticasLexicas.construir(textos, paquete, textos_contexto=textos)
    assert est.pares and isinstance(est.contexto_erratas, bool)
    ruta = tmp_path / "stats.json"
    est.guardar(ruta)
    assert EstadisticasLexicas.cargar(ruta).pares == est.pares
    vieja = est.model_copy(update={"pares": [], "contexto_erratas": False})
    assert Corrector(paquete, vieja).pares == frozenset()
