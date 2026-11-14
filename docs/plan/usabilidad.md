# Plan de usabilidad

Estado: **por hacer.** Escrito el 2026-11-11. Ninguna tarea está empezada.

Objetivo: que una persona que no conoce el proyecto lo pruebe en un minuto, lo instale en cinco y pueda decir qué le
sirvió y qué no, sin enviar sus documentos a nadie.

## Dónde se pierde hoy una persona nueva

| Momento | Qué pasa hoy | Fuente |
|---|---|---|
| Quiere probarlo | No hay demo pública: hay que instalar para ver algo | `README.md` |
| Instala | Se instala desde git con `uv tool install "ipsis @ git+…"`; no está en PyPI | `README.md`, `pyproject.toml` |
| Primer resultado | Seis órdenes: `init`, `models download`, `load`, `index`, `widget theme apply`, `serve` | `README.md` |
| Equipo modesto | En un portátil el presupuesto de 2,5 s alcanza para puntuar unos 4 de 10 candidatos, y nadie lo avisa | bitácora del laboratorio, OBS-0008 y OBS-0014 |
| Versión | El paquete dice 1.1.0, pero `main` ya trae varias preguntas por mensaje, el tema `glass`, la línea clave y Folio | `CHANGELOG.md`, sección *Unreleased* |
| Quiere opinar | Solo hay formularios de error y de mejora en GitHub; el producto no recoge nada | `.github/ISSUE_TEMPLATE/` |
| El primer puesto falla | La fuente correcta está en el segundo o tercer puesto y la interfaz presenta la primera como la mejor | [experimento-reranker.md](experimento-reranker.md) |

## Tareas

Estados: `por hacer` (sin empezar), `pendiente` (empezada o esperando una decisión), `resuelto`.

### U1. Probar sin instalar

| Tarea | Detalle | Estado |
|---|---|---|
| U1.1 Demo pública | Un Space de Hugging Face en CPU con documentos públicos (reglamentos de ejemplo), perfil `medium` y el widget real. Enlace arriba en el README | por hacer |
| U1.2 Imagen Docker publicada | `docker run` con una carpeta de documentos montada; publicada en el registro de contenedores de GitHub desde el flujo `servicio.yml` | por hacer |
| U1.3 Vídeo corto en el README | 30 segundos: pregunta informal, fuentes, contexto. Ya existen las grabaciones de `docs/assets/demo/` | por hacer |

### U2. Instalar y llegar al primer resultado

| Tarea | Detalle | Estado |
|---|---|---|
| U2.1 Publicar la versión pendiente | Etiquetar lo que hoy está en *Unreleased* (1.2.0) | por hacer |
| U2.2 PyPI | `uv tool install ipsis` y `pipx install ipsis`. Antes hay que comprobar que el nombre está libre | por hacer |
| U2.3 Una sola orden | `ipsis quickstart <carpeta>`: crea el proyecto, descarga modelos, carga, indexa y abre la demo. Las seis órdenes siguen existiendo | por hacer |
| U2.4 Aviso de equipo lento | Al arrancar, medir el costo por par del reranker y decir cuántos candidatos caben en el presupuesto; sugerir `light` o menos candidatos si no caben | por hacer |
| U2.5 `ipsis doctor` con siguiente paso | Cada problema detectado termina con la orden que lo arregla | por hacer |

### U3. Que el segundo puesto no se vea como un error

Depende del paso 1 del [experimento del reranker](experimento-reranker.md).

| Tarea | Detalle | Estado |
|---|---|---|
| U3.1 Empate por margen | Cuando el margen entre el primero y el segundo es chico, el widget presenta las fuentes como alternativas del mismo nivel | por hacer |
| U3.2 Línea clave | Precalcular los vectores de línea al indexar y combinar denso con lector antes de encenderla ([ADR 0013](../decisions/0013-key-line-in-ranked-sources.md)) | por hacer |

### U4. Feedback dentro del producto

Sin telemetría y sin procesos siempre activos: todo queda en el servidor de quien instala, apagado por defecto.

| Tarea | Detalle | Estado |
|---|---|---|
| U4.1 «¿Era esto?» | Dos botones por fuente en el widget. Guarda la pregunta, el puesto y el voto en un archivo local | por hacer |
| U4.2 Puesto abierto | Registrar qué puesto abre la persona (la señal `context_source` del plan de conversación). Da el hit@1 real de uso | por hacer |
| U4.3 `ipsis feedback export` | Exporta el registro sin texto de documentos, para revisarlo o compartirlo por decisión propia | por hacer |
| U4.4 `ipsis feedback` | Abre un informe en GitHub con la salida de `ipsis doctor`, sin documentos ni preguntas | por hacer |
| U4.5 Discusiones en GitHub | Activar Discussions con categorías de preguntas y de casos de uso | por hacer |

Las preguntas reales que deja U4 son lo que le falta al laboratorio: hoy todos los bancos los escribió Claude.

### U5. Documentación para quien llega

| Tarea | Detalle | Estado |
|---|---|---|
| U5.1 README en tres pantallas | Qué es, demo, instalación en tres líneas; el resto baja a las guías | por hacer |
| U5.2 «Cuándo no usar ipsis» | Una sección honesta: no resume, no razona entre documentos, no responde lo que no está escrito | por hacer |
| U5.3 Página de resultados | hit@1, hit@3 y latencia en CPU con los bancos públicos, y cómo reproducirlos | por hacer |
| U5.4 Notas de metodología al día | Las dos notas marcadas como pendientes en el [tablero](README.md#documentos) | por hacer |

## Orden y dependencias

| Semanas | Entrega | Depende de |
|---|---|---|
| 1 | U2.1, U2.2 | — |
| 1–3 | U2.3, U1.2, U1.1, U5.1 | U2.2 |
| 2–4 | U3.1, U2.4 | paso 1 del experimento |
| 3–5 | U4.1 a U4.5 | — |
| 5–6 | U5.2, U5.3, U1.3 | U1.1 |

## Cómo se sabe que funcionó

- Una persona nueva llega del README a la primera fuente en menos de cinco minutos, medido con tres personas que
  no conozcan el proyecto.
- La demo pública responde dentro de los 3 s del producto.
- Llega feedback de al menos una instalación que no sea la propia.

## Decisiones que quedan para Claudio

- Si U4 se activa por defecto en `--demo` o siempre queda apagado.
- Qué documentos públicos usa la demo.
- Si la demo pública corre `medium` o `light` (depende de la CPU del Space).
