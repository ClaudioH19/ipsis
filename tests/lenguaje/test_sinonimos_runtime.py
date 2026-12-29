"""Los sinónimos amplían la búsqueda por palabras (ADR 0017); no cambian la pregunta ni lo que se muestra."""
import gzip
from types import SimpleNamespace

import pytest

from ipsis.lenguaje import sinonimos as recursos
from ipsis.lenguaje.consultas import sinonimos_presentes, terminos_de_contenido
from ipsis.lenguaje.lexico import bm25_consulta, id_termino
from ipsis.lenguaje.paquete import cargar_paquete
from ipsis.lenguaje.texto import terminos


def _proyecto(tmp_path, grupos):
    import yaml

    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config/domain.yaml").write_text(yaml.safe_dump({"synonyms": grupos}), encoding="utf-8")
    return cargar_paquete("es", proyecto=tmp_path)


def _corpus(paquete, texto):
    return SimpleNamespace(df={r: 1 for r in terminos(texto, paquete)})


def _raiz(palabra, paquete):
    return terminos(palabra, paquete)[0]


@pytest.fixture
def diccionarios(tmp_path, monkeypatch):
    """Escribe diccionarios de mentira en español: ``diccionarios(lexico=…, tesauro=…, aristas=…)``."""
    def escribir(lexico=(), tesauro=(), aristas=()):
        base = tmp_path / "sinonimos"
        (base / "diccionarios").mkdir(parents=True, exist_ok=True)
        (base / "es.lexicon.tsv").write_text(
            "".join(f"s{i}\tn\t" + "\t".join(g) + "\n" for i, g in enumerate(lexico)), encoding="utf-8")
        (base / "es.thesaurus.tsv").write_text(
            "".join(f"t\t{i}\t{g[0]}\t-\t" + "\t".join(g[1:]) + "\n" for i, g in enumerate(tesauro)), encoding="utf-8")
        filas = ["record_id\tsense_id\tpos\theadword\tsynonym\tqualifiers_json"]
        filas += [f"r\t{i}\tnoun\t{a}\t{b}\t{(resto or ['{}'])[0]}" for i, (a, b, *resto) in enumerate(aristas)]
        (base / "diccionarios/es.synonym-edges.tsv.gz").write_bytes(gzip.compress(("\n".join(filas) + "\n").encode()))
        monkeypatch.setattr(recursos, "files", lambda *_: tmp_path)
        return cargar_paquete("es")
    return escribir


def test_diccionario_suma_solo_lo_que_falta_y_esta_en_el_corpus(diccionarios):
    p = diccionarios(aristas=[("edificio", "inmueble"), ("edificio", "finca")])
    est = _corpus(p, "inmueble")
    dic = recursos.construir_diccionario(p, est)
    e = recursos.expandir("¿Qué edificio?", p, est, dic)
    assert e.formas == {"edificio": ["inmueble"]}  # «finca» no está en los documentos
    assert e.pesos == {_raiz("inmueble", p): recursos.PESO_DICCIONARIO}
    est.df[_raiz("edificio", p)] = 1  # la palabra ya está: no hay nada que ampliar
    assert recursos.expandir("¿Qué edificio?", p, est, dic) == recursos.Expansion()


def test_un_sinonimo_necesita_dos_fuentes_o_ser_directo(diccionarios):
    p = diccionarios(lexico=[("edificio", "inmueble", "finca")], tesauro=[("edificio", "inmueble", "bloque")],
                     aristas=[("edificio", "torre"), ("edificio", "nave", '"{""source"": ""Thesaurus:edificio""}"'),
                              ("palacio", "edificio")])
    est = _corpus(p, "inmueble finca bloque torre nave palacio")
    e = recursos.expandir("edificio", p, est, recursos.construir_diccionario(p, est))
    assert e.formas == {"edificio": ["inmueble", "torre"]}  # las demás solo las dice una fuente
    assert set(e.pesos.values()) == {recursos.PESO_DICCIONARIO}
    assert recursos.PESO_DICCIONARIO < recursos.PESO_IDIOMA < recursos.PESO_PROYECTO


