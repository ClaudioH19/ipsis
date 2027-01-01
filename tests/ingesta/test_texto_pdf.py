"""La estructura de un PDF: lo que declara por dentro y lo que se deduce de lo que se ve (`ipsis/ingesta/texto_pdf.py`)."""
from __future__ import annotations

import pytest
from apoyo import pdf_con_letras

from ipsis.ingesta.parsear import parsear_pdf
from ipsis.ingesta.texto_pdf import _letras_validas
from ipsis.ingesta.unidades import unidades_documento

LARGO = "El estudiante entrega el plan de trabajo a la coordinación antes de comenzar su práctica,"


def _leer(tmp_path, paginas, arbol=None):
    ruta = tmp_path / "d.pdf"
    ruta.write_bytes(pdf_con_letras(paginas, arbol))
    doc = parsear_pdf(str(ruta), doc_id="d", doc_titulo="D", version="1")
    for b in doc.bloques:
        assert doc.texto_completo[b.offset_inicio:b.offset_fin] == b.texto
    return doc


def _hoja(*renglones, desde=720, x=72):
    """Renglones de arriba abajo: ``"texto"``, ``("título", tamaño, negrita)`` o ``None`` para un espacio."""
    salida, y = [], desde
    for r in renglones:
        if r is not None:
            texto, tamano, negrita = r if isinstance(r, tuple) else (r, 11, False)
            salida.append((texto, x, y, tamano, negrita))
        y -= 15
    return salida


def _titulos(doc):
    return [(b.seccion_nivel, b.texto) for b in doc.bloques if b.tipo_contenido == "titulo"]


def _cuerpo(doc):
    return [b.texto for b in doc.bloques if b.tipo_contenido != "titulo"]


def _n(texto):
    return (texto, 11, True)


# ---------------------------------------------------------------------------
# Lo que se ve
# ---------------------------------------------------------------------------
def test_titulos_en_negrita_del_mismo_tamano_y_articulos_numerados(tmp_path):
    doc = _leer(tmp_path, [_hoja(
        ("REGLAMENTO DE PRÁCTICAS", 16, True), None,
        _n("Título I A quiénes aplica"), None,
        f"Art. 1. {LARGO}", "y conserva una copia firmada.", None,
        _n("Título II Duración"), None,
        f"Art. 2. {LARGO}", "que dura ocho semanas.", None,
        f"Art. 3. {LARGO}", "si cambia de empresa.")])
    assert _titulos(doc) == [(1, "REGLAMENTO DE PRÁCTICAS"), (1, "Título I A quiénes aplica"), (2, "Art. 1."),
                             (1, "Título II Duración"), (2, "Art. 2."), (2, "Art. 3.")]
    ultimo = doc.bloques[-1]
    assert ultimo.seccion_path == ["Título II Duración", "Art. 3."]
    assert ultimo.texto == f"{LARGO} si cambia de empresa."


def test_los_niveles_de_la_numeracion(tmp_path):
    doc = _leer(tmp_path, [_hoja(
        _n("1. Alcance"), None, LARGO + " sin excepción.", None,
        _n("1.1. Personas"), None, LARGO + " cada año.", None,
        _n("1.1.1. Ayudantes"), None, LARGO + " cada mes.", None,
        _n("2. Plazos"), None, LARGO + " a tiempo.")])
    assert _titulos(doc) == [(1, "1. Alcance"), (2, "1.1. Personas"), (3, "1.1.1. Ayudantes"), (1, "2. Plazos")]


def test_la_negrita_dentro_de_un_parrafo_y_los_pies_no_son_titulos(tmp_path):
    doc = _leer(tmp_path, [_hoja(
        _n("Importante: el informe se entrega en papel y también en formato digital, sin excepción,"),
        _n("a la secretaría de la escuela dentro del plazo."), None,
        LARGO + " como indica la figura.", None,
        "Figura 1. Camino del informe", None, LARGO + " otra vez.", None,
        "Figura 2. Camino del convenio", None, LARGO + " y otra.", None,
        "Figura 3. Camino de la nota", None, LARGO + " al final.")])
    assert _titulos(doc) == []
    assert any("sin estructura de secciones" in a or "without section structure" in a for a in doc.advertencias)


