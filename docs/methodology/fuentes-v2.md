# Fuentes ordenadas: qué hace el motor

ipsis no redacta una respuesta ni decide si la hay: busca, ordena y publica fragmentos literales de los documentos para que la
persona los lea. El estado es `related` si encontró fuentes y `no_answer` si no.

1. **Buscar.** [Búsqueda híbrida](retrieval.md) de hasta 60 candidatos, con la pregunta tal como se escribió y, si tiene
   erratas, también corregida. Una palabra que no está en los documentos suma sus [sinónimos](lexical.md#synonyms).
2. **Ordenar.** Un [reranker](reranker.md) lee los primeros trozos que encontró la búsqueda, los que quepan en el presupuesto de
   tiempo. Cada fuente se ordena por su mejor trozo leído, y su extracto empieza en él.
3. **Publicar.** Tres fuentes por página, con el texto que las rodea en su sección y su procedencia exacta.

## Forma de la página

Con `v2.presentation.enabled` la primera página trae `result_shape` (`variants`, `documents` o `neutral`): describe cómo se
parecen las dos primeras fuentes, o si la primera distingue casos en su propio texto, y deja que el widget elija mensaje y
disposición. No cambia qué se publica ni su orden ([ADR 0010](../decisions/0010-presentation-by-result-shape.md)).

## Varias preguntas en un mensaje

Un mensaje como «¿cuánto cuesta el P1? ¿y cuánto dura la garantía?» se divide en sus preguntas, cada una se busca por
separado y la respuesta las trae agrupadas ([ADR 0014](../decisions/0014-several-questions-in-one-message.md)). Se corta
en cada pieza que termina en `?` y, dentro de una pregunta, solo antes de una palabra interrogativa precedida de un enlace
(«y», «además») o de una coma, cuando las dos mitades tienen contenido propio. Las interrogativas y los enlaces están en
el paquete de idioma (`varias_preguntas`); sin paquete solo cuentan los signos de interrogación. Un mensaje con una sola
pregunta no cambia.

`/ask` añade `question_groups` (por grupo: `index`, `question`, `status`, `fragments`, `has_more`, `continuation`,
`result_shape` y `media`), `question_index` en cada fuente y `unsearched_questions` (las que pasaron del tope).
`fragments` sigue listando todas las fuentes en orden de grupo, y `has_more`/`continuation` del mensaje no se usan. Para
ampliar una pregunta se envía `question` con el texto del grupo y su `continuation`: para el servicio es una continuación
ordinaria de una sola pregunta.

## Configuración

```yaml
config_version: 8
pipeline: v2
v2:
  results_limit: 3
  max_result_chars: 16000
  context_neighbors: 1
  qa_highlights: false
  query_budget_ms: 2500
  reranker_batch_size: 2
  reranker_max_tokens: 256
  synonym_expansion: true
  presentation:
    enabled: true
  multi_question:
    enabled: true             # false: el mensaje se busca entero, como antes
    max_questions: 3          # 2 a 6; las demás se devuelven en unsearched_questions
    results_per_question: 2   # fuentes por pregunta en la primera página
    split_on_interrogatives: true  # false: solo los signos de interrogación
```

Los proyectos existentes reciben los valores por defecto al cargar. `results_limit` son las fuentes por página; puede haber menos si
las ventanas repiten evidencia. `rerank_k` y `qa_highlights` se aceptan: el primero ya no tiene efecto, y el segundo carga el lector
extractivo para señalar posibles fragmentos en la API, sin cambiar el orden ni declarar una respuesta exacta.

**Presupuesto.** `query_budget_ms` es un límite de trabajo, no un plazo duro. Se reservan 150 ms para publicar, y el reranker no
inicia un lote si su costo estimado no cabe; la estimación se actualiza con cada lote. Los candidatos pendientes se conservan para
«Mostrar más». Una inferencia ya iniciada no se interrumpe. `/ask::deadline_ms` puede reducir el presupuesto, nunca ampliarlo.

## Contexto y procedencia

Las fuentes se amplían para lectura con una unidad anterior y una posterior de la misma sección, documento y versión
(`context_neighbors`), a partir del texto canónico guardado con el índice y sus hashes. Nunca se unen textos separados.

La ventana se centra en la coincidencia cuando el presupuesto limita su
tamaño. Si resulta recortada, la API y la tarjeta lo indican. Cada resultado
conserva los offsets completos de la ventana y los de la coincidencia.
Una coincidencia ya visible en una ventana publicada no se repite en otra
tarjeta de la misma sección y versión. El score original se conserva y no
se publica como probabilidad de respuesta correcta.

## API y widget

`/ask` identifica el modo con `response_mode: ranked_sources`. `fragments`
es la lista de resultados; conserva los campos anteriores y añade `rank`,
`doc_id`, `source_name`, `match_start`, `match_end`, `truncated` y `score_kind`.
Este último distingue `reranker_logit` de `retrieval_score`; no se deben
ordenar fuentes mezclando esos valores. `rank` indica el orden publicado. El nombre de
archivo ayuda a reconocer la fuente y no expone la ruta local. `text` contiene la ventana
literal completa; `offset_start` y `offset_end` la anclan al documento.
La coincidencia está dentro de esa ventana. `answer` ofrece una representación
de texto numerada para clientes anteriores; no certifica una respuesta única.

El widget abre la primera fuente en una hoja, marcada «La más cercana», y deja las demás detrás con su nombre completo; tocar una la
pone al frente ([guía del widget](../es/guia/web.md)). Las palabras de la consulta se destacan sin cambiar el texto. Tocar la
procedencia despliega el contexto y, si `document_reading` está activo, permite leer alrededor y buscar en el documento
([ADR 0015](../decisions/0015-read-around-a-source.md)).

### Dónde empieza el extracto

La búsqueda recupera unidades pequeñas (`child_words`, 80 palabras) y publica la sección que las contiene
(`max_unit_words`, 400). El widget muestra 500 caracteres (400 hasta esta medición), así que un extracto tomado del comienzo puede dejar fuera lo que
coincidió. `excerpt_start` (opcional, en offsets del documento) dice dónde empieza el primer trozo recuperado, llevado al
inicio de su frase si está a menos de 250 caracteres. El widget parte ahí, con «…» delante, solo si la coincidencia no cabe
entera. No usa modelos ni cambia fuentes, orden o texto, y no afirma que ese trozo responda. Falta cuando el trozo está al
comienzo, en índices `legacy` y en clientes anteriores: entonces se muestra el comienzo, como antes. Las tablas no cambian.
Si la primera fuente distingue casos y la pregunta no dice cuál, retrocede hasta el primero cuando está a menos de 250
caracteres. Si aun así no se ven todos, los 500 caracteres se reparten entre ellos, con 110 como mínimo para cada uno (`cases` en la
API; ADR 0010).

Medido el 2026-12-23 en los bancos del repositorio (entonces en español, inglés y portugués; 1.359 preguntas con respuesta), suponiendo publicada la
sección correcta: ¿se ve entera la respuesta literal en 400 caracteres? Resultado en las 384 cuya sección no cabe:

| El extracto empieza en | Todas | Paráfrasis (90) |
|---|---|---|
| Comienzo de la sección (antes) | 1 % | 3 % |
| Trozo que coincidió | 89 % | 59 % |
| Mejor oración de la sección, por palabras | 87 % | 64 % |
| Ventana con más palabras de la pregunta | 75 % | 53 % |

Límites: el trozo se eligió con BM25, no con la recuperación híbrida, y 348 de las 384 preguntas vienen de `banco_pasajes`,
sintético y con muchas respuestas lejos del comienzo a propósito. Compara estrategias, no dice cuánto falla en la práctica.

**Con el motor y los modelos reales** (2026-12-24; solo pasajes que no caben en 400 caracteres y con la fuente correcta entre
las tres primeras):

> `light` era la configuración sin reranker, retirada el 2027-01-02 ([ADR 0003](../decisions/0003-onnx-and-profiles.md)). `medium` es la de todos los proyectos.

| Banco | Perfil | n | Comienzo de la sección | Trozo que coincidió | Ganan / pierden |
|---|---|---|---|---|---|
| `banco_pasajes` es, en, pt (sintético) | `light` | 348 | 0 % | 94 % | 326 / 0 |
| `banco_pasajes` es | `medium` | 115 | 0 % | 94 % | 108 / 0 |
| SQAC dev (Wikipedia y noticias en español, 90 artículos) | `light` | 453 | 42 % | 59 % | 114 / 39 |
| SQAC dev | `medium` | 114 | 41 % | 57 % | 28 / 10 |

En textos reales la ganancia es mucho menor. Los 39 que empeoran tenían la respuesta antes del trozo recuperado. De los 187
que no se ven, en 57 la respuesta está dentro del trozo pero pasa de los 400 caracteres: un trozo mide unos 477 (mediana).
Centrar la ventana en el trozo no cambia casi nada (61 %, y empeoran más: 53).

Por eso el extracto pasó de 400 a **500 caracteres**. Calculado sobre las mismas 453 respuestas de SQAC con `light`, sin
repetir la búsqueda: se ve en el 69 % (311) desde el trozo y en el 48 % (217) desde el comienzo. Frente a los 400 caracteres
del comienzo de la sección, ganan 159 y empeoran 39. SQAC tampoco es un reglamento ni un manual: falta medirlo en esos documentos.

### Párrafos, tablas e imágenes

`source_blocks` trae los párrafos, encabezados y tablas del fragmento, con filas, columnas, celdas y offsets, verificados contra su
texto. El widget los usa para dibujar la tabla; **Ver texto original** muestra el texto literal con sus separadores. La primera fila
solo es encabezado si el documento lo declara o si, en un PDF, se reconoce por cómo se ve. Si la tabla queda cortada por el límite de
contexto, las filas enteras siguen siendo una tabla y la que quedó a medias va como texto literal; si falta estructura, todo va así:
nunca se inventan columnas a partir de una barra `|`. Un solo registro de una planilla o base se muestra como lista
«campo | valor».

Con `document_images`, `images` liga cada imagen a su lugar en el texto ([ADR 0016](../decisions/0016-images-of-the-documents.md)).

## Pedir más fuentes

La primera respuesta incluye `continuation` (un cursor opaco o `null`) y `has_more`. Para la página siguiente se envía a `/ask` la misma
`question`, el mismo `session_id` y el cursor. Los rangos son globales: 1–3, 4–6. Es lo que hace «Ninguna es la mía» en el widget.

- Se guardan los candidatos, las ventanas y las puntuaciones. Cada página puntúa solo los pendientes, dentro de su propio
  presupuesto, y reordena únicamente las fuentes que aún no se publicaron.
- Repetir un cursor devuelve la misma página, sin inferencias. Dos peticiones simultáneas comparten el trabajo.
- Los puntuados van primero, por logit; los pendientes conservan el orden híbrido. Los dos puntajes no se comparan entre sí.
- Un cursor vale para su pregunta, su sesión y su proceso, y caduca a los diez minutos o al recargar el motor. La caché admite 64
  búsquedas. Uno inválido devuelve HTTP 409 y el widget invita a preguntar de nuevo.
- No se busca más allá de los candidatos recuperados: cuando se agotan, el widget invita a reformular.

## Límites

- Que una fuente esté primera no significa que responda. La persona compara ([ADR 0010](../decisions/0010-presentation-by-result-shape.md)).
- Una pregunta ajena a los documentos también trae las fuentes más parecidas: no hay un umbral que diga «no está».
- La memoria de conversación viene apagada, y prefiere no sumar nada ante la duda: parte de los seguimientos se busca sola
  ([ADR 0019](../decisions/0019-conversation-memory-in-v2.md)).
- Busca registros en las tablas, pero no cuenta, ordena ni suma ([plan](../plan/README.md#preguntas-que-se-calculan)).

## Pruebas

`tests/consulta/`, `tests/integracion/test_widget_browser.py` y, con los modelos reales, `tests/integracion/test_caracterizacion.py`.
