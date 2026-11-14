# Experimento 3 del reranker: primero el techo, después un maestro

Estado: **pendiente.** Herramientas listas y probadas en CPU con datos mínimos (2026-11-11); falta la primera sesión
en Kaggle. Reemplaza al experimento 1 (afinado sin maestro) y deja en pausa el experimento 2 (edición de pesos).

Dónde está cada cosa:

| Qué | Dónde |
|---|---|
| Cómo correrlo en Kaggle | [`laboratorio_reranker/kaggle.md`](../../laboratorio_reranker/kaggle.md) |
| Observaciones y cifras | [`laboratorio_reranker/bitacora.md`](../../laboratorio_reranker/bitacora.md) |
| Datos congelados | [`laboratorio_reranker/conjunto_v2.md`](../../laboratorio_reranker/conjunto_v2.md) |
| Protocolos anteriores | [`experimento1_afinado.md`](../../laboratorio_reranker/experimento1_afinado.md), [`experimento2_edicion.md`](../../laboratorio_reranker/experimento2_edicion.md) |

## El problema

En español, `medium` deja la fuente correcta entre las tres primeras casi siempre, pero no siempre en el primer
puesto:

| Medición | hit@1 | hit@3 |
|---|---|---|
| Motor completo, banco real (64 preguntas) | 0,828 | 0,906 |
| bge solo, banco real (61 con la correcta entre los candidatos) | 0,787 | 0,951 |
| bge solo, NoMIRACL `test` (1 408 preguntas) | 0,813 | 0,949 |

El afinado del experimento 1 no movió hit@1 en desarrollo (OBS-0017).

## Por qué no funcionó el experimento 1

1. **Poco del error es del modelo.** De los 15 errores del banco real, 9 son del reranker (formulación y tema sobre
   aspecto). Los otros 6 son etiquetas del banco (3), la vista sin la respuesta (1) y la línea de rasgos (2)
   (OBS-0009). Esos arreglos no se cerraron.
2. **Los datos no enseñan el fallo.** La oclusión pidió negativas del mismo tema y otro aspecto, con las vistas del
   motor (OBS-0010). El conjunto v2 es 80 % SQAC y MLQA: tramos de dos oraciones de Wikipedia y de noticias.
3. **La prueba primaria es la de menor margen.** bge ya se entrenó con MIRACL en español. Ahí se buscaba una
   mejora neta de 1,5 puntos con potencia 0,75.
4. **La selección concentra el ruido de etiquetas.** Cada grupo usa el positivo que bge puntúa peor y las
   negativas que pone por encima: los pares donde modelo y etiqueta más discrepan.
5. **Nada ancla el modelo al base.** Solo entropía cruzada: el máximo aparece a un cuarto de época y hit@3 baja de
   0,963 a 0,955.
6. **Nunca se midió si hay margen.** No se comprobó si un reranker más fuerte ordena bien lo que bge ordena mal.

## Pasos y puertas

Cada paso tiene una puerta fijada antes de correrlo. Si no se cumple, el experimento se detiene y se registra como
resultado negativo.

| Paso | Qué se hace | Puerta | Dónde corre | Estado |
|---|---|---|---|---|
| 0 | Arreglar la medición: etiquetas del banco real, vista del hijo y línea de rasgos; nueva línea base | Queda claro cuánto error es del modelo | PC | por hacer |
| 1 | Presentar como empate cuando el margen entre el primero y el segundo es chico | El error visible baja sin subir la latencia | PC | por hacer |
| 2 | **Techo:** puntuar el desarrollo con maestros grandes | El mejor maestro gana a bge por 2 puntos netos o más de hit@1, con McNemar p < 0,05, en NoMIRACL `dev` formal e informal | Kaggle | pendiente (listo para correr) |
| 3 | Datos del dominio: documentos públicos preparados con el motor, preguntas formales e informales, negativas = hermanos que trae la búsqueda híbrida | 5 000 grupos o más y una prueba reservada de 300 preguntas o más, parte escritas por personas | PC y Claude | por hacer |
| 4 | Entrenar con maestro: filtro de etiquetas y destilación | Algún brazo gana al control y al base en desarrollo sin perder hit@3 | Kaggle | pendiente (listo sobre el conjunto v2) |
| 5 | Confirmar: tres semillas de la configuración ganadora, int8 y la prueba, una sola vez | Los criterios del experimento 1 (abajo) | Kaggle y PC | por hacer |

Los pasos 2 y 4 se pueden correr ya sobre el conjunto v2. El paso 3 cambia los datos y repite el 4.

### Paso 1: lo medido hasta ahora (OBS-0018)

Sobre los 61 casos del banco real ya puntuados (int8, lote 2). Muestra chica y preguntas escritas por Claude: orienta,
no prueba.

