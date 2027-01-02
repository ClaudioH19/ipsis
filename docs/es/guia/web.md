# Widget en tu sitio web

La integración tiene dos partes:

- el **servicio**, que corre en tu servidor (ver
  [despliegue.md](despliegue.md));
- el **widget**, un solo archivo `widget.js` sin dependencias que el
  servicio publica en `/widget.js`.

Para configurarlo en HTML, Astro, Svelte, React, Angular o Python, consulta
[integraciones web](integraciones.md): ejemplos ejecutables, CORS,
configuración y cómo conservar el widget al navegar entre rutas.

![El widget con una fuente abierta y las demás detrás](../../assets/widget-sources-es.png)

## Probar el widget y configurar el proyecto

Desde la carpeta de un proyecto, ejecuta `ipsis serve`. Abre
`/widget/demo.html` con el tema que ya tiene el proyecto y habilita
`/admin/panel`; la página de prueba enlaza al panel y `/` redirige a la página
de prueba. Pega en el panel el token de administración que se muestra en la
terminal. Si ya existe `IPSIS_ADMIN_TOKEN`, se reutiliza; si no, se crea un
token temporal para esta ejecución, sin guardarlo. Se conserva el modo de
producción, incluido HTTPS para el acceso remoto de administración.

Usa `ipsis serve --no-open` para no abrir el navegador. `--no-demo` desactiva
la página de prueba y evita que se abra; `--no-admin` desactiva el panel aunque
haya un token configurado. La API y los archivos del widget siguen
disponibles. Ejecuta `ipsis help serve` para ver todas las opciones.

## Orientación separada de los resultados

Con el motor v2, una sección de orientación se ubica sobre las fuentes
ordenadas. Usa un catálogo fijo de 142 mensajes para cada uno de español,
inglés y portugués, elegido según el idioma de los documentos del proyecto. Los
demás idiomas usan la orientación en inglés como respaldo. Las categorías
son `welcome`, `greeting`, `thanks`, `farewell`, `capability`, `tips`,
`searching`, `results`, `results_variants`, `results_documents`, `results_retry`, `continuation`,
`no_results`, `about`, `limits` y `examples`. Los catálogos YAML están en `ipsis/recursos/voz/` y son
independientes de los tonos y de las plantillas de fuentes existentes. Es texto
de interfaz: nunca evidencia documental ni respuestas generadas.

Las plantillas `results` y `continuation` pueden usar `{count}` (el número con
su sustantivo, ya en singular o plural del idioma: «3 resultados», «1
resultado»), `{n}` (el número solo) y `{query}` (lo que se buscó). El
encabezado «N resultados para …» llega solo a los lectores de pantalla. `results_variants` («puede depender de tu caso») y `results_documents` («lo encontré en varios documentos») reemplazan a `results` en la primera página cuando la API informa `result_shape: variants` o `documents` (tabla de `/ask`, más abajo, y `v2.presentation.enabled`); describen la página y nunca dicen cuál fuente responde. `results_documents` puede usar además `{n_docs}`, la cantidad de documentos distintos entre las fuentes que se ven. Con la forma `neutral`, o con un banco de mensajes sin estas dos categorías, se usa `results` como siempre. «Ninguna es la mía» usa `results_retry`. Las frases incluidas tienen 70 caracteres como máximo, porque son el título de la página. El
menú de ayuda es un icono «?» en el encabezado del asistente.

**Cómo buscar**, **Qué puedo hacer**, **Sobre el asistente**, **Alcance** y
**Ejemplos** rotan entre sus mensajes de forma local, sin enviar una consulta
de búsqueda. Los saludos, agradecimientos y despedidas escritos también van a
esta sección, y conservan las fuentes desplegadas y el botón de continuación.
Solo las expresiones de cortesía completas evitan la recuperación documental;
una consulta mixta como «hola, ¿cuál es el stock del producto A?» sigue
consultando el corpus.

**Varias preguntas en un mensaje.** Si el mensaje trae más de una pregunta, el widget muestra una sección por pregunta,
con un índice fijo desde tres: cada sección tiene la pregunta como título, su propio grupo de hojas
(en el orden del ranking de esa pregunta), su propio **Ninguna es la mía** y, si no encontró nada, su propio aviso. Una
fuente que es la mejor para dos preguntas aparece en las dos. Las preguntas que pasan del tope
(`v2.multi_question.max_questions`) se listan como botones que buscan cada una por separado. Un mensaje con una sola
pregunta se ve igual que antes.

