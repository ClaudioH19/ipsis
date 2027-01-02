"""Los perfiles de instalación se retiraron (ADR 0003): los proyectos y guiones que los nombran siguen funcionando."""
from __future__ import annotations

from pathlib import Path

import pytest

from apoyo import escribir_proyecto, leer_proyecto
from ipsis.cli import main

E5_SMALL, E5_BASE = "intfloat/multilingual-e5-small", "intfloat/multilingual-e5-base"
ASISTENTE = Path("config/assistant.yaml")


@pytest.fixture
def proyecto(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("ipsis.configuracion.esquemas._AVISADO_LIGHT", False)
    assert main(["init", "--language", "es"]) == 0
    return tmp_path


def _nombrar(perfil: str) -> None:
    ASISTENTE.write_text(ASISTENTE.read_text(encoding="utf-8") + f"profile: {perfil}\n", encoding="utf-8")


def _indice(modelo: str, dimension: int | None = None) -> None:
    """Manifiesto de un índice construido con ``modelo`` (lo que deja ``ipsis index``)."""
    from ipsis.configuracion.carga import config_recuperacion
    from ipsis.indice.manifiesto import ManifiestoIndice, guardar_manifiesto
    from ipsis.indice.qdrant import nombre_coleccion_versionada
    from ipsis.modelos.catalogo import obtener

    rec = config_recuperacion()
    nombre = nombre_coleccion_versionada(rec["coleccion_base"], modelo, rec["version_coleccion"])
    guardar_manifiesto(ManifiestoIndice(coleccion=nombre, modelo_denso=modelo, dimension=dimension or obtener(modelo).dimension,
                                        hash_corpus="sha256:corpus", n_chunks=3))


def _estado_indice():
    from ipsis.aplicacion.proyecto import estado_indice
    from ipsis.configuracion.carga import cargar_dominio

    return estado_indice(cargar_dominio()["perfil"])


# --- consola --------------------------------------------------------------------------------
def test_no_se_ofrece_elegir_perfil(proyecto, capsys):
    for orden in (["profile", "show"], ["init", "--help"], ["models", "download", "--help"]):
        capsys.readouterr()
        with pytest.raises(SystemExit):
            main(orden)
        assert "--profile" not in capsys.readouterr().out
    assert main(["configure", "profile=medium"]) == 1
    assert "profile" not in ASISTENTE.read_text(encoding="utf-8")


@pytest.mark.parametrize(("perfil", "avisa"), [("medium", False), ("light", True)])
def test_un_guion_que_pasa_profile_sigue_funcionando(proyecto, capsys, perfil, avisa):
    capsys.readouterr()
    assert main(["init", "--force", "--profile", perfil]) == 0
    assert ("--profile light ya no cambia nada" in capsys.readouterr().out) is avisa
    assert "perfil" not in leer_proyecto(ASISTENTE)


# --- proyectos que decían light --------------------------------------------------------------
def test_light_conserva_su_indice_y_pide_el_modelo_que_falta(proyecto, monkeypatch):
    from ipsis.aplicacion.diagnostico import diagnosticar
    from ipsis.aplicacion.proyecto import perfil_de_instalacion

    _indice(E5_SMALL)  # lo que había indexado con light
    _nombrar("light")
    assert _estado_indice().estado == "compatible"  # mismo modelo denso: no hay que reindexar
    assert perfil_de_instalacion("medium").modelos.reranker
    monkeypatch.setenv("IPSIS_MODELS_DIR", str(proyecto / "vacia"))
    modelos = diagnosticar(abrir_indice=False).chequeo("modelos")
    assert modelos.acciones == ("ipsis models download",) and len(modelos.datos["faltantes"]) == 2


def test_light_avisa_una_vez_y_configurar_quita_la_linea(proyecto, caplog):
    from ipsis.configuracion.carga import cargar_dominio

    _nombrar("light")
    for _ in range(3):
        assert cargar_dominio()["perfil"] == "medium"
    avisos = [r.getMessage() for r in caplog.records if "profile: light" in r.getMessage()]
    assert len(avisos) == 1 and "ipsis models download" in avisos[0]
    assert main(["configure", "assistant_name=Otro"]) == 0
    assert "profile" not in ASISTENTE.read_text(encoding="utf-8")


# --- índice y ajustes -------------------------------------------------------------------------
def test_el_indice_de_otro_modelo_denso_o_dimension_es_incompatible(proyecto):
    assert _estado_indice().estado == "sin_indice"
    _indice(E5_BASE)
    indice = _estado_indice()
    assert (indice.estado, indice.modelo_indice, indice.modelo_requerido) == ("incompatible", E5_BASE, E5_SMALL)
    _indice(E5_SMALL)  # después de reindexar
    assert _estado_indice().estado == "compatible"
    _indice(E5_SMALL, dimension=768)
    assert _estado_indice().estado == "incompatible"


def test_el_diagnostico_dice_si_el_proyecto_ajusta_los_modelos(proyecto):
    from ipsis.aplicacion.diagnostico import diagnosticar

    assert diagnosticar(abrir_indice=False).chequeo("perfil").mensaje == "los estándar"
    motor = Path("config/engine.yaml")
    escribir_proyecto(motor, {**leer_proyecto(motor), "ajustes_perfil": {"modelos": {"reranker": None}}})
    r = diagnosticar(abrir_indice=False)
    assert "profile_overrides" in r.chequeo("perfil").mensaje
    assert not any("reranker" in d for d in r.chequeo("modelos").detalles)
