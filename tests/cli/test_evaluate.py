"""``ipsis evaluate``: lo que muestra y lo que mide, con un motor simulado (sin modelos)."""
from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from ipsis.cli import main
from ipsis.nucleo.esquemas import EvidenceSpan

PROVEEDORES = "ProveedorId,Proveedor,Ciudad\n1,Aceros del Sur,Temuco\n2,Vidrios Norte,Arica\n3,Maderas Lago,Osorno\n"
PRODUCTOS = "ProductoId,Producto,ProveedorId,Precio\n10,Perfil estructural,1,12500\n11,Ventana termopanel,2,89000\n" \
            "12,Tabla cepillada,3,4300\n13,Viga doble T,1,45800\n"
GOLDEN = """question,type,literal_answer,document
¿Cuánto cuesta la ventana termopanel?,answerable,89000,productos
¿Quién vende la tabla cepillada?,answerable,Maderas Lago,productos
¿Quién pinta la bodega?,no_answer,,
"""


@pytest.fixture
def proyecto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Dos planillas que se apuntan: el proveedor de un producto está en el otro archivo."""
    monkeypatch.chdir(tmp_path)
    assert main(["init", "--profile", "light", "--language", "es"]) == 0
    for nombre, texto in (("proveedores", PROVEEDORES), ("productos", PRODUCTOS), ("golden", GOLDEN)):
        (tmp_path / f"{nombre}.csv").write_text(texto, encoding="utf-8")
    assert main(["load", "proveedores.csv"]) == 0
    assert main(["load", "productos.csv"]) == 0
    assert main(["golden", "import", "golden.csv"]) == 0
    return tmp_path


class _Motor:
    """Publica, para cada pregunta, las líneas del corpus que se le digan."""

    backend, top_k, plantillas = "falso", 3, {}
    perfil_instalacion = SimpleNamespace(model_dump=lambda **_: {}, modelos=SimpleNamespace(model_dump=dict))
    retriever = SimpleNamespace()

    def __init__(self, publica, textos):
        self.publica, self.textos, self.cerrado = publica, textos, False

    def calentar(self):
        pass

    def cerrar(self):
        self.cerrado = True

    def consultar(self, pregunta, _sesion):
        from ipsis.nucleo.progreso import informar

        informar("recuperacion")  # las etapas de cada pregunta no deben narrarse
        texto, evidencias = self.textos["productos"], []
        for buscado in self.publica(pregunta):
            inicio = texto.index(buscado)
            evidencias.append(EvidenceSpan(doc_id="productos", chunk_id="c", texto=buscado, offset_inicio=inicio,
                                           offset_fin=inicio + len(buscado)))
        return SimpleNamespace(estado=SimpleNamespace(value="relacionado"), evidencias=evidencias, diagnostico={})


@pytest.fixture
def motor(proyecto, monkeypatch):
    from ipsis.ingesta.ingesta import textos_del_corpus

    textos = textos_del_corpus("documents")

    def usar(publica):
        falso = _Motor(publica, textos)
        monkeypatch.setattr("ipsis.aplicacion.consulta.construir_motor", lambda *_a, **_k: falso)
        return falso

    return usar


def test_el_golden_de_planillas_que_se_apuntan_es_valido(proyecto, capsys):
    """El texto indexado resuelve el proveedor desde el otro archivo: leer cada archivo por separado no lo ve."""
    capsys.readouterr()
    assert main(["golden", "validate"]) == 0


def test_muestra_el_lugar_de_la_fuente_correcta(motor, tmp_path, capsys):
    falso = motor(lambda p: ["12 | Tabla cepillada", "11 | Ventana termopanel | Vidrios Norte | 89000"] if "ventana" in p
                  else ["12 | Tabla cepillada | Maderas Lago | 4300"])
    capsys.readouterr()
    assert main(["evaluate", "--output", "reporte.json"]) == 0
    salida = capsys.readouterr().out
    assert "2 de 3 preguntas tienen una respuesta marcada" in salida
    assert "Fuente correcta primera" in salida and "1 de 2 (50 %)" in salida
    assert "Entre las 3 primeras" in salida and "2 de 2 (100 %)" in salida
    assert "lugar 2" in salida and "¿Cuánto cuesta la ventana termopanel?" in salida
    assert "falsos ok" not in salida.lower() and "Recall" not in salida
    assert len(salida.splitlines()) < 30 and falso.cerrado
    reporte = json.loads((tmp_path / "reporte.json").read_text(encoding="utf-8"))["reporte"]
    assert reporte["lugares"]["total"] == {"n": 2, "primera": 1, "entre_primeras": 2, "publicada": 2}


def test_si_todas_tienen_respuesta_no_habla_de_las_demas(proyecto, motor, capsys):
    (proyecto / "golden.csv").write_text(GOLDEN.replace("¿Quién pinta la bodega?,no_answer,,\n", ""), encoding="utf-8")
    assert main(["golden", "import", "golden.csv"]) == 0
    motor(lambda _p: ["12 | Tabla cepillada | Maderas Lago | 4300"])
    capsys.readouterr()
    assert main(["evaluate"]) == 0
    salida = capsys.readouterr().out
    assert "Preguntas medidas: 2." in salida and "no cuentan" not in salida


def test_dice_que_preguntas_no_encontraron_su_fuente(motor, capsys):
    motor(lambda _p: ["10 | Perfil estructural"])
    capsys.readouterr()
    assert main(["evaluate"]) == 0
    salida = capsys.readouterr().out
    assert "0 de 2 (0 %)" in salida and salida.count("\n  no salió  ") == 2


def test_si_cambian_los_documentos_pide_importar_de_nuevo(proyecto, capsys):
    (proyecto / "documents" / "productos.csv").write_text(PRODUCTOS + "14,Clavos,3,990\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["evaluate"]) == 1
    assert "golden import" in capsys.readouterr().out


def test_ocultar_una_columna_pide_importar_de_nuevo(proyecto, capsys):
    """Los archivos son los mismos, pero el texto que se muestra ya no: los lugares marcados dejaron de valer."""
    assert main(["load", "productos.csv", "--exclude", "productos.Precio"]) == 0
    capsys.readouterr()
    assert main(["evaluate"]) == 1
    assert "golden import" in capsys.readouterr().out


def test_el_proyecto_de_benchmark_oculta_las_mismas_columnas(proyecto, tmp_path_factory, monkeypatch):
    from ipsis.aplicacion.evaluacion import cargar_corpus_del_banco
    from ipsis.evaluacion.banco import cargar_banco
    from ipsis.ingesta.ingesta import textos_del_corpus

    assert main(["load", "productos.csv", "--exclude", "productos.Precio"]) == 0
    manifiesto = proyecto / "golden" / "bank" / "manifest.json"
    esperado = textos_del_corpus("documents")
    monkeypatch.chdir(tmp_path_factory.mktemp("benchmark"))
    assert main(["init", "--profile", "light", "--language", "es"]) == 0
    cargar_corpus_del_banco(manifiesto, cargar_banco(manifiesto), main)
    assert textos_del_corpus("documents") == esperado
    assert "89000" not in esperado["productos"]


def test_sin_golden_dice_como_empezar(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    capsys.readouterr()
    assert main(["evaluate"]) == 0
    assert "ipsis golden template" in capsys.readouterr().out