def test_una_palabra_conocida_no_hereda_los_sinonimos_de_otra_con_su_raiz(diccionarios):
    p = diccionarios(aristas=[("caso", "asunto"), ("casa", "vivienda")])
    assert _raiz("casa", p) == _raiz("caso", p)
    est = _corpus(p, "asunto")
    dic = recursos.construir_diccionario(p, est)
    assert recursos.expandir("¿Qué caso?", p, est, dic).formas == {"caso": ["asunto"]}
    assert recursos.expandir("¿Qué casa?", p, est, dic).formas == {}
    assert recursos.expandir("¿Qué casos?", p, est, dic).formas == {"casos": ["asunto"]}  # el plural sí, por su raíz


def test_ignora_acepciones_marcadas_antonimos_y_nombres_propios(diccionarios):
    marcada = '"{""tags"": [""vulgar""]}"'
    p = diccionarios(lexico=[("edificio", "solar", "cueva")], tesauro=[("edificio", "solar (antonym)")],
                     aristas=[("edificio", "cueva", marcada), ("edificio", "Inmueble"), ("edificio", "bien inmueble"),
                              ("edificio", "bloque")])
    est = _corpus(p, "inmueble bien solar cueva bloque")
    dic = recursos.construir_diccionario(p, est)
    assert recursos.expandir("edificio", p, est, dic).formas == {"edificio": ["bloque"]}


def test_a_lo_mas_cuatro_por_palabra_y_primero_las_mas_respaldadas(diccionarios):
    formas = ("bloque", "finca", "inmueble", "nave", "palacio", "torre")
    p = diccionarios(lexico=[("edificio", "torre")], aristas=[("edificio", f) for f in formas])
    est = _corpus(p, " ".join(formas))
    e = recursos.expandir("edificio", p, est, recursos.construir_diccionario(p, est))
    assert e.formas == {"edificio": ["torre", "bloque", "finca", "inmueble"]}


def test_las_listas_y_el_proyecto_mandan_sobre_el_diccionario(diccionarios, tmp_path):
    diccionarios(aristas=[("necesita", "ansia"), ("oc", "ocio")])
    p = _proyecto(tmp_path, [["OC", "orden de compra"]])
    est = _corpus(p, "requieren ansia ocio orden de compra")
    e = recursos.expandir("¿Qué necesita la OC?", p, est, recursos.construir_diccionario(p, est))
    assert e.formas["oc"] == ["orden de compra"] and "ansia" not in e.formas.get("necesita", [])
    assert {r for r, peso in e.pesos.items() if peso == recursos.PESO_PROYECTO} == set(terminos("orden compra", p))
    assert e.pesos[_raiz("requieren", p)] == recursos.PESO_IDIOMA


def test_no_baja_el_peso_de_una_palabra_de_la_pregunta(diccionarios):
    p = diccionarios(aristas=[("edificio", "inmueble")])
    est = _corpus(p, "inmueble")
    dic = recursos.construir_diccionario(p, est)
    assert _raiz("inmueble", p) not in recursos.expandir("edificio inmueble", p, est, dic).pesos
    assert bm25_consulta(["a", "b"], {"b": 0.3, "c": 0.5}) == {id_termino("a"): 1, id_termino("b"): 1, id_termino("c"): 0.5}
    assert bm25_consulta(["a", "a"]) == {id_termino("a"): 1.0}


def test_bm25_recibe_los_sinonimos_y_el_vector_es_el_de_la_pregunta(monkeypatch):
    from ipsis.consulta import recuperador as recuperacion
    from ipsis.nucleo.esquemas import QueryAnalysis

    consultas, busquedas = [], []
    retriever = recuperacion.RetrieverQdrant(SimpleNamespace())
    retriever._vector_consulta = lambda texto: consultas.append(texto) or [0.5]
    def buscar(*args, **kwargs):
        busquedas.append((args[1], kwargs["vector_precomputado"], kwargs["sinonimos"]))
        return SimpleNamespace(payloads=[], scores=[])
    monkeypatch.setattr(recuperacion, "buscar", buscar)
    q = QueryAnalysis(pregunta_original="edificio", pregunta_normalizada="edificio",
                      contexto={"pregunta_recuperacion": "edificio", "sinonimos": {"inmuebl": 0.5}})
    assert retriever.recuperar(q, 3) == []
    assert consultas == ["edificio"] and busquedas == [("edificio", [0.5], {"inmuebl": 0.5})]


