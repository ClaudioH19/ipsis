"""Una tabla de PDF dibujada con líneas se lee por sus celdas; un subrayado, un recuadro o el marco de la hoja no son una (ADR 0020)."""
from __future__ import annotations

import pytest
from apoyo import pdf_con_letras

from ipsis.ingesta.preparacion import preparar_pdf
from tests.ingesta.test_figuras_pdf import PARRAFO, _linea, _pdf, _texto

XS = (72, 250, 400, 540)


def _preparar(tmp_path, *operadores, cambio=(b"", b""), hojas=()):
    """El documento de una hoja con esos operadores, y las ``hojas`` que le siguen."""
    ruta = tmp_path / "tabla.pdf"
    datos = _pdf([" ".join(operadores), *hojas])
    ruta.write_bytes(datos.replace(*cambio) if cambio[0] else datos)
    return preparar_pdf(ruta, doc_id="d", doc_titulo="D")


def _filas(doc, n=0):
    """Las filas de la tabla ``n``, con las celdas separadas por «|»."""
    tabla = doc.tablas[n]
    return ["|".join(c.texto for c in tabla.celdas if c.fila == f) for f in range(tabla.filas)]


def _reja(ys, xs=XS):
    return " ".join([*(_linea(xs[0], y, xs[-1], y) for y in ys), *(_linea(x, ys[-1], x, ys[0]) for x in xs)])


def _textos(*renglones, xs=XS):
    """Cada renglón: altura y el texto de cada columna; ``None`` si no trae."""
    return " ".join(_texto(x + 6, y, t, 10) for y, *textos in renglones for x, t in zip(xs, textos) if t)


NOMBRES = (705, "Etapa", "Plazo", "Responsable")


def test_una_celda_de_varios_renglones_queda_entera(tmp_path):
    doc = _preparar(tmp_path, _reja((720, 700, 660, 620)), _textos(
        NOMBRES, (686, "Informe de avance", "30 dias", "Jefatura de"), (672, "del primer semestre", None, "la carrera"),
        (646, "Informe final", "60 dias desde", "Comite"), (632, None, "el termino", None)))
    assert _filas(doc) == ["Etapa|Plazo|Responsable", "Informe de avance del primer semestre|30 dias|Jefatura de la carrera",
                           "Informe final|60 dias desde el termino|Comite"]
    assert doc.tablas[0].filas_encabezado == [0]


def test_las_celdas_combinadas_dicen_cuantas_filas_y_columnas_abarcan(tmp_path):
    lineas = [_linea(72, y, 540, y) for y in (720, 700, 640)] + [_linea(250, 670, 540, 670)]
    lineas += [_linea(x, 640, x, 720) for x in (72, 250, 540)] + [_linea(400, 640, 400, 700)]
    doc = _preparar(tmp_path, *lineas, _textos((705, "Practica", "Horas y creditos"), (652, "Profesional I", "160 horas", "4 creditos"),
                                               (682, None, "80 horas", "2 creditos")))
    celdas = {c.texto: (c.fila, c.columna, c.filas, c.columnas) for c in doc.tablas[0].celdas if not c.continuacion_de}
    assert celdas["Horas y creditos"] == (0, 1, 1, 2)
    assert celdas["Profesional I"] == (1, 0, 2, 1)
    assert celdas["80 horas"] == (1, 1, 1, 1) and celdas["160 horas"] == (2, 1, 1, 1)


def test_varias_filas_entre_dos_lineas_salen_una_por_una(tmp_path):
    """Muchas tablas solo dibujan la línea de los nombres de las columnas y el borde."""
    doc = _preparar(tmp_path, _reja((720, 700, 630)), _textos(
        NOMBRES, (686, "Inscripcion ........", "10", "15"), (672, "Informe", "30", "45"), (658, "Examen", "60", "75")))
    assert _filas(doc) == ["Etapa|Plazo|Responsable", "Inscripcion|10|15", "Informe|30|45", "Examen|60|75"]


