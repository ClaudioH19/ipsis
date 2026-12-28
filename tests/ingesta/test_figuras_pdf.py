"""Una figura de un PDF puede ser una foto o un dibujo de líneas; una tabla, un formulario o un recuadro no lo son (ADR 0016)."""
from __future__ import annotations

import io
import time

import pypdfium2 as pdfium
import pytest

from ipsis.ingesta.figuras_pdf import figuras, figuras_de, objetos_de, plantilla, renglones_de
from ipsis.ingesta.imagenes import _PIE, extraer_imagenes
from ipsis.ingesta.preparacion import preparar_documento
from tests.ingesta.test_imagenes import dibujo

PARRAFO = "El comite revisa cada solicitud en un plazo de diez dias habiles desde que la recibe"


def _pdf(paginas: list[str], formas: dict[str, tuple[bytes, bytes]] | None = None) -> bytes:
    """Páginas con operadores escritos a mano. ``formas``: nombre → (diccionario, contenido) de un XObject."""
    objetos = [b"<< /Type /Catalog /Pages 2 0 R >>", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    recursos = ""
    for nombre, (dicc, contenido) in (formas or {}).items():
        objetos.append(b"<< /Type /XObject " + dicc + b" /Length %d >>\nstream\n" % len(contenido) + contenido + b"\nendstream")
        recursos += f"/{nombre} {len(objetos)} 0 R "
    hojas = []
    for operadores in paginas:
        flujo = operadores.encode("latin-1")
        objetos.append(b"<< /Length %d >>\nstream\n" % len(flujo) + flujo + b"\nendstream")
        objetos.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {len(objetos)} 0 R /Resources "
                       f"<< /Font << /F1 3 0 R >> /XObject << {recursos}>> >> >>".encode())
        hojas.append(len(objetos))
    objetos[1] = f"<< /Type /Pages /Kids [{' '.join(f'{n} 0 R' for n in hojas)}] /Count {len(hojas)} >>".encode()
    salida, lugares = io.BytesIO(), []
    salida.write(b"%PDF-1.4\n")
    for n, cuerpo in enumerate(objetos, 1):
        lugares.append(salida.tell())
        salida.write(b"%d 0 obj\n" % n + cuerpo + b"\nendobj\n")
    inicio = salida.tell()
    salida.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objetos) + 1) + b"".join(b"%010d 00000 n \n" % v for v in lugares))
    salida.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objetos) + 1, inicio))
    return salida.getvalue()


def _texto(x, y, texto, tamano=11):
    return f"BT /F1 {tamano} Tf {x} {y} Td ({texto}) Tj ET"


def _caja(x, y, ancho, alto, texto=""):
    return f"{x} {y} {ancho} {alto} re S " + (_texto(x + 8, y + alto / 2 - 4, texto, 10) if texto else "")


def _flecha(x0, y0, x1, y1):
    return f"{x0} {y0} m {x1} {y1} l S {x1} {y1} m {x1 - 8} {y1 + 4} l {x1 - 8} {y1 - 4} l f"


def _linea(x0, y0, x1, y1):
    return f"{x0} {y0} m {x1} {y1} l S"


FLUJO = " ".join([_caja(80, 500, 90, 40, "Solicitud"), _flecha(170, 520, 220, 520), _caja(220, 500, 90, 40, "Revision"),
                  _flecha(310, 520, 360, 520), _caja(360, 500, 90, 40, "Firma")])
TABLA = " ".join([*(_linea(72, y, 500, y) for y in (520, 500, 480, 460, 440)), *(_linea(x, 440, x, 520) for x in (72, 250, 400, 500)),
                  *(_texto(x, y, t) for y in (505, 485, 465, 445) for x, t in ((78, "Informe de avance"), (256, "Seguimiento"), (406, "30 dias")))])
FORMULARIO = " ".join([*(_linea(72, y, 500, y) for y in range(300, 541, 30)), *(_linea(x, 300, x, 540) for x in (72, 200, 500)),
                       *(_texto(78, y + 10, "Nombre") for y in range(300, 540, 30))])


def _cajas(contenido, **formas):
    pagina = pdfium.PdfDocument(_pdf([contenido], formas))[0]
    return [[round(v) for v in c] for c in figuras(pagina, _PIE.match)]


def _cerca(caja, esperada, margen=6):
    return all(abs(a - b) <= margen for a, b in zip(caja, esperada))