- Fusionar el orden híbrido con el del reranker **empeora**: hit@1 pasa de 48/61 a 45 o 46/61. Descartado.
- El margen entre el primero y el segundo separa aciertos de errores: mediana de 1,97 logits en los aciertos y de
  0,54 en los errores.

| Margen mínimo | Preguntas cubiertas | Primer puesto correcto |
|---|---|---|
| 0,5 logits | 47/61 | 85 % |
| 1 logit | 37/61 | 92 % |
| 2 logits | 25/61 | 96 % |

Falta medirlo dentro del motor y decidir la forma en el widget ([ADR 0010](../decisions/0010-presentation-by-result-shape.md)).

### Paso 2: maestros

`kaggle_run.py --etapas techo` puntúa `nomiracl-dev`, `nomiracl-dev-informal` y `sqac-dev` (700 preguntas por
archivo) con cada maestro y los compara con bge en las mismas preguntas.

| Alias | Modelo | Tipo |
|---|---|---|
| `qwen3-4b` | `Qwen/Qwen3-Reranker-4B` | modelo de lenguaje que responde sí o no |
| `bge-gemma` | `BAAI/bge-reranker-v2-gemma` | modelo de lenguaje que responde sí o no |
| `qwen3-0.6b` | `Qwen/Qwen3-Reranker-0.6B` | lo mismo, del tamaño de bge |

Qué se lee del resultado:

- **El maestro gana con claridad:** hay margen y hay maestro. Se sigue al paso 4.
- **El maestro falla en las mismas preguntas** (`fallan_los_dos` alto, rescate bajo): el error es ruido de
  etiquetas o falta de información en el pasaje. No se afina; el esfuerzo va al paso 1.
- **Gana solo el de 0,6 B:** candidato a reemplazo directo, sin entrenar. Se mide su costo en CPU.

### Paso 4: brazos

Todos con LoRA en las 24 capas, lr 5e-5, una época, semilla 13 y parada por hit@1 sobre todo el desarrollo.

| Brazo | Qué cambia | Qué responde |
|---|---|---|
| `control` | nada (mejor configuración del experimento 1) | referencia de la misma sesión |
| `filtrado` | el maestro descarta grupos con positivo dudoso y negativas probablemente falsas | ¿el problema era el ruido de etiquetas? |
| `destilado` | lo anterior, y la pérdida suma la KL contra la distribución del maestro (peso 0,5, temperatura 2) | ¿imitar al maestro ancla y mejora? |

Reglas del filtro (solo usan el orden dentro del grupo, así que no dependen de la escala del maestro):

- se descarta el **grupo** si el maestro deja el positivo por debajo del cuarto puesto;
- se descarta la **negativa** que el maestro puntúa igual o más que el positivo.

La temperatura de la destilación es el parámetro menos seguro: se revisa con los puntajes del maestro que trae el
zip antes de correr las semillas del paso 5.

### Criterios del paso 5

Cambia el criterio primario: en el experimento 1 era mejorar hit@1 en `nomiracl-test`; ahora NoMIRACL es de
retención y el primario es la prueba del dominio. Los demás criterios son los mismos.

1. hit@1 en `nomiracl-test` no baja frente al base (McNemar);
2. hit@3 en `nomiracl-test` no baja más de 0,5 puntos;
3. hit@1 en `nomiracl-test-informal` no baja;
4. sin pérdida en la retención;
5. p95 de latencia dentro de ±10 % del base, en la misma CPU;
6. **nuevo y primario cuando exista la prueba del dominio (paso 3):** hit@1 mejor que el base con McNemar p < 0,05.

Mientras no exista la prueba del dominio, un brazo que cumpla 1 a 5 se considera **candidato**, no resultado.

## Qué no cambia

- La regla «sin juez externo» vale para desarrollo y prueba. El maestro solo da etiquetas blandas al entrenamiento.
- La prueba se mide una vez, al final, en el PC y en int8.
- Los documentos del cliente no entran al entrenamiento ni salen del PC.
- El producto sigue sin entrenar en el cliente: si hay modelo, se entrena una vez y se publica.

## Experimento 2 (edición de pesos): en pausa

Solo se hace la línea base manual (quitar una dirección por capa, un día de trabajo). Si no mueve hit@1 en
desarrollo, no se construye el arnés de Astra ni se pagan las corridas: las sondas ya dicen que ninguna dirección
lineal rescata los errores (OBS-0011). Estado: por hacer.

## Pendientes de registro

- La sesión de diagnóstico del experimento 1 (LoRA lr 1e-4 frente a lr 5e-5 con MIRACL ×3) no está en la bitácora.
  Si se corrió en Kaggle, falta copiar sus cifras a continuación de OBS-0017.
