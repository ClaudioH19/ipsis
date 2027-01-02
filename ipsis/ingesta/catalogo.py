"""Catálogo de documentos del proyecto (``documents/catalog.yaml``)."""
from __future__ import annotations

from ipsis.configuracion import rutas

import json
import pathlib
import hashlib
import re
import shutil
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path


from ipsis.ingesta.parsear import parsear_documento, DocumentoParseado, EXTENSIONES_SOPORTADAS
from ipsis.recursos.mensajes import t


CATALOGO_PATH = rutas.CATALOGO


def cargar_catalogo(ruta: str = CATALOGO_PATH) -> list[dict]:
    """Catálogo de documentos, leído de ``documents/catalog.yaml``.

    Vive en configuración y no en código porque es lo primero que cambia al
    adoptar un dominio nuevo: agregar un documento debe ser agregar una
    entrada al YAML, no editar Python.
    """
    from ipsis.configuracion.archivos import interpretar

    datos = interpretar(pathlib.Path(ruta).read_text(encoding="utf-8"), "catalogo")
    # `datos["documentos"]` puede ser `None` si el catálogo se creó vacío
    # (`ipsis init`, o `_append_entrada_catalogo` antes de la primera entrada:
    # "documentos:\n" sin items parsea a `None`, no a `[]`) -- se normaliza
    # aquí, una sola vez, en vez de que cada llamador tenga que acordarse.
    return datos.get("documentos") or []


def entradas_vigentes(ruta: str = CATALOGO_PATH) -> list[dict]:
    """Entradas del catálogo que se indexan: las que no tienen ``vigente: false``."""
    if not pathlib.Path(ruta).is_file():
        return []
    return [e for e in cargar_catalogo(ruta) if e.get("vigente", True) is not False]


# ---------------------------------------------------------------------------
# `ipsis load`: copia un documento al corpus y lo registra en
# `documents/catalog.yaml`. La lógica vive aquí, no en la CLI: los comandos
# solo traducen argumentos y llaman a ipsis/.
# ---------------------------------------------------------------------------

def _slug(nombre: str) -> str:
    """Slug determinista y legible: sin acentos, minúsculas, solo
    ``[a-z0-9-]``. Nunca vacío (cae a "documento")."""
    base = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode("ascii")
    base = re.sub(r"[^a-zA-Z0-9]+", "-", base).strip("-").lower()
    return base or "documento"


def generar_doc_id(nombre_archivo: str, ids_existentes: set[str], hash_contenido: str) -> str:
    """``doc_id`` estable y legible: el slug del nombre de archivo (sin
    extensión); si ya existe un ``doc_id`` igual (otro documento con nombre
    parecido), se distingue con un sufijo corto del hash de CONTENIDO -- no
    un número de serie ciego, para que dos cargas del mismo archivo en
    momentos distintos sigan produciendo el mismo id si el contenido no
    cambió (ver `ipsis/ingesta/catalogo.py::agregar_documentos_al_catalogo`, que además
    detecta ese caso ANTES de llegar aquí y no duplica la entrada)."""
    base = _slug(Path(nombre_archivo).stem)
    if base not in ids_existentes:
        return base
    candidato = f"{base}-{hash_contenido[:6]}"
    contador = 2
    original = candidato
    while candidato in ids_existentes:
        candidato = f"{original}-{contador}"
        contador += 1
    return candidato


def inferir_titulo(doc: DocumentoParseado, nombre_archivo: str) -> str:
    """El primer encabezado del documento (bloque ``tipo_contenido ==
    "titulo"``); si no hay ninguno, el comienzo del primer bloque narrativo,
    recortado; si el documento no tiene ni un bloque, el nombre de archivo
    humanizado. Nunca inventa un título: siempre es texto que ya existe en
    el documento, o el nombre que el propio usuario le puso al archivo."""
    titulos = [b.texto for b in doc.bloques if b.tipo_contenido == "titulo"]
    # Una fuente con varias tablas no se llama como la primera de ellas: vale el nombre del archivo.
    varias_tablas = len(titulos) > 1 and any(b.metadata.get("record_id") for b in doc.bloques)
    primero_titulo = titulos[0] if titulos and not varias_tablas else None
    if primero_titulo:
        return primero_titulo

    primero_narrativo = next((b.texto for b in doc.bloques if b.tipo_contenido == "narrativo" and not varias_tablas), None)
    if primero_narrativo:
        texto = primero_narrativo.strip()
        return texto[:80].rstrip() + ("..." if len(texto) > 80 else "")

    base = Path(nombre_archivo).stem
    return re.sub(r"[-_]+", " ", base).strip().title() or Path(nombre_archivo).name