# --- lo que sí ----------------------------------------------------------------------------------------------------------
def test_un_diagrama_de_flujo_es_una_figura_completa():
    caja, = _cajas(f"{_texto(72, 700, PARRAFO)} {FLUJO} {_texto(72, 400, PARRAFO)}")
    assert _cerca(caja, (80, 500, 450, 540))


def test_un_grafico_de_barras_trae_los_rotulos_de_sus_ejes():
    barras = " ".join(f".2 .4 .8 rg {120 + 70 * i} 300 40 {alto} re f 0 g {_texto(128 + 70 * i, 288, 2021 + i, 10)}"
                      for i, alto in enumerate((40, 75, 110, 160)))
    eje = _linea(115, 300, 380, 300)
    caja, = _cajas(f"{_texto(72, 700, PARRAFO)} {eje} {barras} {_texto(100, 330, 50, 10)} {_texto(72, 200, PARRAFO)}")
    assert _cerca(caja, (100, 286, 380, 460))


def test_los_paneles_de_un_mismo_pie_son_una_figura():
    def panel(x):
        puntos = " ".join(f"{x + 14 * i} {400 + (i * 37) % 90} {'l' if i else 'm'}" for i in range(11))
        return f"{puntos} S {_linea(x, 390, x, 500)} {_linea(x, 390, x + 140, 390)} {_linea(x, 420, x + 140, 440)}"

    paneles = f"{panel(90)} {panel(250)}"
    contenido = f"{_texto(72, 700, PARRAFO)} {paneles}"
    assert len(_cajas(contenido)) == 2
    caja, = _cajas(f"{contenido} {_texto(90, 350, 'Figura 2. Antes y despues.')}")
    assert _cerca(caja, (90, 390, 390, 500))


def _panel(x, y, ancho=200, alto=100):
    puntos = " ".join(f"{x + ancho * i / 10} {y + 10 + (i * 37) % (alto - 20)} {'l' if i else 'm'}" for i in range(11))
    return f"{puntos} S {_linea(x, y, x, y + alto)} {_linea(x, y, x + ancho, y)} {_linea(x, y + 30, x + ancho, y + 50)}"


def test_dos_figuras_juntas_con_su_propio_pie_son_dos():
    # A la misma altura y a menos distancia que los paneles de una sola figura.
    izq, der = _cajas(f"{_panel(80, 500)} {_panel(295, 500)} {_texto(80, 480, 'Figura 1. Ingreso.')} {_texto(295, 480, 'Figura 2. Salida.')}")
    assert _cerca(izq, (80, 500, 280, 600)) and _cerca(der, (295, 500, 495, 600))


def test_las_figuras_de_dos_columnas_no_se_llevan_el_texto_de_en_medio():
    columna = " ".join(_texto(295, 560 - 14 * i, "El comite revisa cada solicitud en un plazo de diez dias", 8) for i in range(6))
    izq, der = sorted(_cajas(f"{_panel(80, 400, 200, 300)} {_texto(80, 380, 'Figura 1. Ingreso.')} "
                             f"{_panel(295, 600)} {_texto(295, 580, 'Figura 2. Salida.')} {columna}"))
    assert _cerca(izq, (80, 400, 280, 700)) and _cerca(der, (295, 600, 495, 700))


def test_los_paneles_siguen_juntos_aunque_al_lado_haya_otra_figura():
    paneles = f"{_panel(60, 500, 110)} {_panel(185, 500, 110)} {_texto(60, 480, 'Figura 1. Antes y despues del cambio.')}"
    izq, der = _cajas(f"{paneles} {_panel(315, 500)} {_texto(315, 480, 'Figura 2. Salida.')}")
    assert _cerca(izq, (60, 500, 295, 600)) and _cerca(der, (315, 500, 515, 600))


def test_con_pie_basta_un_dibujo_de_lineas_rectas():
    rejilla = " ".join(_caja(100 + 60 * i, 400 + 50 * j, 40, 30) for i in range(5) for j in range(2))
    assert _cajas(rejilla) == []
    assert len(_cajas(f"{rejilla} {_texto(100, 370, 'Figura A.1: Casilleros del pasillo.')}")) == 1


