"""Maestros: puntúa los archivos congelados del conjunto v2 con un reranker más fuerte que bge-reranker-v2-m3.

Sirve para dos cosas del experimento 3 (``docs/plan/experimento-reranker.md``):

1. **Techo (puerta 2).** Sobre los archivos de *desarrollo*: ¿un modelo mayor ordena bien lo que bge ordena mal? Si el
   maestro falla en las mismas preguntas, el error es ruido de etiquetas y afinar no lo arregla.
2. **Etiquetas blandas (paso 4).** Sobre ``entrenamiento.jsonl``: los puntajes del maestro filtran negativas dudosas y
   dan la distribución que el alumno imita (``afinar.py entrenar --maestro``).

El maestro **nunca** decide una etiqueta de desarrollo ni de prueba, y este script se niega a leer archivos de prueba.
No importa ``ipsis`` ni ``comun``: en Kaggle basta ``transformers`` y ``torch``.

    python laboratorio_reranker/maestro.py puntuar --maestro qwen3-4b --archivos <nomiracl-dev.jsonl> ... --salida <dir>
    python laboratorio_reranker/maestro.py resumir --maestro qwen3-4b --archivos <los mismos> --salida <dir>

``puntuar`` se puede reanudar (salta las preguntas ya escritas) y partir entre GPU con ``--parte 0/2`` y ``--parte 1/2``.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import time
from pathlib import Path

# alias -> (familia, id de Hugging Face). ``cross``: clasificador de pares (como bge). ``qwen3`` y ``gemma``: modelo de
# lenguaje que responde sí o no; el puntaje sale del logit de esa respuesta.
MAESTROS = {
    # control: el propio base en la GPU, con la misma revisión fijada que ``comun.TORCH_REV``
    "bge-m3": ("cross", "BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"),
    "gte-base": ("cross", "Alibaba-NLP/gte-multilingual-reranker-base", None),
    "qwen3-0.6b": ("qwen3", "Qwen/Qwen3-Reranker-0.6B", None),
    "qwen3-4b": ("qwen3", "Qwen/Qwen3-Reranker-4B", None),
    "qwen3-8b": ("qwen3", "Qwen/Qwen3-Reranker-8B", None),
    "bge-gemma": ("gemma", "BAAI/bge-reranker-v2-gemma", None),
}
LOTE = {"bge-m3": 64, "gte-base": 64, "qwen3-0.6b": 32, "qwen3-4b": 8, "qwen3-8b": 4, "bge-gemma": 8}

QWEN_PREFIJO = ("<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the "
                "Instruct provided. Note that the answer can only be \"yes\" or \"no\".<|im_end|>\n<|im_start|>user\n")
QWEN_SUFIJO = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
QWEN_INSTRUCCION = "Given a web search query, retrieve relevant passages that answer the query"
GEMMA_INSTRUCCION = ("Given a query A and a passage B, determine whether the passage contains an answer to the query "
                     "by providing a prediction of either 'Yes' or 'No'.")


def _leer(ruta: Path) -> list[dict]:
    return [json.loads(linea) for linea in Path(ruta).read_text(encoding="utf-8").splitlines() if linea.strip()]


def _hash(texto: str) -> int:
    return int(hashlib.sha256(f"maestro:{texto}".encode()).hexdigest(), 16)


def cargar_items(ruta: Path) -> list[dict]:
    """Volcados de desarrollo (``{pregunta, pasajes}``) y grupos de entrenamiento (``{query, pos, neg}``) con una sola
    forma. En un grupo el positivo va primero y después **todas** sus negativas, en el orden del archivo."""
    if "test" in Path(ruta).name:
        raise SystemExit(f"{ruta}: los archivos de prueba no se puntúan con un maestro")
    items = []
    for f in _leer(ruta):
        if "pasajes" in f:
            items.append({"id": f["id"], "pregunta": f["pregunta"], "textos": [p["texto"] for p in f["pasajes"]],
                          "correctos": [bool(p["correcto"]) for p in f["pasajes"]],
                          "base": [p.get("base") for p in f["pasajes"]], "registro": f.get("registro", "formal"),
                          "fuente": f.get("fuente", ""), "clase": "volcado"})
        else:
            items.append({"id": f["id"], "pregunta": f["query"], "textos": f["pos"][:1] + f["neg"],
                          "correctos": [True] + [False] * len(f["neg"]), "base": None,
                          "registro": f.get("registro", "formal"), "fuente": f.get("fuente", ""),
                          "dificil": (f.get("base") or {}).get("dificil"), "clase": "grupo"})
    return items


def elegir(items: list[dict], max_preguntas: int, parte: tuple[int, int]) -> list[dict]:
    """Muestra fija (la misma para cualquier maestro y máquina: orden por hash del id) y su reparto entre procesos."""
    elegidos = sorted(items, key=lambda x: _hash(x["id"]))
    if max_preguntas:
        elegidos = elegidos[:max_preguntas]
    i, n = parte
    return [x for x in elegidos if _hash("parte:" + x["id"]) % n == i]


# ---------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------
class Maestro:
    def __init__(self, alias: str, dispositivo: str = "auto", max_tokens: int = 512, lote: int = 0,
                 instruccion: str | None = None):
        import torch
        from transformers import AutoModelForCausalLM, AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.alias = alias
        self.familia, self.id_hf, fijada = MAESTROS.get(alias, ("cross", alias, None))
        self.dispositivo = ("cuda" if torch.cuda.is_available() else "cpu") if dispositivo == "auto" else dispositivo
        self.max_tokens = max_tokens
        self.lote = lote or LOTE.get(alias, 16)
        tipo = torch.float16 if self.dispositivo == "cuda" else torch.float32
        remoto = self.familia == "cross" and alias not in ("bge-m3",)
        self.tok = AutoTokenizer.from_pretrained(self.id_hf, revision=fijada, trust_remote_code=remoto)
        clase = AutoModelForSequenceClassification if self.familia == "cross" else AutoModelForCausalLM
        self.modelo = clase.from_pretrained(self.id_hf, revision=fijada, dtype=tipo,
                                            trust_remote_code=remoto).to(self.dispositivo).eval()
        # Los maestros sin revisión fijada anotan la que se descargó, para poder repetir la corrida.
        self.revision = fijada or getattr(self.modelo.config, "_commit_hash", None)
        if self.familia == "qwen3":
            self.instruccion = instruccion or QWEN_INSTRUCCION
            self.prefijo = self.tok.encode(QWEN_PREFIJO, add_special_tokens=False)
            self.sufijo = self.tok.encode(QWEN_SUFIJO, add_special_tokens=False)
            self.si, self.no = self.tok.convert_tokens_to_ids("yes"), self.tok.convert_tokens_to_ids("no")
            if None in (self.si, self.no) or self.si == self.no:
                raise RuntimeError("el tokenizador no tiene los tokens 'yes' y 'no' que usa Qwen3-Reranker")
        elif self.familia == "gemma":
            self.instruccion = instruccion or GEMMA_INSTRUCCION
            self.cola = (self.tok.encode("\n", add_special_tokens=False)
                         + self.tok.encode(self.instruccion, add_special_tokens=False))
            self.si = self.tok.encode("Yes", add_special_tokens=False)[0]
        else:
            self.instruccion = None

    # -- una lista de ids por par -------------------------------------------------
    def _ids(self, pregunta: str, pasaje: str) -> list[int]:
        if self.familia == "qwen3":
            cuerpo = self.tok.encode(f"<Instruct>: {self.instruccion}\n<Query>: {pregunta}\n<Document>: {pasaje}",
                                     add_special_tokens=False, truncation=True,
                                     max_length=self.max_tokens - len(self.prefijo) - len(self.sufijo))
            return self.prefijo + cuerpo + self.sufijo
        # gemma: <bos> A: pregunta \n B: pasaje \n instrucción  (el pasaje es lo único que se recorta)
        a = self.tok.encode(f"A: {pregunta}", add_special_tokens=False, truncation=True, max_length=self.max_tokens // 4)
        salto = self.tok.encode("\n", add_special_tokens=False)
        libre = max(16, self.max_tokens - 1 - len(a) - len(salto) - len(self.cola))
        b = self.tok.encode(f"B: {pasaje}", add_special_tokens=False, truncation=True, max_length=libre)
        return [self.tok.bos_token_id] + a + salto + b + self.cola

    def _lote_causal(self, pares: list[tuple[str, str]]) -> list[float]:
        """Relleno a la izquierda hecho a mano: la última posición siempre es la respuesta, sin depender de cómo
        venga configurado el tokenizador."""
        torch = self.torch
        listas = [self._ids(q, p) for q, p in pares]
        largo = max(map(len, listas))
        relleno = self.tok.pad_token_id if self.tok.pad_token_id is not None else 0
        ids = torch.tensor([[relleno] * (largo - len(x)) + x for x in listas], device=self.dispositivo)
        mascara = torch.tensor([[0] * (largo - len(x)) + [1] * len(x) for x in listas], device=self.dispositivo)
        ultimo = self.modelo(input_ids=ids, attention_mask=mascara).logits[:, -1, :].float()
        if self.familia == "qwen3":
            return (ultimo[:, self.si] - ultimo[:, self.no]).tolist()
        return ultimo[:, self.si].tolist()

    def _lote_cross(self, pares: list[tuple[str, str]]) -> list[float]:
        cod = self.tok([q for q, _ in pares], [p for _, p in pares], truncation="longest_first",
                       max_length=self.max_tokens, padding=True, return_tensors="pt").to(self.dispositivo)
        return self.modelo(**cod).logits.float().reshape(len(pares), -1)[:, 0].tolist()

    def puntuar(self, pares: list[tuple[str, str]]) -> list[float]:
        """Un puntaje por par, en el orden recibido. Agrupa por largo y baja el lote si la GPU se queda sin memoria."""
        torch = self.torch
        orden = sorted(range(len(pares)), key=lambda i: -len(pares[i][1]))
        salida = [0.0] * len(pares)
        una = self._lote_cross if self.familia == "cross" else self._lote_causal
        i = 0
        while i < len(orden):
            indices = orden[i:i + self.lote]
            try:
                with torch.inference_mode():
                    puntajes = una([pares[j] for j in indices])
            except torch.cuda.OutOfMemoryError:
                if self.lote == 1:
                    raise
                torch.cuda.empty_cache()
                self.lote = max(1, self.lote // 2)
                print(f"  sin memoria: lote -> {self.lote}", flush=True)
                continue
            for j, s in zip(indices, puntajes, strict=True):
                salida[j] = round(float(s), 5)
            i += len(indices)
        if not all(math.isfinite(s) for s in salida):
            raise RuntimeError(f"{self.alias} devolvió un puntaje no finito")
        return salida


# ---------------------------------------------------------------------------
# puntuar
# ---------------------------------------------------------------------------
def _ruta_parte(salida: Path, alias: str, archivo: Path, parte: tuple[int, int]) -> Path:
    return salida / alias / f"{archivo.stem}.parte{parte[0]}de{parte[1]}.jsonl"


def puntuar(args) -> None:
    parte = tuple(int(x) for x in args.parte.split("/"))
    salida = Path(args.salida)
    (salida / args.maestro).mkdir(parents=True, exist_ok=True)
    maestro = None
    for ruta in map(Path, args.archivos):
        items = elegir(cargar_items(ruta), args.max_preguntas, parte)
        destino = _ruta_parte(salida, args.maestro, ruta, parte)
        hechos = {f["id"] for f in _leer(destino)} if destino.exists() else set()
        unido = salida / args.maestro / f"{ruta.stem}.jsonl"  # lo ya resumido (también de una sesión anterior)
        if unido.exists():
            hechos |= {f["id"] for f in _leer(unido)}
        faltan = [x for x in items if x["id"] not in hechos]
        print(f"{args.maestro} {ruta.name} parte {args.parte}: {len(faltan)} preguntas por puntuar "
              f"({len(hechos)} ya hechas)", flush=True)
        if not faltan:
            continue
        if maestro is None:
            maestro = Maestro(args.maestro, args.dispositivo, args.max_tokens, args.lote, args.instruccion)
            (salida / args.maestro / f"modelo.parte{parte[0]}.json").write_text(json.dumps({
                "alias": args.maestro, "id_hf": maestro.id_hf, "revision": maestro.revision,
                "familia": maestro.familia, "instruccion": maestro.instruccion, "max_tokens": args.max_tokens,
                "dispositivo": maestro.dispositivo, "precision": "fp16" if maestro.dispositivo == "cuda" else "fp32"},
                ensure_ascii=False, indent=2), encoding="utf-8")
        inicio, pares_hechos = time.time(), 0
        with destino.open("a", encoding="utf-8") as archivo:
            for k in range(0, len(faltan), args.preguntas_por_tanda):
                tanda = faltan[k:k + args.preguntas_por_tanda]
                pares = [(x["pregunta"], t) for x in tanda for t in x["textos"]]
                puntajes = maestro.puntuar(pares)
                p = 0
                for x in tanda:
                    n = len(x["textos"])
                    archivo.write(json.dumps({"id": x["id"], "puntajes": puntajes[p:p + n]}) + "\n")
                    p += n
                archivo.flush()
                pares_hechos += len(pares)
                ritmo = pares_hechos / (time.time() - inicio)
                quedan = sum(len(x["textos"]) for x in faltan[k + len(tanda):])
                print(f"  {k + len(tanda)}/{len(faltan)} preguntas, {ritmo:.1f} pares/s, quedan ~{quedan / ritmo / 60:.0f} min",
                      flush=True)


# ---------------------------------------------------------------------------
# resumir
# ---------------------------------------------------------------------------
def mcnemar(ganados: int, perdidos: int) -> float:
    n = ganados + perdidos
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(math.comb(n, i) for i in range(min(ganados, perdidos) + 1)) / 2 ** n)


def _rango(puntajes: list[float], correctos: list[bool]) -> int:
    orden = sorted(range(len(puntajes)), key=lambda i: (-puntajes[i], i))
    return next(r for r, i in enumerate(orden, 1) if correctos[i])


def _metricas(rangos: list[int]) -> dict:
    n = len(rangos)
    if not n:
        return {"n": 0}
    return {"n": n, "hit@1": round(sum(r == 1 for r in rangos) / n, 4), "hit@3": round(sum(r <= 3 for r in rangos) / n, 4),
            "mrr@10": round(sum(1 / r for r in rangos if r <= 10) / n, 4)}


def _resumen_volcado(items: list[dict], puntajes: dict) -> dict:
    """El maestro frente al base (el ``base`` del volcado: int8 del motor) en las mismas preguntas."""
    filas = [x for x in items if x["id"] in puntajes]
    m = [_rango(puntajes[x["id"]], x["correctos"]) for x in filas]
    salida = {"maestro": _metricas(m)}
    if filas and all(s is not None for x in filas for s in x["base"]):
        b = [_rango(x["base"], x["correctos"]) for x in filas]
        gan = sum(x == 1 and y != 1 for x, y in zip(m, b, strict=True))
        per = sum(x != 1 and y == 1 for x, y in zip(m, b, strict=True))
        errores_base = sum(y != 1 for y in b)
        salida |= {"base": _metricas(b), "hit@1_ganados": gan, "hit@1_perdidos": per, "mcnemar_p": round(mcnemar(gan, per), 4),
                   # De lo que el base ordena mal, cuánto ordena bien el maestro; y de lo que acierta, cuánto rompe.
                   "rescate_de_errores_base": f"{gan}/{errores_base}",
                   "fallan_los_dos": sum(x != 1 and y != 1 for x, y in zip(m, b, strict=True))}
    return salida


def _resumen_grupos(items: list[dict], puntajes: dict) -> dict:
    """En entrenamiento el positivo va primero: su rango según el maestro estima cuánta etiqueta es dudosa."""
    def uno(filas: list[dict]) -> dict:
        rangos = [1 + sum(s >= puntajes[x["id"]][0] for s in puntajes[x["id"]][1:]) for x in filas]
        n = len(rangos)
        return {"n": n, "positivo_primero": round(sum(r == 1 for r in rangos) / n, 4),
                "positivo_en_la_mitad_baja": round(sum(r > (len(puntajes[x["id"]]) + 1) // 2
                                                       for r, x in zip(rangos, filas, strict=True)) / n, 4),
                "negativas_sobre_el_positivo_media": round(sum(r - 1 for r in rangos) / n, 3)} if n else {"n": 0}

    filas = [x for x in items if x["id"] in puntajes]
    salida = {"todos": uno(filas)}
    for campo in ("fuente", "registro", "dificil"):
        salida[f"por_{campo}"] = {str(v): uno([x for x in filas if x.get(campo) == v])
                                  for v in sorted({x.get(campo) for x in filas}, key=str)}
    return salida


def resumir(args) -> None:
    salida = Path(args.salida) / args.maestro
    informe = {"maestro": args.maestro, "modelo": None, "archivos": {}}
    modelos = sorted(salida.glob("modelo.parte*.json"))
    if modelos:
        informe["modelo"] = json.loads(modelos[0].read_text(encoding="utf-8"))
    for ruta in map(Path, args.archivos):
        unido = salida / f"{ruta.stem}.jsonl"
        # Lo ya resumido (también de una sesión previa) más las partes nuevas.
        puntajes = {f["id"]: f["puntajes"] for f in _leer(unido)} if unido.exists() else {}
        for parte in sorted(salida.glob(f"{ruta.stem}.parte*.jsonl")):
            puntajes |= {f["id"]: f["puntajes"] for f in _leer(parte)}
        if not puntajes:
            continue
        items = cargar_items(ruta)
        for x in items:
            if x["id"] in puntajes and len(puntajes[x["id"]]) != len(x["textos"]):
                raise SystemExit(f"{ruta.name} {x['id']}: {len(puntajes[x['id']])} puntajes para {len(x['textos'])} pasajes")
        unido.write_text("".join(json.dumps({"id": i, "puntajes": s}) + "\n" for i, s in sorted(puntajes.items())),
                         encoding="utf-8")
        for parte in salida.glob(f"{ruta.stem}.parte*.jsonl"):
            parte.unlink()
        clase = items[0]["clase"]
        resumen = _resumen_volcado(items, puntajes) if clase == "volcado" else _resumen_grupos(items, puntajes)
        informe["archivos"][ruta.stem] = {"clase": clase, "preguntas_puntuadas": len(puntajes), **resumen}
    (salida / "resumen.json").write_text(json.dumps(informe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(informe, ensure_ascii=False, indent=1))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="accion", required=True)
    for nombre, funcion in (("puntuar", puntuar), ("resumir", resumir)):
        p = sub.add_parser(nombre)
        p.add_argument("--maestro", required=True, help=f"alias ({', '.join(MAESTROS)}) o un id de Hugging Face")
        p.add_argument("--archivos", nargs="+", required=True, help="volcados de desarrollo o entrenamiento.jsonl")
        p.add_argument("--salida", required=True)
        if nombre == "puntuar":
            p.add_argument("--max-preguntas", type=int, default=0, help="muestra fija por archivo (0 = todas)")
            p.add_argument("--parte", default="0/1", help="i/n: este proceso puntúa la parte i de n")
            p.add_argument("--dispositivo", choices=["auto", "cuda", "cpu"], default="auto")
            p.add_argument("--max-tokens", type=int, default=512)
            p.add_argument("--lote", type=int, default=0, help="pares por pasada (0 = el del alias)")
            p.add_argument("--preguntas-por-tanda", type=int, default=16, help="cada tanda se escribe al terminar")
            p.add_argument("--instruccion", default=None, help="instrucción en inglés para qwen3 o gemma")
        p.set_defaults(func=funcion)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