def test_los_nombres_sin_lineas_van_con_su_fila(tmp_path):
    lineas = [_linea(72, y, 540, y) for y in (720, 700, 640)] + [_linea(250, y, 540, y) for y in (680, 660)]
    lineas += [_linea(x, 640, x, 720) for x in XS]
    doc = _preparar(tmp_path, *lineas, _textos(NOMBRES, (686, "Inscripcion", "10 dias", "Comite"), (666, "Informe", "30 dias", "Jefatura"),
                                               (646, "Examen", "60 dias", "Decanato")))
    assert _filas(doc)[1:] == ["Inscripcion|10 dias|Comite", "Informe|30 dias|Jefatura", "Examen|60 dias|Decanato"]


@pytest.mark.parametrize("dibujo", [
    _linea(72, 640, 300, 640),                                     # un subrayado
    "60 600 480 120 re S",                                         # un recuadro
    "60 600 480 120 re S 60 690 480 30 re S",                      # un recuadro con su título
    "20 20 572 752 re S 40 40 532 712 re S",                       # el marco de la hoja
    _linea(60, 720, 540, 720) + " " + _linea(60, 600, 540, 600),   # dos reglas
])
def test_lo_que_solo_adorna_no_es_una_tabla(tmp_path, dibujo):
    doc = _preparar(tmp_path, dibujo, *(_texto(72, y, PARRAFO, 10) for y in (700, 686, 672, 658)))
    assert not doc.tablas
    assert " ".join([PARRAFO] * 4) in doc.texto_completo


PRECIOS = ((706, "Inscripcion y", "10 dias", "Comite"), (694, "matricula", None, None), (676, "Informe", "30 dias desde", "Jefatura"),
           (664, None, "el termino", None), (646, "Examen", "60 dias", "Decanato"))


@pytest.mark.parametrize("dibujo", [
    " ".join(_linea(72, y, 540, y) for y in (720, 690, 660, 640)),         # solo líneas entre las filas
    "0.9 g 72 690 468 30 re f 72 640 468 20 re f 0 g",                     # una fila sí y otra no con fondo de color
])
def test_sin_lineas_verticales_cada_franja_es_una_fila(tmp_path, dibujo):
    assert _filas(_preparar(tmp_path, dibujo, _textos(*PRECIOS))) == [
        "Inscripcion y matricula|10 dias|Comite", "Informe|30 dias desde el termino|Jefatura", "Examen|60 dias|Decanato"]


def test_las_lineas_de_los_totales_no_juntan_las_filas_de_un_balance(tmp_path):
    """Las líneas solo van bajo las cifras: los nombres quedan fuera de ellas."""
    filas = [(700, "Caja", "120", "110"), (686, "Inversiones", "340", "300"), (672, "Total corriente", "460", "410"),
             (658, "Edificios", "900", "950"), (644, "Equipos", "100", "90"), (630, "Total activo", "1.460", "1.450")]
    columnas = [_texto(x, f[0], f[k], 10) for k, x in ((1, 78), (2, 256), (3, 406)) for f in filas]
    doc = _preparar(tmp_path, *(_linea(245, y, 540, y) for y in (714, 682, 668, 640, 626)), *columnas)
    assert _filas(doc) == ["|".join(f[1:]) for f in filas]


def test_dos_columnas_de_texto_entre_lineas_no_son_una_tabla(tmp_path):
    """Una hoja de datos de la empresa: rótulos a la izquierda y, a veces, algo a la derecha."""
    rotulos = ["Directorio", "Secretaria", "Auditores", "Abogados", "Bancos", "Oficina", "Registro", "Notaria"]
    textos = [_texto(78, 705 - 30 * n, t, 10) for n, t in enumerate(rotulos)] + [_texto(78, 693, "ejecutivo", 10)]
    textos += [_texto(330, 705 - 30 * n, "Sucursal norte", 10) for n in (0, 3, 6)]
    doc = _preparar(tmp_path, *(_linea(72, y, 540, y) for y in range(720, 479, -30)), *textos)
    assert not doc.tablas


