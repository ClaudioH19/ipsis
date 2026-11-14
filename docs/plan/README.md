# Planes de trabajo

Tablero de estado de todo lo planificado. Un plan se borra al cerrarse: lo que vale queda en `CHANGELOG.md`, los
[ADR](../decisions/) y [docs/methodology/](../methodology/). Estado al 2026-11-11.

| Estado | Significa |
|---|---|
| `resuelto` | Cerrado. Incluye lo medido y descartado: la decisión está tomada y documentada |
| `pendiente` | Empezado, o listo y esperando una ejecución, un dato o una decisión |
| `por hacer` | Definido y sin empezar |

## Planes

| Plan | Estado | Dónde está |
|---|---|---|
| Coherencia entre código y documentación (C1–C8), versión 1.1.0 | resuelto | `tests/test_documentacion.py`, `CONTRIBUTING.md` |
| Presentación por forma de resultados | resuelto | [ADR 0010](../decisions/0010-presentation-by-result-shape.md) |
| Multimedia | resuelto | [ADR 0011](../decisions/0011-media-records-in-a-separate-lane.md) |
| Precisión desde la ingesta | pendiente | [precision-ingesta.md](../methodology/precision-ingesta.md), [ADR 0009](../decisions/0009-structural-preparation-by-default.md) |
| Plan V4 (bancos, memoria, sinónimos, intención) | resuelto | [v4-results.md](../methodology/v4-results.md), [ADR 0007](../decisions/0007-versioned-lexical-sources.md) |
| Expansión de pasajes (doc2query) | resuelto (descartado) | [doc2query.md](../methodology/doc2query.md) |
| Retiro del motor v1 | resuelto | [ADR 0012](../decisions/0012-retire-the-v1-engine.md) |
| Línea clave en las fuentes | pendiente | [ADR 0013](../decisions/0013-key-line-in-ranked-sources.md): implementada y apagada |
| Varias preguntas en un mensaje | resuelto | [ADR 0014](../decisions/0014-several-questions-in-one-message.md) |
| Laboratorio del reranker: diagnóstico (C1–C6, oclusión, sondas) | resuelto | `laboratorio_reranker/bitacora.md`, OBS-0001 a OBS-0015 |
| Laboratorio: experimento 1 (afinado sin maestro) | resuelto (sin mejora) | bitácora, OBS-0017 |
| Laboratorio: experimento 2 (edición de pesos) | por hacer (en pausa) | [experimento-reranker.md](experimento-reranker.md#experimento-2-edición-de-pesos-en-pausa) |
| **Laboratorio: experimento 3 (techo y maestro)** | pendiente | [experimento-reranker.md](experimento-reranker.md) |
| **Motor v2: evaluación reservada y presentación completa** | pendiente | [abajo](#motor-v2-lo-que-falta) |
| **Conversación en v2** | por hacer | [abajo](#conversación-en-v2) |
| **Fuentes tabulares** | por hacer | [abajo](#fuentes-tabulares) |
| **Usabilidad** | por hacer | [usabilidad.md](usabilidad.md) |
| **Negocio y promoción** | por hacer | documento local de Claudio, sin publicar en el repositorio |

## Tareas abiertas

Lo que queda dentro de cada plan no resuelto. El detalle de cada una está en el documento del plan.

| Plan | Tarea | Estado |
|---|---|---|
| Precisión desde la ingesta | F3.3 (condicional) | por hacer |
| | F4.3 | pendiente (espera a Claudio) |
| Presentación | P5 (opcional, solo a pedido) | por hacer |
| Línea clave | Vectores de línea calculados al indexar; combinar denso con lector | por hacer |
| | Encenderla por defecto | pendiente (decisión de Claudio, después de medir) |
| Motor v2 | 1. Evaluación reservada | por hacer |
| | 2. Puerta de promoción | por hacer |
| | 3. Presentación completa (párrafos, listas, tablas con referencia por celda) | por hacer |
| | 5. Comparar el parser propio con Docling | por hacer |
| | Campos del paquete de idioma que solo leía v1 ([ADR 0012](../decisions/0012-retire-the-v1-engine.md)) | por hacer |
| Conversación en v2 | M0.1 a M3, A1, A2, S1, S2 | por hacer |
| Fuentes tabulares | (2) identidad y tonos, (3) contrato tabular, (4) consulta exacta, (5) conector | por hacer |
| Experimento 3 | Paso 0: arreglar la medición (etiquetas, vista del hijo, línea de rasgos) | por hacer |
| | Paso 1: empate por margen | por hacer |
| | Paso 2: techo con maestros | pendiente (listo para correr en Kaggle) |
| | Paso 3: datos del dominio | por hacer |
| | Paso 4: entrenar con maestro | pendiente (listo sobre el conjunto v2) |
| | Paso 5: confirmar con tres semillas y la prueba | por hacer |
| | Registrar en la bitácora la sesión de diagnóstico del experimento 1, si se corrió | pendiente |
| Usabilidad | U1 a U5 | por hacer |
| Versión | Publicar lo que está en *Unreleased* del `CHANGELOG.md` | por hacer |

## Documentos

Qué describe el producto de hoy y qué se conserva como evidencia de lo medido.

### Decisiones (ADR)

| ADR | Estado |
|---|---|
| [0001](../decisions/0001-non-generative-answers.md) respuestas no generativas | resuelto, vigente |
| [0002](../decisions/0002-registry-and-versioned-configuration.md) registro y configuración versionada | resuelto, vigente |
| [0003](../decisions/0003-onnx-and-profiles.md) ONNX en CPU y perfiles | resuelto, vigente |
| [0004](../decisions/0004-lexical-cascade-and-removal-of-regex-guards.md) cascada léxica | resuelto, histórico (motor v1) |
| [0005](../decisions/0005-deterministic-query-understanding.md) comprensión determinista de la consulta | resuelto, vigente en parte (ortografía y sinónimos; el resto era de v1) |
| [0006](../decisions/0006-conversation-memory.md) memoria de conversación | pendiente: sus cifras son de v1; v2 no la usa (plan de conversación) |
| [0007](../decisions/0007-versioned-lexical-sources.md) fuentes léxicas versionadas | resuelto, vigente |
| [0008](../decisions/0008-proactive-posture-and-metadata-similarity.md) postura proactiva | resuelto, histórico (motor v1) |
| [0009](../decisions/0009-structural-preparation-by-default.md) preparación estructural | resuelto, vigente |
| [0010](../decisions/0010-presentation-by-result-shape.md) presentación por forma | resuelto, vigente |
| [0011](../decisions/0011-media-records-in-a-separate-lane.md) audio y vídeo | resuelto, vigente |
| [0012](../decisions/0012-retire-the-v1-engine.md) retiro de v1 | resuelto, vigente |
| [0013](../decisions/0013-key-line-in-ranked-sources.md) línea clave | pendiente: implementada y apagada |
| [0014](../decisions/0014-several-questions-in-one-message.md) varias preguntas | resuelto, vigente |

### Notas de metodología

| Nota | Estado |
|---|---|
| [motor-v2](../methodology/motor-v2.md), [fuentes-v2](../methodology/fuentes-v2.md), [preparacion-estructural](../methodology/preparacion-estructural.md), [retrieval](../methodology/retrieval.md), [multilingual](../methodology/multilingual.md), [evaluation](../methodology/evaluation.md) | resuelto, vigente |
| [reranker](../methodology/reranker.md) | pendiente: la tabla de `medium` es anterior al reranker por idioma |
| [precision-ingesta](../methodology/precision-ingesta.md) | pendiente: sigue al plan del mismo nombre |
| [motor-v2-diagnostico](../methodology/motor-v2-diagnostico.md), [motor-v2-mejoras-lectura](../methodology/motor-v2-mejoras-lectura.md), [consejo-v2](../methodology/consejo-v2.md), [doc2query](../methodology/doc2query.md) | resuelto, histórico (mediciones cerradas) |
| [calibration](../methodology/calibration.md), [policy](../methodology/policy.md), [lexical](../methodology/lexical.md), [reader](../methodology/reader.md), [informal-paraphrases](../methodology/informal-paraphrases.md), [v4-results](../methodology/v4-results.md) | resuelto, histórico (motor v1) |
| `auditoria-2026-10-08/`, `evaluacion-v2/`, `mediciones/`, `modelos-heavy-2026-10-08/` | resuelto, histórico (evidencia) |

### Guías

Las diez guías de [docs/guide/](../guide/) y sus pares de [docs/es/guia/](../es/guia/) están vigentes;
`tests/test_documentacion.py` comprueba que coincidan con el código.

### Laboratorio del reranker

| Documento | Estado |
|---|---|
| `laboratorio_reranker/README.md` | resuelto: diseño y diagnóstico |
| `laboratorio_reranker/bitacora.md` | pendiente: sigue abierta |
| `laboratorio_reranker/conjunto_v2.md` | resuelto: conjunto congelado el 2026-11-08 |
| `laboratorio_reranker/experimento1_afinado.md` | resuelto: una semilla, sin mejora |
| `laboratorio_reranker/experimento2_edicion.md` | por hacer: en pausa |
| `laboratorio_reranker/kaggle.md` | pendiente: guía del experimento 3 |

## Ramas

Estado: `por hacer`. Todas las ramas locales y remotas, menos `lab061126`, ya están fusionadas en `main` y se pueden
borrar sin perder nada. `lab061126` está directamente encima de `main`: unificar es un avance rápido de `main` y,
después, cambiar en `laboratorio_reranker/kaggle.md` y en los dos notebooks el `-b lab061126` del clon.

## Motor v2: lo que falta

Contexto: [mapa de capas](../methodology/motor-v2.md), [fuentes ordenadas](../methodology/fuentes-v2.md),
[diagnóstico](../methodology/motor-v2-diagnostico.md) y [mejoras de lectura](../methodology/motor-v2-mejoras-lectura.md).
Hecho: frontera común de motor, recorrido mínimo, comparador pareado (`herramientas/evaluacion/comparar_motores.py`),
preparación estructural, navegación de fuentes, presupuesto de consulta (2 500 ms), retiro de v1 y varias preguntas
por mensaje. El «consejo» de rerankers se retiró.

Por hacer, y todavía sin criterios cumplidos:

1. **Evaluación reservada.** Separar familias de documentos entre desarrollo y reserva, congelar criterios antes de
   abrirla, y revisar a mano casos reales (sujeto, valores, unidades, completitud, citas). Un LLM no es juez.
2. **Puerta de promoción.** Mejora neta sin fallos críticos nuevos; regresiones por idioma, perfil y estructura
   explicadas; p95 y memoria dentro de lo fijado para la CPU objetivo; regresión general con modelos; instalación,
   migración, reindexación y rollback probados en una copia de proyecto.
3. **Presentación completa.** Bloques de párrafos, listas y tablas con referencia por celda en API y widget;
   conversación e idiomas anunciados acreditados.
4. ~~**Retiro de v1**~~ resuelto el 2026-10-23 (ADR 0012): selector, cascada y reglas antiguas fuera; una configuración
   con `pipeline: v1` se carga como v2.
5. **Preparación documental:** comparar el parser propio con Docling por fidelidad y costo en CPU.

## Conversación en v2

**Problema.** Con v2 como único motor tres cosas no funcionan:

1. **No hay memoria de conversación.** `MemoriaConversacion` (`ipsis/consulta/seguimiento.py`) se conserva, pero
   ya no la crea `construir_motor` (solo la creaba la rama v1, retirada). «¿Y para extranjeros?» se busca sola. Las
   cifras del [ADR 0006](../decisions/0006-conversation-memory.md) (36/38 seguimientos en español) son de v1.
2. **Ambigüedad sin umbral.** La forma `variants` dice «Depende de tu caso» aunque la pregunta ya nombre el caso
   («¿cuántas horas tiene la Práctica II?»).
3. **Ni abstención ni aviso de «parecido».** «¿Capital de Mongolia?» muestra tres tarjetas; «tornillo M8 inox» muestra
   «M8 zincado» sin avisar.

**Invariantes de la memoria** (no se negocian; si una medición mejora rompiendo uno, no se adopta):

- **I1–I2 Aislamiento.** La conversación la emite el servidor (token opaco `secrets.token_urlsafe(24)`). Un token
  desconocido o vencido no recupera memoria. `session_id` solo pagina. Se prueba con hilos intercalados.
- **I3–I5 Qué entra.** Solo raíces del corpus con `df > 0` (núcleo ≤ 3 términos, ≤ 4 temas previos), nunca texto libre. El
  vocabulario de los pasajes no se toma sin señal: solo por `context_source` (un `chunk_id` abierto por la persona y
  publicado en el último turno de esa conversación).
- **I6–I7 Sin distracción.** Al heredar se busca con la pregunta interpretada y con la propia, intercaladas sin sumar
  votos. Qué texto recibe el reranker se decide midiendo; el lector destaca sobre la pregunta propia.
- **I8–I9 Reglas.** Las de ADR 0006: un cambio de tema deliberado no arrastra el anterior, una pregunta fuera de dominio no
  cambia el tema. Solo una pregunta nueva avanza la conversación (no la continuación, la ayuda, la cortesía ni un error).
- **I10–I11 Visible y acotada.** La API publica lo heredado (`interpreted`); el widget muestra «También busqué: *…*» con un
  botón para quitarlo y «Nueva conversación». Se mantienen `expiry_minutes` (30) y `max_sessions` (1 024).

**Reglas fijas:** sin generación (ADR 0001; texto nuevo solo en `recursos/voz` o `recursos/idiomas`, en los tres idiomas);
apagado hasta M3 (`conversation.enabled_v2: false` deja v2 exactamente como hoy); `herencia_indebida` = 0 en los tres
idiomas es condición de cualquier cambio; medir en `dev`, informar en `test`; documentos reales fuera del repo;
nunca inventar cifras.

**Fases** (una tarea por sesión; las marcadas con ⚠ cambian la conducta por defecto y piden aprobación). Todas están
`por hacer`:

| Fase | Contenido | Pendiente de decidir |
|---|---|---|
| M0.1 | `tests/datos/banco_conversaciones/medir.py` sobre v2 (las cifras de v1 solo se pueden reproducir con una copia anterior del código): herencia correcta, indebida y perdida, hit@1/@3 | |
| M0.2 | Banco encadenado (`encadenado.py`): las preguntas independientes de `banco_consultas` y `banco_informal`, aisladas frente a seguidas en una conversación | |
| M0.3 | Seguimientos informales por idioma, con métrica aparte | ⚠ quién los escribe (recomendado: el agente propone 10 por idioma y la persona corrige) |
| M1.1 | Conversación emitida por el servidor (`MemoriaConversacion.emitir`, campo `conversation`) | ⚠ si `conversation` aparece con la opción apagada (recomendado: no) |
| M1.2 | Resolución en `MotorV2._consultar` tras cortesía y ortografía, con intercalado | |
| M1.3 | Experimento: vocabulario del pasaje (sí/no) y reranker con la interpretada o la propia. Se descarta toda variante con `herencia_indebida > 0` o delta encadenado negativo | ⚠ elección de variante a la vista de la tabla |
| M2.1 | `context_source` validado y señal desde el widget | |
| M2.2 | Lo heredado visible y reversible | |
| M3 | Activación por defecto, ADR nuevo, nota en ADR 0006, CHANGELOG, README | ⚠ aprobación |
| A1 | `variants` exige que la pregunta no nombre el alcance ni los rasgos de las fuentes 1 y 2; en `medium`, además `margen < ambiguity_margin` | ⚠ banco real y valor de `ambiguity_margin` (recomendado: activar la regla y el margen solo si separa en `test`) |
| A2 | El caso elegido en «Elige tu caso» queda en el tema (requiere M2.1 y A1) | |
| S1 | Abstención fuera de dominio: ningún término de contenido con `df > 0` tras ortografía, sinónimos y alias. 0 abstenciones falsas en los bancos respondibles | ⚠ aprobación con la tabla |
| S2 | «No encontré exactamente eso; esto es lo más parecido» cuando los términos distintivos (códigos, cifras, medidas) no están en ninguna fuente | ⚠ forma del mensaje (recomendado: repetir solo términos con dígitos o códigos) |

A1 usa el mismo margen del reranker que el paso 1 del [experimento del reranker](experimento-reranker.md): conviene
medirlos juntos.

**Límites.** La memoria vive en el proceso: con varias réplicas una conversación solo sigue si cae siempre en el mismo
proceso (hoy Docker corre uno). Recargar la página empieza otra conversación. Los bancos son pequeños y los escribió el
mismo asistente que construye el sistema: las cifras orientan, no prueban. No se agrega un umbral de puntaje para abstenerse
sin calibrar con preguntas de personas reales.

## Fuentes tabulares

Propuesta, sin implementar. Hoy `ipsis` lee XLSX, XLS, CSV y TSV y localiza registros (fila con encabezados y
coordenadas); no calcula existencias ni suma filas, no tiene conector de base de datos ni sincronización, y repetir `load` no
reemplaza con seguridad un inventario. La clave del widget es pública: no separa datos por persona, rol ni bodega. Lo único
hecho es neutralizar el banco de ayuda de v2 (asistente multipropósito que recupera de las fuentes configuradas y muestra
su procedencia).

Principios de la propuesta:

- **Consulta exacta, no ranking.** Registro por clave y campos configurados, con su origen y fecha de corte. Estados:
  `ok`, `not_found`, `ambiguous`, `field_unavailable`, `stale`, `source_unavailable`. Un cero, una celda vacía y la ausencia
  de registro son estados distintos. El ranking documental nunca decide valores ni agregaciones.
- **Mapeo explícito por fuente.** El administrador declara clave, campos, tipos, unidades y alias (válidos solo en esa
  fuente). Si cambia una columna, la actualización falla; no se elige otra por parecido.
- **Vista aprobada, solo lectura.** Se lee una vista con tablas, columnas y filas listadas; todo lo no configurado se deniega.
  Lo excluido no llega a exportaciones, embeddings, payloads, contexto, logs ni copias. Públicos distintos exigen índices
  separados o autenticación que cubra todas las rutas de lectura. Los secretos viven en el entorno; las consultas están
  predefinidas y parametrizadas.
- **Snapshots completos y atómicos.** Se prepara el índice nuevo fuera del activo y se publica junto con registros, catálogo y
  manifiesto. Si falla, se conserva la generación anterior con su fecha y se rechazan valores exactos al vencer el límite. Una
  revocación de permisos bloquea de inmediato. Un escaneo periódico no es «tiempo real».

Orden: (1) ayuda neutral del motor, resuelto; (2) migrar identidad y tonos de v1 preservando nombres elegidos; (3) contrato
tabular con pruebas de alias, claves compuestas, nulos y cambio de esquema; (4) consulta exacta con aislamiento por audiencia;
(5) conector y sincronización sobre un motor de base de datos concreto. Por definir al implementar: el primer motor, la
audiencia del inventario y la antigüedad máxima admisible.