def test_los_rotulos_de_un_dibujo_no_son_titulos(tmp_path):
    doc = _leer(tmp_path, [_hoja(
        _n("1. Proceso"), None, LARGO + " como se ve.", None, ("Solicitud", 15, False), None, None, ("Revisión", 15, False),
        None, None, ("Firma", 15, False), None, None, ("Archivo", 15, False))])
    assert [t for _, t in _titulos(doc)] == ["1. Proceso"]


# ---------------------------------------------------------------------------
# Lo que no es contenido
# ---------------------------------------------------------------------------
def _documento_con_indice():
    capitulos = ["Objeto", "Requisitos de inscripción", "Duración de la práctica", "Evaluación final"]
    indice = _hoja(("MANUAL", 18, True), None, _n("Contenido"), None,
                   *(f"{t} {'.' * 30} {n + 2}" for n, t in enumerate(capitulos)))
    hojas = [indice] + [_hoja(_n(t), None, LARGO + f" parte {t[0]}.", LARGO + " de nuevo.") for t in capitulos]
    return [[("Universidad de Prueba", 72, 760, 9, False), *h, (str(n + 1), 300, 30, 9, False)] for n, h in enumerate(hojas)], capitulos


def test_el_indice_los_numeros_de_pagina_y_el_encabezado_repetido_quedan_fuera(tmp_path):
    hojas, capitulos = _documento_con_indice()
    doc = _leer(tmp_path, hojas)
    assert [t for _, t in _titulos(doc)][-4:] == capitulos
    assert "....." not in doc.texto_completo
    assert doc.texto_completo.count("Universidad de Prueba") == 1
    assert doc.texto_completo.count("Requisitos de inscripción") == 1
    assert not any(b.texto.isdigit() for b in doc.bloques)


def test_una_lista_de_precios_no_es_un_indice(tmp_path):
    doc = _leer(tmp_path, [_hoja(_n("1. Precios"), None, "Cuaderno 3", "Lápiz 4", "Goma 5", "Regla 6", "Tijera 7")])
    assert all(x in doc.texto_completo for x in ("Cuaderno 3", "Lápiz 4", "Goma 5", "Regla 6", "Tijera 7"))


# ---------------------------------------------------------------------------
# Palabras y párrafos
# ---------------------------------------------------------------------------
def test_las_palabras_dibujadas_en_trozos_salen_enteras(tmp_path):
    doc = _leer(tmp_path, [_hoja((["Disposiciones gene", "rales de ingeniería mecán", "ica para quienes comienzan."], 11, False))])
    assert doc.texto_completo.strip() == "Disposiciones generales de ingeniería mecánica para quienes comienzan."


def test_la_palabra_cortada_con_guion_se_une_tambien_entre_hojas(tmp_path):
    doc = _leer(tmp_path, [
        _hoja(LARGO, "y sigue el procedi-", "miento que indica la escuela, que con-", desde=100),
        _hoja("tinúa en la hoja siguiente.")])
    assert _cuerpo(doc) == [f"{LARGO} y sigue el procedimiento que indica la escuela, que continúa en la hoja siguiente."]


# ---------------------------------------------------------------------------
# Tablas dibujadas, sin declarar
# ---------------------------------------------------------------------------
def _columnas(filas, desde=700, xs=(72, 260, 400)):
    return [(t, x, desde - 16 * n, 11, False) for n, fila in enumerate(filas) for t, x in zip(fila, xs) if t]


def _preparar(tmp_path, paginas):
    from ipsis.ingesta.preparacion import preparar_pdf

    ruta = tmp_path / "d.pdf"
    ruta.write_bytes(pdf_con_letras(paginas))
    return preparar_pdf(ruta, doc_id="d", doc_titulo="D")


def test_una_tabla_dibujada_con_espacios_se_reconoce_con_sus_columnas(tmp_path):
    filas = [("Práctica", "Horas", "Informe"), ("Inicial", "80", "No"), ("Profesional I", "160", "Sí"), ("Profesional II", "320", "Sí")]
    d = _preparar(tmp_path, [_hoja(LARGO, "que se detalla en la tabla.") + _columnas(filas, desde=660)])
    tabla, = d.tablas
    assert (tabla.filas, tabla.columnas, tabla.filas_encabezado) == (4, 3, [0])
    assert not tabla.encabezado_explicito  # el PDF no lo dice: se dedujo
    assert "Profesional II | 320 | Sí" in d.texto_completo


