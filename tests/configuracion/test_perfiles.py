"""La configuración estándar de modelos y los ajustes del proyecto sobre ella."""
from __future__ import annotations

import pytest

from ipsis.configuracion.carga import config_recuperacion
from ipsis.configuracion.esquemas import validar_asistente, validar_motor
from ipsis.configuracion.perfiles import PERFILES, cargar_perfil_instalacion, perfil_efectivo


def test_modelo_denso_del_ajuste_se_usa_al_indexar_y_consultar():
    from ipsis.configuracion.variantes_modelos import ajustes_variante

    cfg = {"recuperacion": {"modelo": None, "modo": "hibrida"}, "ajustes_perfil": ajustes_variante("harrier")}
    assert config_recuperacion(cfg, perfil="medium")["modelo"] == "onnx-community/harrier-oss-v1-270m-ONNX"


def test_hay_una_configuracion_estandar_y_otra_de_diagnostico():
    assert PERFILES == ("medium", "bm25")
    medium, bm25 = (cargar_perfil_instalacion(p) for p in PERFILES)
    assert medium.presupuesto_p95_ms <= 1000 and medium.modelos.reranker and medium.modelos.lector
    assert bm25.modelos.reranker is None and bm25.recuperacion_modo == "dispersa"


def test_perfil_desconocido():
    with pytest.raises(ValueError, match="disponibles"):
        cargar_perfil_instalacion("ultra")


def test_ajustes_del_proyecto_se_fusionan():
    perfil = perfil_efectivo("medium", {"modelos": {"reranker": "Horizon-Labs/multilingual-reranker-small"}})
    assert perfil.modelos.reranker == "Horizon-Labs/multilingual-reranker-small"
    assert perfil.modelos.lector == cargar_perfil_instalacion("medium").modelos.lector  # lo demás se conserva


def test_el_perfil_ya_no_tiene_cascada_ni_umbrales():
    campos = set(cargar_perfil_instalacion("medium").model_dump())
    assert not campos & {"cascada", "etapas", "lexico", "umbrales_por_defecto", "alternativas", "origen_umbrales"}


def test_un_engine_yaml_con_ajustes_de_la_cascada_v1_los_ignora_al_cargar():
    antiguo = {"config_version": 8, "pipeline": "v2", "recuperacion": {"estrategia_chunking": "CH-F256", "coleccion_base": "x"},
               "ajustes_perfil": {"modelos": {"reranker": None},
                                  "cascada": {"rerank_k": 6}, "umbrales_por_defecto": {"ok": 0.7},
                                  "default_thresholds": {"ok": 0.7}, "alternativas": {"umbral": 0.4}}}
    ajustes = validar_motor(antiguo)["ajustes_perfil"]
    assert ajustes == {"modelos": {"reranker": None}}
    perfil_efectivo("medium", ajustes)  # los ajustes que quedan son válidos


def test_el_modelo_denso_sale_del_perfil_si_no_se_fija():
    cfg = {"recuperacion": {"modelo": None, "coleccion_base": "x"}}
    assert config_recuperacion(cfg, perfil="medium")["modelo"] == cargar_perfil_instalacion("medium").modelos.denso
    cfg["recuperacion"]["modelo"] = "intfloat/multilingual-e5-base"
    assert config_recuperacion(cfg, perfil="medium")["modelo"] == "intfloat/multilingual-e5-base"


@pytest.mark.parametrize("retirado", ["light", "heavy"])
def test_un_proyecto_con_un_perfil_retirado_usa_la_configuracion_estandar(retirado):
    assert validar_asistente({"config_version": 8, "nombre_asistente": "X", "perfil": retirado})["perfil"] == "medium"


def test_un_proyecto_que_no_nombra_perfil_usa_la_configuracion_estandar():
    v2 = {"config_version": 2, "nombre_asistente": "X", "perfil": "_generico"}
    assert validar_asistente(v2)["perfil"] == "medium"  # en v2, «perfil» era el de dominio


# --- el reranker estándar y el que fija un proyecto -------------------------------------------
BGE = "onnx-community/bge-reranker-v2-m3-ONNX"


def test_el_reranker_estandar_puntua_10_candidatos_y_esta_en_el_catalogo():
    from ipsis.modelos.catalogo import CATALOGO

    perfil = perfil_efectivo("medium", None)
    assert perfil.modelos.reranker == BGE and perfil.rerank_candidatos == 10
    assert CATALOGO[BGE].tarea == "reranker"


@pytest.mark.parametrize("modelo", ["Horizon-Labs/multilingual-reranker-small", None])
def test_un_proyecto_que_fija_su_reranker_o_lo_quita_no_recibe_los_candidatos_del_estandar(modelo):
    perfil = perfil_efectivo("medium", {"modelos": {"reranker": modelo}})
    assert perfil.modelos.reranker == modelo and perfil.rerank_candidatos is None


def test_los_ajustes_del_proyecto_se_fusionan_con_el_reranker_estandar():
    efectivo = perfil_efectivo("medium", {"recuperacion_modo": "vectorial"})
    assert efectivo.modelos.reranker == BGE and efectivo.recuperacion_modo == "vectorial"


# --- ``language`` en proyectos anteriores (ADR 0022) ------------------------------------------
@pytest.fixture
def _sin_avisar(monkeypatch):
    monkeypatch.setattr("ipsis.configuracion.esquemas._AVISADO_IDIOMA", False)


@pytest.mark.parametrize("clave", ["idioma", "language"])
@pytest.mark.parametrize("valor", ["es", "es-CL", "ES_cl"])
def test_un_proyecto_que_decia_espanol_carga_sin_avisos(_sin_avisar, caplog, clave, valor):
    cargado = validar_asistente({"config_version": 8, "nombre_asistente": "X", clave: valor})
    assert not {"idioma", "language"} & set(cargado) and caplog.records == []


def test_un_proyecto_en_otro_idioma_carga_y_avisa_una_sola_vez(_sin_avisar, caplog):
    for _ in range(2):
        cargado = validar_asistente({"config_version": 8, "nombre_asistente": "X", "idioma": "pt"})
        assert "idioma" not in cargado
    assert len(caplog.records) == 1 and "ipsis sync" in caplog.text and "pt" in caplog.text


def test_configurar_un_proyecto_anterior_quita_la_linea_del_idioma(tmp_path, monkeypatch):
    from ipsis.cli import main

    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    asistente = tmp_path / "config/assistant.yaml"
    asistente.write_text(asistente.read_text(encoding="utf-8") + "language: es\n", encoding="utf-8")
    assert main(["configure", "language=en"]) == 1  # ya no es una clave
    assert main(["configure", "assistant_name=Otro"]) == 0
    assert "language" not in asistente.read_text(encoding="utf-8")
