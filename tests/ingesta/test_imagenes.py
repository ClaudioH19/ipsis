"""Las imágenes de un documento quedan ancladas al texto al que acompañan, sin cambiar ese texto (ADR 0016)."""
from __future__ import annotations

import hashlib
import io
from pathlib import Path

import docx
import pytest
from docx.oxml import parse_xml
from docx.shared import Cm, Pt
from lxml import etree
from PIL import Image, ImageDraw

from ipsis.indice.imagenes import cargar_imagenes, ruta_imagenes
from ipsis.ingesta.imagenes import extraer_imagenes, imagenes_desactualizadas, indexar_imagenes
from ipsis.ingesta.preparacion import preparar_documento


def dibujo(color="#1f5fbf", tamano=(300, 180), formato="PNG", **opciones) -> bytes:
    imagen = Image.new("RGB", tamano, "white")
    ImageDraw.Draw(imagen).rectangle((20, 20, tamano[0] - 60, tamano[1] - 50), fill=color)
    salida = io.BytesIO()
    imagen.save(salida, formato, **opciones)
    return salida.getvalue()


def _word(ruta: Path, armar) -> Path:
    documento = docx.Document()
    armar(documento)
    documento.save(str(ruta))
    return ruta


def _extraer(ruta: Path):
    preparado = preparar_documento(ruta, doc_id="d", doc_titulo="D")
    return preparado, extraer_imagenes(ruta, preparado)


def _tramo(preparado, imagen, cual="ancla"):
    return preparado.texto_completo[getattr(imagen, f"{cual}_inicio"):getattr(imagen, f"{cual}_fin")]


def _abrir(extraccion, imagen):
    return Image.open(io.BytesIO(extraccion.datos[imagen.imagen_id]))


# --- Word ---------------------------------------------------------------------------------------------------------------
def test_word_ancla_la_imagen_a_su_pie_y_conserva_la_descripcion_del_autor(tmp_path):
    def armar(d):
        d.add_heading("Inscripción", 1)
        d.add_paragraph("El trámite sigue cuatro pasos.")
        d.add_picture(io.BytesIO(dibujo()), width=Cm(8))
        d.inline_shapes[0]._inline.docPr.set("descr", "Los cuatro pasos del trámite")
        d.add_paragraph("Figura 1. Flujo de inscripción.", style="Caption")
        d.add_heading("Evaluación", 1)
        d.add_paragraph("Se evalúa con un informe.")

    preparado, x = _extraer(_word(tmp_path / "a.docx", armar))
    imagen, = x.imagenes
    assert _tramo(preparado, imagen, "pie") == "Figura 1. Flujo de inscripción." == _tramo(preparado, imagen)
    assert imagen.descripcion == "Los cuatro pasos del trámite"
    antes = preparado.texto_completo[:imagen.offset_inicio]
    assert antes.rstrip().endswith("El trámite sigue cuatro pasos.") and "Figura 1" not in antes
    assert _abrir(x, imagen).size == (300, 180) == (imagen.ancho, imagen.alto)


def test_word_sin_pie_acompana_al_texto_de_su_seccion(tmp_path):
    def armar(d):
        d.add_heading("Uno", 1)
        d.add_paragraph("Texto de uno.")
        d.add_picture(io.BytesIO(dibujo("#aa0000")), width=Cm(8))
        d.add_heading("Dos", 1)
        d.add_picture(io.BytesIO(dibujo("#00aa00")), width=Cm(8))
        d.add_paragraph("Texto de dos.")

    preparado, x = _extraer(_word(tmp_path / "a.docx", armar))
    assert [_tramo(preparado, i) for i in x.imagenes] == ["Texto de uno.", "Texto de dos."]
    assert all(i.pie_inicio is None and i.descripcion is None for i in x.imagenes)