def test_las_lineas_entre_filas_de_un_renglon_no_cambian_la_tabla(tmp_path):
    textos = _textos((724, None, "Cifras al", "Cifras al"), (706, None, "2022", "2021"), (686, "Ingresos", "2.548", "2.711"),
                     (666, "Gastos", "1.120", "1.340"), (646, "Resultado", "1.428", "1.371"))
    sin = _preparar(tmp_path, textos)
    con = _preparar(tmp_path, *(_linea(72, y, 540, y) for y in (720, 700, 680, 660, 640)), textos)
    assert _filas(con) == _filas(sin) and con.tablas[0].filas_encabezado == sin.tablas[0].filas_encabezado != []


def test_las_columnas_sin_linea_dentro_de_una_celda_se_separan(tmp_path):
    lineas = [_linea(72, y, 540, y) for y in range(720, 639, -20)] + [_linea(x, 640, x, 720) for x in (72, 250, 540)]
    filas = [(706, "Norte", "12", "340"), (686, "Centro", "15", "410"), (666, "Sur", "9", "280"), (646, "Austral", "4", "95")]
    assert _filas(_preparar(tmp_path, *lineas, _textos(*filas))) == ["|".join(f[1:]) for f in filas]


def test_los_nombres_de_columna_escritos_sobre_la_reja_son_suyos(tmp_path):
    doc = _preparar(tmp_path, _reja((700, 680, 660, 640)), _texto(72, 750, PARRAFO, 10), _textos(
        (705, "Sede", "Alumnos", "Cupos"), (686, "Norte", "120", "150"), (666, "Centro", "340", "360"), (646, "Sur", "80", "95")))
    assert _filas(doc)[0] == "Sede|Alumnos|Cupos" and doc.tablas[0].filas_encabezado == [0]
    assert PARRAFO in doc.texto_completo.replace("\n", " ")


def test_los_nombres_de_columna_sin_linea_debajo_no_se_juntan_con_la_primera_fila(tmp_path):
    lineas = [*(_linea(72, y, 540, y) for y in (720, 674, 650)), *(_linea(x, 650, x, 720) for x in XS)]
    ruta = tmp_path / "tabla.pdf"
    ruta.write_bytes(pdf_con_letras([[("Etapa", 78, 706, 10, True), ("Plazo", 256, 706, 10, True), ("Responsable", 406, 706, 10, True),
                                      ("Informe", 78, 692, 10, False), ("30 dias", 256, 692, 10, False), ("Jefatura", 406, 692, 10, False),
                                      ("de avance", 78, 680, 10, False),
                                      ("Examen", 78, 658, 10, False), ("60 dias", 256, 658, 10, False), ("Comite", 406, 658, 10, False)]],
                                    dibujo=" ".join(lineas)))
    doc = preparar_pdf(ruta, doc_id="d", doc_titulo="D")
    assert _filas(doc) == ["Etapa|Plazo|Responsable", "Informe de avance|30 dias|Jefatura", "Examen|60 dias|Comite"]


def _sin_lados(*nombres):
    """Una tabla sin líneas entre los nombres de sus dos últimas columnas."""
    return (*(_linea(72, y, 540, y) for y in (720, 700, 680, 660)), *(_linea(x, 660, x, 720) for x in (72, 250, 540)),
            _linea(400, 660, 400, 700), *(_texto(x, 706, t, 10) for x, t in nombres),
            _textos((686, "Informe", "30 dias", "Jefatura"), (666, "Examen", "60 dias", "Decanato")))


def test_los_nombres_de_columna_sin_lineas_entre_ellos_van_cada_uno_en_la_suya(tmp_path):
    doc = _preparar(tmp_path, *_sin_lados((78, "Etapa"), (256, "Plazo"), (406, "Responsable")))
    assert _filas(doc) == ["Etapa|Plazo|Responsable", "Informe|30 dias|Jefatura", "Examen|60 dias|Decanato"]
    doc = _preparar(tmp_path, *_sin_lados((78, "Etapa"), (300, "U"), (380, "S"), (460, "O")))
    assert _filas(doc)[0] == "Etapa|U S O"  # un nombre de letras espaciadas


