# Tu golden set

> ipsis no necesita un golden set para funcionar. Sirve para medir si la búsqueda encuentra el pasaje correcto en tus documentos.

El golden set es el banco de preguntas reales del cliente con el que se mide
el asistente. Vive en la carpeta `golden/` de cada proyecto y nunca
se mezcla con el banco sintético de las pruebas (`tests/datos/banco/`).

El banco versionado queda en `golden/bank/` (`manifest.json` más los casos
en JSONL). Se arma a partir de un CSV simple que completa una persona. Con 30 a 60 preguntas revisadas
por una persona conocedora del corpus sirve para ajustar y comparar perfiles.
Debe cubrir las seis categorías internas (exacta, paráfrasis, sin respuesta,
premisa falsa, ambigua, conversacional) y separar casos `dev` y `test`.

## Paso a paso

```bash
ipsis golden template            # golden/golden.csv con preguntas sugeridas desde tus documentos
# completa el CSV en Excel, LibreOffice o un editor
ipsis golden import golden/golden.csv
ipsis golden validate              # ¿sigue coincidiendo con el corpus?
ipsis evaluate                     # si encuentra el pasaje, y la latencia
```

1. **Plantilla.** `ipsis golden template [--n N]` elige secciones diversas de
   tus documentos (TF-IDF y MMR, sin modelos) y escribe filas con
   `instructions`, `suggested_passage` y `key_terms` para ayudarte. Un
   ~35% son trampas: preguntas del **mismo tema** cuyo dato no está. No pisa
   un `golden.csv` existente sin `--force`. Junto al CSV queda un `README.txt`
   en el idioma del proyecto.
2. **Completar.** Columnas:

   | Columna | Contenido |
   |---|---|
   | `question` | Como la escribiría un usuario real |
   | `type` | `answerable`, `no_answer`, `false_premise`, `ambiguous` o `conversational` |
   | `literal_answer` | Solo si es respondible: el dato mínimo, copiado tal cual del documento |
   | `document` | El documento donde está (nombre o id) |
   | `subtype`, `pair` | `same_topic_trap` y el `id` de la respondible del mismo tema |
   | `id`, `notes` | Opcionales |

   Las columnas de ayuda se ignoran al importar. Los CSV anteriores a ipsis
   0.9, con columnas en español (`pregunta`, `tipo`, `respuesta_literal`…) y
   tipos en español (`respondible`, `sin_respuesta`…), se siguen importando.
3. **Importar.** `ipsis golden import` acepta el CSV (coma o punto y coma,
   con o sin BOM), un `.jsonl` o un SQuAD 2.0. Ubica cada respuesta literal en
   el documento y guarda sus offsets; clasifica las respondibles en exactas o
   paráfrasis. Si hay errores, los lista todos con su fila y no escribe nada.
   Avisa si hay menos de 30 filas o menos de un 30% sin respuesta.
4. **Exportar.** `ipsis golden export --format squad2|csv` para usarlo en
   otras herramientas.

## Reglas de curación

- `dev` puede usarse para ajustar la configuración; `test` permanece cerrado hasta la
  comparación final.
- La separación dev/test se hace al importar. Es 50/50 dentro de cada estrato:
  - categoría interna (exacta, paráfrasis, sin respuesta…);
  - más el subtipo (trampa del mismo tema).

  Así, con bancos chicos, las exactas no quedan todas de un lado. Es
  determinista: reimportar el mismo archivo da la misma separación.
- Toda pregunta respondible incluye respuesta literal y evidencia con offsets.
- Las preguntas usadas para descubrir o corregir un defecto no deben ser la
  única medición de ese comportamiento.
- No se copian documentos institucionales sensibles al repositorio; el
  manifiesto identifica y hashea el corpus evaluado localmente.

## Leer la evaluación y comparar perfiles

```bash
ipsis evaluate --output reports/evaluation.json
ipsis benchmark --bank golden/bank/manifest.json --profiles light,medium --output reports/profiles
```

- **`recall@k` y `mrr`:** si el pasaje del golden está entre los primeros *k* que encuentra la búsqueda híbrida, y qué tan
  arriba. Se miden **antes** del reranker, así que `medium` y `light` dan lo mismo.
- **`exactitud_offsets`:** si las citas coinciden con el texto fuente.
- **Latencia:** media y p95, total y por etapa. `benchmark` la compara con el presupuesto del perfil.

El motor publica fuentes y nunca decide una respuesta, así que las cifras sobre respuestas directas (`directas`, falsos `ok`,
cobertura literal, tramo QA) salen siempre en cero o vacías. Se conservan para poder leer informes antiguos. Un 0 % ahí no es
una falla, y un «pasa» no prueba la calidad.

Para ver el orden que ve la persona, haz algunas preguntas del golden con `ipsis ask --diagnostics`. En un clon del
repositorio, `herramientas/evaluacion/ranking_pasajes.py` lo mide sobre un banco completo
([guía](../../../herramientas/evaluacion/README.md)).

`compare` rechaza informes medidos con criterios distintos: vuelve a evaluar ambos.