@pytest.mark.parametrize("bloques, pies", [
    # Pies debajo, con una tabla rotulada en medio.
    (["Texto.", 1, "Figura 1. Uno.", 2, "Figura 2. Dos.", "Tabla 1. Notas.", 3, "Más texto."],
     ["Figura 1. Uno.", "Figura 2. Dos.", None]),
    # Pies encima.
    (["Texto.", "Figura 1. Uno.", 1, "Figura 2. Dos.", 2, "Más texto."], ["Figura 1. Uno.", "Figura 2. Dos."]),
    # Estilo APA: el rótulo y el título, encima y en dos líneas.
    (["Texto.", "Figura 1", "Etapas del trámite", 1, "Figura 2", "Plano del piso", 2, "Más texto."],
     ["Figura 1\nEtapas del trámite", "Figura 2\nPlano del piso"]),
])
def test_word_no_cruza_los_pies_de_dos_figuras_seguidas(tmp_path, bloques, pies):
    def armar(d):
        d.add_heading("Uno", 1)
        for b in bloques:
            if isinstance(b, int):
                d.add_picture(io.BytesIO(dibujo(f"#{b}{b}00aa")), width=Cm(6))
            else:
                d.add_paragraph(b, style="Caption" if b.startswith("Tabla") else None)

    preparado, x = _extraer(_word(tmp_path / "a.docx", armar))
    assert [_tramo(preparado, i, "pie") if i.pie_inicio is not None else None for i in x.imagenes] == pies


def test_word_pone_la_imagen_de_una_tabla_en_su_celda(tmp_path):
    def armar(d):
        d.add_heading("Señales", 1)
        tabla = d.add_table(rows=2, cols=2)
        for (f, c), texto in {(0, 0): "Señal", (0, 1): "Significado", (1, 0): "Alto", (1, 1): "Detenerse"}.items():
            tabla.cell(f, c).text = texto
        tabla.cell(1, 0).paragraphs[0].add_run().add_picture(io.BytesIO(dibujo()), width=Cm(3))

    preparado, x = _extraer(_word(tmp_path / "a.docx", armar))
    imagen, = x.imagenes
    celda = next(c for c in preparado.tablas[0].celdas if c.texto == "Alto")
    assert imagen.offset_inicio == imagen.offset_fin == celda.referencia.offset_fin
    assert "Detenerse" in _tramo(preparado, imagen) and "Significado" not in _tramo(preparado, imagen)


def test_word_no_guarda_lo_que_el_autor_recorto(tmp_path):
    def armar(d):
        d.add_paragraph("Texto.")
        d.add_picture(io.BytesIO(dibujo(tamano=(400, 200))), width=Cm(8))
        blip = next(d.element.body.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}blip"))
        blip.addnext(parse_xml('<a:srcRect xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" l="50000" b="25000"/>'))

    _, x = _extraer(_word(tmp_path / "a.docx", armar))
    assert _abrir(x, x.imagenes[0]).size == (200, 150)


def test_word_omite_adornos_y_dice_cuales_no_pudo_leer(tmp_path):
    def armar(d):
        d.add_paragraph("Primero.")
        d.add_picture(io.BytesIO(dibujo("#111111")), width=Pt(20))                      # ícono
        blanco = io.BytesIO()
        Image.new("RGB", (300, 200), "white").save(blanco, "PNG")
        d.add_picture(blanco, width=Cm(5))                                              # vacía
        for _ in range(4):                                                              # logotipo repetido
            d.add_paragraph("Otro.")
            d.add_picture(io.BytesIO(dibujo("#222222")), width=Cm(5))
        d.add_picture(io.BytesIO(dibujo("#333333")), width=Cm(5))
        next(p for p in d.part.package.iter_parts() if str(p.partname).endswith("image4.png"))._blob = b"\x01\x00\x00\x00EMF"

    ruta = _word(tmp_path / "a.docx", armar)
    _, x = _extraer(ruta)
    assert x.imagenes == [] and len(x.omitidas) == 1


