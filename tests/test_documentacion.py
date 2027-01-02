"""La documentación no contradice al código.

La guía de uso documenta todos los comandos de la CLI, los índices enlazan todas las guías, los enlaces relativos
existen y los datos que se copian a mano (modelos estándar, ``config_version``, formatos, versión publicada)
coinciden con su fuente de verdad en el código.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
README = RAIZ / "README.md"
GUIAS = RAIZ / "docs" / "es" / "guia"
GUIA_DE_USO = GUIAS / "uso.md"


def _comandos(parser, ruta=()):
    for accion in parser._actions:
        if isinstance(accion, argparse._SubParsersAction):
            for nombre, sub in accion.choices.items():
                if any(isinstance(a, argparse._SubParsersAction) for a in sub._actions):
                    yield from _comandos(sub, ruta + (nombre,))
                else:
                    yield ruta + (nombre,)


def test_cada_comando_aparece_en_la_guia_de_uso():
    from ipsis.cli import construir_parser

    texto = GUIA_DE_USO.read_text(encoding="utf-8")
    faltan = [" ".join(c) for c in _comandos(construir_parser()) if f"ipsis {' '.join(c)}" not in texto]
    assert not faltan, f"documenta en {GUIA_DE_USO.relative_to(RAIZ)}: {faltan}"


def test_los_enlaces_relativos_de_la_documentacion_existen():
    import re

    raiz = RAIZ
    archivos = [raiz / "README.md", raiz / "CHANGELOG.md", raiz / "CONTRIBUTING.md", raiz / "SECURITY.md",
                raiz / "CODE_OF_CONDUCT.md", raiz / ".github" / "PULL_REQUEST_TEMPLATE.md",
                raiz / "tests" / "datos" / "banco_universal" / "README.md", *sorted((raiz / "docs").rglob("*.md")),
                *sorted((raiz / "examples").rglob("*.md")), raiz / "herramientas" / "avatar" / "LEEME.md"]
    rotos = []
    for archivo in archivos:
        if not archivo.is_file() or "node_modules" in archivo.parts:
            continue
        texto = re.sub(r"```.*?```", "", archivo.read_text(encoding="utf-8"), flags=re.S)
        enlaces = re.findall(r"\]\(([^)\s]+)\)", texto) + re.findall(r'(?:src|srcset|href)="([^"]+)"', texto)
        for destino in enlaces:
            if re.match(r"^[a-z]+:|^#|^mailto:", destino):
                continue
            ruta = destino.split("#")[0]
            if ruta and not (archivo.parent / ruta).exists():
                rotos.append(f"{archivo.relative_to(raiz)} → {destino}")
    assert not rotos, rotos


# ---------------------------------------------------------------------------
# Coherencia entre el código y la documentación (plan de coherencia, C1).
#
# Cada prueba que hoy falla lleva ``xfail(strict=True)`` con la tarea del plan que la arregla: esa tarea quita
# la marca, y si alguien arregla la documentación antes, ``strict`` avisa para que la quite.
# ---------------------------------------------------------------------------

FUENTES_V2 = RAIZ / "docs" / "methodology" / "fuentes-v2.md"


def _leer(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


# Cómo nombra la documentación a cada modelo. Un modelo nuevo sin alias se busca por su nombre corto (lo que va
# tras la última «/», sin «-ONNX»); si la documentación lo abrevia, se declara aquí.
ALIAS_DE_MODELOS = {
    "multilingual-e5-small": "e5-small",
    "mdeberta-v3-base-squad2": "mDeBERTa",  # el sufijo -onnx se quita antes de buscar el alias
}


def _nombre_en_la_documentacion(id_modelo: str) -> str:
    corto = re.sub(r"-ONNX$", "", id_modelo.rsplit("/", 1)[-1], flags=re.I)
    return ALIAS_DE_MODELOS.get(corto, corto)


@pytest.mark.parametrize("archivo", [README, GUIAS / "instalacion.md"], ids=["README.md", "instalacion.md"])
def test_la_documentacion_nombra_los_modelos_vigentes(archivo):
    """``models.dense`` y ``models.reranker``. El lector no: solo se carga con ``v2.qa_highlights``."""
    from ipsis.configuracion.perfiles import ESTANDAR, cargar_perfil_instalacion

    perfil, texto = cargar_perfil_instalacion(ESTANDAR), _leer(archivo).casefold()
    modelos = [perfil.modelos.denso, perfil.modelos.reranker]
    faltan = [m for m in modelos if _nombre_en_la_documentacion(m).casefold() not in texto]
    assert not faltan, f"{archivo.name} no nombra {faltan}"


# ``config_version`` de otros archivos no es el de assistant.yaml / engine.yaml: ``personality.yaml`` lleva el suyo.
CONFIG_VERSION_AJENA = {
    "docs/es/guia/personalidad.md": "config_version del tono (personality.yaml), no del proyecto",
}
CON_EJEMPLOS_DE_CONFIGURACION = [*sorted(GUIAS.glob("*.md")), FUENTES_V2]


def _parametros_de_config_version() -> list:
    parametros = []
    for ruta in CON_EJEMPLOS_DE_CONFIGURACION:
        if ruta.relative_to(RAIZ).as_posix() in CONFIG_VERSION_AJENA:
            continue
        parametros.append(pytest.param(ruta, id=ruta.relative_to(RAIZ / "docs").as_posix()))
    return parametros


@pytest.mark.parametrize("ruta", _parametros_de_config_version())
def test_ejemplos_usan_la_config_version_vigente(ruta):
    """Todo ``config_version: N`` dentro de un bloque de código usa ``CONFIG_VERSION``.

    ``CONFIG_VERSION_AJENA`` deja fuera las guías cuyo ``config_version`` es el de otro archivo.
    """
    from ipsis.configuracion.esquemas import CONFIG_VERSION

    bloques = re.findall(r"```[a-z]*\n(.*?)```", _leer(ruta), flags=re.S)
    versiones = [int(n) for bloque in bloques for n in re.findall(r"^\s*config_version:\s*(\d+)\s*$", bloque, flags=re.M)]
    desactualizadas = sorted({v for v in versiones if v != CONFIG_VERSION})
    assert not desactualizadas, f"{ruta.relative_to(RAIZ)} usa config_version {desactualizadas}; el código está en {CONFIG_VERSION}"


def test_la_guia_de_configuracion_describe_la_version_vigente():
    """La frase «la versión vigente es N» y la tabla «Versión / Qué cambió» llegan hasta ``CONFIG_VERSION``."""
    from ipsis.configuracion.esquemas import CONFIG_VERSION

    ruta = GUIAS / "configuracion.md"
    texto = _leer(ruta)
    declarada = re.search(r"versión\s+vigente\s+es\s+la\s+`(\d+)`", texto)
    assert declarada, f"{ruta.name}: no se encontró la frase de la versión vigente"
    filas = {int(n) for n in re.findall(r"^\|\s*(\d+)\s*\|", texto, flags=re.M)}
    faltan = [v for v in range(2, CONFIG_VERSION + 1) if v not in filas]
    problemas = []
    if int(declarada.group(1)) != CONFIG_VERSION:
        problemas.append(f"dice que la vigente es {declarada.group(1)}; el código está en {CONFIG_VERSION}")
    if faltan:
        problemas.append(f"la tabla de versiones no describe {faltan}")
    assert not problemas, f"{ruta.name}: {problemas}"


# Cómo nombra el README a cada formato (``\b`` evita que «XLS» se dé por nombrado con «XLSX»; se admite el plural).
NOMBRE_DE_FORMATO = {".docx": "DOCX", ".pdf": "PDF", ".md": "Markdown", ".markdown": "Markdown", ".tex": "LaTeX",
                     ".txt": "TXT", ".xlsx": "XLSX", ".xls": "XLS", ".csv": "CSV", ".tsv": "TSV",
                     ".json": "JSON", ".jsonl": "JSON", ".ndjson": "JSON", ".db": "SQLite", ".sqlite": "SQLite", ".sqlite3": "SQLite"}


def test_formatos_soportados_en_el_readme():
    """Cada extensión de ``EXTENSIONES_SOPORTADAS`` se nombra en el README."""
    from ipsis.ingesta.parsear import EXTENSIONES_SOPORTADAS

    sin_nombre = sorted(EXTENSIONES_SOPORTADAS - NOMBRE_DE_FORMATO.keys())
    assert not sin_nombre, f"agrega a NOMBRE_DE_FORMATO cómo se llama {sin_nombre} en el README"
    texto = _leer(README)
    faltan = sorted({NOMBRE_DE_FORMATO[e] for e in EXTENSIONES_SOPORTADAS
                     if not re.search(rf"\b{NOMBRE_DE_FORMATO[e]}s?\b", texto, flags=re.I)})
    assert not faltan, f"el README no nombra los formatos {faltan}"


@pytest.mark.parametrize("indice", [README, GUIAS.parent / "README.md"], ids=["README.md", "docs/es/README.md"])
def test_cada_guia_esta_en_los_indices(indice):
    """El README y el índice de ``docs/es/`` enlazan todas las guías: una guía sin enlace no la encuentra nadie."""
    enlaces = set(re.findall(r"guia/([a-z]+\.md)\)", _leer(indice)))
    faltan = sorted({g.name for g in GUIAS.glob("*.md")} - enlaces)
    assert not faltan, f"{indice.relative_to(RAIZ)} no enlaza {faltan}"


def test_badge_de_version_coincide_con_pyproject():
    """El badge de versión del README dice lo mismo que ``project.version`` de ``pyproject.toml``."""
    import tomllib

    version = tomllib.loads(_leer(RAIZ / "pyproject.toml"))["project"]["version"]
    badge = re.search(r"img\.shields\.io/badge/versi%C3%B3n-([0-9][0-9A-Za-z.]*)-", _leer(README))
    assert badge, "no se encontró el badge de versión del README"
    assert badge.group(1) == version, f"el README dice {badge.group(1)}; pyproject.toml dice {version}"


def _filas_de_comandos() -> list[str]:
    """Las filas de la tabla de referencia de comandos: la tabla (líneas seguidas que empiezan con ``|``) que contiene
    la fila de ``ipsis load``. Otras tablas de la guía, como la de problemas frecuentes, también citan comandos."""
    bloques, actual = [], []
    for linea in _leer(GUIA_DE_USO).splitlines():
        if linea.startswith("|"):
            actual.append(linea)
        elif actual:
            bloques.append(actual)
            actual = []
    bloques.append(actual)
    tabla = next(b for b in bloques if any(f.startswith("| `ipsis load") for f in b))
    return [f for f in tabla if f.startswith("| `ipsis ")]


def test_la_fila_de_ipsis_load_lista_todos_los_formatos():
    """La tabla de comandos dice qué formatos carga ``ipsis load``: los mismos que ``EXTENSIONES_SOPORTADAS``.

    En esa fila Markdown se abrevia «MD»; el resto de los nombres es el de ``NOMBRE_DE_FORMATO``.
    """
    from ipsis.ingesta.parsear import EXTENSIONES_SOPORTADAS

    fila = next(f for f in _filas_de_comandos() if f.startswith("| `ipsis load"))
    nombres = {**NOMBRE_DE_FORMATO, ".md": "MD", ".markdown": "MD"}
    sin_nombre = sorted(EXTENSIONES_SOPORTADAS - nombres.keys())
    assert not sin_nombre, f"agrega a NOMBRE_DE_FORMATO cómo se llama {sin_nombre}"
    faltan = sorted({nombres[e] for e in EXTENSIONES_SOPORTADAS if not re.search(rf"\b{nombres[e]}\b", fila)})
    assert not faltan, f"la fila de `ipsis load` no lista {faltan}"


def test_la_tabla_de_comandos_no_repite_filas():
    """Ninguna firma de comando (el primer código de la fila) se repite en la tabla de referencia.

    Un mismo comando puede tener varias filas si su firma cambia (``ipsis ask "<pregunta>"`` con y sin
    ``--diagnostics``); una fila idéntica ya se coló una vez (``ipsis sync``).
    """
    firmas = [re.match(r"\| `([^`]+)`", fila).group(1) for fila in _filas_de_comandos()]
    repetidas = sorted({f for f in firmas if firmas.count(f) > 1})
    assert not repetidas, f"{GUIA_DE_USO.name} repite filas de {repetidas}"
