"""El paquete de español: carga, validación y sobrescrituras del proyecto."""
from __future__ import annotations

from pathlib import Path

from ipsis.lenguaje.paquete import cargar_paquete


def test_el_paquete_espanol_esta_completo():
    paquete = cargar_paquete()
    assert paquete.codigo == "es"
    assert paquete.stemmer == "spanish"
    assert paquete.numeros["dos"] == 2
    assert "enero" in paquete.meses
    assert paquete.conversacional.patrones["greeting"]
    assert paquete.mensajes.sin_seccion and paquete.mensajes.conectores["secuencia"]
    assert paquete.interfaz["search_placeholder"]


def test_el_proyecto_sobrescribe_solo_lo_que_declara(tmp_path: Path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "language.yaml").write_text(
        "mensajes:\n  sin_respuesta: Nada por aquí.\n", encoding="utf-8"
    )
    paquete = cargar_paquete(proyecto=tmp_path)
    # Ese texto ahora es del tono: el paquete lo entrega como sobrescritura de tono.
    assert paquete.plantillas_legado == {"no_answer": ["Nada por aquí."]}
    from ipsis.lenguaje.tonos import cargar_tono

    tono = cargar_tono(sobrescrituras=paquete.plantillas_legado)
    assert tono.variantes("no_answer") == ["Nada por aquí."]
    assert tono.variantes("premise_not_found") == cargar_tono().variantes("premise_not_found")


def test_un_language_yaml_de_v1_carga_sin_las_claves_retiradas(tmp_path: Path):
    """ADR 0012: lo que solo leía el motor v1 se ignora; lo demás del archivo se aplica."""
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "language.yaml").write_text(
        "sustantivo_al_final: true\npronombres_anaforicos: [lo]\nmodificador_antepuesto: true\n"
        "respaldo_intencion:\n  modelo:\n    similitud: 0.9\n    margen: 0.0\n"
        "intenciones:\n  inicio:\n    pistas: [apenas]\n  propia:\n    patrones: [de que color]\n    exige_pista: true\n"
        "  solo_pistas:\n    pistas: [apenas]\n", encoding="utf-8")
    paquete, base = cargar_paquete(proyecto=tmp_path), cargar_paquete()
    assert paquete.intenciones["inicio"] == base.intenciones["inicio"]
    assert paquete.intenciones["propia"].patrones == ["de que color"]
    assert "solo_pistas" not in paquete.intenciones