# --- lo que no ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("contenido", [
    TABLA,
    f"{TABLA} {_texto(72, 420, 'Tabla 1. Documentos por etapa.')}",
    f"{TABLA} {_texto(72, 420, 'Figura 1. Mal rotulada.')}",
    FORMULARIO,
    # Un aviso con fondo, esquinas redondeadas y texto.
    ".9 .9 .6 rg 80 500 m 480 500 l 490 500 490 510 490 510 c 490 560 l 490 570 480 570 480 570 c 80 570 l 70 570 70 560 70 560 c "
    f"70 510 l 70 500 80 500 80 500 c f 0 g {_texto(84, 545, PARRAFO)} {_texto(84, 530, PARRAFO)} {_texto(84, 515, PARRAFO)}",
    # Subrayados y la línea de un encabezado.
    " ".join(f"{_texto(72, 700 - 30 * i, PARRAFO)} {_linea(72, 698 - 30 * i, 300, 698 - 30 * i)}" for i in range(6)) + _linea(40, 740, 570, 740),
], ids=["tabla", "tabla con pie", "tabla mal rotulada", "formulario", "aviso", "subrayados"])
def test_no_confunde(contenido):
    assert _cajas(f"{_texto(72, 760, PARRAFO)} {contenido}") == []


def test_la_figura_no_se_lleva_la_tabla_que_tiene_encima():
    curva = "100 300 m 200 420 250 280 400 400 c S 100 290 m 100 420 l S 100 290 m 400 290 l S 100 320 m 400 350 l S"
    caja, = _cajas(f"{TABLA} {curva} {_texto(100, 262, 'Figura 3. Avance.')}")
    assert caja[3] < 435


def test_el_membrete_y_la_marca_de_agua_no_son_figuras_ni_agrandan_las_demas():
    logo = "60 740 m 75 770 l 90 740 l f 60 735 m 70 725 80 725 90 735 c 75 700 l f"
    marca = "100 200 m 480 600 l 500 580 l 120 180 l h f 130 260 m 200 200 l 220 220 l h f"
    paginas = [f"{logo} .9 g {marca} 0 g {_texto(72, 660, PARRAFO)} {extra}" for extra in ("", FLUJO, "", "")]
    pdf = pdfium.PdfDocument(_pdf(paginas))
    objetos = [objetos_de(p) for p in pdf]
    fijas = plantilla(objetos)
    halladas = [figuras_de(o, renglones_de(p.get_textpage(), _PIE.match), tuple(p.get_cropbox()), fijas) for o, p in zip(objetos, pdf)]
    assert [len(h) for h in halladas] == [0, 1, 0, 0]
    assert _cerca(halladas[1][0], (80, 500, 450, 540))


# --- coordenadas y costo ------------------------------------------------------------------------------------------------
FOTO = dibujo(tamano=(400, 240), formato="JPEG")
XFOTO = (b"/Subtype /Image /Width 400 /Height 240 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode", FOTO)


def test_lo_anidado_en_otro_objeto_queda_en_su_lugar_de_la_pagina():
    # El dibujo está dentro de una forma que la página encoge al 90 % y traslada.
    forma = (b"/Subtype /Form /BBox [0 0 612 792]", FLUJO.encode())
    caja, = _cajas("q .9 0 0 .9 100 100 cm /Fm Do Q", Fm=forma)
    assert _cerca(caja, (172, 550, 505, 586))


def test_una_foto_recortada_mide_lo_que_se_ve():
    caja, = _cajas(f"{_texto(72, 700, PARRAFO)} q 150 350 100 80 re W n q 400 0 0 240 72 300 cm /Im Do Q Q", Im=XFOTO)
    assert _cerca(caja, (150, 350, 250, 430), 1)


def test_un_grafico_con_decenas_de_miles_de_trazos_no_demora_la_indexacion():
    puntos = " ".join(f"{100 + i % 300} {300 + (i * 7) % 200} m {101 + i % 300} {301.5 + (i * 7) % 200} l S" for i in range(30_000))
    pagina = pdfium.PdfDocument(_pdf([puntos]))[0]
    inicio = time.perf_counter()
    caja, = figuras(pagina)
    assert _cerca(caja, (100, 300, 400, 500)) and time.perf_counter() - inicio < 10


def test_el_dibujo_se_guarda_con_su_pie_y_junto_a_su_texto(tmp_path):
    lineas = f"{_texto(72, 700, PARRAFO)} {FLUJO} {_texto(72, 470, 'Figura 1. Etapas del tramite.')} {_texto(72, 420, PARRAFO + ' otra vez')}"
    ruta = tmp_path / "a.pdf"
    ruta.write_bytes(_pdf([lineas]))
    preparado = preparar_documento(ruta, doc_id="d", doc_titulo="D")
    x = extraer_imagenes(ruta, preparado)
    imagen, = x.imagenes
    assert preparado.texto_completo[imagen.pie_inicio:imagen.pie_fin] == "Figura 1. Etapas del tramite." and imagen.pagina == 1
    assert abs(imagen.ancho / imagen.alto - 374 / 44) < 1


