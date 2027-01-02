"""Evalúa el banco universal. Mide el estado actual del software; no ajusta nada."""
from __future__ import annotations

import contextlib
import io
import os
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent / "es"


def evaluar_artefacto():
    """Proyecto temporal (``ipsis init``) con el corpus del banco."""
    from ipsis.aplicacion.evaluacion import evaluar_backend_activo
    from ipsis.cli import main
    from ipsis.evaluacion.banco import cargar_banco

    from ipsis.lenguaje.entidades import configurar_idioma, configurar_perfil, idioma_activo, perfil_activo

    manifiesto = RAIZ / "manifiesto.json"
    cargar_banco(manifiesto)  # valida el banco antes de indexar
    anterior = Path.cwd()
    # ``ipsis index`` fija el idioma y el perfil de dominio del proceso: se
    # restauran para no contaminar a quien llame después (p. ej. otras pruebas).
    idioma_previo, perfil_previo = idioma_activo(), perfil_activo()
    with tempfile.TemporaryDirectory(prefix="rag_universal_") as temporal:
        try:
            os.chdir(temporal)
            with contextlib.redirect_stdout(io.StringIO()):
                assert main(["init"]) == 0
                assert main(["load", str(RAIZ / "corpus")]) == 0
                assert main(["index"]) == 0
                artefacto = evaluar_backend_activo(str(manifiesto))
        finally:
            os.chdir(anterior)
            configurar_idioma(idioma_previo)
            configurar_perfil(perfil_previo)
    return artefacto
