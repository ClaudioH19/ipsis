"""La caché de sinónimos de un índice: se reutiliza, se rehace cuando toca y nunca impide consultar."""
from types import SimpleNamespace

import pytest

from ipsis.indice import sinonimos as modulo
from ipsis.lenguaje.paquete import cargar_paquete
from ipsis.lenguaje.sinonimos import DiccionarioCorpus

DICCIONARIO = DiccionarioCorpus({"sueldo": [("salario", "salari")]}, {"sueld": ["sueldo"]}, frozenset({"sueldo"}))


@pytest.fixture
def calculos(monkeypatch):
    hechos = []
    monkeypatch.setattr(modulo, "construir_diccionario", lambda *_: hechos.append(1) or DICCIONARIO)
    return hechos


def test_se_calcula_una_vez_y_se_rehace_si_cambia_el_vocabulario(tmp_path, calculos):
    p, est = cargar_paquete("es"), SimpleNamespace(df={"salari": 1})
    primera = modulo.diccionario_del_indice("c", p, est, tmp_path)
    segunda = modulo.diccionario_del_indice("c", p, est, tmp_path)
    assert primera == segunda == DICCIONARIO and calculos == [1]
    est.df["contrat"] = 1
    modulo.diccionario_del_indice("c", p, est, tmp_path)
    assert calculos == [1, 1]
    modulo.diccionario_del_indice("c", p.model_copy(update={"stopwords": [*p.stopwords, "zzz"]}), est, tmp_path)
    assert calculos == [1, 1, 1]
    assert [a.name for a in tmp_path.iterdir()] == ["c.synonyms.json"]


@pytest.mark.parametrize("contenido", ["", "[]", "{", '{"key": 1}'])
def test_una_cache_danada_se_rehace(tmp_path, calculos, contenido):
    ruta = modulo.ruta_sinonimos("c", tmp_path)
    ruta.write_text(contenido, encoding="utf-8")
    p, est = cargar_paquete("es"), SimpleNamespace(df={"salari": 1})
    assert modulo.diccionario_del_indice("c", p, est, tmp_path) == DICCIONARIO
    assert modulo.diccionario_del_indice("c", p, est, tmp_path) == DICCIONARIO and calculos == [1]


def test_sin_poder_escribir_igual_responde(tmp_path, calculos):
    p, est = cargar_paquete("es"), SimpleNamespace(df={"salari": 1})
    assert modulo.diccionario_del_indice("c", p, est, tmp_path / "no-existe") == DICCIONARIO


def test_sin_idioma_propio_no_hay_diccionario(tmp_path, calculos):
    est = SimpleNamespace(df={"word": 1})
    assert modulo.diccionario_del_indice("c", cargar_paquete("ru"), est, tmp_path) == DiccionarioCorpus()
    assert modulo.diccionario_del_indice("c", None, est, tmp_path) == DiccionarioCorpus()
    assert not calculos and not list(tmp_path.iterdir())