def test_un_comentario_en_el_xml_de_word_no_detiene_la_indexacion(tmp_path):
    """Otros programas dejan comentarios en el XML: antes, uno solo impedía indexar todos los documentos."""
    def armar(d):
        d.add_paragraph("Antes.")
        d.element.body.insert(1, etree.Comment(" generado por otro programa "))
        d.add_paragraph("Después.")
        d.add_picture(io.BytesIO(dibujo()), width=Cm(8))

    preparado, x = _extraer(_word(tmp_path / "a.docx", armar))
    assert preparado.texto_completo.split() == ["Antes.", "Después."]
    assert _tramo(preparado, x.imagenes[0]) == "Después."


@pytest.mark.parametrize("texto", ["Diagrama&#10;&#10;Descripción generada automáticamente", "Imagen 3", "foto_12.jpg", "  "])
def test_una_descripcion_que_no_escribio_nadie_no_se_publica(tmp_path, texto):
    def armar(d):
        d.add_paragraph("Texto.")
        d.add_picture(io.BytesIO(dibujo()), width=Cm(8))
        d.inline_shapes[0]._inline.docPr.set("descr", texto.replace("&#10;", "\n"))

    assert _extraer(_word(tmp_path / "a.docx", armar))[1].imagenes[0].descripcion is None


# --- Markdown -----------------------------------------------------------------------------------------------------------
MD = """# Guía

## Conexión

Conecte el cable azul.

![Panel trasero](img/panel.png "título")

Figura 2. Panel trasero del equipo.

## Apagado

Mantenga el botón. <img src='boton.jpg' alt="El botón rojo"> Espere.
"""


def _guia(carpeta: Path, texto: str = MD) -> Path:
    (carpeta / "img").mkdir(parents=True, exist_ok=True)
    (carpeta / "img/panel.png").write_bytes(dibujo())
    (carpeta / "boton.jpg").write_bytes(dibujo("#bb0000", formato="JPEG"))
    (carpeta / "guia.md").write_text(texto, encoding="utf-8")
    return carpeta / "guia.md"


def test_markdown_ubica_cada_imagen_en_su_marca(tmp_path):
    preparado, x = _extraer(_guia(tmp_path))
    panel, boton = x.imagenes
    fuente = preparado.texto_completo
    assert fuente[panel.offset_inicio:panel.offset_fin] == '![Panel trasero](img/panel.png "título")'
    assert (panel.descripcion, _tramo(preparado, panel, "pie")) == ("Panel trasero", "Figura 2. Panel trasero del equipo.")
    assert fuente[boton.offset_inicio:boton.offset_fin].startswith("<img") and boton.descripcion == "El botón rojo"
    assert _tramo(preparado, boton).startswith("Mantenga el botón.")
    assert set(x.archivos) == {"img/panel.png", "boton.jpg"} and not x.omitidas


def test_markdown_no_sale_de_la_carpeta_ni_usa_la_red(tmp_path, monkeypatch):
    import socket

    monkeypatch.setattr(socket, "socket", lambda *a, **k: pytest.fail("usó la red"))
    (tmp_path / "secreto.png").write_bytes(dibujo())
    destinos = ["../secreto.png", str(tmp_path / "secreto.png"), "https://ejemplo.cl/a.png", "//ejemplo.cl/a.png",
                "file:///etc/a.png", "%2e%2e/secreto.png", "..\\secreto.png", "falta.png"]
    texto = "# T\n\nHola.\n\n" + "\n\n".join(f"![x{i}]({d})" for i, d in enumerate(destinos)) + "\n"
    _, x = _extraer(_guia(tmp_path / "docs", texto))
    assert x.imagenes == [] and x.omitidas == destinos
    assert x.archivos == {"falta.png": None}                                  # si aparece, ``ipsis sync`` la agrega


def test_una_foto_se_guarda_sin_sus_metadatos(tmp_path):
    exif = Image.Exif()
    exif[0x010F] = "CAMARA-SECRETA"
    ruta = _guia(tmp_path)
    (tmp_path / "boton.jpg").write_bytes(dibujo(formato="JPEG", exif=exif))
    _, x = _extraer(ruta)
    guardada = x.datos[x.imagenes[1].imagen_id]
    assert guardada[8:12] == b"WEBP" and b"CAMARA-SECRETA" not in guardada and not Image.open(io.BytesIO(guardada)).getexif()