def test_el_marco_de_los_nombres_no_se_lleva_las_filas(tmp_path):
    """Las líneas solo rodean los nombres de las columnas y, debajo, todas las filas juntas."""
    lineas = [*(_linea(72, y, 540, y) for y in (720, 700, 630)), *(_linea(x, 630, x, 720) for x in (72, 540)),
              _linea(250, 700, 250, 720)]
    doc = _preparar(tmp_path, *lineas, _textos(
        NOMBRES, (686, "Informe", "Hasta junio", "Jefatura"), (670, "Examen y", "Hasta julio", "Decanato"),
        (658, "su defensa", None, None), (642, "Acta", "Sin plazo", "Rectoria")))
    assert _filas(doc) == ["Etapa|Plazo|Responsable", "Informe|Hasta junio|Jefatura", "Examen y su defensa|Hasta julio|Decanato",
                           "Acta|Sin plazo|Rectoria"]


CUENTAS = [(686, "Caja", "120", "110"), (666, "Inversiones", "340", "300"), (646, "Edificios", "900", "950"), (626, "Equipos", "100", "90")]


def test_un_recuadro_que_solo_rodea_las_cifras_no_las_separa_de_sus_nombres(tmp_path):
    doc = _preparar(tmp_path, _reja((700, 680, 660, 640, 620), (250, 400, 540)), _textos(*CUENTAS))
    assert _filas(doc) == ["|".join(c[1:]) for c in CUENTAS]


def test_el_texto_al_lado_de_una_tabla_no_es_de_sus_filas(tmp_path):
    parrafo = [_texto(330, y, "El plazo corre desde la fecha", 10) for y in range(712, 600, -13)]
    doc = _preparar(tmp_path, _reja((720, 700, 670, 640, 610), (72, 200, 300)), *parrafo, _textos(
        (706, "Sede", "Cupos"), (688, "Campus norte", "120"), (676, "y anexos", None), (658, "Campus sur", "80"), (646, "y anexos", None),
        (628, "Campus centro", "95"), (616, "y anexos", None), xs=(72, 200)))
    assert _filas(doc) == ["Sede|Cupos", *(f"Campus {c} y anexos|{n}" for c, n in (("norte", 120), ("sur", 80), ("centro", 95)))]


def test_un_recuadro_por_seccion_no_junta_las_cuentas_de_un_balance(tmp_path):
    """El nombre de la sección, al margen, abarca sus cuentas; no todas traen las dos cifras."""
    doc = _preparar(tmp_path, _reja((720, 700, 650, 606), (72, 150, 330, 440, 540)), _textos(
        (706, "Seccion", "Cuenta", "2026", "2025"), (686, None, "Caja", "120", "110"), (672, None, "Por cobrar", "45", None),
        (658, "Activo", "Inversiones", "340", "300"), (640, None, "Proveedores", "210", "190"),
        (626, "Pasivo", "Prestamos", "80", "70"), (612, None, "Otros", "15", None), xs=(72, 150, 330, 440)))
    assert _filas(doc) == ["Seccion|Cuenta|2026|2025", "Caja|120|110", "Por cobrar|45", "Activo|Inversiones|340|300",
                           "Proveedores|210|190", "Pasivo|Prestamos|80|70", "Otros|15"]


def test_una_lista_numerada_en_cada_celda_no_parte_la_fila(tmp_path):
    celdas = [(688, "Que se entrega", "1. Informe", "1. Acta"), (676, "al terminar la", "2. Bitacora", "2. Carta"),
              (664, "practica de", "3. Encuesta", "3. Nota"), (652, "verano", None, None)]
    otra = [(y - 55, *resto) for y, *resto in celdas]
    doc = _preparar(tmp_path, _reja((720, 700, 645, 590)), _textos((706, "Pregunta", "Alumno", "Empresa"), *celdas, *otra))
    fila = "Que se entrega al terminar la practica de verano|1. Informe 2. Bitacora 3. Encuesta|1. Acta 2. Carta 3. Nota"
    assert _filas(doc) == ["Pregunta|Alumno|Empresa", fila, fila]


