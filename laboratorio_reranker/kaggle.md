# Correr el experimento 3 en Kaggle

Una celda, una orden, un zip de métricas. El plan y sus puertas están en
[`docs/plan/experimento-reranker.md`](../docs/plan/experimento-reranker.md); aquí solo está cómo ejecutarlo.

| Dónde | Qué |
|---|---|
| Kaggle (GPU) | Maestros, entrenamiento de los brazos, evaluación en desarrollo y exportación a ONNX int8 |
| PC | Conjunto congelado, línea base y la medición final en int8 sobre la prueba (`conjunto.py evaluar`) |

Kaggle nunca recibe ni lee los archivos de prueba (`*-test*`).

## 1. Preparar (una sola vez)

1. Cuenta de Kaggle con el **teléfono verificado** (Settings → Phone verification). Sin eso no hay GPU ni internet.
2. Un dataset **privado** con estos archivos de `.cache\laboratorio-reranker\conjunto-v2\7-congelado\`:
   - `manifiesto.json`
   - `entrenamiento.jsonl`
   - `nomiracl-dev.jsonl`
   - `nomiracl-dev-informal.jsonl`
   - `sqac-dev.jsonl`

   Si ya subiste el dataset para el experimento 1, sirve el mismo: el script lo encuentra solo, se llame como se llame.
3. Un notebook nuevo con, en el panel derecho:
   - **Accelerator:** GPU T4 x2;
   - **Internet:** On;
   - **Add Input:** el dataset.

## 2. Sesión A: el techo (≈ 1 a 2 horas)

Sube `laboratorio_reranker/kaggle_sesion_a.ipynb` (File → Import Notebook) o pega esto en una celda:

```python
!git clone -b lab061126 --depth 1 https://github.com/ClaudioH19/ipsis.git /kaggle/working/ipsis
!python /kaggle/working/ipsis/laboratorio_reranker/kaggle_run.py --etapas techo
```

Qué hace:

- instala las versiones fijadas y comprueba que los archivos son los del manifiesto;
- puntúa el desarrollo (700 preguntas por archivo como máximo) con cada maestro, una mitad en cada GPU;
- compara cada maestro con bge y decide la **puerta 2**;
- deja `/kaggle/working/metricas-ipsis.zip`.

Al terminar imprime el estado de cada etapa. Descarga el zip desde el panel **Output** (o `Data → Output` en la
versión guardada). Con ese zip se analiza si vale la pena entrenar.

## 3. Sesión B: maestro, brazos y evaluación (≈ 5 a 8 horas)

Solo si la puerta 2 pasó. Para no depender de que la pestaña siga abierta, usa **Save Version → Save & Run All
(Commit)**: corre en segundo plano hasta 12 horas y guarda la salida. El notebook es `kaggle_sesion_b.ipynb`.

```python
!git clone -b lab061126 --depth 1 https://github.com/ClaudioH19/ipsis.git /kaggle/working/ipsis
!python /kaggle/working/ipsis/laboratorio_reranker/kaggle_run.py --etapas todo
```

- `todo` repite el techo, puntúa `entrenamiento.jsonl` con el mejor maestro, entrena los tres brazos, los evalúa en
  desarrollo y exporta a int8 el mejor (solo si gana al base).
- Para **no repetir** el techo, agrega la salida de la sesión A como entrada del notebook (Add Input → Notebook
  Output Files, o sube el zip extraído como dataset). El script copia esos resultados y solo puntúa lo que falta.
- Si la puerta no pasó y aun así quieres entrenar: `--forzar --maestro-entrenamiento qwen3-4b`.

Salidas:

| Archivo | Contenido | Tamaño |
|---|---|---|
| `metricas-ipsis.zip` | Todo lo necesario para el análisis (abajo) | pocos MB |
| `modelos/<brazo>/` | ONNX int8 del brazo exportado, con tokenizador y `run.json` | ≈ 570 MB |

## 4. Qué trae el zip

| Ruta dentro de `resultados/` | Para qué sirve |
|---|---|
| `estado.json` | Qué etapas terminaron, cuánto tardaron y, si fallaron, el error |
| `techo.json` | La puerta 2 y, por maestro y por archivo: hit@1, hit@3, preguntas ganadas y perdidas frente a bge, McNemar y cuántos errores de bge rescata |
| `maestro/<alias>/<archivo>.jsonl` | El puntaje del maestro para cada pasaje de cada pregunta (sin textos) |
| `maestro/<alias>/resumen.json` | Lo mismo, resumido; en entrenamiento, en qué puesto deja el maestro al positivo (estimación de etiquetas dudosas) |
| `run-<brazo>.json` | Configuración, grupos y negativas descartados por el filtro, curva de pérdida y curva de desarrollo |
| `evaluar-dev.json` | El base y cada brazo por archivo, con el puesto del correcto **por pregunta** |
| `exportacion-<brazo>.json` | Paridad entre PyTorch y el int8 exportado |
| `logs/*.txt` | La salida completa de cada proceso |
| `entorno.json`, `datos.json` | Commit, GPU, paquetes y comprobación del conjunto |

Los puntajes van por `id` de pregunta. No hay textos de pasajes ni modelos dentro del zip.

## 5. Volver al PC

1. Guarda el zip en `.cache\laboratorio-reranker\kaggle\<fecha>\` y ábrelo ahí.
2. Si hay un modelo exportado, cópialo a `.cache\laboratorio-reranker\modelos\<brazo>\`. Debe quedar
   `onnx\model_int8.onnx` junto a `tokenizer.json` y `config.json`.
3. La prueba se mide **una sola vez**, con el brazo elegido en desarrollo:

   ```bat
   python laboratorio_reranker\conjunto.py evaluar --modelo local:.cache\laboratorio-reranker\modelos\<brazo> --incluir-prueba
   ```

## Opciones útiles

| Opción | Efecto |
|---|---|
| `--etapas techo,maestro` | Corre solo esas etapas (`techo`, `maestro`, `entrenar`, `evaluar`, `exportar`, o `todo`) |
| `--maestros qwen3-4b,bge-gemma,qwen3-0.6b` | Maestros de la etapa techo; si uno falla, sigue con el resto |
| `--max-preguntas-techo 0` | Todo el desarrollo en vez de 700 preguntas por archivo |
| `--brazos control,destilado` | Qué brazos entrenar |
| `--grupos-por-pasada 2` | Más grupos por pasada si la memoria alcanza (no cambia la pérdida) |
| `--exportar todos` o `ninguno` | Por defecto exporta solo el mejor, y solo si gana al base |
| `--conservar-copias` | No borra las copias en PyTorch (2,3 GB por brazo) |

## Qué está probado y qué no

- **Probado en CPU con datos mínimos** (2026-11-11): el recorrido completo con bge como maestro de sí mismo
  (techo, puntajes de entrenamiento, dos brazos LoRA, evaluación y zip).
- **Sin probar antes de la primera sesión:** los maestros grandes. `qwen3-*` y `bge-gemma` usan el formato de sus
  fichas de modelo, pero no se pudieron descargar en el portátil. Si uno falla, queda anotado en `estado.json` y en
  su log, y la corrida sigue con los otros.
- El tiempo por maestro es una estimación: cada proceso imprime los pares por segundo y lo que falta.

## El experimento 1 (histórico)

Las celdas del experimento 1 (B1 parcial y B2 LoRA, sin maestro) quedaron en el historial de git de este archivo
(commit `cc4f348`). Su resultado está en la bitácora, OBS-0017. El brazo `control` del experimento 3 repite su mejor
configuración para que la comparación sea de la misma sesión.
