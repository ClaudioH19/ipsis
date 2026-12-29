"""Volver a indexar un proyecto que ya tiene índice: al agregar documentos, desde la CLI, ``serve`` y el panel (sin modelos)."""
from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest

from ipsis.aplicacion.corpus import indexar_proyecto, indice_desactualizado
from ipsis.cli import main
from ipsis.configuracion.carga import config_recuperacion
from ipsis.indice.contextos import cargar_contextos
from ipsis.indice.manifiesto import cargar_manifiesto
from ipsis.indice.qdrant import crear_cliente_qdrant, nombre_coleccion_versionada
from ipsis.lenguaje.sinonimos import DiccionarioCorpus
from ipsis.recursos.mensajes import t


class CodificadorFalso:
    """Vectores deterministas por hash de palabra, con la dimensión del modelo del perfil ``light``."""

    dimension = 384

    def __init__(self, *_a, **_k):
        pass

    def codificar_documentos(self, textos):
        filas = np.zeros((len(textos), self.dimension), dtype="float32")
        for fila, texto in zip(filas, textos):
            for palabra in texto.lower().split():
                fila[int(hashlib.md5(palabra.encode()).hexdigest(), 16) % self.dimension] += 1
        return filas / np.maximum(np.linalg.norm(filas, axis=1, keepdims=True), 1.0)


def _documento(carpeta: Path, nombre: str, texto: str = "") -> str:
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"{nombre}.md"
    ruta.write_text(f"# {nombre.title()}\n\n## Horario\n\n{texto or f'El servicio de {nombre} abre a las 9:00 horas.'}\n", encoding="utf-8")
    return str(ruta)


