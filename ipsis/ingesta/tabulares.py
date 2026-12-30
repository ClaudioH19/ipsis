"""Fuentes con tablas (planillas, CSV, JSON y bases de datos): registros completos y su lugar de origen, sin cálculo.

``leer_tablas`` abre cualquiera de ellas y entrega ``Tabla``; ``ipsis.ingesta.descubrir`` reconoce el esquema y este módulo
escribe un registro por fila. No hay un camino por formato: solo cambia cómo se abre el archivo."""
from __future__ import annotations

import csv
from datetime import date, datetime, time
import json
import re
from pathlib import Path

from ipsis.ingesta.descubrir import Tabla, aplicar_reglas, componer, descubrir, nombre_registro, separar_nombre
from ipsis.ingesta.fuentes_datos import EXTENSIONES_BASE, EXTENSIONES_JSON, leer_json, leer_sqlite
from ipsis.ingesta.hojas import hallar_tablas
from ipsis.recursos.mensajes import t as mensaje

MAX_CELDAS = 500_000
MAX_CELDAS_BASE = 200_000  # entre todas las tablas de una base: unos 2 GB de memoria al indexar
PARSER_VERSION = "tabular-2"
_PLANILLAS = {".xlsx", ".xls", ".csv", ".tsv"}
EXTENSIONES = _PLANILLAS | EXTENSIONES_JSON | EXTENSIONES_BASE


def _texto(valor, formato="General"):
    if valor is None:
        return ""
    if isinstance(valor, bool):
        return "TRUE" if valor else "FALSE"
    if isinstance(valor, datetime):  # una fecha sin hora se lee como fecha
        return valor.date().isoformat() if valor.time() == time(0) else valor.isoformat(" ")
    if isinstance(valor, (date, time)):
        return valor.isoformat()
    if isinstance(valor, (int, float)):
        if isinstance(valor, float) and valor.is_integer():
            valor = int(valor)
        if isinstance(valor, int) and re.fullmatch(r"0+", formato):
            return ("-" if valor < 0 else "") + str(abs(valor)).zfill(len(formato))
    return str(valor)


def _columna(n):
    salida = ""
    while n:
        n, resto = divmod(n - 1, 26)
        salida = chr(65 + resto) + salida
    return salida


def _referencia(hoja, fila, columna):
    return f"'{hoja.replace(chr(39), chr(39)*2)}'!{_columna(columna)}{fila}"


def _celda_excel(celda, almacenada, hoja, avisos):
    valor = celda.value
    formula = valor if celda.data_type == "f" else None
    if formula is not None and not isinstance(formula, str):  # matricial o tabla de datos: un objeto de openpyxl
        formula = valor = getattr(formula, "text", None) or "="
    if formula:
        if almacenada.value is None and almacenada.data_type == "str":
            valor = None  # el resultado guardado es un texto vacío
        elif almacenada.value is None:
            avisos.append(f"{hoja}!{celda.coordinate}: fórmula sin resultado guardado; se conserva la fórmula")
        else:
            valor = almacenada.value
            avisos.append(f"{hoja}!{celda.coordinate}: resultado de fórmula guardado; no se recalcula")
    return {"text": _texto(valor, celda.number_format), "locator": _referencia(hoja, celda.row, celda.column),
            "value_type": celda.data_type, "number_format": celda.number_format, "formula": formula,
            "bold": bool(celda.font and celda.font.b)}


def _repetir_combinadas(filas, rangos, avisos, hoja):
    """Una celda combinada hacia abajo vale para todas sus filas: se repite en cada una con la coordenada de la original."""
    por_fila = dict(filas)
    for r1, c1, r2, c2 in rangos:
        origen = por_fila.get(r1)
        if r2 > r1 and origen is not None and c1 < len(origen) and origen[c1]["text"].strip():
            for f in range(r1 + 1, r2 + 1):
                if f in por_fila and c1 < len(por_fila[f]):
                    por_fila[f][c1] = dict(origen[c1])
            avisos.append(f"{hoja}: celdas combinadas; su valor se lee en cada fila que abarcan")


