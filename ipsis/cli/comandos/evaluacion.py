"""Grupo evaluación: evaluar, comparar y benchmark."""
from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from pathlib import Path

from ipsis.aplicacion.benchmark import benchmark_perfiles
from ipsis.aplicacion.evaluacion import (
    comparar_reportes,
    ejecutar_benchmark,
    evaluar_backend_activo,
    medir_latencia,
)
from ipsis.cli.base import Comando
from ipsis.recursos.mensajes import t

MANIFIESTO_GOLDEN = "golden/bank/manifest.json"
SALIDA_BENCHMARK = "reports/benchmark"


MAXIMO_CASOS = 10  # preguntas que se listan; las demás quedan en el reporte JSON


def _de(valor: int, total: int) -> str:
    return t("evaluate.ratio", value=valor, total=total, rate=100 * valor / total) if total else t("cli.none")


class ComandoEvaluar(Comando):
    nombre = "evaluate"
    ayuda = "evaluate.help"

    def registrar(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--bank", dest="banco", default=MANIFIESTO_GOLDEN, help=t("evaluate.opt_bank"))
        parser.add_argument("--output", dest="salida", default=None, help=t("evaluate.opt_output"))

    def ejecutar(self, args: argparse.Namespace) -> int:
        ruta = Path(args.banco)
        if not ruta.exists():
            print(t("evaluate.no_golden"))
            print(t("evaluate.start"))
            print(t("evaluate.see_docs"))
            return 0

        print(t("evaluate.running", path=ruta))
        try:
            artefacto = evaluar_backend_activo(str(ruta))
        except Exception as e:  # noqa: BLE001 -- CLI convierte el fallo en mensaje
            print(t("evaluate.failed", error=e))
            return 1
        r = artefacto.reporte
        self._mostrar(r.lugares, r.n_casos)
        print(t("evaluate.latency", mean=r.latencia_media_ms, p95=r.latencia_p95_ms))
        if args.salida:
            salida = Path(args.salida)
            salida.parent.mkdir(parents=True, exist_ok=True)
            salida.write_text(artefacto.model_dump_json(indent=2), encoding="utf-8")
            print(t("evaluate.written", path=salida))
        if r.fuentes_no_literales:
            print(t("evaluate.not_literal", n=r.fuentes_no_literales))
            return 1
        return 0

    @staticmethod
    def _mostrar(lugares, n_casos: int) -> None:
        total = lugares.total
        if not total.n:
            print(t("evaluate.nothing_to_measure", total=n_casos))
            return
        print(t("evaluate.all_answerable" if total.n == n_casos else "evaluate.answerable", n=total.n, total=n_casos))
        print()
        print(t("evaluate.first", ratio=_de(total.primera, total.n)))
        print(t("evaluate.among_first", k=lugares.primeras, ratio=_de(total.entre_primeras, total.n)))
        for categoria, resumen in lugares.por_categoria.items():
            print(t(f"evaluate.type_{categoria}", first=_de(resumen.primera, resumen.n), k=lugares.primeras,
                    among=_de(resumen.entre_primeras, resumen.n)))
        print()
        fuera = sorted((f for f in lugares.casos if f.respondible and f.lugar != 1),
                       key=lambda f: -(f.lugar or 1_000))
        if not fuera:
            return
        print(t("evaluate.not_first", n=len(fuera)))
        for fila in fuera[:MAXIMO_CASOS]:
            print(t("evaluate.case_place" if fila.lugar else "evaluate.case_absent", place=fila.lugar,
                    question=fila.pregunta))
        if len(fuera) > MAXIMO_CASOS:
            print(t("evaluate.more_cases", n=len(fuera) - MAXIMO_CASOS))
        print()


class ComandoComparar(Comando):
    nombre = "compare"
    ayuda = "compare.help"

    def registrar(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("artefactos", metavar="reports", nargs="+", help=t("compare.arg_reports"))
        parser.add_argument("--output", dest="salida", default="reports/comparison.json",
                            help=t("compare.opt_output"))

    def ejecutar(self, args: argparse.Namespace) -> int:
        try:
            informe, salida = comparar_reportes(args.artefactos, args.salida)
        except Exception as e:  # noqa: BLE001
            print(t("compare.failed", error=e))
            return 1
        print(t("compare.dataset", id=informe.dataset_id, version=informe.dataset_version,
                n=informe.filas[0].lugares.n))
        for fila in informe.filas:
            print(t("compare.row", backend=fila.backend, first=_de(fila.lugares.primera, fila.lugares.n),
                    k=informe.primeras, among=_de(fila.lugares.entre_primeras, fila.lugares.n),
                    p95=fila.latencia_p95_ms))
        print(t("compare.written", path=salida))
        return 0


class ComandoBenchmark(Comando):
    """Tres modos: perfiles (``--profiles``), solo latencia o modos de recuperación.
    Los modos que crean proyectos temporales reciben ``main`` para ejecutar comandos."""

    nombre = "benchmark"
    ayuda = "benchmark.help"

    def __init__(self, ejecutar_cli: Callable[[list[str]], int]) -> None:
        self.ejecutar_cli = ejecutar_cli

    def registrar(self, parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--bank", dest="banco", required=True, action="append", help=t("benchmark.opt_bank"))
        parser.add_argument("--latency-only", dest="solo_latencia", action="store_true",
                            help=t("benchmark.opt_latency_only"))
        parser.add_argument("--profiles", dest="perfiles", default=None, help=t("benchmark.opt_profiles"))
        parser.add_argument("--repetitions", dest="repeticiones", type=int, default=20,
                            help=t("benchmark.opt_repetitions"))
        parser.add_argument("--output", dest="salida", default=None, help=t("benchmark.opt_output"))

    def ejecutar(self, args: argparse.Namespace) -> int:
        if args.perfiles and not args.solo_latencia:
            return self._perfiles(args)
        if args.solo_latencia:
            return self._solo_latencia(args)
        try:
            ruta = ejecutar_benchmark(args.banco[0], args.salida or SALIDA_BENCHMARK, self.ejecutar_cli)
        except Exception as e:  # noqa: BLE001
            print(t("benchmark.failed", error=e))
            return 1
        print(t("benchmark.written", path=ruta))
        print(t("benchmark.no_decisions"))
        return 0

    def _perfiles(self, args: argparse.Namespace) -> int:
        perfiles = [p.strip() for p in args.perfiles.split(",") if p.strip()]
        try:
            reporte, ruta_json, ruta_md, salida, codigo = benchmark_perfiles(
                args.banco, perfiles, self.ejecutar_cli, args.salida)
        except (ValueError, RuntimeError) as e:
            print(t("benchmark.failed", error=e))
            return 1
        print(reporte.nota)
        for p in reporte.perfiles:
            total = p.lugares.total
            marca = t("benchmark.within" if p.cumple_presupuesto else "benchmark.over")
            print(t("benchmark.profile_row", name=p.nombre, first=_de(total.primera, total.n), k=p.lugares.primeras,
                    among=_de(total.entre_primeras, total.n), p50=p.latencia.p50, p95=p.latencia.p95,
                    budget=p.presupuesto_p95_ms, mark=marca))
        print(t("benchmark.reports", md=ruta_md, json=ruta_json, folder=salida))
        return codigo

    def _solo_latencia(self, args: argparse.Namespace) -> int:
        perfiles = [p.strip() for p in (args.perfiles or "light,medium").split(",") if p.strip()]
        informe = medir_latencia(args.banco[0], perfiles, self.ejecutar_cli, repeticiones=args.repeticiones)
        salida = Path(args.salida or SALIDA_BENCHMARK)
        salida.mkdir(parents=True, exist_ok=True)
        (salida / "latency.json").write_text(json.dumps(informe, indent=2, ensure_ascii=False), encoding="utf-8")
        for perfil, datos in informe["perfiles"].items():
            marca = t("benchmark.ok" if datos["cumple_presupuesto"] else "benchmark.over_short")
            print(t("benchmark.latency_row", profile=perfil, p50=datos["total"]["p50"], p95=datos["total"]["p95"],
                    budget=datos["presupuesto_p95_ms"], mark=marca))
            for etapa, valores in datos["etapas"].items():
                print(t("benchmark.stage_row", stage=etapa, p50=valores["p50"], p95=valores["p95"]))
        return 0 if all(d["cumple_presupuesto"] for d in informe["perfiles"].values()) else 1


__all__ = ["ComandoBenchmark", "ComandoComparar", "ComandoEvaluar"]