@pytest.fixture
def origen(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr("ipsis.modelos.denso.CodificadorDenso", CodificadorFalso)
    # Recorrer los diccionarios de verdad toma segundos en cada índice, y aquí no importa qué traen.
    monkeypatch.setattr("ipsis.indice.sinonimos.construir_diccionario", lambda *_: DiccionarioCorpus())
    return tmp_path / "origen"


@pytest.fixture
def proyecto(tmp_path, monkeypatch, origen, capsys):
    """Un proyecto con un documento cargado e indexado."""
    (tmp_path / "p").mkdir()
    monkeypatch.chdir(tmp_path / "p")
    assert main(["init", "--profile", "light", "--language", "es"]) == 0
    assert main(["load", _documento(origen, "biblioteca")]) == 0 and main(["index"]) == 0
    assert _vigente() == (1, {"biblioteca"})
    capsys.readouterr()


def _nombre(version: int | None = None) -> str:
    cfg = config_recuperacion()
    return nombre_coleccion_versionada(cfg["coleccion_base"], cfg["modelo"], version or cfg["version_coleccion"])


def _vigente() -> tuple[int, set[str]]:
    """La versión que usa el proyecto y los documentos de su índice."""
    _, documentos = cargar_contextos(cargar_manifiesto(_nombre()), incluir_documentos=True)
    return config_recuperacion()["version_coleccion"], set(documentos)


def _colecciones() -> set[str]:
    cliente = crear_cliente_qdrant(qdrant_path=config_recuperacion()["qdrant_path"], modo="local")
    try:
        return {c.name for c in cliente.get_collections().collections}
    finally:
        cliente.close()


@pytest.mark.parametrize("comando", ["index", "sync"])
def test_un_documento_cargado_despues_entra_al_indice(proyecto, origen, capsys, comando):
    assert main(["load", _documento(origen, "gimnasio")]) == 0
    assert indice_desactualizado()
    assert main([comando]) == 0
    assert _vigente() == (2, {"biblioteca", "gimnasio"}) and not indice_desactualizado()
    assert t("sync.version_bumped", old=1, new=2) in capsys.readouterr().out
    assert _colecciones() == {_nombre(1), _nombre(2)}  # el anterior se conserva
    assert main(["sync"]) == 0 and t("sync.nothing") in capsys.readouterr().out
    assert _vigente()[0] == 2


def test_sync_avisa_en_la_simulacion_y_no_toca_nada(proyecto, origen, capsys):
    main(["load", _documento(origen, "gimnasio")])
    capsys.readouterr()
    assert main(["sync", "--dry-run"]) == 0
    assert t("sync.index_outdated") in capsys.readouterr().out and _vigente() == (1, {"biblioteca"})


def test_sync_sin_indice_lo_construye(tmp_path, monkeypatch, origen):
    (tmp_path / "p").mkdir()
    monkeypatch.chdir(tmp_path / "p")
    assert main(["init", "--profile", "light", "--language", "es"]) == 0
    assert not indice_desactualizado()  # sin documentos no hay nada que indexar
    assert main(["load", _documento(origen, "biblioteca")]) == 0 and main(["sync"]) == 0
    assert _vigente() == (1, {"biblioteca"})


def test_sync_indexa_lo_que_quedo_pendiente_con_no_index(proyecto, capsys):
    _documento(Path("documents"), "gimnasio")
    assert main(["sync", "--no-index"]) == 0 and _vigente() == (1, {"biblioteca"})
    assert main(["sync"]) == 0 and _vigente() == (2, {"biblioteca", "gimnasio"})


def test_si_falla_a_mitad_el_proyecto_sigue_con_el_indice_anterior(proyecto, origen, monkeypatch, capsys):
    main(["load", _documento(origen, "gimnasio")])
    motor = Path("config/engine.yaml").read_text(encoding="utf-8")

    def falla(*_a, **_k):
        raise RuntimeError("disco lleno")

    with monkeypatch.context() as m:
        m.setattr(CodificadorFalso, "codificar_documentos", falla)
        assert main(["index"]) == 1 and "disco lleno" in capsys.readouterr().out
    assert Path("config/engine.yaml").read_text(encoding="utf-8") == motor and _vigente() == (1, {"biblioteca"})
    assert _nombre(2) in _colecciones()  # quedó a medias: no se usa ni estorba
    assert main(["sync"]) == 0 and _vigente() == (3, {"biblioteca", "gimnasio"})


def test_el_primer_indice_interrumpido_no_bloquea_los_siguientes(tmp_path, monkeypatch, origen):
    (tmp_path / "p").mkdir()
    monkeypatch.chdir(tmp_path / "p")
    assert main(["init", "--profile", "light", "--language", "es"]) == 0
    assert main(["load", _documento(origen, "biblioteca")]) == 0
    with monkeypatch.context() as m:
        m.setattr(CodificadorFalso, "codificar_documentos", lambda *_a: (_ for _ in ()).throw(KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            indexar_proyecto("documents")
    assert main(["index"]) == 0 and _vigente() == (2, {"biblioteca"})


def test_indexar_deja_listos_los_sinonimos_y_prune_borra_los_anteriores(proyecto, origen):
    from ipsis.indice.sinonimos import ruta_sinonimos

    assert ruta_sinonimos(_nombre(1)).is_file()
    main(["load", _documento(origen, "gimnasio")])
    assert main(["index"]) == 0 and ruta_sinonimos(_nombre(2)).is_file()
    assert main(["sync", "--prune"]) == 0
    assert ruta_sinonimos(_nombre(2)).is_file() and not ruta_sinonimos(_nombre(1)).exists()


def test_con_los_sinonimos_apagados_no_se_calculan(proyecto, origen):
    from ipsis.indice.sinonimos import ruta_sinonimos

    motor = Path("config/engine.yaml")
    motor.write_text(motor.read_text(encoding="utf-8").replace("v2:\n", "v2:\n  synonym_expansion: false\n", 1), encoding="utf-8")
    main(["load", _documento(origen, "gimnasio")])
    assert main(["index"]) == 0 and _vigente()[0] == 2 and not ruta_sinonimos(_nombre()).exists()


def test_prune_borra_las_anteriores_aunque_no_haya_cambios(proyecto, origen, capsys):
    main(["load", _documento(origen, "gimnasio")])
    assert main(["index"]) == 0 and len(_colecciones()) == 2
    assert main(["sync", "--dry-run", "--prune"]) == 0 and len(_colecciones()) == 2
    capsys.readouterr()
    assert main(["sync", "--prune"]) == 0
    assert t("sync.pruned", names=_nombre(1)) in capsys.readouterr().out
    assert _colecciones() == {_nombre(2)} and _vigente() == (2, {"biblioteca", "gimnasio"})


def test_serve_de_una_carpeta_indexa_lo_que_se_agrego(tmp_path, monkeypatch, origen, capsys):
    _documento(origen, "biblioteca")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr("uvicorn.run", lambda *a, **k: None)
    servir = ["serve", str(origen), "--no-open"]
    assert main(servir) == 0
    _documento(origen, "gimnasio")
    with monkeypatch.context() as m:  # no se pudo indexar: la próxima vez no lo da por vigente
        m.setattr("ipsis.cli.comandos.corpus.indexar_proyecto", lambda *_a: (_ for _ in ()).throw(RuntimeError("sin espacio")))
        assert main(servir) == 1
    assert main(servir) == 0
    capsys.readouterr()
    assert main(servir) == 0 and t("serve.index_reused") in capsys.readouterr().out
    monkeypatch.chdir(origen / ".ipsis-project")
    assert _vigente() == (2, {"biblioteca", "gimnasio"})