def test_la_columna_vacia_no_corre_las_demas(tmp_path):
    filas = [("", "2004", "2005"), ("Ingresos", "120", "130"), ("Donaciones", "", "15"), ("Total", "120", "145")]
    d = _preparar(tmp_path, [_columnas(filas)])
    tabla, = d.tablas
    donacion = next(c for c in tabla.celdas if c.texto == "15")
    assert (donacion.fila, donacion.columna) == (2, 2) and tabla.filas_encabezado == [0]


def test_si_la_primera_fila_ya_trae_datos_no_es_encabezado(tmp_path):
    d = _preparar(tmp_path, [_columnas([("Primer año", "$ 200"), ("Segundo año", "$ 204"), ("Tercer año", "$ 208")])])
    assert d.tablas[0].filas_encabezado == []
    hijos, padres = unidades_documento(d)
    segundo = next(h for h in hijos if h.texto_fuente == "Segundo año | $ 204")
    assert "Primer año" not in segundo.texto_embedding and "contexto_lectura" not in padres[segundo.parent_id].metadata


def test_una_celda_de_varios_renglones_queda_en_su_fila(tmp_path):
    filas = [("Cargo", "Horas", "Empresa anterior"), ("Coordinación de prácticas", "40", "Servicios Industriales"),
             ("profesionales", "", "del Sur, jefatura"), ("Secretaría", "20", "Ninguna"), ("Dirección", "44", "Escuela Técnica")]
    d = _preparar(tmp_path, [_columnas(filas)])
    tabla, = d.tablas
    assert tabla.filas == 4 and tabla.filas_encabezado == [0]
    assert "Coordinación de prácticas profesionales | 40 | Servicios Industriales del Sur, jefatura" in d.texto_completo


def test_filas_de_puro_texto_no_se_unen(tmp_path):
    filas = [("Nombre", "Cargo"), ("Bernardita Pérez", "Coordinadora"), ("Ana Soto", "Directora"), ("Luis Paz", "Secretario")]
    d = _preparar(tmp_path, [_columnas(filas)])
    assert d.tablas[0].filas == 4 and "Bernardita Pérez | Coordinadora\nAna Soto | Directora" in d.texto_completo


def test_un_titulo_entre_dos_fichas_sigue_siendo_titulo(tmp_path):
    """Las fichas técnicas ponen el nombre de cada parte en negrita, con más espacio arriba que abajo."""
    def ficha(titulo, y, *filas):
        return [(titulo, 72, y, 11, True), *((t, x, y - 16 * (n + 1), 11, False) for n, f in enumerate(filas) for t, x in zip(f, (72, 260)))]
    d = _preparar(tmp_path, [ficha("Chasis", 700, ("Monocasco:", "Fibra de carbono"), ("Ruedas:", "Magnesio"), ("Frenos:", "Carbono"))
                             + ficha("Transmisión", 620, ("Caja:", "Ocho marchas"), ("Embrague:", "Carbono"), ("Cambio:", "Hidráulico"))])
    assert [e.texto for e in d.elementos if e.tipo == "titulo"] == ["Chasis", "Transmisión"]
    assert [t.filas for t in d.tablas] == [3, 3]


def test_el_rotulo_de_un_articulo_no_es_una_columna(tmp_path):
    filas = [("Art. 1.", "No se realiza la segunda sin aprobar la primera."), ("Art. 2.", "Se realiza de forma presencial."),
             ("Art. 3.", "El informe se entrega en la secretaría.")]
    d = _preparar(tmp_path, [_columnas(filas, xs=(72, 130))])
    assert not d.tablas and [e.texto for e in d.elementos if e.tipo == "titulo"] == ["Art. 1.", "Art. 2.", "Art. 3."]
    d = _preparar(tmp_path, [_columnas([("Nivel 1", "12 horas"), ("Nivel 2", "20 horas"), ("Nivel 3", "40 horas")])])
    assert "Nivel 2 | 20 horas" in d.texto_completo and d.tablas


