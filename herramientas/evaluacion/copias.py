"""Copias aisladas de un proyecto para medir sin tocar el índice servido."""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sqlite3


def copiar_proyecto(origen: Path, destino: Path):
    for nombre in ("config", "documents", ".ipsis/index"):
        shutil.copytree(origen / nombre, destino / nombre,
                        ignore=shutil.ignore_patterns(".lock", "*.sqlite", "*.sqlite-wal", "*.sqlite-shm"))
    for archivo in (origen / ".ipsis/index").rglob("*.sqlite"):
        objetivo = destino / archivo.relative_to(origen)
        objetivo.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(archivo.resolve().as_uri() + "?mode=ro", uri=True) as fuente:
            with sqlite3.connect(objetivo) as copia:
                fuente.backup(copia)


def preguntas_desde_json(ruta):
    valores = json.loads(Path(ruta).read_text(encoding="utf-8"))
    if not isinstance(valores, list) or not valores:
        raise ValueError("questions debe contener una lista no vacía")
    salida = []
    for i, valor in enumerate(valores):
        if not isinstance(valor, (str, dict)):
            raise ValueError("cada caso debe ser texto u objeto")
        caso = {"id": str(i + 1), "question": valor} if isinstance(valor, str) else dict(valor)
        if not isinstance(caso.get("question"), str) or not caso["question"].strip():
            raise ValueError("cada caso requiere question")
        caso.setdefault("id", str(i + 1))
        if not isinstance(caso["id"], str) or not caso["id"]:
            raise ValueError("id debe ser texto no vacío")
        for clave in ("required", "forbidden"):
            if not isinstance(caso.get(clave, []), list) or not all(isinstance(s, str) for s in caso.get(clave, [])):
                raise ValueError(f"{clave} debe ser una lista de textos")
        salida.append(caso)
    if len({c["id"] for c in salida}) != len(salida):
        raise ValueError("los identificadores deben ser únicos")
    return salida


def aislar_indice(cfg, proyecto):
    """Abrir exclusivamente el índice copiado, incluso con rutas absolutas o env."""
    recuperacion = cfg["recuperacion"]
    ruta = Path(recuperacion["qdrant_path"])
    if not ruta.is_absolute():
        ruta = proyecto / ruta
    ruta = ruta.resolve()
    raiz = (proyecto / ".ipsis/index").resolve()
    if not ruta.is_relative_to(raiz):
        raise ValueError("la medición requiere un índice local dentro de .ipsis/index")
    if cfg.get("qdrant", {}).get("modo", "local") != "local":
        raise ValueError("la medición requiere un snapshot local de Qdrant")
    recuperacion["qdrant_path"] = str(ruta)
    cfg.setdefault("qdrant", {})["modo"] = "local"
    os.environ["QDRANT_MODE"] = "local"
