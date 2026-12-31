# Trabajo pendiente

Solo lo que sigue abierto. Un plan se borra al cerrarse o al descartarse: lo que vale queda en `CHANGELOG.md`, los
[ADR](../decisions/) y las [notas](../methodology/README.md). Al 2026-12-31 hay tres:

- [Memoria de conversación: activarla](#memoria-de-conversación-activarla): está hecha y viene apagada.
- [Cuando no hay una respuesta clara](#cuando-no-hay-una-respuesta-clara): el caso ya nombrado y las preguntas ajenas. Sin iniciar.
- [Preguntas que se calculan](#preguntas-que-se-calculan): «¿cuántos pedidos hay?», «el más caro». Sin iniciar.

Falta además medir todo con documentos y preguntas de personas reales: casi todas las cifras del repositorio vienen de bancos
sintéticos o de textos públicos.

## Memoria de conversación: activarla

`conversation_memory` ya funciona en el motor, la API, el widget y la consola ([ADR 0019](../decisions/0019-conversation-memory-in-v2.md)).
Viene apagada. Queda:

- **Corregir los seguimientos informales** (`tests/datos/banco_conversaciones/*/informales.yaml`): los propuso el mismo asistente
  que construye el sistema, así que una persona tiene que revisar si alguien preguntaría así.
- **Decidir si se enciende en los proyectos nuevos**, con la tabla del ADR y, mejor, con conversaciones reales. Los existentes no cambian solos.
- **Que el caso que la persona pone al frente quede en el tema.** Hoy abrir «Práctica II» solo ayuda a reconocer el seguimiento;
  no se suma a la búsqueda.

Lo que no se negocia al tocarla: `herencia_indebida` = 0 en los tres idiomas; lo heredado siempre se ve y se quita; solo se suman
palabras que la persona escribió y que están en los documentos; la conversación la emite el servidor; un cambio de tema no arrastra
el anterior.

## Cuando no hay una respuesta clara

Dos cosas no funcionan, y ninguna es de la memoria:

1. **El caso ya nombrado.** La forma `variants` dice «Depende de tu caso» aunque la pregunta ya lo nombre («¿cuántas horas tiene la
   Práctica II?»). Propuesta: exigir que la pregunta no nombre el alcance ni los rasgos de las dos primeras fuentes.
2. **Ni abstención ni aviso de «parecido».** «¿Capital de Mongolia?» muestra tres fuentes; «tornillo M8 inox» muestra «M8 zincado»
   sin avisar. Propuestas: no responder si ningún término de contenido está en los documentos tras corregir erratas y buscar
   sinónimos (con cero abstenciones falsas en los bancos respondibles), y decir «no encontré exactamente eso» cuando falta un código,
   una cifra o una medida.

Las dos cambian la conducta por defecto: piden aprobación con la tabla a la vista. No se agrega un umbral de puntaje para abstenerse
sin calibrarlo con preguntas de personas reales.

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
