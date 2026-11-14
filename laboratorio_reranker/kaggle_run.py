"""Una sola orden para correr el experimento 3 en Kaggle y dejar las métricas en un zip.

Pegar en una celda de un notebook con GPU T4 x2, internet y el dataset congelado como entrada (``kaggle.md``):

    !git clone -b lab061126 --depth 1 https://github.com/ClaudioH19/ipsis.git /kaggle/working/ipsis
    !python /kaggle/working/ipsis/laboratorio_reranker/kaggle_run.py --etapas techo

Etapas (``--etapas``, separadas por coma, o ``todo``):

- ``techo``: puntúa el **desarrollo** con cada maestro y decide la puerta 2 (¿hay margen que aprender?);
- ``maestro``: puntúa ``entrenamiento.jsonl`` con el maestro elegido;
- ``entrenar``: los brazos (control, filtrado y destilado), repartidos entre las GPU;
- ``evaluar``: el base y cada brazo en desarrollo, pareado por pregunta;
- ``exportar``: ONNX int8 del mejor brazo, solo si gana al base en desarrollo.

Cada etapa se salta si su salida ya existe, y si una falla, el resto sigue cuando puede. Al terminar (bien o mal)
queda ``<salida>/metricas-ipsis.zip`` con resúmenes, puntajes por caso, curvas, logs y el entorno; sin textos ni
modelos. La prueba (``*-test``) nunca se lee aquí: se mide una vez, al final, en el PC (``conjunto.py evaluar``).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import traceback
import zipfile
from datetime import datetime
from pathlib import Path

AQUI = Path(__file__).resolve().parent
REPO = AQUI.parent
PY = sys.executable
DEPENDENCIAS = ["peft==0.21.2", "transformers==4.57.6", "onnx==1.23.2", "onnxruntime==1.31.0"]
DESARROLLO = ["nomiracl-dev.jsonl", "nomiracl-dev-informal.jsonl", "sqac-dev.jsonl"]
# La puerta 2 se decide en el registro que importa al producto: NoMIRACL formal e informal (jueces humanos).
ARCHIVOS_PUERTA = ["nomiracl-dev", "nomiracl-dev-informal"]
PUERTA_PUNTOS, PUERTA_P = 0.02, 0.05
ETAPAS = ["techo", "maestro", "entrenar", "evaluar", "exportar"]
COMUN = "--metodo lora --lr 5e-5 --epocas 1 --semilla 13 --acumulacion 16 --no-checkpointing --evaluar-cada 80 --n-desarrollo 0"
# Un factor por brazo: el control repite la mejor configuración anterior; «filtrado» solo limpia las etiquetas con el
# maestro; «destilado» además imita su distribución.
BRAZOS = {
    "control": "",
    "filtrado": "--maestro {maestro}",
    "destilado": "--maestro {maestro} --destilacion 0.5 --temperatura 2",
}


def log(texto: str) -> None:
    print(f"[{datetime.now():%H:%M:%S}] {texto}", flush=True)


def gpus() -> int:
    try:
        salida = subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True, check=True).stdout
        return sum(1 for linea in salida.splitlines() if linea.startswith("GPU "))
    except (OSError, subprocess.CalledProcessError):
        return 0


def sha_lf(ruta: Path) -> str:
    return hashlib.sha256(ruta.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def mcnemar(ganados: int, perdidos: int) -> float:
    import math

    n = ganados + perdidos
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(ganados, perdidos) + 1)) / 2 ** n)


class Corrida:
    def __init__(self, args):
        self.args = args
        self.salida = Path(args.salida)
        self.res = self.salida / "resultados"
        self.logs = self.res / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.n_gpu = 0 if args.cpu else gpus()
        self.estado_ruta = self.res / "estado.json"
        self.estado = json.loads(self.estado_ruta.read_text(encoding="utf-8")) if self.estado_ruta.exists() else {}
        self.datos = self.buscar_datos()

    # -- datos ----------------------------------------------------------------
    def buscar_datos(self) -> Path:
        if self.args.datos:
            return Path(self.args.datos)
        candidatos = [p.parent for p in Path("/kaggle/input").rglob("manifiesto.json")
                      if (p.parent / "entrenamiento.jsonl").exists()]
        if not candidatos:
            raise SystemExit("No encuentro el conjunto congelado: agrega el dataset al notebook (Add Input) o pasa --datos. "
                             "Debe traer manifiesto.json, entrenamiento.jsonl y los archivos de desarrollo.")
        return candidatos[0]

    def dev(self) -> list[Path]:
        return [self.datos / n for n in DESARROLLO if (self.datos / n).exists()]

    def verificar_datos(self) -> dict:
        manifiesto = json.loads((self.datos / "manifiesto.json").read_text(encoding="utf-8"))
        informe = {"carpeta": str(self.datos), "archivos": {}}
        for nombre in ["entrenamiento.jsonl", *DESARROLLO]:
            ruta = self.datos / nombre
            if not ruta.exists():
                informe["archivos"][nombre] = "FALTA"
                continue
            esperado = manifiesto.get("archivos", {}).get(nombre, {}).get("sha256")
            informe["archivos"][nombre] = "OK" if esperado == sha_lf(ruta) else "DISTINTO del manifiesto"
        prueba = sorted(p.name for p in self.datos.glob("*test*"))
        if prueba:
            informe["aviso"] = f"el dataset trae archivos de prueba ({prueba}); este script no los lee"
        log(f"datos: {json.dumps(informe, ensure_ascii=False)}")
        malos = {k: v for k, v in informe["archivos"].items() if v != "OK"}
        if "entrenamiento.jsonl" in malos or not self.dev():
            raise SystemExit(f"El conjunto no coincide con el congelado: {malos}")
        if malos and not self.args.humo:
            log(f"AVISO: {malos}. Se sigue con los archivos de desarrollo que sí están.")
        return informe

    # -- procesos ---------------------------------------------------------------
    def lanzar(self, nombre: str, orden: list[str], gpu: int | None = None) -> subprocess.Popen:
        entorno = dict(os.environ, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8", TOKENIZERS_PARALLELISM="false")
        if gpu is not None:
            entorno["CUDA_VISIBLE_DEVICES"] = str(gpu)
        archivo = (self.logs / f"{nombre}.txt").open("a", encoding="utf-8")
        archivo.write(f"\n$ {' '.join(orden)}\n")
        archivo.flush()
        return subprocess.Popen(orden, stdout=archivo, stderr=subprocess.STDOUT, cwd=REPO, env=entorno)

    def esperar(self, procesos: dict[str, subprocess.Popen]) -> dict[str, int]:
        """Espera mostrando cada minuto la última línea de cada log, para ver el avance sin abrir archivos."""
        codigos, ultimo = {}, 0.0
        while len(codigos) < len(procesos):
            for nombre, p in procesos.items():
                if nombre not in codigos and p.poll() is not None:
                    codigos[nombre] = p.returncode
                    log(f"{nombre}: terminó con código {p.returncode}")
            if time.time() - ultimo > 60:
                ultimo = time.time()
                for nombre in procesos:
                    if nombre not in codigos:
                        log(f"  {nombre}: {self.cola(nombre)}")
            time.sleep(2)
        return codigos

    def cola(self, nombre: str, lineas: int = 1) -> str:
        ruta = self.logs / f"{nombre}.txt"
        if not ruta.exists():
            return ""
        texto = ruta.read_text(encoding="utf-8", errors="replace").strip().splitlines()
        return " | ".join(t.strip() for t in texto[-lineas:])

    def en_paralelo(self, trabajos: list[tuple[str, list[str]]]) -> dict[str, int]:
        """Una cola de trabajos sobre las GPU disponibles (o uno a la vez en CPU)."""
        libres = list(range(self.n_gpu)) or [None]
        pendientes, activos, codigos, ultimo = list(trabajos), {}, {}, time.time()
        while pendientes or activos:
            while pendientes and libres:
                nombre, orden = pendientes.pop(0)
                gpu = libres.pop(0)
                activos[nombre] = (self.lanzar(nombre, orden, gpu), gpu)
                log(f"{nombre}: lanzado" + (f" en la GPU {gpu}" if gpu is not None else " en CPU"))
            for nombre, (proceso, gpu) in list(activos.items()):
                if proceso.poll() is not None:
                    codigos[nombre] = proceso.returncode
                    libres.append(gpu)
                    del activos[nombre]
                    log(f"{nombre}: terminó con código {proceso.returncode}")
            if time.time() - ultimo > 60:
                ultimo = time.time()
                for nombre in activos:
                    log(f"  {nombre}: {self.cola(nombre)}")
            time.sleep(2)
        return codigos

    def marcar(self, etapa: str, estado: str, **detalle) -> None:
        self.estado[etapa] = {"estado": estado, "hora": datetime.now().isoformat(timespec="seconds"), **detalle}
        self.estado_ruta.write_text(json.dumps(self.estado, ensure_ascii=False, indent=2), encoding="utf-8")
        log(f"== {etapa}: {estado} {json.dumps(detalle, ensure_ascii=False) if detalle else ''}")

    # -- etapa: techo -----------------------------------------------------------
    def puntuar_con(self, alias: str, archivos: list[Path], max_preguntas: int) -> bool:
        partes = max(1, self.n_gpu)
        base = [PY, str(AQUI / "maestro.py")]
        comun = ["--maestro", alias, "--archivos", *map(str, archivos), "--salida", str(self.res / "maestro")]
        extra = ["--max-preguntas", str(max_preguntas)] + (["--dispositivo", "cpu"] if self.args.cpu else [])
        procesos = {f"maestro-{alias}-{i}": self.lanzar(f"maestro-{alias}-{i}", [*base, "puntuar", *comun, *extra,
                                                                               "--parte", f"{i}/{partes}"],
                                                       i if self.n_gpu else None) for i in range(partes)}
        codigos = self.esperar(procesos)
        if any(codigos.values()):
            log(f"{alias}: falló ({self.cola(next(n for n, c in codigos.items() if c), 3)})")
            return False
        return subprocess.run([*base, "resumir", *comun], cwd=REPO, capture_output=True, text=True).returncode == 0

    def techo(self) -> None:
        maximo = 3 if self.args.humo else self.args.max_preguntas_techo
        por_maestro, fallidos = {}, []
        for alias in self.args.maestros.split(","):
            if self.puntuar_con(alias, self.dev(), maximo):
                por_maestro[alias] = json.loads((self.res / "maestro" / alias / "resumen.json").read_text(encoding="utf-8"))
            else:
                fallidos.append(alias)
        puerta = self.decidir_puerta(por_maestro)
        (self.res / "techo.json").write_text(json.dumps({"puerta": puerta, "maestros": por_maestro, "fallidos": fallidos},
                                                        ensure_ascii=False, indent=2), encoding="utf-8")
        if not por_maestro:
            raise RuntimeError(f"ningún maestro terminó: {fallidos}")
        self.marcar("techo", "ok", puerta=puerta, fallidos=fallidos)

    def decidir_puerta(self, por_maestro: dict) -> dict:
        """Puerta 2, fijada antes de correr: el mejor maestro gana al base en hit@1 sobre NoMIRACL de desarrollo
        (formal + informal) por al menos 2 puntos netos y con McNemar p < 0,05."""
        filas = {}
        for alias, resumen in por_maestro.items():
            partes = [resumen["archivos"][a] for a in ARCHIVOS_PUERTA if a in resumen["archivos"] and "base" in resumen["archivos"][a]]
            if not partes:
                continue
            n = sum(p["maestro"]["n"] for p in partes)
            gan, per = sum(p["hit@1_ganados"] for p in partes), sum(p["hit@1_perdidos"] for p in partes)
            filas[alias] = {"n": n, "hit@1_maestro": round(sum(p["maestro"]["hit@1"] * p["maestro"]["n"] for p in partes) / n, 4),
                            "hit@1_base": round(sum(p["base"]["hit@1"] * p["base"]["n"] for p in partes) / n, 4),
                            "ganados": gan, "perdidos": per, "neto_puntos": round((gan - per) / n, 4),
                            "mcnemar_p": round(mcnemar(gan, per), 4)}
        if not filas:
            return {"pasa": False, "motivo": "sin maestros medidos"}
        mejor = max(filas, key=lambda a: filas[a]["neto_puntos"])
        pasa = filas[mejor]["neto_puntos"] >= PUERTA_PUNTOS and filas[mejor]["mcnemar_p"] < PUERTA_P
        return {"pasa": pasa, "mejor": mejor, "criterio": f"neto >= {PUERTA_PUNTOS} y p < {PUERTA_P} en {ARCHIVOS_PUERTA}",
                "por_maestro": filas}

    # -- etapa: maestro ---------------------------------------------------------
    def maestro_elegido(self) -> str:
        if self.args.maestro_entrenamiento:
            return self.args.maestro_entrenamiento
        ruta = self.res / "techo.json"
        if not ruta.exists():
            raise RuntimeError("falta techo.json: corre la etapa techo o pasa --maestro-entrenamiento")
        puerta = json.loads(ruta.read_text(encoding="utf-8"))["puerta"]
        if not puerta.get("pasa") and not self.args.forzar:
            raise RuntimeError(f"la puerta 2 no pasó ({puerta}): no se entrena. Para seguir igual, --forzar")
        return puerta["mejor"]

    def maestro(self) -> None:
        alias = self.maestro_elegido()
        if not self.puntuar_con(alias, [self.datos / "entrenamiento.jsonl"], 6 if self.args.humo else self.args.max_grupos_maestro):
            raise RuntimeError(f"{alias} no terminó de puntuar el entrenamiento")
        resumen = json.loads((self.res / "maestro" / alias / "resumen.json").read_text(encoding="utf-8"))
        self.marcar("maestro", "ok", maestro=alias, entrenamiento=resumen["archivos"].get("entrenamiento", {}).get("todos"))

    # -- etapa: entrenar --------------------------------------------------------
    def carpeta_de(self, brazo: str) -> Path | None:
        hechas = sorted(p.parent for p in (REPO / ".cache" / "laboratorio-reranker").glob(f"*-e4-afinado-{brazo}-*/run.json"))
        return hechas[-1] if hechas else None

    def entrenar(self) -> None:
        brazos = self.args.brazos.split(",")
        con_maestro = [b for b in brazos if "{maestro}" in BRAZOS[b]]
        alias = self.maestro_elegido() if con_maestro else None
        puntajes = self.res / "maestro" / str(alias) / "entrenamiento.jsonl"
        if con_maestro and not puntajes.exists():
            raise RuntimeError(f"faltan los puntajes de {alias} sobre el entrenamiento: corre la etapa maestro")
        comun = COMUN.split()
        if self.args.humo:
            comun = ("--metodo lora --lr 5e-5 --epocas 1 --semilla 13 --acumulacion 2 --no-checkpointing --evaluar-cada 2 "
                     "--n-desarrollo 2 --max-grupos 4 --dispositivo cpu").split()
        elif self.args.cpu:
            comun += ["--dispositivo", "cpu"]
        trabajos = []
        for brazo in brazos:
            if self.carpeta_de(brazo):
                log(f"{brazo}: ya entrenado, se salta")
                continue
            orden = [PY, str(AQUI / "afinar.py"), "entrenar", *comun, "--nombre", brazo, "--grupos-por-pasada",
                     str(self.args.grupos_por_pasada), "--grupos", str(self.datos / "entrenamiento.jsonl"),
                     "--desarrollo", *map(str, self.dev()), *BRAZOS[brazo].format(maestro=puntajes).split()]
            trabajos.append((f"entrenar-{brazo}", orden))
        codigos = self.en_paralelo(trabajos)
        resumen = {}
        for brazo in brazos:
            carpeta = self.carpeta_de(brazo)
            if carpeta:
                shutil.copy(carpeta / "run.json", self.res / f"run-{brazo}.json")
                resumen[brazo] = json.loads((carpeta / "run.json").read_text(encoding="utf-8"))["resumen"].get("mejor")
        fallidos = [n for n, c in codigos.items() if c]
        if not resumen:
            raise RuntimeError(f"ningún brazo terminó: {fallidos}")
        self.marcar("entrenar", "ok" if not fallidos else "parcial", mejor_por_brazo=resumen, fallidos=fallidos)

    # -- etapa: evaluar ---------------------------------------------------------
    def evaluar(self) -> None:
        copias = [str(c) for b in self.args.brazos.split(",") if (c := self.carpeta_de(b)) and (c / "copia").is_dir()]
        if not copias:
            raise RuntimeError("no hay copias entrenadas que evaluar")
        orden = [PY, str(AQUI / "afinar.py"), "evaluar-dev", "--copia", *copias, "--desarrollo", *map(str, self.dev()),
                 "--salida", str(self.res / "evaluar-dev.json")]
        if self.args.humo:
            orden += ["--max-preguntas", "2"]
        if self.esperar({"evaluar-dev": self.lanzar("evaluar-dev", orden, 0 if self.n_gpu else None)})["evaluar-dev"]:
            raise RuntimeError(f"evaluar-dev falló: {self.cola('evaluar-dev', 3)}")
        informe = json.loads((self.res / "evaluar-dev.json").read_text(encoding="utf-8"))["resultados"]
        self.marcar("evaluar", "ok", resultados=informe)

    # -- etapa: exportar --------------------------------------------------------
    def mejor_brazo(self) -> str | None:
        """El brazo con más hit@1 neto frente al base en todo el desarrollo; ninguno si no gana más de lo que pierde."""
        ruta = self.res / "evaluar-dev.json"
        if not ruta.exists():
            return None
        netos = {}
        for nombre, archivos in json.loads(ruta.read_text(encoding="utf-8"))["resultados"].items():
            if nombre != "base":
                netos[nombre] = sum(f["hit@1_ganados"] - f["hit@1_perdidos"] for f in archivos.values())
        mejor = max(netos, key=netos.get, default=None)
        return mejor if mejor and netos[mejor] > 0 else None

    def exportar(self) -> None:
        if self.args.exportar == "ninguno":
            return self.marcar("exportar", "omitida", motivo="--exportar ninguno")
        elegido = self.mejor_brazo() if self.args.exportar == "mejor" else None
        carpetas = {b: self.carpeta_de(b) for b in self.args.brazos.split(",")}
        if self.args.exportar == "mejor":
            carpetas = {b: c for b, c in carpetas.items() if c and elegido and c.name == elegido}
            if not carpetas:
                return self.marcar("exportar", "omitida", motivo="ningún brazo gana al base en desarrollo")
        exportados = {}
        for brazo, carpeta in carpetas.items():
            if not carpeta or not (carpeta / "copia").is_dir():
                continue
            orden = [PY, str(AQUI / "afinar.py"), "exportar", str(carpeta), "--paridad", str(self.dev()[0]), "--n-paridad", "50"]
            if self.esperar({f"exportar-{brazo}": self.lanzar(f"exportar-{brazo}", orden)})[f"exportar-{brazo}"]:
                continue
            destino = self.salida / "modelos" / brazo
            (destino / "onnx").mkdir(parents=True, exist_ok=True)
            shutil.copy(carpeta / "onnx" / "onnx" / "model_int8.onnx", destino / "onnx")
            for archivo in ("tokenizer.json", "config.json", "exportacion.json"):
                shutil.copy(carpeta / "onnx" / archivo, destino)
            shutil.copy(carpeta / "run.json", destino)
            shutil.copy(carpeta / "onnx" / "exportacion.json", self.res / f"exportacion-{brazo}.json")
            shutil.rmtree(carpeta / "onnx")
            exportados[brazo] = str(destino)
        self.marcar("exportar", "ok" if exportados else "error", modelos=exportados)

    # -- cierre -----------------------------------------------------------------
    def entorno(self) -> None:
        def orden(*o):
            try:
                return subprocess.run(o, capture_output=True, text=True, cwd=REPO).stdout.strip()
            except OSError:
                return ""

        datos = {"fecha": datetime.now().isoformat(timespec="seconds"), "commit": orden("git", "rev-parse", "HEAD"),
                 "python": platform.python_version(), "sistema": platform.platform(), "gpus": orden("nvidia-smi", "-L"),
                 "argumentos": {k: v for k, v in vars(self.args).items()}, "paquetes": orden(PY, "-m", "pip", "freeze")}
        (self.res / "entorno.json").write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")

    def empaquetar(self) -> Path:
        self.entorno()
        destino = self.salida / "metricas-ipsis.zip"
        with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
            for ruta in sorted(self.res.rglob("*")):
                if ruta.is_file():
                    z.write(ruta, ruta.relative_to(self.salida))
        log(f"métricas: {destino} ({destino.stat().st_size / 1e6:.1f} MB)")
        return destino

    def limpiar_modelos(self) -> None:
        """Las copias en PyTorch pesan 2,3 GB cada una: fuera, salvo que se pidan."""
        if self.args.conservar_copias or self.args.humo:
            return
        for brazo in self.args.brazos.split(","):
            carpeta = self.carpeta_de(brazo)
            if carpeta and (carpeta / "copia").is_dir():
                shutil.rmtree(carpeta / "copia")


def reusar_previos(corrida: Corrida) -> None:
    """Resultados de una sesión anterior agregados como entrada del notebook (su ``resultados/`` o el zip extraído):
    se copian sin pisar nada, para no volver a puntuar con el maestro."""
    for estado in Path("/kaggle/input").rglob("resultados/estado.json") if Path("/kaggle/input").is_dir() else []:
        for ruta in estado.parent.rglob("*"):
            destino = corrida.res / ruta.relative_to(estado.parent)
            if ruta.is_file() and not destino.exists() and ruta.name != "estado.json":
                destino.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy(ruta, destino)
        log(f"resultados previos reutilizados desde {estado.parent}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--etapas", default="techo", help=f"{', '.join(ETAPAS)} separadas por coma, o 'todo'")
    parser.add_argument("--datos", default=None, help="carpeta del conjunto congelado (por defecto se busca en /kaggle/input)")
    parser.add_argument("--salida", default="/kaggle/working" if Path("/kaggle/working").is_dir() else str(REPO / ".cache" / "laboratorio-reranker" / "kaggle"))
    parser.add_argument("--maestros", default="qwen3-4b,bge-gemma,qwen3-0.6b", help="maestros de la etapa techo, en orden")
    parser.add_argument("--max-preguntas-techo", type=int, default=700, help="preguntas por archivo de desarrollo (0 = todas)")
    parser.add_argument("--maestro-entrenamiento", default=None, help="por defecto, el mejor de techo.json si pasa la puerta")
    parser.add_argument("--max-grupos-maestro", type=int, default=0, help="grupos de entrenamiento a puntuar (0 = todos)")
    parser.add_argument("--brazos", default="control,filtrado,destilado", help=f"de {', '.join(BRAZOS)}")
    parser.add_argument("--grupos-por-pasada", type=int, default=1)
    parser.add_argument("--exportar", choices=["mejor", "todos", "ninguno"], default="mejor")
    parser.add_argument("--forzar", action="store_true", help="entrenar aunque la puerta 2 no pase")
    parser.add_argument("--conservar-copias", action="store_true", help="no borrar las copias PyTorch (2,3 GB por brazo)")
    parser.add_argument("--sin-instalar", action="store_true")
    parser.add_argument("--cpu", action="store_true", help="no usar GPU aunque exista")
    parser.add_argument("--humo", action="store_true", help="prueba mínima en CPU: 3 preguntas, 4 grupos")
    args = parser.parse_args()
    if args.humo:
        args.cpu = True
    etapas = ETAPAS if args.etapas == "todo" else args.etapas.split(",")
    desconocidas = [e for e in etapas if e not in ETAPAS] + [b for b in args.brazos.split(",") if b not in BRAZOS]
    if desconocidas:
        raise SystemExit(f"no existe: {desconocidas}")
    if not args.sin_instalar:
        log(f"instalando {DEPENDENCIAS}")
        subprocess.run([PY, "-m", "pip", "install", "-q", *DEPENDENCIAS], check=True)
    corrida = Corrida(args)
    log(f"GPU: {corrida.n_gpu}; datos: {corrida.datos}; salida: {corrida.salida}; etapas: {etapas}")
    try:
        (corrida.res / "datos.json").write_text(json.dumps(corrida.verificar_datos(), ensure_ascii=False, indent=2),
                                                encoding="utf-8")
        reusar_previos(corrida)
        for etapa in etapas:
            if corrida.estado.get(etapa, {}).get("estado") == "ok":
                log(f"== {etapa}: ya estaba hecha, se salta")
                continue
            inicio = time.time()
            try:
                getattr(corrida, etapa)()
                corrida.estado[etapa]["minutos"] = round((time.time() - inicio) / 60, 1)
            except Exception as error:  # una etapa caída no impide empaquetar lo que sí salió
                corrida.marcar(etapa, "error", detalle=str(error), traza=traceback.format_exc()[-1500:])
                if etapa in ("techo", "maestro", "entrenar"):
                    log("las etapas siguientes dependen de esta: se detiene aquí")
                    break
        if corrida.estado.get("evaluar", {}).get("estado") == "ok" and etapas[-1] in ("evaluar", "exportar"):
            corrida.limpiar_modelos()
    finally:
        corrida.estado_ruta.write_text(json.dumps(corrida.estado, ensure_ascii=False, indent=2), encoding="utf-8")
        zip_ruta = corrida.empaquetar()
    print("\n" + "=" * 78)
    for etapa, datos in corrida.estado.items():
        print(f"{etapa:9s} {datos['estado']:8s} {json.dumps({k: v for k, v in datos.items() if k not in ('estado', 'hora', 'traza')}, ensure_ascii=False)[:900]}")
    print(f"\nDescarga: {zip_ruta}")


if __name__ == "__main__":
    main()
