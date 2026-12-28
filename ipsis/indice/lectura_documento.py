"""Leer alrededor de una fuente y buscar dentro de su documento (ADR 0015).

Todo es texto literal del documento indexado: el documento se parte en tramos contiguos (sus secciones) que, unidos, lo
cubren entero, y la búsqueda es de palabras tal como aparecen, sin modelos.
"""
from __future__ import annotations

import re
import unicodedata

MAX_TRAMO = 6000
MAX_COINCIDENCIAS = 200


def plegar(texto: str) -> str:
    """Minúsculas sin tildes, **carácter a carácter**: los offsets del resultado son los del original."""
    salida = []
    for c in texto:
        base = unicodedata.normalize("NFD", c)[0].lower()
        salida.append(base if len(base) == 1 else c)
    return "".join(salida)


def tramos(documento, unidades, max_caracteres: int = MAX_TRAMO) -> list[dict]:
    """Secciones del documento en orden: ``{seccion, inicio, fin}``. Un tramo empieza donde terminó el anterior, así que
    los títulos y los párrafos que no pertenecen a ninguna unidad también quedan dentro. Una sección larga se parte
    entre unidades."""
    fuente, salida, fin_anterior = documento.texto_completo, [], 0
    for u in sorted(unidades, key=lambda u: (u.offset_inicio, u.offset_fin)):
        if u.offset_fin <= fin_anterior:
            continue
        ruta = list(u.seccion_path)
        if salida and salida[-1]["seccion"] == ruta and u.offset_fin - salida[-1]["inicio"] <= max_caracteres:
            salida[-1]["fin"] = u.offset_fin
        else:
            salida.append({"seccion": ruta, "inicio": fin_anterior, "fin": u.offset_fin})
        fin_anterior = u.offset_fin
    if not salida:
        salida = [{"seccion": [], "inicio": 0, "fin": len(fuente)}]
    salida[-1]["fin"] = len(fuente)
    for tramo in salida:  # sin los blancos de los bordes
        texto = fuente[tramo["inicio"]:tramo["fin"]]
        tramo["inicio"] += len(texto) - len(texto.lstrip())
        tramo["fin"] = max(tramo["inicio"], tramo["fin"] - (len(texto) - len(texto.rstrip())))
    return salida


class LectorDeDocumentos:
    def __init__(self, documentos: dict, unidades: dict, imagenes=None):
        self._documentos, self._unidades, self._imagenes, self._cache = documentos, unidades, imagenes, {}

    def _abrir(self, doc_id: str, version: str):
        doc = self._documentos.get(doc_id)
        if doc is None or doc.version != version:
            return None, []
        if doc_id not in self._cache:
            lista = tramos(doc, self._unidades.get(doc_id, []))
            self._cache[doc_id] = (lista, plegar(doc.texto_completo))
        return doc, self._cache[doc_id][0]

    def leer(self, doc_id: str, version: str, offset: int) -> dict | None:
        """El tramo que contiene ``offset`` y cómo se llaman sus vecinos; ``None`` si ese documento o versión no está."""
        doc, lista = self._abrir(doc_id, version)
        if doc is None or not 0 <= offset <= len(doc.texto_completo):
            return None
        i = next((i for i, tramo in enumerate(lista) if offset < tramo["fin"]), len(lista) - 1)
        from ipsis.indice.presentacion import bloques_fuente

        tramo = lista[i]
        return {**self._ficha(doc, tramo), "texto": doc.texto_completo[tramo["inicio"]:tramo["fin"]],
                "offset_fin": tramo["fin"], "bloques": bloques_fuente(doc, tramo["inicio"], tramo["fin"]),
                "imagenes": self._imagenes.en(doc, tramo["inicio"], tramo["fin"]) if self._imagenes is not None else [],
                "anterior": self._ficha(doc, lista[i - 1]) if i else None,
                "siguiente": self._ficha(doc, lista[i + 1]) if i + 1 < len(lista) else None}

    @staticmethod
    def _ficha(doc, tramo) -> dict:
        return {"seccion": tramo["seccion"][-1] if tramo["seccion"] else doc.titulo, "offset_inicio": tramo["inicio"]}

    def buscar(self, doc_id: str, version: str, consulta: str) -> dict | None:
        """Dónde aparece ``consulta`` en el documento. Primero la frase entera; si no está, cada palabra suya de tres
        letras o más. ``terminos`` dice qué se buscó al final."""
        doc, _ = self._abrir(doc_id, version)
        if doc is None:
            return None
        texto = self._cache[doc_id][1]
        palabras = re.findall(r"\w+", plegar(consulta))
        lugares: list[tuple[int, int]] = []
        for terminos in ([" ".join(palabras)], [p for p in dict.fromkeys(palabras) if len(p) >= 3]):
            alternativas = "|".join(r"\W+".join(map(re.escape, t.split())) for t in terminos if t)
            if alternativas:
                lugares = [m.span() for m in re.finditer(rf"\b(?:{alternativas})", texto)]
            if lugares:
                break
        return {"terminos": terminos if lugares else [], "total": len(lugares),
                "lugares": [{"offset_inicio": a, "offset_fin": b} for a, b in lugares[:MAX_COINCIDENCIAS]]}