@pytest.mark.parametrize("codigo,palabra,presente", [
    ("es", "sueldo", "salario"), ("en", "salary", "wage"), ("pt", "carro", "automovel"),
])
def test_diccionarios_reales(codigo, palabra, presente):
    p = cargar_paquete(codigo)
    est = _corpus(p, presente)
    dic = recursos.construir_diccionario(p, est)
    assert recursos.expandir(palabra, p, est, dic).formas == {palabra: [presente]}


def test_un_idioma_de_respaldo_no_hereda_el_diccionario_ingles(monkeypatch):
    monkeypatch.setattr(recursos, "files", lambda *_: pytest.fail("no debe leer los diccionarios"))
    ruso = cargar_paquete("ru")
    assert recursos.construir_diccionario(ruso, SimpleNamespace(df={"word": 1})) == recursos.DiccionarioCorpus()


def test_sigla_del_proyecto_requiere_frase_completa(tmp_path):
    p = _proyecto(tmp_path, [["OC", "orden de compra"]])
    est = SimpleNamespace(df={r: 1 for r in terminos("orden de compra", p)})
    assert sinonimos_presentes("¿Dónde envío la OC?", p, est) == {"oc": ["orden de compra"]}
    assert "de" not in terminos_de_contenido("OC", p, est)
    assert sinonimos_presentes("orden", p, SimpleNamespace(df={"oc": 1})) == {}
    # Un único token presente de la frase no basta.
    assert sinonimos_presentes("OC", p, SimpleNamespace(df={"orden": 1})) == {}
    propio = p.model_copy(update={"sinonimos": [["orden", "mandato"]]})
    est = SimpleNamespace(df={r: 1 for r in terminos("mandato", p)})
    assert sinonimos_presentes("orden", propio, est) == {"orden": ["mandato"]}


def test_dominio_reemplaza_equivalencias_generales(tmp_path):
    p = _proyecto(tmp_path, [["necesita", "exige"]])
    est = SimpleNamespace(df={r: 1 for r in terminos("requieren exigen", p)})
    assert sinonimos_presentes("necesita", p, est) == {"necesita": ["exige"]}


def test_frase_resuelta_no_expande_tambien_sus_componentes(diccionarios, tmp_path):
    diccionarios(aristas=[("oficina", "despacho")])
    p = _proyecto(tmp_path, [["oficina central", "sede"]])
    est = _corpus(p, "sede despacho")
    dic = recursos.construir_diccionario(p, est)
    assert recursos.expandir("oficina central", p, est, dic).formas == {"oficina central": ["sede"]}
    assert recursos.expandir("oficina", p, est, dic).formas == {"oficina": ["despacho"]}


def test_cache_de_stopwords_respeta_configuracion_y_stemmer():
    from ipsis.lenguaje.lexico import terminos_pregunta

    p = SimpleNamespace(stemmer="english", stopwords=["the", "running"])
    assert terminos_pregunta("the running cats", p) == ["cat"]
    p.stopwords[:] = ["the", "cats"]
    assert terminos_pregunta("the running cats", p) == ["run"]
    p.stemmer = None
    assert terminos_pregunta("the running cats", p) == ["running"]


def test_huella_cambia_con_dominio_y_reglas(tmp_path):
    p = cargar_paquete("es")
    assert recursos.huella_lexica(p) == recursos.huella_lexica(cargar_paquete("es"))
    assert recursos.huella_lexica(p) != recursos.huella_lexica(_proyecto(tmp_path, [["OC", "orden de compra"]]))
    assert recursos.huella_lexica(p) != recursos.huella_lexica(p.model_copy(update={"sinonimos": []}))
    invertidas = dict(reversed(list(p.intenciones.items())))
    assert recursos.huella_lexica(p) != recursos.huella_lexica(p.model_copy(update={"intenciones": invertidas}))
    assert recursos.huella_lexica(p) != recursos.huella_lexica(p.model_copy(update={"numeros": {}}))
    assert recursos.huella_lexica(p) == recursos.huella_lexica(p.model_copy(update={"nombre": "Otro título"}))


@pytest.mark.parametrize("grupos", [[["solo"]], [[""]], "OC", [["OC", 7]]])
def test_dominio_invalido_falla_al_cargar(tmp_path, grupos):
    with pytest.raises(ValueError, match="synonyms"):
        _proyecto(tmp_path, grupos)