# --- PDF ----------------------------------------------------------------------------------------------------------------
def _pdf(paginas: list[tuple[list[tuple[str, int]], list[tuple[bytes, tuple]]]], ruta: Path) -> Path:
    """Páginas con ``(texto, y)`` e imágenes ``(JPEG, (x, y, ancho, alto))``, escritas a mano como en ``apoyo.py``."""
    objetos = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    hojas = []
    for lineas, imagenes in paginas:
        operaciones = [f"BT /F1 11 Tf 72 {y} Td ({texto}) Tj ET" for texto, y in lineas]
        recursos = ""
        for contenido, (x, y, ancho, alto) in imagenes:
            w, h = Image.open(io.BytesIO(contenido)).size
            objetos.append(b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceRGB /BitsPerComponent 8 "
                           b"/Filter /DCTDecode /Length %d >>\nstream\n" % (w, h, len(contenido)) + contenido + b"\nendstream")
            recursos += f"/I{len(objetos)} {len(objetos)} 0 R "
            operaciones.append(f"q {ancho} 0 0 {alto} {x} {y} cm /I{len(objetos)} Do Q")
        flujo = " ".join(operaciones).encode("latin-1")
        objetos.append(b"<< /Length %d >>\nstream\n" % len(flujo) + flujo + b"\nendstream")
        objetos.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objetos)} 0 R /Resources "
                       f"<< /Font << /F1 3 0 R >> /XObject << {recursos}>> >> >>".encode())
        hojas.append(len(objetos))
    objetos[1] = f"<< /Type /Pages /Kids [{' '.join(f'{n} 0 R' for n in hojas)}] /Count {len(hojas)} >>".encode()
    salida, lugares = io.BytesIO(b"%PDF-1.4\n"), []
    salida.seek(0, 2)
    for n, cuerpo in enumerate(objetos, 1):
        lugares.append(salida.tell())
        salida.write(b"%d 0 obj\n" % n + cuerpo + b"\nendobj\n")
    inicio = salida.tell()
    salida.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1) + b"".join(b"%010d 00000 n \n" % v for v in lugares))
    salida.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objetos) + 1, inicio))
    ruta.write_bytes(salida.getvalue())
    return ruta


FOTO = dibujo("#1f5fbf", (400, 240), "JPEG")
LOGO = dibujo("#777777", (200, 100), "JPEG")
PAGINA_1 = [("La sala de estudio abre de lunes a viernes, de ocho a veinte horas.", 700),
            ("Figura 3. Tablero de turnos de la sala.", 400), ("Cada grupo reserva hasta dos horas seguidas.", 360)]
PAGINA_2 = [("Los casilleros se asignan por semestre a cada estudiante de la carrera.", 700),
            ("La llave de respaldo queda en la porteria del edificio central.", 300)]
PAGINA_3 = [("El laboratorio se reserva por correo con dos dias de anticipacion.", 700)]


def test_pdf_deduce_el_lugar_por_el_pie_o_por_el_texto_cercano(tmp_path):
    otra = dibujo("#aa3300", (400, 240), "JPEG")
    preparado, x = _extraer(_pdf([(PAGINA_1, [(FOTO, (72, 420, 400, 240))]), (PAGINA_2, [(otra, (72, 440, 400, 240))])],
                                 tmp_path / "a.pdf"))
    con_pie, sin_pie = x.imagenes
    assert _tramo(preparado, con_pie, "pie") == "Figura 3. Tablero de turnos de la sala." and con_pie.pagina == 1
    assert sin_pie.pie_inicio is None and sin_pie.pagina == 2
    assert "casilleros se asignan" in _tramo(preparado, sin_pie)
    recorte = _abrir(x, con_pie)                                              # la figura, no la página
    assert abs(recorte.width / recorte.height - 400 / 240) < .02