def _yaml_valor(valor) -> str:
    """Serializa un valor escalar como YAML de flujo válido, en una línea --
    usa el mismo truco que ``ipsis/paquete_revision_externa.py::_json_una_linea``:
    un JSON válido de un escalar simple ES YAML de flujo válido, así que no
    hace falta razonar sobre el "quoting" de PyYAML a mano para un `dump`
    parcial (que además perdería los comentarios del resto del archivo)."""
    return json.dumps(valor, ensure_ascii=False)


def plantilla_catalogo_vacio() -> str:
    """Contenido inicial de ``documents/catalog.yaml`` sin documentos -- la usa
    tanto ``ipsis init`` (para que el archivo exista desde el principio, con
    un mensaje claro en vez de un ``FileNotFoundError``) como
    ``_append_entrada_catalogo`` (si `ipsis load` es lo primero que se
    corre). Nota: ``documentos:`` sin items parsea a ``None`` con
    ``yaml.safe_load``, no a una lista vacía -- ``cargar_catalogo`` ya lo
    normaliza."""
    return (
        "# Documentos del corpus.\n"
        "# Los agrega 'ipsis load <archivo|carpeta>'. Edítalo a mano solo para corregir\n"
        "# 'doc_title', 'version' o 'active' de una entrada que ya existe.\n"
        "documents:\n"
    )


def _append_entrada_catalogo(ruta_catalogo: str, entrada: dict) -> None:
    """Agrega una entrada al FINAL de ``documents/catalog.yaml`` sin volver a
    serializar el archivo completo -- es lo que garantiza que los
    comentarios existentes (y las entradas ya escritas a mano) queden
    intactos, letra por letra, en vez de depender de que un dumper YAML los
    preserve (PyYAML con `yaml.safe_load`/`safe_dump` los descarta
    siempre)."""
    ruta = Path(ruta_catalogo)
    if not ruta.exists():
        ruta.parent.mkdir(parents=True, exist_ok=True)
        ruta.write_text(plantilla_catalogo_vacio(), encoding="utf-8")

    texto_actual = ruta.read_text(encoding="utf-8")
    if not texto_actual.endswith("\n"):
        texto_actual += "\n"

    bloque = (
        f"\n  - file: {_yaml_valor(entrada['archivo'])}\n"
        f"    doc_id: {entrada['doc_id']}\n"
        f"    doc_title: {_yaml_valor(entrada['doc_titulo'])}\n"
        f"    version: {_yaml_valor(str(entrada['version']))}\n"
        f"    active: {'true' if entrada['vigente'] else 'false'}\n"
        f"    content_hash: {entrada['hash_contenido']}\n"
        + "".join(f"    {clave}: {_yaml_valor(valor)}\n" for clave, valor in (
            ("connection_env", entrada.get("conexion")), ("include", entrada.get("incluir")),
            ("exclude", entrada.get("excluir"))) if valor)
    )
    ruta.write_text(texto_actual + bloque, encoding="utf-8")


_CLAVES_ENTRADA = {"archivo": ("file", "archivo"), "vigente": ("active", "vigente"),
                   "hash_contenido": ("content_hash", "hash_contenido"), "version": ("version",),
                   "incluir": ("include", "incluir"), "excluir": ("exclude", "excluir")}
_OPCIONALES = {"incluir", "excluir"}  # si la entrada no los tiene, se agregan