def test_los_puntos_de_relleno_separan_las_celdas(tmp_path):
    d = _preparar(tmp_path, [_hoja(*(f"{t} {'.' * 30} {n}" for t, n in
                                     (("Filtro de aire", "12 meses"), ("Correa", "24 meses"), ("Bujías", "36 meses"))))])
    assert "Correa | 24 meses" in d.texto_completo


def test_dos_columnas_de_texto_no_son_una_tabla(tmp_path):
    izquierda = ["El estudiante entrega el plan de trabajo a la", "coordinación antes de comenzar su práctica, y", "conserva una copia firmada por la empresa que lo", "recibe durante las ocho semanas que dura."]
    derecha = ["La empresa designa a una persona que acompaña al", "estudiante, revisa su avance cada semana y firma", "el informe final antes de que llegue a la escuela,", "que lo evalúa en un plazo de quince días."]
    d = _preparar(tmp_path, [[(t, x, 700 - 15 * n, 9, False) for x, lado in ((60, izquierda), (320, derecha)) for n, t in enumerate(lado)]])
    assert not d.tablas and " ".join(izquierda) in " ".join(d.texto_completo.split())


# ---------------------------------------------------------------------------
# Lo que el PDF declara
# ---------------------------------------------------------------------------
def test_los_titulos_declarados_mandan_aunque_se_vean_como_texto(tmp_path):
    hoja = _hoja("Bases del concurso", "Quiénes pueden postular", LARGO + " sin costo.", "Cuándo", "Inscripción", LARGO + " en marzo.",
                 ("Hoja de la oficina de admisión", 8, False))
    doc = _leer(tmp_path, [hoja], [("Document", [
        ("H1", [(0, 0)]), ("H2", [(0, 1)]), ("P", [(0, 2)]), ("H2", [(0, 3)]), ("H3", [(0, 4)]), ("P", [(0, 5)])])])
    # El nombre del documento no es una sección de la que cuelguen las demás.
    assert _titulos(doc) == [(1, "Bases del concurso"), (1, "Quiénes pueden postular"), (1, "Cuándo"), (2, "Inscripción")]


def _tabla():
    filas = [("Práctica", "Horas"), ("Inicial", "80"), ("Profesional I", "160"), ("Profesional II", "320")]
    hoja = [("Duración", 72, 720, 11, False)]
    nodos = []
    for f, fila in enumerate(filas):
        celdas = []
        for c, texto in enumerate(fila):
            celdas.append(("TH" if f == 0 else "TD", [("P", [(0, len(hoja))])]))
            hoja.append((texto, 72 + 200 * c, 690 - 20 * f, 11, False))
        nodos.append(("TR", celdas))
    return [hoja], [("Document", [("H1", [(0, 0)]), ("Table", nodos)])]


def test_una_tabla_declarada_se_lee_por_filas(tmp_path):
    doc = _leer(tmp_path, *_tabla())
    assert _cuerpo(doc) == ["Práctica | Horas", "Inicial | 80", "Profesional I | 160", "Profesional II | 320"]


def test_la_tabla_declarada_se_prepara_como_una_de_word(tmp_path):
    from ipsis.indice.presentacion import bloques_fuente
    from ipsis.ingesta.preparacion import preparar_pdf

    ruta = tmp_path / "d.pdf"
    ruta.write_bytes(pdf_con_letras(*_tabla()))
    d = preparar_pdf(ruta, doc_id="d", doc_titulo="D")
    tabla, = d.tablas
    assert (tabla.filas, tabla.columnas, tabla.filas_encabezado, tabla.encabezado_explicito) == (4, 2, [0], True)
    hijos, padres = unidades_documento(d)
    ii = next(h for h in hijos if h.texto_fuente == "Profesional II | 320")
    assert "Práctica | Horas" in ii.texto_embedding  # la fila se busca con los nombres de sus columnas
    assert "Horas: 320" in padres[ii.parent_id].metadata["contexto_lectura"]["texto"]
    bloque = next(b for b in bloques_fuente(d, 0, len(d.texto_completo)) if b["kind"] == "table")
    assert [[c["text"] for c in f["cells"]] for f in bloque["rows"]][-1] == ["Profesional II", "320"]


