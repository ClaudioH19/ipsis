# Tu golden set

> ipsis no necesita un golden set para funcionar. Sirve para medir si la búsqueda encuentra el pasaje correcto en tus documentos.

El golden set es el banco de preguntas reales del cliente con el que se mide
el asistente. Vive en la carpeta `golden/` de cada proyecto y nunca
se mezcla con el banco sintético de las pruebas (`tests/datos/banco/`).

El banco versionado queda en `golden/bank/` (`manifest.json` más los casos
en JSONL). Se arma a partir de un CSV simple que completa una persona. Con 30 a 60 preguntas revisadas
por una persona conocedora del corpus sirve para ajustar y comparar configuraciones.
Conviene que traiga preguntas de todos los documentos, unas con sus palabras y
otras como las diría quien no los ha leído.

## Paso a paso

```bash
ipsis golden template            # golden/golden.csv con preguntas sugeridas desde tus documentos
# completa el CSV en Excel, LibreOffice o un editor
ipsis golden import golden/golden.csv
ipsis golden validate              # ¿sigue coincidiendo con el corpus?
ipsis evaluate                     # en qué lugar sale la fuente correcta, y cuánto tarda
```

1. **Plantilla.** `ipsis golden template [--n N]` elige secciones diversas de
   tus documentos (TF-IDF y MMR, sin modelos) y escribe una fila por sección, con
   `instructions`, `suggested_passage` y `key_terms` para ayudarte. Todas son
   para preguntas que se responden con esa sección, que son las que mide
   `ipsis evaluate`. No pisa un `golden.csv` existente sin `--force`. Junto al CSV queda un `README.txt`
   en el idioma del proyecto.
2. **Completar.** Columnas:

   | Columna | Contenido |
   |---|---|
   | `question` | Como la escribiría un usuario real |
   | `type` | `answerable`: la respuesta está en los documentos |
   | `literal_answer` | El dato mínimo que la responde, copiado tal cual del documento |
   | `document` | El documento donde está (nombre o id) |
   | `id`, `notes` | Opcionales |

   También se importan filas `no_answer`, `false_premise`, `ambiguous` y
   `conversational`, con las columnas `subtype` y `pair` de las plantillas
   anteriores, pero no cuentan en la evaluación.

   Las columnas de ayuda se ignoran al importar. Los CSV anteriores a ipsis
   0.9, con columnas en español (`pregunta`, `tipo`, `respuesta_literal`…) y
   tipos en español (`respondible`, `sin_respuesta`…), se siguen importando.
3. **Importar.** `ipsis golden import` acepta el CSV (coma o punto y coma,
   con o sin BOM), un `.jsonl` o un SQuAD 2.0. Ubica cada respuesta literal en
   el documento y guarda sus offsets; clasifica las respondibles en exactas o
   paráfrasis. Si hay errores, los lista todos con su fila y no escribe nada.
   Si la respuesta aparece varias veces, marca la de la línea que más se parece
   a la pregunta y te dice cuál fue: si es otra, copia un trozo más largo.
   Avisa si hay menos de 20 preguntas con respuesta.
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

## Leer la evaluación y comparar

`ipsis evaluate` hace cada pregunta como la haría una persona y mira en qué lugar sale la **fuente correcta**: la que muestra
entera la respuesta que marcaste, en el lugar del documento que marcaste.

```text
Preguntas medidas: 38.

  Fuente correcta primera   31 de 38 (82 %)
  Entre las 3 primeras      36 de 38 (95 %)
    Con las palabras del documento: primera 24 de 26 (92 %) · entre las 3 primeras 26 de 26 (100 %)
    Con otras palabras: primera 7 de 12 (58 %) · entre las 3 primeras 10 de 12 (83 %)

Preguntas donde la fuente correcta no salió primera (7):
  no salió  ¿Qué pasa si falto a la práctica?
  lugar 3   ¿Quién firma el convenio?
  …

Tiempo por pregunta: media 62 ms, p95 118 ms.
```

(Cifras de ejemplo.)

- **Fuente correcta primera:** es la que el widget muestra abierta.
- **Entre las 3 primeras:** está a la vista, aunque haya que abrirla. Si el proyecto publica menos de tres fuentes por página,
  cuenta esas.
- **La lista del final** es lo más útil: dice qué preguntas revisar. Muestra hasta 10; `--output` las guarda todas.
- **Las preguntas sin respuesta no cuentan.** ipsis siempre muestra lo más cercano que encuentra y no decide si responde
  ([ADR 0012](../../decisions/0012-retire-the-v1-engine.md)), así que no hay fuente correcta que buscar.
- **Con pocas preguntas, una sola cambia mucho la cifra:** con 20, cada una son 5 puntos.
- El porcentaje es de tus preguntas, no la probabilidad de que una fuente sea la correcta.

Una fuente puede no contar como correcta y servir igual, por ejemplo si el dato está también en otra sección. Revisa la lista antes
de cambiar algo.

Para comparar los modelos estándar con buscar solo por palabras (`bm25`), o dos reportes guardados, por ejemplo antes y después de un cambio:

```bash
ipsis benchmark --bank golden/bank/manifest.json --profiles bm25,medium --output reports/benchmark
```

```bash
ipsis compare antes.json despues.json
```

`benchmark` termina con error solo si una configuración excede su presupuesto de latencia. `compare` rechaza los reportes de versiones
anteriores de ipsis, que medían otra cosa: vuelve a evaluar.