def _tablas_de_hoja(hoja, filas, columnas, combinadas, avisos, declarado):
    """Las tablas que se reconocen en una hoja y, aparte, las filas que no son de ninguna."""
    def coordenadas(cols):
        return [{"text": _columna(c + 1), "locator": f"columna {_columna(c + 1)} (etiqueta de coordenada)"} for c in cols]

    def recortar(celdas, cols):
        return [celdas[c] if c < len(celdas) else {"text": "", "locator": _referencia(hoja, 0, c + 1)} for c in cols]

    regiones = hallar_tablas(filas, columnas, combinadas)
    for numero, region in enumerate(regiones, 1):
        ultima = max([len(region.encabezado[1]) if region.encabezado else 0, *(len(f) for _, f in region.filas), 0])
        cols = region.columnas
        if cols == list(range(cols[0], cols[-1] + 1)) and cols[-1] == columnas - 1 and ultima > columnas:
            cols = list(range(cols[0], ultima))
        nombre = region.titulo or (hoja if len(regiones) == 1 or numero == 1 else f"{hoja} ({numero})")
        if region.encabezado is None:
            avisos.append(f"{hoja}: una tabla sin encabezados; se rotula con la letra de cada columna")
            yield Tabla(hoja, nombre, coordenadas(cols), [(n, recortar(f, cols)) for n, f in region.filas])
            continue
        yield Tabla(hoja, nombre, recortar(region.encabezado[1], cols), [(n, recortar(f, cols)) for n, f in region.filas],
                    region.encabezado[0], declarado, secciones=region.secciones)
        if region.sueltas:
            yield Tabla(hoja, "fuera de tablas", coordenadas(range(columnas)), region.sueltas)


def _xlsx(ruta, avisos):
    from openpyxl import load_workbook
    from openpyxl.utils.cell import range_boundaries

    libro = load_workbook(ruta, data_only=False, keep_links=False)
    valores = None
    try:
        valores = load_workbook(ruta, data_only=True, read_only=True, keep_links=False)
        for hoja in libro.worksheets:
            # Una hoja con formato aplicado a columnas enteras declara un millón de filas: cuentan las que tienen algo.
            # ``iter_rows`` crearía las vacías (gigas de memoria), así que se miran las que el archivo trae.
            con_datos = [(c.row, c.column) for c in hoja._cells.values() if c.value is not None]
            ultima_fila, ultima_columna = (max(x) for x in zip(*con_datos)) if con_datos else (0, 0)
            if ultima_fila * ultima_columna > MAX_CELDAS:
                raise ValueError(f"{hoja.title}: rango de más de {MAX_CELDAS} celdas; divide el inventario")
            if not con_datos:
                continue
            if hoja.sheet_state != "visible":
                avisos.append(f"Hoja oculta incluida: {hoja.title}")
            llenas = {c for _, c in con_datos}
            ocultas = sorted({c for d in hoja.column_dimensions.values() if d.hidden and d.min
                              for c in llenas if d.min <= c <= d.max})
            if ocultas:
                avisos.append(f"Columnas ocultas incluidas en {hoja.title}: {', '.join(map(_columna, ocultas))}")
            combinadas = [(r.min_row, r.min_col - 1, r.max_row, r.max_col - 1) for r in hoja.merged_cells.ranges]
            regiones = [(t.displayName, range_boundaries(t.ref), bool(t.headerRowCount)) for t in hoja.tables.values()]
            if not regiones:
                regiones = [(hoja.title, (1, 1, ultima_columna, ultima_fila), False)]
            cubiertas = set()
            for nombre, (a, b, c, d), declarado in regiones:
                if (c-a+1) * (d-b+1) > MAX_CELDAS:
                    raise ValueError(f"{nombre}: rango demasiado grande; divide el inventario")
                filas = []
                cache = valores[hoja.title].iter_rows(min_row=b, max_row=d, min_col=a, max_col=c)
                for fila, guardada in zip(hoja.iter_rows(min_row=b, max_row=d, min_col=a, max_col=c), cache):
                    copias = []
                    for celda, almacenada in zip(fila, guardada):
                        copias.append(_celda_excel(celda, almacenada, hoja.title, avisos))
                        cubiertas.add((celda.row, celda.column))
                    if any(c["text"].strip() for c in copias):
                        filas.append((fila[0].row, copias))
                if not filas:
                    continue
                if not hoja.tables:
                    _repetir_combinadas(filas, combinadas, avisos, hoja.title)
                    anchas = [(r1, c1, c2) for r1, c1, _, c2 in combinadas]
                    yield from _tablas_de_hoja(hoja.title, filas, ultima_columna, anchas, avisos, False)
                elif declarado:
                    yield Tabla(hoja.title, nombre, filas[0][1], filas[1:], filas[0][0], True)
                else:
                    headers = [{"text": _columna(i), "locator": f"columna {_columna(i)} (etiqueta de coordenada)"}
                               for i in range(a, c+1)]
                    yield Tabla(hoja.title, nombre, headers, filas)
            # No descartar notas ni registros fuera de tablas declaradas.
            if hoja.tables:
                extras = []
                hasta = {"min_row": 1, "max_row": ultima_fila, "min_col": 1, "max_col": ultima_columna}
                for fila, almacenadas in zip(hoja.iter_rows(**hasta), valores[hoja.title].iter_rows(**hasta)):
                    celdas = [_celda_excel(c, v, hoja.title, avisos) if (c.row, c.column) not in cubiertas
                               else {"text": "", "locator": _referencia(hoja.title, c.row, c.column)}
                               for c, v in zip(fila, almacenadas)]
                    if any(c["text"].strip() for c in celdas):
                        extras.append((fila[0].row, celdas))
                if extras:
                    headers = [{"text": _columna(i+1), "locator": f"columna {_columna(i+1)} (etiqueta de coordenada)"}
                               for i in range(ultima_columna)]
                    avisos.append(f"{hoja.title}: filas fuera de tablas conservadas por coordenadas de columna")
                    yield Tabla(hoja.title, "fuera de tablas", headers, extras)
    finally:
        libro.close()
        if valores is not None:
            valores.close()


