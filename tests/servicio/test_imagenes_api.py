"""Las imágenes de los documentos se publican solo si el proyecto las muestra (``document_images``, ADR 0016)."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from ipsis.indice.imagenes import cargar_imagenes, guardar_imagenes
from ipsis.indice.lectura_documento import LectorDeDocumentos
from ipsis.ingesta.imagenes import Extraccion
from ipsis.nucleo.documentos import ImagenDocumento
from ipsis.servicio import api
from ipsis.servicio.seguridad import LimitadorPeticiones
from tests.indice.test_lectura_documento import TEXTO, _lector
from tests.servicio.test_alcance_publico import _contrato

ID = "a" * 32
PIE = "La defensa oral dura 45 minutos."


@pytest.fixture
def almacen(tmp_path):
    a = TEXTO.index(PIE)
    imagen = ImagenDocumento(imagen_id=ID, offset_inicio=a, offset_fin=a, ancla_inicio=a, ancla_fin=a + len(PIE), ancho=300,
                             alto=200, descripcion="Un reloj", pie_inicio=a, pie_fin=a + len(PIE), pagina=3)
    guardar_imagenes("col", "sha256:a", {"r": Extraccion(imagenes=[imagen], datos={ID: b"RIFF....WEBP"})}, tmp_path)
    return cargar_imagenes("col", "sha256:a", tmp_path)


@pytest.fixture
def cliente(monkeypatch, almacen):
    def crear(activa=True, con_almacen=True, **dominio):
        base = api.configuracion_asistente()
        monkeypatch.setattr(api, "configuracion_asistente", lambda: {
            **base, "lectura_documento": True, "imagenes_documento": activa, **dominio})
        doc, unidades, _ = _lector()
        doc = SimpleNamespace(**vars(doc), doc_id="r")
        motor = type("Motor", (), {"lector_documentos": LectorDeDocumentos({"r": doc}, {"r": unidades}, almacen),
                                   "imagenes_documentos": almacen if con_almacen else None})()
        return TestClient(api.crear_app(motor))
    return crear


LEER = {"doc_id": "r", "version": "1", "offset": TEXTO.index("45 minutos")}


def test_la_seccion_trae_su_imagen_y_el_servicio_la_entrega(cliente):
    c = cliente()
    imagen, = c.post("/document/read", json=LEER).json()["images"]
    a = TEXTO.index(PIE)
    assert imagen == {"image_id": ID, "offset_start": a, "offset_end": a, "width": 300, "height": 200, "alt": "Un reloj",
                      "caption": PIE, "labels": None, "page": 3}
    assert "images" not in c.post("/document/read", json={**LEER, "offset": 0}).json()
    respuesta = c.get(f"/document/image/{ID}")
    assert respuesta.content == b"RIFF....WEBP" and respuesta.headers["content-type"] == "image/webp"
    assert "private" in respuesta.headers["cache-control"] and respuesta.headers["x-content-type-options"] == "nosniff"


def test_los_rotulos_de_una_figura_de_pdf_van_con_ella_y_la_marca_de_markdown_no(tmp_path):
    documento = SimpleNamespace(doc_id="r", texto_completo=TEXTO)
    for pagina, esperados in ((3, PIE), (None, None)):
        imagen = ImagenDocumento(imagen_id=ID, offset_inicio=TEXTO.index(PIE), offset_fin=TEXTO.index(PIE) + len(PIE), ancla_inicio=0,
                                 ancla_fin=len(TEXTO), ancho=300, alto=200, pagina=pagina)
        guardar_imagenes("c2", "sha256:a", {"r": Extraccion(imagenes=[imagen], datos={ID: b"RIFF....WEBP"})}, tmp_path)
        publicada, = cargar_imagenes("c2", "sha256:a", tmp_path).en(documento, 0, len(TEXTO))
        assert api.ImagenFuente(**api._imagenes_publicas([publicada])[0]).labels == esperados


def test_apagado_no_se_publican_ni_se_entregan(cliente):
    c = cliente(activa=False)
    assert "images" not in c.post("/document/read", json=LEER).json()
    assert c.get(f"/document/image/{ID}").status_code == 404


@pytest.mark.parametrize("imagen_id", ["b" * 32, "images.json", "..%2Fimages", "%2e%2e"])
def test_solo_se_entregan_las_de_este_indice(cliente, imagen_id):
    assert cliente().get(f"/document/image/{imagen_id}").status_code == 404


def test_un_indice_sin_imagenes_responde_404(cliente):
    assert cliente(con_almacen=False).get(f"/document/image/{ID}").status_code == 404


def test_piden_la_clave_y_no_gastan_las_preguntas_del_visitante(cliente):
    c = cliente(claves_widget=["publica"])
    clave = {api.NOMBRE_CABECERA_CLAVE_WIDGET: "publica"}
    assert c.get(f"/document/image/{ID}").status_code in (401, 403)
    servicio = c.app.state.servicio
    servicio.limitador = LimitadorPeticiones(capacidad=1, tasa_por_segundo=.001)
    servicio.limitador_imagenes = LimitadorPeticiones(capacidad=3, tasa_por_segundo=.001)
    assert [c.get(f"/document/image/{ID}", headers=clave).status_code for _ in range(4)] == [200, 200, 200, 429]
    assert c.post("/document/read", json=LEER, headers=clave).status_code == 200


def test_ask_publica_las_imagenes_solo_si_el_proyecto_las_muestra(almacen):
    doc = SimpleNamespace(doc_id="r", texto_completo=TEXTO)
    contrato = _contrato(texto=TEXTO, offset_fin=len(TEXTO), imagenes=almacen.en(doc, 0, len(TEXTO)))
    assert "images" not in api.respuesta_publica(contrato)["fragments"][0]
    publica = api.respuesta_publica(contrato, imagenes=True)["fragments"][0]["images"]
    assert [i["image_id"] for i in publica] == [ID]
    api.ImagenFuente.model_validate(publica[0])


def test_los_proyectos_anteriores_no_publican_imagenes():
    from ipsis.configuracion.esquemas import AsistenteConfig

    assert AsistenteConfig().imagenes_documento is False