La orientación se revela carácter por carácter, sin retrasar las peticiones de
red ni mostrar las fuentes carácter por carácter. Un mensaje nuevo cancela la animación anterior. Las
preferencias de movimiento reducido, incluso si cambian mientras se escribe,
muestran el texto completo; `ipsis widget style set animations.enabled=false`
también desactiva la escritura. Los lectores de pantalla reciben el mensaje
completo una sola vez, en lugar de actualizaciones por carácter. Los errores de
búsqueda aparecen en la orientación y dejan disponibles los resultados
existentes.

`GET /config` agrega `assistant_messages` (categoría → lista de textos fijos),
`suggested_questions`, `animations_enabled` y las etiquetas de orientación
localizadas en `interface`.

## Insertarlo

La forma más simple: pide el código ya armado y pégalo antes de `</body>`.

```bash
ipsis widget snippet --api https://asistente.tu-dominio.cl
ipsis widget snippet --api https://asistente.tu-dominio.cl --component   # como Web Component
```

Con la etiqueta `<script>`:

```html
<script src="https://asistente.tu-dominio.cl/widget.js"
        data-api="https://asistente.tu-dominio.cl"
        data-position="bottom-right" data-size="normal" data-launcher="bubble"
        defer></script>
```

O como Web Component:

```html
<ipsis-chat api="https://asistente.tu-dominio.cl" position="bottom-left"></ipsis-chat>
<script src="https://asistente.tu-dominio.cl/widget.js" defer></script>
```

Agrega el origen exacto de tu sitio a CORS
(`ipsis configure cors_origins=https://www.tu-sitio.cl`). Si usas claves de
widget (`data-widget-key`), recuerda que son públicas: identifican y limitan
el tráfico, no son un secreto.

Los atributos y valores están en inglés en todos los idiomas; los textos que
ve el visitante salen del idioma del proyecto.

## Ubicación, tamaño y lanzador

Se configuran en `config/styles.yaml` (sección `placement`) o con atributos
en la etiqueta. **Si el sitio declara un atributo, ese manda.**

| Opción | Atributo (`data-` en el `<script>`) | Valores |
|---|---|---|
| Posición | `position` | `bottom-right` (por defecto), `bottom-left`, `top-right`, `top-left`, `embedded` |
| Distancia al borde | `offset-x`, `offset-y` | píxeles (24 por defecto) |
| Capa | `z-index` | entero (2147483000 por defecto) |
| Tamaño del panel | `size` | `compact` (340×520), `normal` (390×600), `wide` (440×680) |
| Lanzador | `launcher` | `bubble` (botón redondo), `tab` (botón con el nombre), `hidden` |

Otros atributos: `title` y `greeting` (solo se usan si `/config` no
responde), `color` (acento) y `widget-key`.

**Incrustado.** El chat vive dentro de un contenedor de tu página, siempre
abierto, sin botón ni ventana flotante. El contenedor decide el alto:

```html
<div style="height:560px">
  <ipsis-chat api="https://asistente.tu-dominio.cl" mode="embedded"></ipsis-chat>
</div>
<script src="https://asistente.tu-dominio.cl/widget.js" defer></script>
```

**Lanzador oculto.** Tu sitio abre el chat con su propio botón:

```html
<button onclick="window.Ipsis.open()">¿Dudas? Pregunta al manual</button>
```

## API JavaScript del sitio

Se supone un widget por página.