@pytest.mark.parametrize("contenido", [b"", b"no es un pdf", b"%PDF-1.4\nroto"])
def test_un_archivo_danado_no_tumba_el_proceso(tmp_path, contenido):
    ruta = tmp_path / "roto.pdf"
    ruta.write_bytes(contenido)
    with pytest.raises(Exception) as error:
        parsear_pdf(str(ruta), doc_id="d", doc_titulo="D", version="1")
    assert not isinstance(error.value, (AssertionError, AttributeError, TypeError))


def test_los_rotulos_en_negrita_con_un_solo_renglon_debajo_no_son_titulos(tmp_path):
    botones = [x for n in ("Grabar", "Pausa", "Avance", "Retroceso") for x in (_n(n), "Pulse el botón dos veces seguidas para que la cinta comience a moverse.", None)]
    doc = _leer(tmp_path, [_hoja(("Manual del equipo", 16, True), None, LARGO, LARGO, None, *botones)])
    assert [x for _, x in _titulos(doc)] == ["Manual del equipo"]
    assert "Grabar" in doc.texto_completo


def test_la_fila_de_totales_de_un_balance_no_es_un_titulo(tmp_path):
    doc = _leer(tmp_path, [_hoja(("Informe anual", 16, True), None, LARGO, LARGO, None, _n("Resultado neto 19.232,79 2.774,59"), None,
                                 LARGO, LARGO)])
    assert [x for _, x in _titulos(doc)] == ["Informe anual"]


def test_cada_parrafo_y_cada_fila_dicen_su_pagina(tmp_path):
    """De ahí sale junto a qué texto va una imagen, aunque el encabezado de las hojas se lea una sola vez."""
    from ipsis.ingesta.imagenes import _TextoPDF
    hojas = [[("Reglamento de prácticas de la facultad", 72, 770, 9, False), *_hoja(f"Hoja {n}. {LARGO}", LARGO)] for n in "ABCD"]
    hojas[2] += _columnas([("Concepto", "Valor"), ("Plazo", "12 meses"), ("Costo", "40 pesos")], desde=600)
    d = _preparar(tmp_path, hojas)
    texto = _TextoPDF(d, 4)
    for n, letra in enumerate("ABCD"):
        a, b = texto.paginas[n]
        suyo = d.texto_completo[texto.offsets[a]:texto.offsets[b - 1] + 1]
        assert f"Hoja {letra}." in suyo and suyo.count("Hoja") == 1
    assert {tuple(e.metadata["paginas"]) for e in d.elementos if e.metadata.get("tipo") == "fila"} == {(3, 3)}


# ---------------------------------------------------------------------------
# Archivos que no se pueden leer
# ---------------------------------------------------------------------------
def test_un_pdf_con_contrasena_o_danado_se_explica(tmp_path, monkeypatch):
    from pypdf import PdfReader, PdfWriter
    monkeypatch.setenv("IPSIS_LANG", "es")
    ruta = tmp_path / "d.pdf"
    ruta.write_bytes(pdf_con_letras([_hoja(LARGO)]))
    cerrado = PdfWriter()
    cerrado.add_page(PdfReader(ruta).pages[0])
    cerrado.encrypt("secreta", algorithm="RC4-128")
    cerrado.write(ruta)
    with pytest.raises(ValueError, match="contraseña"):
        parsear_pdf(str(ruta), doc_id="d", doc_titulo="D", version="1")
    ruta.write_bytes(b"%PDF-1.4 cortado")
    with pytest.raises(ValueError, match="dañado"):
        parsear_pdf(str(ruta), doc_id="d", doc_titulo="D", version="1")


def test_media_letra_suelta_no_impide_guardar_el_texto():
    assert _letras_validas("A\ud835\udc00 b\ud835") == "A𝐀 b\ufffd"


def test_las_vinetas_de_word_se_leen_como_vinetas():
    assert _letras_validas("\uf0b7 Entregar el informe") == "• Entregar el informe"