def test_unas_edades_dentro_de_una_frase_no_parten_la_fila(tmp_path):
    doc = _preparar(tmp_path, _reja((720, 700, 650, 630, 610)), _textos(
        (706, "Examen", "Edad", "Cuando"), (686, "Mamografia o", "35 con", "Una vez entre los 35"),
        (672, "control anual", "40 sin", "y los 40; despues"), (658, None, "riesgo", "cada ano"),
        (638, "Presion", "18", "Cada ano"), (618, "Vista", "60", "Cada dos")))
    assert _filas(doc)[1] == "Mamografia o control anual|35 con 40 sin riesgo|Una vez entre los 35 y los 40; despues cada ano"


def test_las_filas_muy_separadas_dentro_de_la_reja_siguen_juntas(tmp_path):
    filas = [(686, "Norte", "12", "40"), (654, "Centro", "34", "98"), (612, "Sur", "9", "31")]
    assert _filas(_preparar(tmp_path, _reja((720, 700, 600)), _textos(NOMBRES, *filas)))[1:] == ["|".join(f[1:]) for f in filas]


def test_el_rotulo_de_un_grupo_no_se_junta_con_el_total_de_arriba(tmp_path):
    """La línea va sobre el total: entre ella y la siguiente queda también el nombre del grupo que empieza."""
    filas = [(700, "Terreno", None, "5.000"), (686, "Obras", "273", "14.050"), (674, "Imprevistos", "27", "1.405"),
             (654, "Total obras", "300", "15.455"), (631, "Honorarios", None, None), (610, "Tasacion", None, "10"),
             (598, "Arquitecto", None, "700"), (586, "Total honorarios", "26", "1.342")]
    doc = _preparar(tmp_path, *(_linea(72, y, 540, y) for y in (712, 668, 620, 578)), _textos(*filas))
    assert _filas(doc) == ["|".join(t for t in f[1:] if t) for f in filas]


def test_una_cifra_con_una_nota_volada_sigue_en_su_fila(tmp_path):
    """La reja corta el renglón en la «R» de la nota, que está más arriba que su cifra."""
    meses = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio"]
    textos = [f"BT /F1 10 Tf 78 {686 - 11 * n} Td ({m}) Tj 178 0 Td ({n + 3}.454) Tj "
              f"150 5 Td /F1 6 Tf (R ) Tj 5 -5 Td /F1 10 Tf ({n}.663) Tj ET" for n, m in enumerate(meses)]
    doc = _preparar(tmp_path, _reja((720, 700, 620)), _textos((706, "Mes", "Gas", "Carbon")), *textos)
    assert _filas(doc)[1:] == [f"{m}|{n + 3}.454|R {n}.663" for n, m in enumerate(meses)]


def test_una_reja_de_puros_signos_no_es_una_tabla(tmp_path):
    doc = _preparar(tmp_path, _reja((720, 700, 680)), _textos((706, "&", "%", "!"), (686, "+", "Aviso", "?")), _texto(72, 600, PARRAFO, 10))
    assert not doc.tablas


def test_el_titulo_dentro_de_la_reja_presenta_la_tabla(tmp_path):
    lineas = [*(_linea(72, y, 540, y) for y in (740, 720, 700, 680, 660)), *(_linea(x, 660, x, 740) for x in (72, 540)),
              *(_linea(x, 660, x, 720) for x in (250, 400))]
    doc = _preparar(tmp_path, *lineas, _textos(NOMBRES, (686, "Informe", "30 dias", "Jefatura"), (666, "Examen", "60 dias", "Decanato")),
                    _texto(220, 725, "Plazos de la practica", 10))
    assert _filas(doc) == ["Etapa|Plazo|Responsable", "Informe|30 dias|Jefatura", "Examen|60 dias|Decanato"]
    assert doc.texto_completo.index("Plazos de la practica") < doc.texto_completo.index("Etapa")


