"""Construye el banco de consultas naturales con las reglas del banco universal.

Fuentes: ``es/corpus/*.md`` y ``es/casos.yaml``. Derivados
(versionados): ``es/banco.jsonl`` y ``es/manifiesto.json``.

    python tests/datos/banco_consultas/construir.py
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

RAIZ = Path(__file__).resolve().parent


def _universal():
    ruta = RAIZ.parent / "banco_universal" / "construir.py"
    spec = importlib.util.spec_from_file_location("banco_universal_construir", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def construir() -> tuple[str, str]:
    return _universal().construir(raiz=RAIZ, dataset="consultas")


def escribir() -> None:
    manifiesto, casos = construir()
    (RAIZ / "es" / "manifiesto.json").write_bytes(manifiesto.encode("utf-8"))
    (RAIZ / "es" / "banco.jsonl").write_bytes(casos.encode("utf-8"))


if __name__ == "__main__":
    escribir()