def _xls(ruta, avisos):
    import xlrd

    libro = xlrd.open_workbook(str(ruta), formatting_info=True, on_demand=True)
    avisos.append("XLS: se recuperan valores guardados; no se recalculan fórmulas")
    try:
        for hoja in libro.sheets():
            if hoja.nrows * hoja.ncols > MAX_CELDAS:
                raise ValueError(f"{hoja.name}: rango demasiado grande; divide el inventario")
            filas = []
            for y in range(hoja.nrows):
                celdas = []
                for x in range(hoja.ncols):
                    celda = hoja.cell(y, x)
                    valor = celda.value
                    if celda.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        valor = None
                    elif celda.ctype == xlrd.XL_CELL_DATE:
                        valor = xlrd.xldate_as_datetime(valor, libro.datemode)
                    elif celda.ctype == xlrd.XL_CELL_BOOLEAN:
                        valor = bool(valor)
                    elif celda.ctype == xlrd.XL_CELL_ERROR:
                        valor = xlrd.error_text_from_code.get(valor, f"error XLS {valor}")
                    formato = libro.format_map[libro.xf_list[hoja.cell_xf_index(y, x)].format_key].format_str
                    celdas.append({"text": _texto(valor, formato), "locator": _referencia(hoja.name, y+1, x+1),
                                   "number_format": formato, "value_type": str(celda.ctype),
                                   "bold": bool(libro.font_list[libro.xf_list[hoja.cell_xf_index(y, x)].font_index].bold)})
                if any(c["text"].strip() for c in celdas):
                    filas.append((y+1, celdas))
            if filas:
                combinadas = [(a + 1, c, b, d - 1) for a, b, c, d in hoja.merged_cells]
                _repetir_combinadas(filas, combinadas, avisos, hoja.name)
                yield from _tablas_de_hoja(hoja.name, filas, hoja.ncols, [(r1, c1, c2) for r1, c1, _, c2 in combinadas],
                                           avisos, False)
    finally:
        libro.release_resources()


def _registros_csv(ruta, lector):
    numero = 0
    try:
        for numero, valores in enumerate(lector, 1):
            yield numero, valores
    except csv.Error as e:
        raise ValueError(mensaje("data.bad_csv", name=ruta.name, row=numero + 1, detail=e)) from e