def test_pdf_omite_logotipos_fondos_y_paginas_escaneadas(tmp_path):
    logo = (LOGO, (480, 730, 100, 50))
    paginas = [(PAGINA_1, [logo]), (PAGINA_2, [logo, (FOTO, (0, 0, 612, 792))]), (PAGINA_3, [logo]), ([], [(FOTO, (72, 300, 400, 240))])]
    assert _extraer(_pdf(paginas, tmp_path / "a.pdf"))[1].imagenes == []


# --- lo que se guarda ---------------------------------------------------------------------------------------------------
@pytest.fixture
def proyecto(tmp_path):
    ruta = _guia(tmp_path / "documents")
    preparado = preparar_documento(ruta, doc_id="guia", doc_titulo="Guía")
    donde = {"carpeta": tmp_path / "documents", "directorio": tmp_path / "index"}
    return preparado, donde


def test_guardar_y_publicar_solo_las_del_tramo(proyecto):
    preparado, donde = proyecto
    antes = preparado.model_dump_json()
    assert indexar_imagenes("col", [preparado], "sha256:a", **donde).total == 2
    assert preparado.model_dump_json() == antes                                # lo que se busca no cambia
    almacen = cargar_imagenes("col", "sha256:a", donde["directorio"])
    corte = preparado.texto_completo.index("Apagado")
    conexion, apagado = almacen.en(preparado, 0, corte), almacen.en(preparado, corte, len(preparado.texto_completo))
    assert [i["pie"] for i in conexion] == ["Figura 2. Panel trasero del equipo."]
    assert [i["descripcion"] for i in apagado] == ["El botón rojo"]
    assert almacen.leer(conexion[0]["imagen_id"])[8:12] == b"WEBP"
    assert almacen.leer("0" * 32) is None and almacen.leer("../images") is None


def test_una_seccion_recortada_conserva_la_imagen_aunque_pierda_el_pie(proyecto):
    preparado, donde = proyecto
    indexar_imagenes("col", [preparado], "sha256:a", **donde)
    hasta = preparado.texto_completo.index("Figura 2") - 1
    assert len(cargar_imagenes("col", "sha256:a", donde["directorio"]).en(preparado, 0, hasta)) == 1


def test_con_otro_texto_o_un_almacen_danado_no_hay_imagenes(proyecto):
    preparado, donde = proyecto
    indexar_imagenes("col", [preparado], "sha256:a", **donde)
    assert cargar_imagenes("col", "sha256:b", donde["directorio"]) is None
    ruta_imagenes("col", donde["directorio"]).write_bytes(b"PK roto")
    assert cargar_imagenes("col", "sha256:a", donde["directorio"]) is None


def test_se_nota_cuando_cambia_una_imagen_suelta(proyecto):
    preparado, donde = proyecto
    assert imagenes_desactualizadas("col", "sha256:a", **donde)
    indexar_imagenes("col", [preparado], "sha256:a", **donde)
    assert not imagenes_desactualizadas("col", "sha256:a", **donde)
    (donde["carpeta"] / "boton.jpg").write_bytes(dibujo("#00bb00", formato="JPEG"))
    assert imagenes_desactualizadas("col", "sha256:a", **donde)


def test_un_documento_que_cambio_o_falla_no_detiene_a_los_demas(proyecto, monkeypatch):
    preparado, donde = proyecto
    otro = preparar_documento(_guia(donde["carpeta"]), doc_id="otro", doc_titulo="Otro")
    otro.source_hash = "sha256:" + hashlib.sha256(b"antes").hexdigest()          # el archivo ya no es el que se indexó
    resumen = indexar_imagenes("col", [preparado, otro], "sha256:a", **donde)
    assert resumen.total == 2 and resumen.omitidas == {}

    def falla(ruta, documento):
        raise RuntimeError("archivo dañado")

    monkeypatch.setattr("ipsis.ingesta.imagenes.extraer_imagenes", falla)
    resumen = indexar_imagenes("col", [preparado], "sha256:a", **donde)
    assert resumen.total == 0 and "archivo dañado" in resumen.omitidas["guia"][0]


