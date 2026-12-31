"""Regresión documental reproducible: formatos, temas, calidad y variantes de modelos."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import gc
import hashlib
import json
import os
import platform
from pathlib import Path
import sys
import time

RAIZ = Path(__file__).resolve().parents[2]
BANCO = RAIZ / "tests/datos/banco_general"
sys.path.insert(0, str(RAIZ))


def encontradas(fila):
    """Preguntas cuya fuente correcta sale entre las primeras."""
    primeras = fila["lugares"]["primeras"]
    return {c["caso_id"] for c in fila["lugares"]["casos"] if c["lugar"] is not None and c["lugar"] <= primeras}


def comparar(actual, base):
    """Dejar de encontrar una fuente falla aunque el total no cambie."""
    if base.get("criterio") != actual["criterio"]:
        return ["Criterios de evaluación incompatibles; volver a medir la línea base"]
    anteriores = {(r["nombre"], r["dataset_id"]): r for r in base["resultados"]}
    fallos = []
    if not actual["resultados"]:
        return ["La evaluación no produjo resultados"]
    if len(anteriores) != len(base["resultados"]):
        return ["Referencia con trabajos duplicados"]
    for fila in actual["resultados"]:
        llave = (fila["nombre"], fila["dataset_id"])
        previo = anteriores.get(llave)
        if previo is None:
            fallos.append(f"Sin referencia para {llave}")
            continue
        if fila["dataset_sha256"] != previo["dataset_sha256"]:
            fallos.append(f"Cambió el banco de {llave}; revisar y versionar la referencia")
            continue
        perdidas = encontradas(previo) - encontradas(fila)
        if perdidas:
            fallos.append(f"{llave}: la fuente correcta ya no sale entre las primeras en {sorted(perdidas)}")
        if actual.get("hardware") == base.get("hardware"):
            limite = max(fila["presupuesto_p95_ms"], previo["latencia"]["p95"] * 1.25)
            if fila["latencia"]["p95"] > limite:
                fallos.append(f"{llave}: p95 {fila['latencia']['p95']} ms supera {limite:.1f} ms")
    return fallos


def markdown(reporte):
    lineas = ["# Regresión documental general", "", f"Criterio: `{reporte['criterio']}`.", "",
        "Corpus sintético: dice si los formatos se leen y consultan, no cómo irá con otros documentos.", "",
        "| Perfil / variante | Banco | Fuente correcta primera | Entre las primeras | No salió | p95 ms | Presupuesto p95 |",
        "|---|---|---:|---:|---:|---:|---:|"]
    for fila in reporte["resultados"]:
        c = fila["lugares"]["total"]
        cumple = "sí" if fila["latencia"]["p95"] <= fila["presupuesto_p95_ms"] else "NO"
        lineas.append(f"| {fila['nombre']} | {fila['dataset_id']} | {c['primera']}/{c['n']} | {c['entre_primeras']}/{c['n']} | "
                      f"{c['n'] - c['publicada']} | {fila['latencia']['p95']} | {cumple} ({fila['presupuesto_p95_ms']} ms) |")
    lineas += ["", "## Fallos de ejecución o regresión", ""]
    lineas += [f"- {f}" for f in reporte["fallos"]] or ["Ninguno."]
    lineas += ["", "## Preguntas donde la fuente correcta no salió primera", ""]
    fuera = [f"- {fila['nombre']} / {fila['dataset_id']} / `{caso['caso_id']}` (lugar: {caso['lugar'] or 'no salió'}): "
             f"{caso['pregunta']}" for fila in reporte["resultados"] for caso in fila["lugares"]["casos"]
             if caso["respondible"] and caso["lugar"] != 1]
    lineas += fuera or ["Ninguna."]
    return "\n".join(lineas) + "\n"


def ejecutar(perfiles, variantes, manifiestos, salida, descargar=False):
    from ipsis.aplicacion.benchmark import _evaluar_en_proyecto
    from ipsis.cli import main
    from ipsis.configuracion.perfiles import perfil_efectivo
    from ipsis.configuracion.variantes_modelos import ajustes_variante
    from ipsis.evaluacion.banco import cargar_banco, validar_evidencias_contra_corpus
    from ipsis.evaluacion.benchmark import latencia_de
    from ipsis.evaluacion.metricas import CRITERIO
    from ipsis.ingesta.parsear import parsear_documento
    from ipsis.modelos.catalogo import obtener
    from ipsis.modelos.descarga import descargar as bajar, ruta_local

    bancos = [(p.resolve(), cargar_banco(p)) for p in manifiestos]
    if len({b.manifiesto.dataset_id for _, b in bancos}) != len(bancos):
        raise ValueError("No se permiten bancos con dataset_id duplicado")
    for p, banco in bancos:
        textos = {a.doc_id: parsear_documento(str(p.parent / banco.manifiesto.corpus.directorio / a.ruta),
                  doc_id=a.doc_id, doc_titulo=a.doc_id, version="1").texto_completo for a in banco.manifiesto.corpus.archivos}
        validar_evidencias_contra_corpus(banco, textos)
    trabajos = [(p, p, None) for p in perfiles] + [("medium+"+v, "medium", ajustes_variante(v)) for v in variantes]
    import onnxruntime

    reporte = {"schema_version": 2, "criterio": CRITERIO,
        "fecha_utc": datetime.now(timezone.utc).isoformat(),
        "trabajos_esperados": len(trabajos) * len(bancos),
        "hardware": {"sistema": platform.system(), "maquina": platform.machine(), "cpu": platform.processor(),
                     "hilos": os.environ.get("IPSIS_ONNX_THREADS", "2"), "onnxruntime": onnxruntime.__version__},
        "fuentes_sha256": {str(p.relative_to(RAIZ)): hashlib.sha256(p.read_bytes()).hexdigest()
                           for p in sorted((RAIZ / "ipsis").rglob("*"))
                           if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"},
        "resultados": [], "fallos": []}
    salida.mkdir(parents=True, exist_ok=True)
    for nombre, perfil, ajustes in trabajos:
        efectivo = perfil_efectivo(perfil, ajustes)
        try:
            for id_hf in efectivo.modelos.model_dump().values():
                if id_hf:
                    bajar(obtener(id_hf)) if descargar else ruta_local(obtener(id_hf))
        except Exception as exc:
            reporte["fallos"].append(f"{nombre}: modelos no disponibles: {exc}")
            print(reporte["fallos"][-1], flush=True)
            continue
        for manifiesto, banco in bancos:
            print(f"Midiendo {nombre} / {banco.manifiesto.dataset_id} ({len(banco.casos)} casos)...", flush=True)
            inicio = time.perf_counter()
            try:
                artefacto, indexado = _evaluar_en_proyecto(perfil, manifiesto, banco, main, ajustes)
                artefacto = artefacto.model_copy(update={"backend": nombre})
                ruta = salida / f"{nombre.replace('+', '-')}-{banco.manifiesto.dataset_id}.json"
                ruta.write_text(artefacto.model_dump_json(indent=2)+"\n", encoding="utf-8")
                lugares = artefacto.reporte.lugares
                fila = {"nombre": nombre, "dataset_id": banco.manifiesto.dataset_id,
                    "dataset_sha256": artefacto.dataset_sha256, "configuracion_sha256": artefacto.configuracion_sha256,
                    "modelos": {rol: obtener(m).model_dump(mode="json") for rol, m in efectivo.modelos.model_dump().items() if m},
                    "perfil_resuelto": efectivo.model_dump(mode="json"),
                    "presupuesto_p95_ms": efectivo.presupuesto_p95_ms,
                    "latencia": latencia_de(artefacto.observaciones).model_dump(), "indexado_s": round(indexado, 2),
                    "lugares": lugares.model_dump(), "artefacto": ruta.name}
                reporte["resultados"].append(fila)
                c = lugares.total
                print(f"  Fuente correcta primera {c.primera}/{c.n}; entre las primeras {c.entre_primeras}/{c.n}; "
                      f"p95 {fila['latencia']['p95']} ms; total {time.perf_counter()-inicio:.1f} s", flush=True)
            except Exception as exc:
                reporte["fallos"].append(f"{nombre} / {banco.manifiesto.dataset_id}: {type(exc).__name__}: {exc}")
                print(reporte["fallos"][-1], flush=True)
            finally:
                gc.collect()
            (salida / "general.json").write_text(json.dumps(reporte, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    return reporte


def cli(argv=None):
    from ipsis.configuracion.variantes_modelos import VARIANTES_MODELOS

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profiles", default="light,medium")
    p.add_argument("--variants", default="", help="all o nombres de variantes separados por coma")
    p.add_argument("--qualities", default="bueno,medio,malo", help="bueno,medio,malo; none para medir solo --extra-bank")
    p.add_argument("--extra-bank", type=Path, action="append", default=[])
    p.add_argument("--output", type=Path, default=RAIZ / ".cache/regresion-general")
    p.add_argument("--baseline", type=Path, help="Reporte anterior (general.json) con el que comparar")
    p.add_argument("--strict", action="store_true", help="Exigir el presupuesto de latencia de cada perfil")
    p.add_argument("--download", action="store_true", help="Descargar los modelos requeridos antes de medir")
    args = p.parse_args(argv)
    perfiles = [x for x in args.profiles.split(",") if x]
    variantes = list(VARIANTES_MODELOS) if args.variants == "all" else [x for x in args.variants.split(",") if x]
    calidades = [] if args.qualities == "none" else [x for x in args.qualities.split(",") if x]
    if (not perfiles and not variantes) or set(perfiles)-{"light", "medium"} or set(variantes)-set(VARIANTES_MODELOS):
        p.error("Perfil o variante inválidos")
    if set(calidades)-{"bueno", "medio", "malo"} or (not calidades and not args.extra_bank):
        p.error("Calidades permitidas: bueno,medio,malo; none requiere --extra-bank")
    if any(len(xs) != len(set(xs)) for xs in (perfiles, variantes, calidades)):
        p.error("No se permiten selecciones duplicadas")
    if args.baseline and not args.baseline.is_file():
        p.error(f"No existe {args.baseline}")
    referencia = json.loads(args.baseline.read_text(encoding="utf-8")) if args.baseline else None
    os.environ.setdefault("IPSIS_ONNX_THREADS", "2")
    manifiestos = [BANCO / c / "manifiesto.json" for c in calidades] + args.extra_bank
    salida = args.output.resolve()
    reporte = ejecutar(perfiles, variantes, manifiestos, salida, args.download)
    if referencia:
        reporte["fallos"] += comparar(reporte, referencia)
    if args.strict:
        for r in reporte["resultados"]:
            if r["latencia"]["p95"] > r["presupuesto_p95_ms"]:
                reporte["fallos"].append(f"{r['nombre']} / {r['dataset_id']}: incumple modo estricto")
    reporte["modo"] = "regresion" if referencia else "exploratorio"
    for extension, contenido in (("json", json.dumps(reporte, ensure_ascii=False, indent=2)+"\n"), ("md", markdown(reporte))):
        (salida / f"general.{extension}").write_text(contenido, encoding="utf-8")
    print(f"Reporte: {salida / 'general.md'}; fallos: {len(reporte['fallos'])}", flush=True)
    return int(bool(reporte["fallos"]))


if __name__ == "__main__":
    raise SystemExit(cli())