def test_la_ultima_fila_puede_no_tener_linea_debajo(tmp_path):
    precios = [(708, "Informe", "30 dias desde", "Jefatura"), (696, None, "el termino", None), (676, "Examen", "60 dias", "Comite"),
               (646, "Acta", "5 dias", "Decanato"), (616, "Titulo", "90 dias", "Rectoria")]
    lineas = [_linea(72, y, 540, y) for y in (720, 690, 660, 630)]
    assert _filas(_preparar(tmp_path, *lineas, _textos(*precios)))[-1] == "Titulo|90 dias|Rectoria"
    doc = _preparar(tmp_path, *lineas, _textos(*precios[:4]), _texto(72, 616, "Los plazos corren desde la inscripcion en la carrera", 10))
    assert len(_filas(doc)) == 3 and "Los plazos corren desde" in doc.texto_completo


def test_el_signo_de_la_moneda_escrito_despues_va_antes_de_su_cifra(tmp_path):
    filas = [(706, "Informes", "1.200"), (686, "Examenes", "3.400"), (666, "Becas", "560")]
    textos = [f"BT /F1 10 Tf 78 {y} Td ({a}) Tj 202 0 Td ({b} ) Tj -26 0 Td ($) Tj ET" for y, a, b in filas]
    assert _filas(_preparar(tmp_path, _reja((720, 700, 680, 660), (72, 250, 400)), *textos)) == [f"{a}|$ {b}" for _, a, b in filas]


def test_el_texto_dibujado_dos_veces_se_lee_una(tmp_path):
    textos = _textos(NOMBRES, (686, "Informe", "30 dias", "Jefatura"), (666, "Examen", "60 dias", "Decanato"))
    doc = _preparar(tmp_path, _reja((720, 700, 680, 660)), textos, "q 1 0 0 1 0.5 0 cm", textos, "Q")
    assert _filas(doc) == ["Etapa|Plazo|Responsable", "Informe|30 dias|Jefatura", "Examen|60 dias|Decanato"]


def test_las_cifras_de_una_tabla_junto_al_borde_no_son_numeros_de_pagina(tmp_path):
    """El borde de la hoja es donde va el número de página: cada celda, suelta, parece uno."""
    sesiones = [(y, str(7 - n), f"{9 - n} de marzo", str(11 + n % 2)) for n, y in enumerate(range(146, 40, -20), 1)]
    hoja = [*(_texto(72, y, PARRAFO, 10) for y in range(700, 300, -14))]
    doc = _preparar(tmp_path, _reja((180, *range(160, 39, -20))), _textos((165, "Sesion", "Fecha", "Asistentes"), *sesiones),
                    *hoja, _texto(300, 20, "1"), hojas=[" ".join([*hoja, _texto(300, 20, str(n))]) for n in (2, 3, 4)])
    assert _filas(doc)[1:] == ["|".join(s[1:]) for s in sesiones]
    assert not doc.texto_completo.rstrip().endswith("4")


def test_una_tabla_con_lineas_en_una_hoja_de_lado(tmp_path):
    textos = _textos(NOMBRES, (686, "Informe de avance", "30 dias", "Jefatura"), (672, "del semestre", None, None),
                     (646, "Examen", "60 dias", "Comite"))
    doc = _preparar(tmp_path, "q 0 1 -1 0 792 0 cm", _reja((720, 700, 660, 640)), textos, "Q",
                    cambio=(b"/MediaBox [0 0 612 792]", b"/Rotate 90 /MediaBox [0 0 792 612]"))
    assert _filas(doc) == ["Etapa|Plazo|Responsable", "Informe de avance del semestre|30 dias|Jefatura", "Examen|60 dias|Comite"]