# --- ipsis load, sync ---------------------------------------------------------------------------------------------------
def test_load_copia_las_imagenes_que_nombra_un_markdown_sin_reemplazar_otras(tmp_path, monkeypatch):
    from ipsis.ingesta.catalogo import agregar_documentos_al_catalogo

    texto = MD + "\n![clave](privado.txt)\n\n![fuera](../fuera.png)\n"
    ruta = _guia(tmp_path / "origen", texto)
    (tmp_path / "origen/privado.txt").write_text("secreto", encoding="utf-8")
    (tmp_path / "fuera.png").write_bytes(dibujo())
    proyecto_ = tmp_path / "proyecto"
    (proyecto_ / "documents").mkdir(parents=True)
    (proyecto_ / "documents/boton.jpg").write_bytes(b"otra")
    monkeypatch.chdir(proyecto_)
    cargado, = agregar_documentos_al_catalogo([str(ruta)])
    assert Path("documents/img/panel.png").read_bytes() == (tmp_path / "origen/img/panel.png").read_bytes()
    assert Path("documents/boton.jpg").read_bytes() == b"otra"
    assert any("boton.jpg" in a for a in cargado.advertencias)
    assert not Path("documents/privado.txt").exists() and not (proyecto_ / "fuera.png").exists()


@pytest.fixture
def proyecto_indexado(tmp_path, monkeypatch):
    """Un proyecto con el texto ya indexado y sin imágenes, sin cargar modelos."""
    from ipsis.cli import main
    from ipsis.configuracion.carga import config_recuperacion
    from ipsis.indice.contextos import guardar_contextos
    from ipsis.indice.manifiesto import ManifiestoIndice, guardar_manifiesto
    from ipsis.indice.qdrant import nombre_coleccion_versionada
    from ipsis.ingesta.catalogo import agregar_documentos_al_catalogo
    from ipsis.ingesta.ingesta import huella_archivos
    from ipsis.lenguaje.paquete import cargar_paquete

    ruta = _guia(tmp_path / "origen")
    (tmp_path / "p").mkdir()
    monkeypatch.chdir(tmp_path / "p")
    assert main(["init", "--profile", "light", "--language", "es"]) == 0
    agregar_documentos_al_catalogo([str(ruta)])
    cfg = config_recuperacion()
    nombre = nombre_coleccion_versionada(cfg["coleccion_base"], cfg["modelo"], cfg["version_coleccion"])
    preparado = preparar_documento("documents/guia.md", doc_id="guia", doc_titulo="Guía")
    huella = guardar_contextos(nombre, [preparado], {}, {})
    guardar_manifiesto(ManifiestoIndice(coleccion=nombre, modelo_denso=cfg["modelo"], dimension=384, hash_corpus="sha256:x",
                                        hash_archivos=huella_archivos("documents", cfg), stemmer=cargar_paquete("es").stemmer,
                                        n_chunks=1, preparacion={"contextos_sha256": huella}))
    return nombre, huella


def test_sync_guarda_las_imagenes_que_faltan_sin_volver_a_indexar(proyecto_indexado, monkeypatch, capsys):
    from ipsis.cli import main
    from ipsis.recursos.mensajes import t

    monkeypatch.setattr("ipsis.aplicacion.corpus.indexar_proyecto", lambda *a, **k: pytest.fail("reindexó"))
    capsys.readouterr()
    assert main(["sync", "--dry-run"]) == 0 and t("sync.images_pending") in capsys.readouterr().out
    assert not ruta_imagenes(proyecto_indexado[0]).exists()
    assert main(["sync"]) == 0
    assert t("index.images_saved", n=2) in capsys.readouterr().out
    assert cargar_imagenes(*proyecto_indexado) is not None
    assert main(["sync"]) == 0 and t("sync.nothing") in capsys.readouterr().out


def test_apagado_sync_no_guarda_ninguna(proyecto_indexado, capsys):
    from ipsis.cli import main

    assert main(["configure", "document_images=false"]) == 0
    assert main(["sync"]) == 0
    assert not ruta_imagenes(proyecto_indexado[0]).exists()