def actualizar_entrada_catalogo(ruta_catalogo: str, doc_id: str, **cambios) -> None:
    """Cambia los campos de ``_CLAVES_ENTRADA`` de la entrada ``doc_id`` editando solo esas líneas:
    los comentarios y el resto del archivo quedan intactos (mismo criterio que ``_append_entrada_catalogo``).
    Entiende las claves en inglés (``file``, ``active``, ``content_hash``) y las antiguas en español."""
    desconocidas = set(cambios) - set(_CLAVES_ENTRADA)
    if desconocidas:
        raise ValueError(f"campos no editables: {sorted(desconocidas)}")
    ruta = Path(ruta_catalogo)
    lineas = ruta.read_text(encoding="utf-8").split("\n")
    marca = next((i for i, l in enumerate(lineas) if re.fullmatch(rf"\s*doc_id:\s*{re.escape(doc_id)}\s*", l)), None)
    if marca is None:
        raise KeyError(doc_id)
    inicio = marca
    while inicio > 0 and not lineas[inicio].lstrip().startswith("- "):
        inicio -= 1
    fin = marca + 1
    while fin < len(lineas) and not lineas[fin].lstrip().startswith("- "):
        fin += 1
    for campo, valor in cambios.items():
        texto = (("true" if valor else "false") if campo == "vigente" else
                 _yaml_valor(valor) if campo in ("archivo", "version", *_OPCIONALES) else str(valor))
        for i in range(inicio, fin):
            m = re.match(rf"^(\s*(?:- )?)({'|'.join(_CLAVES_ENTRADA[campo])}):\s*.*$", lineas[i])
            if m:
                lineas[i] = f"{m.group(1)}{m.group(2)}: {texto}"
                break
        else:
            if campo not in _OPCIONALES:
                raise KeyError(f"{doc_id}: no tiene {_CLAVES_ENTRADA[campo][0]}")
            if valor:
                sangria = re.match(r"\s*", lineas[marca].replace("- ", "  ", 1)).group(0)
                lineas.insert(marca + 1, f"{sangria}{_CLAVES_ENTRADA[campo][0]}: {texto}")
                fin += 1
    ruta.write_text("\n".join(lineas), encoding="utf-8")


@dataclass
class DocumentoCargado:
    archivo: str
    doc_id: str
    doc_titulo: str
    version: str
    vigente: bool
    hash_contenido: str
    ya_existia: bool = False
    advertencias: list[str] = field(default_factory=list)
    # Otro documento del catálogo con el mismo nombre de archivo y distinto contenido:
    # el nuevo se agrega aparte y el anterior sigue vigente hasta que se retire.
    homonimo_de: str | None = None
    # Ya estaba y cambió lo que se publica de él, o se volvió a leer su base.
    actualizado: bool = False
    # Motivo por el que no se cargó (PDF escaneado, archivo dañado…); el resto sigue.
    rechazo: str | None = None


_EXTENSIONES_TABULARES = {".xlsx", ".xls", ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".db", ".sqlite", ".sqlite3"}
_EXTENSIONES_IMAGEN = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff"}


def _copiar_imagenes(ruta_origen: Path, carpeta_corpus: Path, contenido: bytes) -> list[str]:
    """Copia con un Markdown las imágenes que nombra, en la misma ruta relativa. Solo las que están junto a él o en una
    subcarpeta. Nunca reemplaza otra distinta: esa se avisa."""
    if ruta_origen.suffix.lower() not in (".md", ".markdown"):
        return []
    from ipsis.ingesta.imagenes import archivo_local, referencias_markdown

    avisos = []
    texto = contenido.decode("utf-8", errors="replace")
    for destino in dict.fromkeys(destino for _, _, destino, _ in referencias_markdown(texto)):
        origen = archivo_local(ruta_origen.parent, destino)
        if origen is None or not origen.is_file() or origen.suffix.lower() not in _EXTENSIONES_IMAGEN:
            continue
        copia = carpeta_corpus / origen.relative_to(ruta_origen.parent.resolve())
        if not copia.exists():
            copia.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(origen, copia)
        elif copia.read_bytes() != origen.read_bytes():
            avisos.append(t("load.image_conflict", file=copia.relative_to(carpeta_corpus).as_posix()))
    return avisos


