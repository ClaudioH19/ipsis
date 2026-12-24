"""/document/read y /document/find: apagados salvo que el proyecto los active, con la misma seguridad que /ask."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ipsis.servicio import api
from tests.indice.test_lectura_documento import TEXTO, _lector


@pytest.fixture
def cliente(monkeypatch):
    def crear(activa=True, lector=True, **dominio):
        base = api.configuracion_asistente()
        monkeypatch.setattr(api, "configuracion_asistente", lambda: {**base, "lectura_documento": activa, **dominio})
        motor = type("Motor", (), {"lector_documentos": _lector()[2] if lector else None})()
        return TestClient(api.crear_app(motor))
    return crear


LEER = {"doc_id": "r", "version": "1", "offset": TEXTO.index("45 minutos")}
BUSCAR = {"doc_id": "r", "version": "1", "query": "defensa"}


def test_leer_y_buscar_publican_texto_literal(cliente):
    c = cliente()
    seccion = c.post("/document/read", json=LEER).json()
    assert seccion["text"] == TEXTO[seccion["offset_start"]:seccion["offset_end"]]
    assert seccion["previous"]["section"] == "Artículo 1. Inscripción" and seccion["next"]["section"] == "Artículo 3. Notas"
    hallado = c.post("/document/find", json=BUSCAR).json()
    assert hallado["total"] == 3 and hallado["terms"] == ["defensa"]
    assert all(TEXTO[m["offset_start"]:m["offset_end"]].lower() == "defensa" for m in hallado["matches"])


@pytest.mark.parametrize("opciones", [{"activa": False}, {"lector": False}])
def test_sin_activar_o_sin_texto_en_el_indice_responde_404(cliente, opciones):
    c = cliente(**opciones)
    assert c.post("/document/read", json=LEER).status_code == 404
    assert c.post("/document/find", json=BUSCAR).status_code == 404


def test_documento_desconocido_404_y_peticion_invalida_422(cliente):
    c = cliente()
    assert c.post("/document/read", json={**LEER, "version": "9"}).status_code == 404
    assert c.post("/document/find", json={**BUSCAR, "doc_id": "../etc"}).status_code == 404
    assert c.post("/document/read", json={**LEER, "offset": -1}).status_code == 422
    assert c.post("/document/find", json={**BUSCAR, "query": "x" * 201}).status_code == 422


def test_piden_la_clave_del_widget(cliente):
    c = cliente(claves_widget=["publica"])
    assert c.post("/document/read", json=LEER).status_code in (401, 403)
    assert c.post("/document/find", json=BUSCAR).status_code in (401, 403)
    assert c.post("/document/read", json=LEER, headers={api.NOMBRE_CABECERA_CLAVE_WIDGET: "publica"}).status_code == 200


def test_el_lector_se_sirve_como_modulo(cliente):
    respuesta = cliente().get("/reader.js")
    assert respuesta.status_code == 200 and respuesta.headers["content-type"].startswith("text/javascript")
    assert "innerHTML" not in respuesta.text and "insertAdjacentHTML" not in respuesta.text


def test_los_proyectos_anteriores_no_publican_el_documento():
    from ipsis.configuracion.esquemas import AsistenteConfig

    assert AsistenteConfig().lectura_documento is False
