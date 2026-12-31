"""Mide un banco caso por caso: el de consultas naturales o el universal.

    python tests/datos/banco_consultas/medir.py <salida.json> [light,medium] [es,en,pt] [banco_consultas|banco_universal]
    python tests/datos/banco_consultas/medir.py --comparar <antes.json> <despues.json>

Cada idioma se indexa en un proyecto temporal (``ipsis init``, ``load``,
``index``) y se evalúa con ``ipsis evaluate``. Por caso guarda el lugar en que
sale la fuente correcta (``None`` si no salió).

Para medir otro árbol de código (un worktree de un commit anterior, para
comparar), ``IPSIS_CODIGO=<carpeta del worktree>``: se importa ``ipsis`` de
ahí en vez del paquete instalado; ese árbol tiene que medir con el mismo criterio.
``--comparar`` imprime, por perfil e idioma, cuántas salen primeras antes →
después y los casos que cambiaron de lugar.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
from pathlib import Path

DATOS = Path(__file__).resolve().parents[1]
IDIOMAS = ("es", "en", "pt")


def _importar_codigo() -> None:
    codigo = os.environ.get("IPSIS_CODIGO")
    if not codigo:
        return
    # El paquete está instalado en modo editable (import hook): se quita para importar desde ``codigo``.
    sys.meta_path[:] = [f for f in sys.meta_path if "editable" not in type(f).__name__.lower()
                        and "editable" not in getattr(f, "__module__", "").lower()]
    sys.path.insert(0, codigo)
    import ipsis

    assert Path(ipsis.__file__).resolve().is_relative_to(Path(codigo).resolve()), ipsis.__file__


def medir(idioma: str, perfil: str, banco: str = "banco_consultas") -> dict:
    from ipsis.aplicacion.evaluacion import evaluar_backend_activo
    from ipsis.cli import main
    from ipsis.lenguaje.entidades import configurar_idioma, configurar_perfil, idioma_activo, perfil_activo

    raiz = DATOS / banco
    previo = (idioma_activo(), perfil_activo())
    anterior = Path.cwd()
    with tempfile.TemporaryDirectory(prefix=f"{banco}_{idioma}_{perfil}_", ignore_cleanup_errors=True) as tmp:
        try:
            os.chdir(tmp)
            with contextlib.redirect_stdout(io.StringIO()):
                assert main(["init", "--profile", perfil, "--language", idioma]) == 0
                assert main(["load", str(raiz / idioma / "corpus")]) == 0
                assert main(["index"]) == 0
                artefacto = evaluar_backend_activo(str(raiz / idioma / "manifiesto.json"))
        finally:
            os.chdir(anterior)
            configurar_idioma(previo[0])
            configurar_perfil(previo[1])
    reporte = artefacto.reporte
    total = reporte.lugares.total
    return {"casos": {f.caso_id: {"pregunta": f.pregunta, "lugar": f.lugar} for f in reporte.lugares.casos if f.respondible},
            "criterio": reporte.criterio, "primera": total.primera, "entre_primeras": total.entre_primeras,
            "media_ms": reporte.latencia_media_ms, "p95_ms": reporte.latencia_p95_ms}


def comparar(antes: dict, despues: dict) -> list[str]:
    lineas = []
    for perfil, idiomas in despues.items():
        for idioma, d in idiomas.items():
            a = antes.get(perfil, {}).get(idioma)
            if a is None:
                continue
            if a.get("criterio") != d.get("criterio"):
                raise ValueError("Los reportes usan distintos criterios; vuelve a medir ambas versiones.")
            lineas.append(f"{perfil} {idioma}: primera {a['primera']} → {d['primera']}, entre las primeras "
                          f"{a['entre_primeras']} → {d['entre_primeras']}, media {a['media_ms']} → {d['media_ms']} ms")
            for caso_id, c in d["casos"].items():
                p = a["casos"].get(caso_id)
                if p and p["lugar"] != c["lugar"]:
                    lineas.append(f"    {caso_id}: {p['lugar'] or 'no salió'} → {c['lugar'] or 'no salió'}  {c['pregunta']}")
    return lineas


def main_cli(argv: list[str]) -> None:
    if argv and argv[0] == "--comparar":
        antes, despues = (json.loads(Path(a).read_text(encoding="utf-8")) for a in argv[1:3])
        print("\n".join(comparar(antes, despues)))
        return
    _importar_codigo()
    salida = Path(argv[0])
    perfiles = (argv[1] if len(argv) > 1 else "light,medium").split(",")
    idiomas = (argv[2] if len(argv) > 2 else ",".join(IDIOMAS)).split(",")
    banco = argv[3] if len(argv) > 3 else "banco_consultas"
    resultado: dict = {}
    for perfil in perfiles:
        for idioma in idiomas:
            r = medir(idioma, perfil, banco)
            resultado.setdefault(perfil, {})[idioma] = r
            print(perfil, idioma, f"primera={r['primera']}/{len(r['casos'])}", f"entre las primeras={r['entre_primeras']}",
                  f"media={r['media_ms']} ms", flush=True)
    salida.write_text(json.dumps(resultado, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main_cli(sys.argv[1:])
