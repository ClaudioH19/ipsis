"""Hijos buscables y contextos fuente; nunca cruza sección o tabla."""
from __future__ import annotations

import re

from ipsis.nucleo.documentos import DocumentoPreparado
from ipsis.nucleo.esquemas import ChunkRecord

CHUNKER_VERSION = "unidades-estructura-1.2"

_TITULO_TABLA = re.compile(r"\s*(?:tabla|table|tabela|cuadro|quadro)\s+\S*\d", re.IGNORECASE)
MAX_CONTEXTO_PDF = 300  # letras del texto vecino con que se busca cada fila: más largo, la fila no cabría en el modelo

_MARCA_LISTA = re.compile(r"^\s*(?:[-•*·]\s|\(?[a-z]\)|\d+\))", re.IGNORECASE)


def parece_titulo_corto(texto: str) -> bool:
    """Línea corta que hace de título sin serlo (formularios, plantillas, documentos sin estilos de encabezado):
    hasta 8 palabras y 60 caracteres, sin puntuación final ni marca de lista."""
    texto = " ".join((texto or "").split())
    return bool(texto) and len(texto) <= 60 and len(texto.split()) <= 8 and texto[-1] not in ".;,:" and not _MARCA_LISTA.match(texto)


def unidades_documento(documento: DocumentoPreparado, max_palabras=400, palabras_hijo=80):
    if max_palabras < 1 or palabras_hijo < 1:
        raise ValueError("los presupuestos de unidades deben ser positivos")
    por_id = {e.element_id: e for e in documento.elementos}
    tablas = {t.table_id: t for t in documento.tablas}
    padres, hijos, grupos, actual = {}, [], [], []
    # Alcance: la etiqueta corta («Práctica Profesional II») que encabeza lo que sigue en la misma sección.
    etiqueta, ruta_etiqueta, etiqueta_grupo = None, None, None

    def etiqueta_corta(texto):
        texto = " ".join((texto or "").split())
        return texto if texto and len(texto) <= 80 and len(texto.split()) <= 10 else None

    def cerrar():
        nonlocal actual
        if len(actual) == 1 and actual[0].element_id in tablas:
            sola = tablas[actual[0].element_id]
            grupos.append(([por_id[fid] for fid in sola.filas_ids], sola, etiqueta_grupo))
        elif actual:
            grupos.append((actual, None, etiqueta_grupo))
        actual = []

    es_pdf = documento.parser_version.startswith("pdf-")

    def peso(*elementos):
        """Palabras; en un PDF, también letras: hay escrituras que no separan las palabras."""
        return sum(max(len(x.texto.split()), len(x.texto) // 8 if es_pdf else 0) for x in elementos)

    for e in documento.elementos:
        if e.metadata.get("tipo") == "fila":
            continue
        if e.tipo == "tabla":
            # En un PDF, una tabla que cabe entera sigue junto al texto de su sección: lo que dice de qué trata suele estar
            # ahí, y el PDF la trae a veces en trozos que solos no dicen nada.
            junta = es_pdf and peso(e) <= max_palabras
            if not junta or actual and (actual[-1].seccion_path != e.seccion_path or peso(*actual, e) > max_palabras):
                cerrar()
            tabla = tablas[e.element_id]
            filas = [por_id[fid] for fid in tabla.filas_ids]
            if etiqueta and list(ruta_etiqueta or []) != list(e.seccion_path):
                etiqueta = None
            previo = por_id.get(tabla.contexto_previo_id)
            etiqueta_tabla = etiqueta_corta(previo.texto) if previo is not None else None
            etiqueta_tabla = etiqueta_tabla or etiqueta
            if documento.parser_version.startswith("tabular-"):
                grupos.append((filas, tabla, None))
                continue
            if junta:
                if not actual:
                    etiqueta_grupo = etiqueta_tabla
                actual.append(e)
                continue
            # Una tabla pequeña es una unidad completa; una grande conserva
            # filas enteras, y referencias separadas a sus encabezados.
            grupo, n = [], 0
            for fila in filas:
                palabras = len(fila.texto.split())
                if grupo and n + palabras > max_palabras:
                    grupos.append((grupo, tabla, etiqueta_tabla))
                    grupo, n = [], 0
                grupo.append(fila)
                n += palabras
            if grupo:
                grupos.append((grupo, tabla, etiqueta_tabla))
        elif e.tipo == "titulo":
            cerrar()
            etiqueta = None
        elif e.texto.strip():
            # Sin encabezados, una línea corta que parece título abre una unidad nueva (no cruza «secciones» visuales).
            # En un PDF también son cortas las celdas sueltas y los restos de una figura: ahí solo corta si ya hay algo que cerrar.
            titulo_visual = not e.seccion_path and parece_titulo_corto(e.texto) and (not es_pdf or peso(*actual) >= palabras_hijo)
            if actual and (e.metadata.get("enfasis_parrafo") or titulo_visual or actual[-1].seccion_path != e.seccion_path or
                           peso(*actual, e) > max_palabras):
                cerrar()
            if list(ruta_etiqueta or []) != list(e.seccion_path):
                etiqueta = None
            # Con encabezados, la etiqueta es una línea en énfasis; sin ellos (la sección está vacía) sirve cualquier
            # línea corta que parezca un título: así el alcance también existe en documentos poco estructurados.
            enfasis = bool(e.metadata.get("enfasis_parrafo"))
            if etiqueta_corta(e.texto) and (enfasis or (not e.seccion_path and parece_titulo_corto(e.texto))):
                # En un PDF, una línea corta en medio de la unidad puede ser una celda: no nombra lo que sigue.
                etiqueta = etiqueta_corta(e.texto) if enfasis or not (es_pdf and actual) else None
                ruta_etiqueta = list(e.seccion_path)
            if not actual:
                etiqueta_grupo = etiqueta
            actual.append(e)
    cerrar()

    enteros = [e for e in documento.elementos if e.metadata.get("tipo") != "fila"] if es_pdf else []
    siguientes = {e.element_id: enteros[i + 1:i + 3] for i, e in enumerate(enteros) if e.tipo == "tabla"}

    def sin_nombres(tabla):
        """Una tabla de PDF ya dice si sus columnas tienen nombre; en las demás, la primera fila se conserva como contexto."""
        return es_pdf and not tabla.filas_encabezado

    def referencias(tabla):
        refs, anterior = [], por_id.get(tabla.contexto_previo_id)
        if anterior is not None:
            refs.append({"element_id": anterior.element_id, "offset_inicio": anterior.offset_inicio,
                "offset_fin": anterior.offset_fin, "rol": "contexto_previo"})
        for fid in [tabla.filas_ids[i] for i in tabla.filas_encabezado] or tabla.filas_ids[:0 if sin_nombres(tabla) else 1]:
            header = por_id[fid]
            refs.append({"element_id": fid, "offset_inicio": header.offset_inicio,
                "offset_fin": header.offset_fin, "rol": "encabezado" if tabla.encabezado_explicito else "primera_fila"})
        if es_pdf and (pie := titulo_debajo(tabla, anterior)) is not None:
            refs.append({"element_id": pie.element_id, "offset_inicio": pie.offset_inicio,
                "offset_fin": pie.offset_fin, "rol": "titulo_debajo"})
        return refs

    def titulo_debajo(tabla, anterior):
        """«Tabla 2: …» escrito bajo la tabla, como en los artículos; si arriba ya hay uno, el de abajo es de la siguiente."""
        if anterior is not None and _TITULO_TABLA.match(anterior.texto):
            return None
        sigue = [e for e in siguientes.get(tabla.table_id, ()) if e.seccion_path == por_id[tabla.table_id].seccion_path]
        es_suyo = sigue and sigue[0].tipo == "parrafo" and _TITULO_TABLA.match(sigue[0].texto)
        return sigue[0] if es_suyo and not (len(sigue) > 1 and sigue[1].tipo == "tabla") else None

    def texto_contexto(ref):
        texto = documento.texto_completo[ref["offset_inicio"]:ref["offset_fin"]]
        if not es_pdf or len(texto) <= MAX_CONTEXTO_PDF:
            return texto
        if ref["rol"] == "contexto_previo" and not _TITULO_TABLA.match(texto):  # de un párrafo, lo que presenta la tabla es lo último
            return texto[-MAX_CONTEXTO_PDF:].split(None, 1)[-1]
        return texto[:MAX_CONTEXTO_PDF] if ref["rol"] in ("contexto_previo", "titulo_debajo") else texto

    for numero, (grupo, tabla, alcance) in enumerate(grupos):
        inicio, fin = grupo[0].offset_inicio, grupo[-1].offset_fin
        contexto_refs = referencias(tabla) if tabla is not None else []
        primera = tabla or tablas.get(grupo[0].element_id)
        anterior = por_id.get(primera.contexto_previo_id) if primera is not None else None
        if anterior is not None and grupo[0].element_id in (primera.table_id, primera.filas_ids[0]) and (
                len(anterior.texto.split()) + sum(len(e.texto.split()) for e in grupo) <= max_palabras):
            inicio = anterior.offset_inicio
        pid = f"{documento.doc_id}__u{numero:04d}"
        fuente = documento.texto_completo[inicio:fin]
        padre = ChunkRecord(chunk_id=pid, doc_id=documento.doc_id, doc_titulo=documento.titulo,
            version=documento.version, texto_fuente=fuente,
            texto_embedding="\n".join([*grupo[0].seccion_path, fuente]),
            offset_inicio=inicio, offset_fin=fin, seccion_path=grupo[0].seccion_path,
            tipo_contenido="tabla" if tabla else "narrativo", parent_id=grupo[0].metadata.get("parent_id"),
            metadata={"elementos": [e.element_id for e in grupo], "table_id": tabla.table_id if tabla else None,
                      "referencias_contexto": contexto_refs, "structure_hash": documento.structure_hash,
                      **({"alcance": alcance} if alcance else {})})
        if tabla is not None and not sin_nombres(tabla):
            from ipsis.ingesta.lectura import contexto_tabla

            lectura = contexto_tabla(documento, tabla, [e.element_id for e in grupo], por_id)
            padre.metadata["contexto_lectura"] = lectura.model_dump(mode="json")
        padres[pid] = padre
        buscables = [(e, tabla, contexto_refs) for e in
                     (grupo[1:] if documento.parser_version.startswith("tabular-") and tabla else grupo)]
        if tabla is None:  # una fuente con texto y tablas: cada fila se busca con los nombres de sus columnas
            buscables = [(por_id[fid], t, refs) for e in grupo for t in [tablas.get(e.element_id)]
                         for refs in [referencias(t) if t else []] for fid in (t.filas_ids if t else [e.element_id])]
        for e, suya, refs in buscables:
            prefijo = "\n".join([documento.titulo, *padre.seccion_path,
                *map(texto_contexto, refs)])
            # «ArtistId» también se busca como «Artist Id»: solo en el texto que se indexa, no en el que se muestra.
            if nombres := grupo[0].metadata.get("search_names"):
                prefijo += "\n" + nombres
            # Filas completas siempre; párrafos largos se dividen sin perder texto.
            limites = [(0, len(e.texto))]
            if not suya:
                palabras = list(re.finditer(r"\S+", e.texto))
                puntos = [0, *[palabras[i].start() for i in range(palabras_hijo, len(palabras), palabras_hijo)], len(e.texto)]
                limites = list(zip(puntos, puntos[1:]))
            for desde, hasta in limites:
                texto = e.texto[desde:hasta]
                if not texto.strip():
                    continue
                cid = f"{documento.doc_id}__s{len(hijos):05d}"
                hijos.append(ChunkRecord(chunk_id=cid, doc_id=documento.doc_id, doc_titulo=documento.titulo,
                    version=documento.version, texto_fuente=texto, texto_embedding=f"{prefijo}\n{texto}",
                    offset_inicio=e.offset_inicio + desde, offset_fin=e.offset_inicio + hasta,
                    seccion_path=padre.seccion_path, tipo_contenido="tabla" if suya else "narrativo", parent_id=pid,
                    metadata={"element_id": e.element_id, "table_id": suya.table_id if suya else None,
                              "referencias_contexto": refs, "structure_hash": documento.structure_hash,
                              **({"alcance": alcance} if alcance else {})}))
    for chunks in (list(padres.values()), hijos):
        for i, ch in enumerate(chunks):
            ch.prev_id = chunks[i - 1].chunk_id if i else None
            ch.next_id = chunks[i + 1].chunk_id if i + 1 < len(chunks) else None
    return hijos, padres


def aplicar_senales(hijos, padres, opciones, codificador=None):
    """Alcance y rasgos distintivos: se guardan en el padre y sus hijos (payload y presentación) y, si
    ``opciones`` lo pide, se agregan como líneas de cabecera al texto que se indexa y se puntúa."""
    from ipsis.ingesta.hermanos import rasgos_distintivos
    from ipsis.lenguaje.entidades import idioma_activo
    from ipsis.lenguaje.texto import normalizar

    paquete = idioma_activo()
    m = paquete.mensajes if paquete is not None else None
    fmt_alcance = m.cabecera_alcance if m else "Alcance: {alcance}"
    fmt_rasgos = m.cabecera_rasgos if m else "Se distingue por: {rasgos}"
    maximo = int(opciones.get("rasgos_distintivos") or 0)
    rasgos = {}
    if maximo:
        vacias = frozenset(normalizar(t.casefold()) for t in paquete.stopwords) if paquete is not None else frozenset()
        grupos = None
        if opciones.get("similitud_hermanos", "tfidf") == "vectores":
            if codificador is None:
                raise ValueError("similitud_hermanos: vectores necesita el codificador denso (solo al indexar)")
            from ipsis.ingesta.hermanos import grupos_por_vectores

            ids = sorted(padres)
            grupos = grupos_por_vectores(ids, codificador.codificar_documentos([padres[i].texto_embedding for i in ids]),
                                         float(opciones.get("umbral_vectores", 0.95)))
        rasgos = rasgos_distintivos({pid: p.texto_fuente for pid, p in padres.items()},
                                    float(opciones.get("umbral_hermanos", 0.5)), maximo, vacias, grupos)

    def con_lineas(registro):
        lineas = []
        alcance = registro.metadata.get("alcance")
        if opciones.get("alcance") and alcance and alcance.casefold() not in registro.texto_embedding.casefold():
            lineas.append(fmt_alcance.format(alcance=alcance))
        if registro.metadata.get("rasgos_distintivos") and maximo:
            lineas.append(fmt_rasgos.format(rasgos=", ".join(registro.metadata["rasgos_distintivos"])))
        if lineas:
            previo = registro.texto_embedding[:len(registro.texto_embedding) - len(registro.texto_fuente)]
            registro.texto_embedding = previo + "\n".join(lineas) + "\n" + registro.texto_fuente

    for pid, padre in padres.items():
        padre.metadata.update(rasgos.get(pid, {}))
    for hijo in hijos:
        hijo.metadata.update(rasgos.get(hijo.parent_id, {}))
        con_lineas(hijo)
    for padre in padres.values():
        con_lineas(padre)


def construir_payloads_estructurados(docs, taxonomia, opciones, codificador=None):
    from ipsis.ingesta.chunking import Chunk
    from ipsis.ingesta.metadata import construir_payload
    from ipsis.indice.estadisticas import EstadisticasLexicas
    from ipsis.lenguaje.entidades import idioma_activo

    todos, padres, documentos = [], {}, []
    for doc in docs:
        preparado = DocumentoPreparado.model_validate(doc.estructura)
        hijos, contextos = unidades_documento(preparado, opciones["max_palabras_unidad"], opciones["palabras_hijo"])
        todos.extend(hijos)
        padres.update(contextos)
        documentos.append(preparado)
    aplicar_senales(todos, padres, opciones, codificador)
    est = EstadisticasLexicas.construir([c.texto_fuente for c in todos], idioma_activo())
    payloads = []
    por_doc = {d.doc_id: d for d in documentos}
    for i, hijo in enumerate(todos):
        chunk = Chunk(chunk_id=hijo.chunk_id, doc_id=hijo.doc_id, orden=i, seccion_path=hijo.seccion_path,
            seccion_nivel=len(hijo.seccion_path), tipo_contenido=hijo.tipo_contenido, texto=hijo.texto_fuente,
            offset_inicio=hijo.offset_inicio, offset_fin=hijo.offset_fin, estrategia="CH-STRUCT")
        p = construir_payload(chunk, hijo.doc_titulo, hijo.version, True, taxonomia, hijo.texto_embedding,
                              pipeline_version=CHUNKER_VERSION, estadisticas=est)
        p.update(parent_id=hijo.parent_id, prev_id=hijo.prev_id, next_id=hijo.next_id,
                 **hijo.metadata, preparacion={**opciones, "parser_version": por_doc[hijo.doc_id].parser_version,
                     "chunker_version": CHUNKER_VERSION, "source_hash": por_doc[hijo.doc_id].source_hash})
        payloads.append(p)
    return todos, payloads, padres, documentos
