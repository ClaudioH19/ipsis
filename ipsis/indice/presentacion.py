"""Bloques visuales de la fuente: sin interpretación semántica ni cambios de texto."""
from __future__ import annotations


def _filas_enteras(documento, tabla, renglones: dict, inicio: int, fin: int) -> tuple[int, int, list[dict]] | None:
    """Las filas de ``tabla`` que caben enteras entre ``inicio`` y ``fin``, con el tramo que ocupan: una tabla larga puede
    quedar repartida entre dos fuentes, y cada parte sigue siendo una tabla."""
    lugares = [renglones.get(x) for x in tabla.filas_ids]
    enteras = {i for i, lugar in enumerate(lugares) if lugar and inicio <= lugar[0] and lugar[1] <= fin}
    if len(enteras) < tabla.filas:  # las que comparten una celda combinada con una fila que no cabe tampoco están enteras
        enteras -= {i for c in tabla.celdas if c.filas > 1 and c.fila not in enteras for i in range(c.fila, c.fila + c.filas)}
    if not enteras:
        return None
    primera, ultima = min(enteras), max(enteras)
    # Los nombres que se deducen de cómo se ve un PDF cuentan: sin ellos, una cifra no dice de qué es.
    nombran = tabla.encabezado_explicito or str(getattr(documento, "parser_version", "")).startswith("pdf-")
    filas = [{"header": bool(nombran and i in tabla.filas_encabezado), "cells": []} for i in range(primera, ultima + 1)]
    for c in tabla.celdas:
        if primera <= c.fila <= ultima and not c.continuacion_de:
            filas[c.fila - primera]["cells"].append({
                "column": c.columna, "column_span": c.columnas, "row_span": min(c.filas, ultima + 1 - c.fila), "text": c.texto,
                "offset_start": c.referencia.offset_inicio, "offset_end": c.referencia.offset_fin, "locator": c.referencia.localizador})
    return lugares[primera][0], lugares[ultima][1], filas


def bloques_fuente(documento, inicio: int, fin: int) -> list[dict]:
    fuente = documento.texto_completo
    candidatos = []
    elementos = getattr(documento, "elementos", []) or getattr(documento, "bloques", [])
    tablas = {t.table_id: t for t in getattr(documento, "tablas", [])}
    renglones = {e.element_id: (e.offset_inicio, e.offset_fin) for e in elementos
                 if tablas and getattr(e, "metadata", {}).get("tipo") == "fila"}
    for elemento in elementos:
        metadata = getattr(elemento, "metadata", {})
        if metadata.get("tipo") == "fila":
            continue  # sus celdas pertenecen al elemento tabla
        a, b = max(inicio, elemento.offset_inicio), min(fin, elemento.offset_fin)
        if a >= b:
            continue
        tipo = getattr(elemento, "tipo", getattr(elemento, "tipo_contenido", "narrativo"))
        bloque = {"kind": "heading" if tipo == "titulo" else "paragraph",
                  "text": fuente[a:b], "offset_start": a, "offset_end": b}
        completo = a == elemento.offset_inicio and b == elemento.offset_fin
        tabla = tablas.get(getattr(elemento, "element_id", None))
        if tabla is not None and (filas := _filas_enteras(documento, tabla, renglones, a, b)):
            desde, hasta = (a, b) if completo else filas[:2]
            bloque.update(kind="table", columns=tabla.columnas, rows=filas[2],
                          text=fuente[desde:hasta], offset_start=desde, offset_end=hasta)
        elif tipo == "tabla" and completo and metadata.get("cells"):
            bloque.update(kind="table", columns=metadata["columns"],
                          rows=[{"header": metadata.get("header", False),
                                 "cells": metadata["cells"]}],
                          _table_id=metadata["table_id"])
        candidatos.append(bloque)
    candidatos.sort(key=lambda b: b["offset_start"])
    salida, posicion = [], inicio
    for bloque in candidatos:
        a, b = bloque["offset_start"], bloque["offset_end"]
        if a < posicion:
            continue
        if posicion < a and fuente[posicion:a].strip():
            salida.append({"kind": "paragraph", "text": fuente[posicion:a],
                           "offset_start": posicion, "offset_end": a})
        tabla_id = bloque.pop("_table_id", None)
        if (tabla_id and salida and salida[-1].get("_table_id") == tabla_id
                and salida[-1]["columns"] == bloque["columns"] and not fuente[posicion:a].strip()):
            anterior = salida[-1]
            anterior["rows"].extend(bloque["rows"])
            anterior["offset_end"] = b
            anterior["text"] = fuente[anterior["offset_start"]:b]
        else:
            if tabla_id:
                bloque["_table_id"] = tabla_id
            salida.append(bloque)
        posicion = b
    if posicion < fin and fuente[posicion:fin].strip():
        salida.append({"kind": "paragraph", "text": fuente[posicion:fin],
                       "offset_start": posicion, "offset_end": fin})
    for bloque in salida:
        bloque.pop("_table_id", None)
        for fila in bloque.get("rows", []):
            for celda in fila["cells"]:
                a, b = celda["offset_start"], celda["offset_end"]
                if not inicio <= a <= b <= fin or fuente[a:b] != celda["text"]:
                    raise ValueError("celda visual fuera del texto fuente")
    return salida