def agregar_documentos_al_catalogo(rutas: list[str], carpeta_corpus: str = rutas.DOCUMENTOS,
                                    ruta_catalogo: str = CATALOGO_PATH, *, incluir=(), excluir=(),
                                    conexion: str | None = None, version: str = "1") -> list[DocumentoCargado]:
    """Copia cada archivo de ``rutas`` a ``carpeta_corpus`` (si no está ya
    ahí) y agrega una entrada nueva a ``documents/catalog.yaml`` -- salvo que su
    HASH de contenido ya esté registrado (misma carga repetida: se avisa y
    no se duplica). Devuelve un resumen por documento, incluidas las
    advertencias del parser (p.ej. "sin estructura de secciones") para que
    el llamador (la CLI) las muestre. Un documento que no se puede leer
    (``DocumentoEscaneadoError`` u otro error del parser) no detiene a los
    demás: vuelve con ``rechazo`` y no se copia ni se cataloga."""
    Path(carpeta_corpus).mkdir(parents=True, exist_ok=True)

    catalogo_actual = cargar_catalogo(ruta_catalogo) if Path(ruta_catalogo).exists() else []
    ids_existentes = {e["doc_id"] for e in catalogo_actual}
    hashes_existentes = {e["hash_contenido"]: e["doc_id"] for e in catalogo_actual if e.get("hash_contenido")}

    resultado: list[DocumentoCargado] = []
    from ipsis.nucleo.progreso import informar

    for numero, ruta_str in enumerate(rutas, 1):
        ruta_origen = Path(ruta_str)
        informar("documento", archivo=ruta_origen.name, actual=numero, total=len(rutas))
        if not ruta_origen.is_file():
            raise FileNotFoundError(t("core.file_missing", path=ruta_origen))
        ext = ruta_origen.suffix.lower()
        if ext not in EXTENSIONES_SOPORTADAS:
            raise ValueError(t("core.unsupported_extension", path=ruta_origen, extension=ext,
                               supported=sorted(EXTENSIONES_SOPORTADAS)))

        contenido = ruta_origen.read_bytes()
        hash_contenido = hashlib.sha256(contenido).hexdigest()

        con_reglas = ext in _EXTENSIONES_TABULARES and bool(incluir or excluir)
        if hash_contenido in hashes_existentes:
            previo = next(e for e in catalogo_actual if e["doc_id"] == hashes_existentes[hash_contenido])
            reglas = {k: list(v) for k, v in (("incluir", incluir), ("excluir", excluir)) if v}
            if con_reglas and any(list(previo.get(k) or ()) != v for k, v in reglas.items()):
                actualizar_entrada_catalogo(ruta_catalogo, previo["doc_id"], **reglas)
                resultado.append(DocumentoCargado(
                    archivo=ruta_origen.name, doc_id=previo["doc_id"], doc_titulo=previo["doc_titulo"],
                    version=str(previo.get("version", "1")), vigente=True, hash_contenido=hash_contenido, actualizado=True))
                continue
            resultado.append(DocumentoCargado(
                archivo=ruta_origen.name, doc_id=hashes_existentes[hash_contenido],
                doc_titulo=t("runtime.already_loaded"), version="-", vigente=True,
                hash_contenido=hash_contenido, ya_existia=True,
            ))
            continue

        doc_id = generar_doc_id(ruta_origen.name, ids_existentes, hash_contenido)

        # Parsea desde el ORIGEN, antes de copiar nada: si el documento se
        # rechaza (p.ej. un PDF escaneado, DocumentoEscaneadoError), no debe
        # quedar un archivo huérfano en documents/ sin entrada en el
        # catálogo -- defecto real encontrado reproduciendo 'ipsis load' con
        # un PDF escaneado en un directorio externo al repo.
        try:
            doc_parseado = parsear_documento(str(ruta_origen), doc_id=doc_id, doc_titulo="(pendiente)",
                                             version="1")
        except Exception as e:  # noqa: BLE001 -- un archivo ilegible no bloquea la carpeta
            resultado.append(DocumentoCargado(
                archivo=ruta_origen.name, doc_id="", doc_titulo="", version="-", vigente=False,
                hash_contenido=hash_contenido, rechazo=str(e)))
            continue
        titulo = inferir_titulo(doc_parseado, ruta_origen.name)
        advertencias = list(doc_parseado.advertencias)

        destino = Path(carpeta_corpus) / ruta_origen.name
        homonimo = next((e["doc_id"] for e in catalogo_actual
                         if e["archivo"] == ruta_origen.name and e.get("vigente", True) is not False), None)
        if destino.is_file() and hashlib.sha256(destino.read_bytes()).hexdigest() != hash_contenido:
            destino = destino.with_name(
                f"{destino.stem}-{hash_contenido[:6]}{destino.suffix}"
            )
        if destino.resolve() != ruta_origen.resolve():
            shutil.copy2(ruta_origen, destino)
            advertencias.extend(_copiar_imagenes(ruta_origen, Path(carpeta_corpus), contenido))
        ids_existentes.add(doc_id)

        entrada = {
            "archivo": destino.name, "doc_id": doc_id, "doc_titulo": titulo,
            "version": version, "vigente": True, "hash_contenido": hash_contenido,
            **({"incluir": list(incluir), "excluir": list(excluir)} if con_reglas else {}),
            **({"conexion": conexion} if conexion else {}),
        }
        _append_entrada_catalogo(ruta_catalogo, entrada)
        catalogo_actual.append(entrada)
        hashes_existentes[hash_contenido] = doc_id

        resultado.append(DocumentoCargado(
            archivo=entrada["archivo"], doc_id=doc_id, doc_titulo=titulo, version=version,
            vigente=True, hash_contenido=hash_contenido, advertencias=advertencias,
            homonimo_de=homonimo,
        ))
    return resultado