| Llamada | Qué hace |
|---|---|
| `window.Ipsis.open()` | Abre el panel |
| `window.Ipsis.close()` | Lo cierra |
| `window.Ipsis.state()` | `{open, position, size, launcher, session}` |
| `window.Ipsis.avatar.trigger(evento)` | Hace reaccionar al avatar con un evento de la tabla de [personalidad.md](personalidad.md#cómo-reacciona-el-avatar). Devuelve `false` si aún no hay avatar |
| `window.Ipsis.avatar.state()` | `{ready, persistent, transient, gaze}` |

Eventos que emite el elemento: `ipsis:open`, `ipsis:close`,
`ipsis:question` (`{question}`), `ipsis:answer` (`{status, answer}`, donde
`answer` es la respuesta completa de `POST /ask`), `ipsis:error`
(`{message}`) e `ipsis:avatar`. Este último trae `{state: "ready", name}`
cuando el avatar se montó, `{state: "error", message}` cuando no se pudo y
quedó el ícono, y `{state: "event", event, key}` en cada reacción.

## API HTTP

El `session_id` se crea en cada carga de página, sin `localStorage`. Solo sirve para pedir más fuentes de una búsqueda.

**Conversación.** Con `conversation_memory: true` ([configuración](configuracion.md#memoria-de-la-conversación)), `POST /ask`
devuelve `conversation`, un valor opaco que emite el servidor. Envíalo en la pregunta siguiente para que pueda ser de
seguimiento; sin él, o si venció, empieza otra conversación. Si la pregunta heredó palabras, vienen en `inherited` (con varias
preguntas en un mensaje, en cada grupo): **muéstralas siempre** y ofrece quitarlas, repitiendo la pregunta con `inherit: false`.
`context_source` es opcional: el `chunk_id` de la fuente que la persona abrió, para reconocer mejor de qué sigue hablando. Con la opción
apagada, los tres campos se ignoran y la respuesta no los trae. El widget ya hace todo esto; recargar la página o pulsar
«Nueva conversación» empieza otra, y cerrar y reabrir el panel la conserva.

El widget usa tres endpoints públicos; también puedes llamarlos tú:

| Endpoint | Qué devuelve |
|---|---|
| `POST /ask` con `{"question": "...", "session_id": "..."}` | `status` (`ok`, `related`, `no_answer`, `conversational`, `degraded`, `saturated`), `answer`, `answer_blocks` (`answer` por párrafo: `type` es `lead`, `passage` o `message`, con `text`, `connector`, `citation` y `chunk_id`; el texto de `passage` es literal del documento), `fragments` (`doc_title`, `section`, `offset_start`, `offset_end`, `text`, `score`…), `plan` (`clarification` cuando la pregunta no tiene tema: el asistente lo pide), `confidence_level` (`high`: respuesta directa leída por el lector QA, 96,6 % correcta en los bancos medidos; `medium`: respuesta directa sin lector, 85 %; `low`: pasaje relacionado; ausente si no hay respuesta), `confidence`, `latency_ms`, `exact_answer` cuando el lector marcó un tramo, `alternatives` (solo en `no_answer` con la postura proactiva: pasajes literales parecidos, con los campos de `fragments`; no responden la pregunta) y `conversational_category` Con el motor v2 y `v2.presentation.enabled`, la primera página trae además `result_shape`: `variants` (las dos primeras fuentes son casos de lo mismo, como «Práctica I» y «Práctica II», o la primera distingue varios en su propio texto, y la pregunta no dice cuál), `documents` (vienen de documentos distintos) o `neutral`. Cada una de `fragments` dice además por qué apareció: `matched_terms`, las palabras de la pregunta que están en ella (`term`, y `forms`, cómo están escritas ahí, sinónimos incluidos), y `missing_terms`, las que no tiene; que falte una palabra no dice que la fuente no responda. `cases` (opcional, en la primera fuente) dice dónde está cada caso cuando la pregunta no dice cuál: `offset_start`, `offset_end`, `name_start` y `name_end`, en offsets del documento, y `excerpt_end`, hasta dónde mostrarlo, si no caben todos en el extracto. `result_shape` describe la página, no si la primera fuente responde; `clear` solo aparece con un `clear_margin` explícito, que no se recomienda. Las páginas siguientes (`continuation`) nunca la traen. También en la primera página, con el carril multimedia encendido (`media.enabled` y un `media.min_score`), `media`: fichas de audio y video escritas por una persona (`media_id`, `title`, `kind`, `url`, `start_seconds`, `chapter_title`, `chapter_description`, `description`, `duration`, `version`). Nunca cambia `fragments`; por ahora solo se publican las fichas con enlace web. |
| `POST /document/read` con `{"doc_id", "version", "offset"}` | Solo con `document_reading: true` (si no, 404). La sección literal que contiene ese punto: `section`, `offset_start`, `offset_end`, `text`, `source_blocks`, y `previous` / `next` (`section`, `offset_start`) |
| `GET /document/image/{image_id}` | Solo con `document_images: true` (si no, 404). Una imagen de los documentos indexados, en WebP. Su `image_id` viene en `images`, que `fragments` y `/document/read` traen entonces si el texto tiene alguna: `offset_start`, `offset_end`, `width`, `height`, `alt` (escrito por el autor), `caption` (literal), `labels` (en un PDF, el texto que está dentro de la figura, que es lo que cubren `offset_start` y `offset_end`) y `page` |
| `POST /document/find` con `{"doc_id", "version", "query"}` | Solo con `document_reading: true`. Dónde aparecen esas palabras: `terms` (lo que se buscó), `total` y `matches` (`offset_start`, `offset_end`), en el orden del documento |
| `GET /config` | Lo que necesita el widget: `assistant_name`, `greeting`, `response_mode`, `preset`, `density`, `citations`, los textos de `interface`, la `microcopy` del tono, `assistant_messages`, `animations_enabled`, `placement` y `avatar` |
| `GET /health`, `GET /ready` | Vida y preparación (con el mismo diagnóstico que `ipsis doctor` en `project`) |

Con claves de widget configuradas, `POST /ask` exige el encabezado
`X-Ipsis-Widget-Key`.

## Avatar

Si `personality.yaml` tiene un avatar activo y válido, el widget lo muestra
en lugar del ícono:

- **Carga bajo demanda:** el motor (`/avatar.js`, 52 KB comprimido) se pide
  al abrir el panel por primera vez. Con `avatar.in_launcher: true` se pide
  antes, cuando el navegador está ocioso, para mostrarlo en el botón.
- **Nunca rompe el chat:** si falla la red, la definición o la CSP, queda el
  ícono y se emite `ipsis:avatar` con el error.
- **Decorativo:** lleva `aria-hidden`; los estados ya tienen texto.

## Pantallas

- **Teléfono** (≤ 480 px de ancho, o apaisado bajo): hoja a pantalla
  completa.
  - Respeta los bordes seguros (`safe-area-inset`, con
    `viewport-fit=cover` en tu página).
  - Sigue el alto visible, así el teclado virtual no tapa el campo de
    texto.
- **Tablet** (481–1024 px): panel ajustado al espacio disponible.
- **Escritorio:** panel flotante en la esquina elegida.
- **Preferencias del sistema:** modo oscuro, `prefers-reduced-motion` (sin
  animaciones) y contraste alto (`forced-colors`).

## Diseño de búsqueda

Con el motor v2 (`response_mode: ranked_sources` en `GET /config`) el widget usa un diseño de búsqueda:

- **Buscador abajo**, como un chat: los resultados se desplazan encima, en escritorio y en teléfono. El
  campo tiene un botón para borrar.
- **El asistente encabeza la página:** su frase es el título, sin burbuja, con tu pregunta en pequeño encima. Con
  `avatar.placement: message` (el valor por defecto de los proyectos nuevos) el avatar queda a su lado; `header`,
  `top-corner` y `bottom-corner` siguen disponibles ([personalidad.md](personalidad.md)).
- **Carga:** mientras se busca, el asistente queda solo al centro; al llegar las fuentes sube a su lugar. Con Folio, sale
  volando como avión de papel y vuelve con la respuesta. Respeta `prefers-reduced-motion` y `animations.enabled: false`.
- **Una hoja abierta y las demás detrás:** la primera llega abierta y marcada «La más cercana» (nunca como la respuesta); las
  otras asoman detrás con su nombre completo. Tocar una la trae al frente. La hoja abierta muestra el pasaje literal,
  con las palabras que coinciden subrayadas, y encima un renglón que dice por qué apareció: «Coincide en: horas, práctica · No
  menciona: online» ([ADR 0021](../../decisions/0021-say-why-a-source-appeared.md)). Solo nombra su documento cuando las fuentes vienen de
  varios. Si el pasaje no cabe, el extracto empieza en el trozo que hizo coincidir la búsqueda
  (`excerpt_start` en la API), con «…» delante. Una tabla no se corta a lo ancho: se ve con sus columnas y, si es larga, con las filas desde la que
  coincidió; el resto está en el contexto. Con `presentation.expand_context: true` todas llegan abiertas.
- **En escritorio, las otras hojas van al costado:** con fuentes a la vista, el panel flotante se ensancha a 720 px (en ventanas
  de 900 px o más) y todas quedan visibles junto a la abierta. Con `size: compact` conserva su ancho. Incrustado, se ordena
  igual si su contenedor deja al menos unos 610 px.
- **Leer alrededor y buscar en el documento** (`document_reading: true` en `config/assistant.yaml`;
  [ADR 0015](../../decisions/0015-read-around-a-source.md)): tocar la hoja abierta, en cualquier parte, abre su documento en
  ese pasaje, marcado. Desplazarse lo recorre entero: la sección anterior y la siguiente se suman al llegar a un borde, y también con «↑»
  y «↓». El campo de abajo busca palabras en ese
  documento, sin distinguir tildes ni mayúsculas; cada envío pasa a la siguiente aparición. «Volver a las respuestas» o
  Escape regresan. **Quien pueda usar el widget podrá leer el texto completo de los documentos indexados.** Los proyectos
  nuevos lo traen encendido y los anteriores, apagado: `ipsis configure document_reading=true` y reiniciar el servicio.
  Apagado, tocar la hoja muestra entera la sección que ya venía con la fuente, en la misma hoja.
- **Imágenes de los documentos** (`document_images: true` en `config/assistant.yaml`;
  [ADR 0016](../../decisions/0016-images-of-the-documents.md)): si la sección de una fuente tenía una foto o un esquema, la hoja
  lo muestra en su lugar, con su pie. Al tocarlo se amplía. Si la sección tiene más, un botón las abre con el texto completo.
  Word, Markdown y PDF, donde también recorta los esquemas y gráficos dibujados con líneas; puede que alguno no se detecte. Los
  gráficos y formas hechos en Word se muestran si exportas el documento a PDF. **Quien pueda usar el widget las verá, incluidas
  firmas y fotos de personas.** Los proyectos nuevos lo
  traen encendido y los anteriores, apagado: `ipsis configure document_images=true`, `ipsis sync` (no vuelve a indexar el texto)
  y reiniciar el servicio.
- **Nombre de cada hoja:** lo que distingue a la unidad de sus hermanas (por ejemplo «Práctica Profesional II»). La API lo
  devuelve como `scope` y los términos que distinguen unidades parecidas como `distinctive_terms`.
- **Forma de la página** (`v2.presentation.enabled`, encendido por defecto, hace que la API devuelva `result_shape`;
  [ADR 0010](../../decisions/0010-presentation-by-result-shape.md)): cambia lo que dice el asistente, según las fuentes sean
  `variants` de lo mismo («¿Cuál es el tuyo?») o vengan de varios `documents`. Dos secciones son casos de lo mismo si sus títulos
  solo cambian en una o dos palabras: «Práctica Profesional I», «Práctica Inicial». Una sola fuente también puede distinguir sus
  casos, en frases, párrafos o filas que empiezan igual: «La práctica industrial deberá…», «La práctica profesional deberá…». Si el
  primero está cerca, el extracto empieza en él. Cada caso va en su párrafo, con su nombre en negrita; si no caben todos, la hoja
  muestra cómo empieza cada uno, y tocar uno abre el documento en él. En una tabla solo se marcan los nombres. Ni las fuentes ni su
  orden cambian, y no se agrega texto.
- **«Ninguna es la mía»:** bajo las hojas, pide la página siguiente y abre su primera fuente. Las anteriores se pliegan en una
  sola hoja, «Volver a las N anteriores»: no se pierde ninguna. No aparece si no hay más resultados.
- **Carril multimedia** (solo con `media.enabled`): tras las fuentes, un bloque aparte «También hay un video sobre esto» muestra el
  texto de la propia ficha (tipo, duración, capítulo y minuto, descripción, «Según la descripción del video») y un botón que abre el
  enlace en otra pestaña. En YouTube y Vimeo el enlace incluye el minuto del capítulo. No hay reproductor incrustado (ni iframe) y los
  enlaces que no son `http`/`https` nunca se muestran.
- **Página de prueba:** `/widget/demo.html` ocupa toda la pantalla en teléfonos (sin encabezado de página;
  el formulario de la clave de acceso está en `#clave-acceso`) y se ajusta a la ventana en escritorio.

## Citas

Cada fuente muestra primero su pasaje, con el texto literal, y debajo de dónde
sale: sección y documento. Tocar esa línea despliega el contexto, con
el archivo, la versión y la posición en caracteres.

## Textos

- **Del tono activo** (ver [personalidad.md](personalidad.md)): la
  bienvenida, «buscando…» y los mensajes de error
  vienen de `/config` en 7 variantes, y el widget rota entre ellas.
- **Orientación de v2:** su catálogo fijo y separado tiene 142 mensajes por
  idioma admitido, con ejemplos e información sobre el asistente y su alcance.
- **Textos de la interfaz** (etiquetas de botones, placeholder…): vienen del
  paquete de idioma del proyecto.
- **Accesibilidad:** «buscando…» y los errores se anuncian a los lectores
  de pantalla con una región `aria-live`.
- **Seguridad:** ningún texto de la API se inserta como HTML; todo usa
  `textContent`.

## Estilo

Los resultados son hojas de papel (`cards`), separadores (`lines`) o
un margen editorial (`editorial`). Los presets `classic`, `minimal`,
`editorial`, `contrast`, `search`, `search_compact`, `ocean`, `forest`,
`midnight` y `glass` combinan estos diseños con sus colores y tipografías. Dos de ellos van más
allá del color y tienen estructura propia: **editorial** (`editorial`, `forest`: titulares
serif, filetes de periódico, rótulos en versalitas y enlaces subrayados en lugar de botones
píldora; `forest` compone los resultados como notas de papel con barra lateral) e
**institucional** (`ocean`, `midnight`: cabecera sólida, esquinas rectas, rótulos en
mayúsculas y un filete sobre cada resultado). Las fuentes son pilas del sistema: no se
descarga nada de terceros.

El preset **glass** sigue el aspecto de iOS y macOS: un panel de vidrio esmerilado (`backdrop-filter`) que deja
asomar la página, bordes de medio píxel, esquinas muy redondeadas, campo y sugerencias en píldora, botón de envío redondo, azul del sistema (`#007aff`, `#0a84ff` en modo oscuro)
y entradas y pulsaciones elásticas. Usa la fuente del sistema (San Francisco en dispositivos Apple) y un campo de 16 px
para que iOS no haga zoom al enfocarlo. Su estructura vive en una hoja que `/styles.css` añade solo con este preset,
así que los demás temas no descargan nada extra; sin `backdrop-filter` el panel queda opaco, y con movimiento reducido
o `animations.enabled: false` nada se mueve.

Los títulos tienen color, fuente, tamaño y peso propios. Puedes ajustar las
secciones, los bordes y el fondo de los resultados sin cambiar el color de los
botones. Por ejemplo:

```bash
ipsis widget theme apply forest
ipsis widget style set presentation.result_layout=cards colors.heading="#14532d" typography.heading_family="Georgia, serif" typography.heading_size=20px
ipsis widget style set shape.result_radius=12px shape.result_gap=18px
ipsis widget style set content.title="Centro de ayuda" content.welcome_title="¿Qué necesitas revisar?"
ipsis widget theme preview --output preview.html
```

| Clave de `styles.yaml` | Qué cambia |
|---|---|
| `colors.heading`, `colors.section` | Colores de títulos y secciones |
| `colors.result_surface`, `colors.result_border` | Fondo y demarcadores de los resultados |
| `typography.heading_family`, `heading_size`, `heading_weight`, `section_size` | Tipografía de títulos y secciones |
| `shape.result_radius`, `result_gap`, `result_padding` | Radios, separación y relleno |
| `presentation.show_result_numbers`, `show_section_path` | Numeración y ruta de secciones |
| `presentation.expand_context` | Abre los contextos desde el inicio |
| `presentation.show_suggestions` | Muestra las preguntas de ejemplo |
| `content.title`, `subtitle`, `welcome_title`, `welcome_text` | Cabecera y presentación inicial; vacío usa el idioma del proyecto |

El panel `/admin/panel` incluye estas opciones en **Widget → Estilo completo**.
Cambiar de preset conserva los textos de `content` y el CSS personalizado.
La vista previa usa el widget real con datos de ejemplo y funciona sin servicio
ni índice.

En español, inglés y portugués, la bienvenida ofrece seis preguntas que
rellenan el campo sin enviarlo. Los botones **Sobre el asistente**, **Alcance**
y **Ejemplos** amplían los mensajes fijos. Estos textos de interfaz se muestran
separados de las fuentes documentales y no ejecutan consultas.

**Preguntas frecuentes** permite explorar al menos 100 preguntas completas
por idioma, repartidas en diez temas. `/config::default_questions` publica
pregunta y tema; la respuesta fija se resuelve en el servicio. Las consultas
con información documental añadida siguen consultando el índice. Las 142
variantes de mensajes son un catálogo distinto de las preguntas reconocidas.

El menú **Ayuda** (el icono «?» del encabezado) se abre sobre los resultados,
sin cambiar su altura. Todas las animaciones respetan `animations.enabled` y el
movimiento reducido.

Todo el aspecto vive en `config/styles.yaml` y se aplica sin reiniciar el
servicio:

- **Presets:** `ipsis widget theme list` y `ipsis widget theme apply editorial`.
- **Cada valor:** `ipsis widget style show` y, por ejemplo,
  `ipsis widget style set colors.accent=#0ea5e9 shape.panel_radius=10px
  typography.family="Inter, sans-serif"`. Secciones: `colors`,
  `dark_colors`, `typography`, `shape`, `shadows`, `animations`,
  `placement` y `presentation`.
- **Sin terminal:** el panel `/admin/panel`, pestaña Widget, «Estilo
  completo» (ver [personalidad.md](personalidad.md#panel-gráfico-adminpanel)).
- **Vista previa sin servicio:** `ipsis widget theme preview`.

## CSP de tu sitio

Si tu sitio usa Content Security Policy, permite el dominio del asistente:

```text
script-src  'self' https://asistente.tu-dominio.cl;
connect-src 'self' https://asistente.tu-dominio.cl;
style-src   'self' https://asistente.tu-dominio.cl 'unsafe-inline';
img-src     'self' data:;
```

- `style-src` permite la hoja `/styles.css` y el estilo propio del widget,
  que vive aislado en su Shadow DOM.
- `img-src data:` es para las imágenes de los documentos. Sin eso, el texto se muestra sin ellas.
- El avatar animado necesita además `'unsafe-eval'` en `script-src`,
  porque su librería valida la definición con ajv, que compila el esquema en
  el navegador. Sin eso, el widget muestra el ícono y el chat funciona igual.
- Si el widget se sirve desde otro dominio, el servicio debe permitir tu
  sitio en `cors_origins`: el motor del avatar es un módulo ES y el
  navegador lo pide con CORS.

## Exportar archivos estáticos

```bash
ipsis widget export ./public/ipsis --api https://asistente.tu-dominio.cl --position bottom-left
```

Genera, para servirlos desde otro servidor:

- `widget.js` y `snippet.html`;
- `avatar.js` y `avatar.js.LICENSE.txt` (el motor y sus licencias);
- `reader.js` (leer alrededor de una fuente, solo se pide al usarlo);
- `avatars/<nombre>.avatar.json`: el avatar activo, con los colores del
  proyecto. Si hay avatar, el snippet lleva `avatar-base="."`: el widget
  carga el motor y la definición desde esa carpeta, no desde el servicio.

## Ejemplos ejecutables

- `examples/html`: página estática configurable desde `config.js`;
- `examples/react`: proyecto Vite y adaptador de eventos para React;
- `examples/astro`, `examples/svelte`, `examples/angular`: adaptadores de frameworks;
- `examples/python`: página FastAPI que incrusta el widget;
- `examples/wordpress`: plugin instalable con el shortcode `[ipsis]`.

Los comandos y las URLs locales están en
[examples/README.md](../../../examples/README.md).

Las pruebas de navegador (`pytest -m browser`) usan Chromium real y
verifican:

- teclado, foco y diálogo;
- cada posición en teléfono, tablet y escritorio, sin desbordes y con el
  campo visible con el teclado abierto;
- las fuentes, literales y con su procedencia;
- la API `window.Ipsis`.