def _extraer(tmp_path, *operadores):
    ruta = tmp_path / "a.pdf"
    ruta.write_bytes(_pdf([" ".join(operadores)]))
    preparado = preparar_documento(ruta, doc_id="d", doc_titulo="D")
    return preparado.texto_completo, extraer_imagenes(ruta, preparado).imagenes


def test_la_figura_ocupa_el_lugar_de_sus_rotulos(tmp_path):
    texto, (imagen,) = _extraer(tmp_path, _texto(72, 700, PARRAFO), FLUJO, _texto(72, 470, "Figura 1. Etapas del tramite."),
                                _texto(72, 420, PARRAFO + " otra vez"))
    assert texto[imagen.offset_inicio:imagen.offset_fin].split() == ["Solicitud", "Revision", "Firma"]
    assert texto[imagen.pie_inicio:imagen.pie_fin] == "Figura 1. Etapas del tramite."
    assert texto[:imagen.offset_inicio].strip() == PARRAFO                    # el texto del documento sigue entero


def test_un_parrafo_dentro_de_la_figura_sigue_siendo_texto(tmp_path):
    curva = "80 400 m 200 640 300 380 560 600 c S 80 400 m 80 640 l S 80 400 m 560 400 l S 80 420 m 560 620 l 300 600 l S 90 600 m 500 420 l S"
    _, (imagen,) = _extraer(tmp_path, _texto(72, 700, PARRAFO), curva, _texto(90, 500, PARRAFO), _texto(72, 370, "Figura 1. Avance."))
    assert imagen.offset_inicio == imagen.offset_fin


def test_dos_figuras_no_se_tapan_en_el_texto(tmp_path):
    otro = " ".join([_caja(80, 250, 90, 40, "Ingreso"), _flecha(170, 270, 220, 270), _caja(220, 250, 90, 40, "Control"),
                     _flecha(310, 270, 360, 270), _caja(360, 250, 90, 40, "Salida")])
    _, imagenes = _extraer(tmp_path, _texto(72, 700, PARRAFO), FLUJO, _texto(72, 400, PARRAFO + " otra vez"), otro)
    assert len(imagenes) == 2 and imagenes[0].offset_fin <= imagenes[1].offset_inicio


def _pies(tmp_path, *operadores):
    texto, imagenes = _extraer(tmp_path, *operadores)
    return [texto[i.pie_inicio:i.pie_fin] if i.pie_inicio is not None else None for i in imagenes]


def test_cada_figura_de_dos_columnas_lleva_su_pie(tmp_path):
    # El de la derecha queda más alto que el de la izquierda, y más cerca de la figura que no es suya.
    pies = _pies(tmp_path, _panel(80, 480, 200, 120), _texto(80, 462, "Figura 1. Ingreso."),
                 _panel(295, 500), _texto(295, 484, "Figura 2. Salida."))
    assert sorted(pies) == ["Figura 1. Ingreso.", "Figura 2. Salida."]


def test_el_pie_de_la_figura_de_arriba_no_sirve_a_la_de_debajo(tmp_path):
    # La segunda tiene una tabla entre ella y su pie: sin pie es mejor que con uno ajeno.
    filas = " ".join(_texto(80, 400 - 14 * i, f"Dato {i}: {i * 7} mm") for i in range(6))
    pies = _pies(tmp_path, _panel(80, 600), _texto(80, 585, "Figura 1. Cinta de poliester."),
                 _panel(80, 420, 200, 150), filas, _texto(80, 300, "Figura 2. Cinta de nailon."))
    assert pies.count("Figura 1. Cinta de poliester.") == 1 and len(pies) == 2


def test_si_el_documento_pone_los_pies_encima_cada_figura_toma_el_de_encima(tmp_path):
    pies = _pies(tmp_path, _texto(80, 715, "Figura 1. Ingreso."), _panel(80, 600),
                 _texto(80, 580, "Figura 2. Salida."), _panel(80, 465))
    assert pies == ["Figura 1. Ingreso.", "Figura 2. Salida."]


def test_el_pie_no_se_confunde_con_su_mencion_en_el_texto(tmp_path):
    pies = _pies(tmp_path, _texto(80, 740, "El tramite tiene tres pasos. [Figura 1] Ingresos y egresos van aparte."),
                 _panel(80, 500), _texto(80, 480, "Figura 1. Ingreso."))
    assert pies == ["Figura 1. Ingreso."]
