# Trabajo pendiente

Solo lo que sigue abierto. Un plan se borra al cerrarse o al descartarse: lo que vale queda en `CHANGELOG.md`, los
[ADR](../decisions/) y las [notas](../methodology/README.md). Al 2026-12-30 hay dos, y ninguno está iniciado:

- [Conversación en v2](#conversación-en-v2): que «¿y para extranjeros?» recuerde de qué se hablaba.
- [Preguntas que se calculan](#preguntas-que-se-calculan): «¿cuántos pedidos hay?», «el más caro».

Falta además medir todo con documentos y preguntas de personas reales: casi todas las cifras del repositorio vienen de bancos
sintéticos o de textos públicos.

## Conversación en v2

Abierto el 2026-10-19, sin iniciar.

**Problema.** Tres cosas no funcionan:

1. **No hay memoria de conversación.** `MemoriaConversacion` (`ipsis/consulta/seguimiento.py`) se conserva, pero
   nada la usa. «¿Y para extranjeros?» se busca sola. Las cifras del
   [ADR 0006](../decisions/0006-conversation-memory.md) (36/38 seguimientos en español) son del motor v1, ya retirado.
2. **Ambigüedad sin umbral.** La forma `variants` dice «Depende de tu caso» aunque la pregunta ya nombre el caso
   («¿cuántas horas tiene la Práctica II?»).
3. **Ni abstención ni aviso de «parecido».** «¿Capital de Mongolia?» muestra tres fuentes; «tornillo M8 inox» muestra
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

**Fases** (una tarea por sesión; las marcadas con ⚠ cambian la conducta por defecto y piden aprobación):

| Fase | Contenido | Pendiente de decidir |
|---|---|---|
| M0.1 | `tests/datos/banco_conversaciones/medir.py` sobre v2: herencia correcta, indebida y perdida, hit@1/@3 | |
| M0.2 | Banco encadenado (`encadenado.py`): las preguntas independientes de `banco_consultas` y `banco_informal`, aisladas frente a seguidas en una conversación | |
| M0.3 | Seguimientos informales por idioma, con métrica aparte | ⚠ quién los escribe (recomendado: el agente propone 10 por idioma y la persona corrige) |
| M1.1 | Conversación emitida por el servidor (`MemoriaConversacion.emitir`, campo `conversation`) | ⚠ si `conversation` aparece con la opción apagada (recomendado: no) |
| M1.2 | Resolución en `MotorV2._consultar` tras cortesía y ortografía, con intercalado | |
| M1.3 | Experimento: vocabulario del pasaje (sí/no) y reranker con la interpretada o la propia. Se descarta toda variante con `herencia_indebida > 0` o delta encadenado negativo | ⚠ elección de variante a la vista de la tabla |
| M2.1 | `context_source` validado y señal desde el widget | |
| M2.2 | Lo heredado visible y reversible | |
| M3 | Activación por defecto, un ADR nuevo, nota en ADR 0006, CHANGELOG, README | ⚠ aprobación |
| A1 | `variants` exige que la pregunta no nombre el alcance ni los rasgos de las fuentes 1 y 2; en `medium`, además `margen < ambiguity_margin` | ⚠ banco real y valor de `ambiguity_margin` (recomendado: activar la regla y el margen solo si separa en `test`) |
| A2 | El caso que la persona pone al frente queda en el tema (requiere M2.1 y A1) | |
| S1 | Abstención fuera de dominio: ningún término de contenido con `df > 0` tras ortografía y sinónimos. 0 abstenciones falsas en los bancos respondibles | ⚠ aprobación con la tabla |
| S2 | «No encontré exactamente eso; esto es lo más parecido» cuando los términos distintivos (códigos, cifras, medidas) no están en ninguna fuente | ⚠ forma del mensaje (recomendado: repetir solo términos con dígitos o códigos) |

**Límites.** La memoria vive en el proceso: con varias réplicas una conversación solo sigue si cae siempre en el mismo
proceso (hoy Docker corre uno). Recargar la página empieza otra conversación. Los bancos son pequeños y los escribió el
mismo asistente que construye el sistema: las cifras orientan, no prueban. No se agrega un umbral de puntaje para abstenerse
sin calibrar con preguntas de personas reales.

## Preguntas que se calculan

ipsis lee planillas, JSON y bases de datos y encuentra sus registros ([ADR 0018](../decisions/0018-one-way-to-read-any-table.md)).

«¿Cuántos pedidos hay?», «el más caro», «los de marzo», «total de stock». El ranking encuentra
registros, no cuenta ni ordena, y nunca debe decidir una suma. Con el esquema descubierto se puede consultar la copia de forma exacta:
plantillas fijas de consulta (contar, filtrar, ordenar, sumar) sobre columnas y valores reconocidos en la pregunta, sin generar SQL
libre. Principios que siguen en pie:

- Estados separados: `ok`, `not_found`, `ambiguous`, `field_unavailable`, `stale`. Un cero, una celda vacía y la ausencia de registro no son lo mismo.
- Mostrar siempre qué se entendió (tabla, columna y filtro) y las filas usadas. Si hay más de una lectura, mostrarlas y no elegir.
- La clave del widget es pública: no separa datos por persona, rol ni bodega. Públicos distintos exigen índices separados o
  autenticación en todas las rutas de lectura.

**Límite actual.** Cada fila es un registro del índice (unos 50 KB de memoria al indexar); por eso una base admite 200.000 celdas. Las
consultas exactas también quitarían ese límite.