def _csv(ruta, avisos):
    contenido = ruta.read_bytes()
    try:
        # Excel guarda «Texto Unicode» en UTF-16, que siempre empieza con su marca.
        texto = contenido.decode("utf-16" if contenido[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig")
    except UnicodeDecodeError:
        texto = contenido.decode("cp1252")
        avisos.append("CSV leído con codificación Windows-1252")
    import io

    delimitador = "\t" if ruta.suffix.lower() == ".tsv" else None
    if delimitador is None:
        try:
            delimitador = csv.Sniffer().sniff(texto[:32768], delimiters=",;\t|").delimiter
        except csv.Error:
            # Sniffer falla con saltos de línea dentro de celdas entrecomilladas.
            # Comparar registros CSV, no líneas físicas, conserva esas celdas.
            from collections import Counter

            candidatos = []
            for d in (",", ";", "\t", "|"):
                registros = [r for r in csv.reader(io.StringIO(texto[:32768], newline=""), delimiter=d) if r]
                if registros and len(registros[0]) > 1:
                    frecuencias = Counter(map(len, registros))
                    candidatos.append((max(frecuencias.values()) / len(registros), len(registros[0]), d))
            delimitador = max(candidatos)[2] if candidatos else ","
    filas, total = [], 0
    for numero, valores in _registros_csv(ruta, csv.reader(io.StringIO(texto, newline=""), delimiter=delimitador, strict=True)):
        total += len(valores)
        if total > MAX_CELDAS:
            raise ValueError("CSV demasiado grande; divide el inventario")
        if any(v.strip() for v in valores):
            filas.append((numero, [{"text": v, "locator": f"fila {numero}, columna {_columna(i+1)}"}
                                   for i, v in enumerate(valores)]))
    if filas:
        ancho = max(len(f) for _, f in filas)
        yield from _tablas_de_hoja(ruta.stem, filas, ancho, (), avisos, True)


def leer_tablas(ruta, origen="", incluir=(), excluir=()):
    """``(tablas, avisos)`` de cualquier fuente con tablas, sin las columnas que no se publican. Todavía sin relacionar."""
    ruta, avisos = Path(ruta), []
    extension = ruta.suffix.lower()
    if extension in EXTENSIONES_JSON:
        tablas = leer_json(ruta, MAX_CELDAS)
    elif extension in EXTENSIONES_BASE:
        tablas, avisos = leer_sqlite(ruta, MAX_CELDAS_BASE, excluir)
    else:
        tablas = list({".xlsx": _xlsx, ".xls": _xls, ".csv": _csv, ".tsv": _csv}[extension](ruta, avisos))
    for tabla in tablas:
        tabla.origen = origen or ruta.name
    return aplicar_reglas(tablas, incluir, excluir), avisos


def esquema_de(rutas):
    """Lee y relaciona varias fuentes a la vez: ``[(ruta, incluir, excluir)]`` → ``{ruta: (tablas, avisos, registros)}``.

    Se descubren juntas porque una puede apuntar a otra: ``pedidos.csv`` a ``clientes.json``."""
    leidas = {str(ruta): leer_tablas(ruta, incluir=incluir, excluir=excluir) for ruta, incluir, excluir in rutas}
    todas = [t for tablas, _ in leidas.values() for t in tablas]
    descubrir(todas)
    registros = componer(todas)
    return {ruta: (tablas, avisos, registros) for ruta, (tablas, avisos) in leidas.items()}


def parsear_tabular(ruta, doc_id, doc_titulo, version, esquema=None):
    """Un registro por fila. ``esquema`` es la entrada de ``esquema_de`` si se leyó junto con otras fuentes."""
    from ipsis.ingesta.parsear import Bloque, DocumentoParseado

    ruta = Path(ruta)
    tablas, avisos, registros_de = esquema or esquema_de([(ruta, (), ())])[str(ruta)]
    avisos, partes, bloques, offset, registros = list(avisos), [], [], 0, 0

    def agregar(texto, seccion, metadata, tipo="tabla"):
        nonlocal offset
        inicio = offset
        partes.append(texto + "\n")
        offset += len(texto) + 1
        bloques.append(Bloque(len(bloques), seccion, len(seccion), tipo, texto, inicio, offset-1, metadata))

    for tabla in tablas:
        headers, filas = registros_de[id(tabla)]
        ancho = max([len(headers), *(len(c) for _, c in filas)])
        lugar = [tabla.grupo] + ([tabla.nombre] if tabla.nombre != tabla.grupo else [])
        if not filas or not ancho:
            avisos.append(f"{tabla.grupo}: sin filas de datos")
            continue
        agregar(" / ".join(lugar), [tabla.grupo, tabla.nombre], {}, "titulo")
        legibles = [separar_nombre(h["text"]) for h in headers]
        busqueda = " | ".join(legibles) if legibles != [h["text"] for h in headers] else None
        for indice, (fila, datos) in enumerate(filas):
            registro = json.dumps([tabla.grupo, tabla.nombre, fila], ensure_ascii=False)
            propio = nombre_registro(tabla, indice) or f"Fila {fila}"
            seccion = lugar + ([tabla.secciones[fila]] if fila in tabla.secciones else []) + [propio]
            for es_header, celdas in ((True, headers), (False, datos)):
                copias, textos, posicion = [], [], offset
                for columna in range(ancho):
                    fila_ref = tabla.fila_encabezado if es_header else fila
                    localizador = (_referencia(tabla.grupo, fila_ref, columna+1) if ruta.suffix.lower() in {".xlsx", ".xls"}
                                   else f"fila {fila_ref}, columna {_columna(columna+1)} (posición omitida)")
                    c = celdas[columna] if columna < len(celdas) else {"text": "", "locator": localizador}
                    if columna:
                        posicion += 3
                    copias.append({**{k: v for k, v in c.items() if k != "bold"}, "column": columna, "column_span": 1,
                                   "row_span": 1, "offset_start": posicion, "offset_end": posicion + len(c["text"])})
                    textos.append(c["text"])
                    posicion += len(c["text"])
                agregar(" | ".join(textos), seccion, {"table_id": registro, "record_id": registro,
                    "source_sheet": tabla.grupo, "source_row": fila, "header": es_header and tabla.encabezado_declarado,
                    "columns": ancho, "cells": copias, "parser_version": PARSER_VERSION,
                    **({"search_names": busqueda} if busqueda else {})})
            registros += 1
    if not registros:
        raise ValueError("el inventario no contiene filas de datos recuperables")
    return DocumentoParseado(doc_id, doc_titulo, version, str(ruta), "".join(partes), bloques,
                             advertencias=sorted(set(avisos)))


def preparar_tabular(ruta, *, doc_id, doc_titulo, version="1", esquema=None):
    """La misma extracción en el contrato estructural: una tabla por registro."""
    import hashlib
    from ipsis.ingesta.preparacion import _hash
    from ipsis.nucleo.documentos import CeldaPreparada, DocumentoPreparado, ReferenciaFuente, TablaPreparada
    from ipsis.nucleo.esquemas import ElementRecord

    doc = parsear_tabular(ruta, doc_id, doc_titulo, version, esquema)
    elementos, tablas, grupos = [], [], {}
    for b in doc.bloques:
        if b.metadata.get("record_id"):
            grupos.setdefault(b.metadata["record_id"], []).append(b)
        else:
            elementos.append(ElementRecord(element_id=f"{doc_id}__e{b.indice}", tipo=b.tipo_contenido,
                texto=b.texto, offset_inicio=b.offset_inicio, offset_fin=b.offset_fin, seccion_path=b.seccion_path))
    for numero, filas in enumerate(grupos.values()):
        tid = f"{doc_id}__tabla{numero}"
        inicio, fin = filas[0].offset_inicio, filas[-1].offset_fin
        elementos.append(ElementRecord(element_id=tid, tipo="tabla", texto=doc.texto_completo[inicio:fin],
            offset_inicio=inicio, offset_fin=fin, seccion_path=filas[0].seccion_path,
            metadata={"tipo": "tabla", "record_id": filas[0].metadata["record_id"]}))
        ids, celdas = [], []
        for y, b in enumerate(filas):
            fid = f"{tid}__fila{y}"
            ids.append(fid)
            elementos.append(ElementRecord(element_id=fid, tipo="tabla", texto=b.texto,
                offset_inicio=b.offset_inicio, offset_fin=b.offset_fin, seccion_path=b.seccion_path,
                metadata={**b.metadata, "tipo": "fila", "parent_id": tid}))
            for c in b.metadata["cells"]:
                celdas.append(CeldaPreparada(cell_id=f"{fid}__c{c['column']}", fila=y, columna=c["column"],
                    texto=c["text"], referencia=ReferenciaFuente(element_id=fid,
                    offset_inicio=c["offset_start"], offset_fin=c["offset_end"], localizador=c["locator"])))
        tablas.append(TablaPreparada(table_id=tid, filas=len(filas), columnas=filas[0].metadata["columns"],
            celdas=celdas, filas_ids=ids, filas_encabezado=[0], encabezado_explicito=filas[0].metadata["header"],
            referencia=ReferenciaFuente(element_id=tid, offset_inicio=inicio, offset_fin=fin,
                localizador=f"{filas[0].metadata['source_sheet']}, fila {filas[0].metadata['source_row']}")))
    elementos.sort(key=lambda e: (e.offset_inicio, e.metadata.get("tipo") == "fila"))
    return DocumentoPreparado(doc_id=doc_id, titulo=doc_titulo, version=str(version), ruta_origen=str(ruta),
        texto_completo=doc.texto_completo, elementos=elementos, tablas=tablas, parser_version=PARSER_VERSION,
        source_hash="sha256:" + hashlib.sha256(Path(ruta).read_bytes()).hexdigest(),
        structure_hash=_hash([e.model_dump(mode="json") for e in elementos]), advertencias=doc.advertencias)
