/*
 * Widget de chat embebible -- ipsis.
 *
 * Un único archivo, sin frameworks ni dependencias externas. Se integra con
 * una línea:
 *
 *   <script src="https://tu-servidor/widget.js" data-api="https://tu-servidor"></script>
 *
 * O como Web Component declarativo:
 *   <ipsis-chat api="https://tu-servidor"></ipsis-chat>
 *   <script src="https://tu-servidor/widget.js"></script>
 *
 * El componente acepta `api`, `widget-key`, `color`, `title`, `greeting`,
 * `position`, `size`, `launcher`, `offset-x`, `offset-y`, `z-index` y
 * `mode="embedded"`; emite ipsis:open, ipsis:close, ipsis:question,
 * ipsis:answer, ipsis:error e ipsis:avatar.
 *
 * Atributos `data-` soportados en la etiqueta <script>:
 *   data-api        base del servicio (si se omite, usa el mismo origen
 *                   desde el que se sirvió este archivo -- normalmente
 *                   correcto, porque el servicio sirve su propio widget).
 *   data-widget-key clave pública de widget (opcional, ver
 *                   ipsis/servicio/seguridad.py -- NO es un secreto).
 *   data-color      color de acento (hex), por defecto "#2563eb".
 *   data-title      título del panel (se sobrescribe con lo que traiga
 *                   /config en cuanto responda, salvo que /config falle).
 *   data-greeting   saludo inicial de repuesto, por si /config no responde.
 *   data-position   "bottom-right" (por defecto) | "bottom-left" | "top-right"
 *                   | "top-left" | "embedded"; también data-size, data-launcher,
 *                   data-offset-x, data-offset-y y data-z-index.
 *
 * La API pública (atributos, /config, /ask, eventos y window.Ipsis) usa
 * nombres en inglés; por dentro el widget conserva los suyos.
 *
 * Reglas de diseño del widget:
 *  - Shadow DOM: el CSS del sitio anfitrión no debe deformar el widget, ni
 *    al revés.
 *  - Los CUATRO estados de una respuesta (ok / related / no_answer /
 *    conversational) se pintan DISTINTO -- es la mitad de la honestidad del
 *    sistema.
 *  - Ningún texto que venga de la API se inserta como HTML: SIEMPRE
 *    `textContent`, nunca `innerHTML` con datos de la API interpolados.
 *  - Accesible: roles ARIA, cierre con Escape, foco atrapado en el panel
 *    abierto, pantalla completa en móvil.
 *  - Identificador de sesión nuevo en cada carga de página (la API exige `session_id`).
 */
(function () {
  "use strict";

  // -------------------------------------------------------------------
  // 0. Punto de entrada: el propio <script> que cargó este archivo trae
  //    los atributos data-* de configuración.
  // -------------------------------------------------------------------
  var scriptActual = document.currentScript;
  if (!scriptActual) {
    // Navegadores muy antiguos sin document.currentScript: se busca el
    // último <script> que apunte a este archivo.
    var candidatos = document.getElementsByTagName("script");
    for (var i = candidatos.length - 1; i >= 0; i--) {
      if (/widget\.js(\?|$)/.test(candidatos[i].src)) {
        scriptActual = candidatos[i];
        break;
      }
    }
  }
  var datos = (scriptActual && scriptActual.dataset) || {};
  if (window.customElements && !window.customElements.get("ipsis-chat")) {
    window.customElements.define("ipsis-chat", class extends HTMLElement {});
  }
  var host = document.querySelector("ipsis-chat:not([data-ipsis-ready])");
  if (!host) {
    host = document.createElement(window.customElements ? "ipsis-chat" : "div");
    document.body.appendChild(host);
  }
  host.id = host.id || "ipsis-widget-host";
  host.setAttribute("data-ipsis-ready", "true");

  function opcion(atributo, dato, repuesto) {
    return host.getAttribute(atributo) || datos[dato] || repuesto;
  }
  var API_BASE = opcion("api", "api", window.location.origin).replace(/\/$/, "");
  var CLAVE_WIDGET = opcion("widget-key", "widgetKey", "") || null;
  var COLOR_ACENTO = opcion("color", "color", "#2563eb");
  var TITULO_INICIAL = opcion("title", "title", "Assistant");
  var SALUDO_INICIAL = opcion("greeting", "greeting", "Hi, how can I help you?");
  var CABECERA_CLAVE_WIDGET = "X-Ipsis-Widget-Key";
  // Carpeta alternativa para el motor y la definición del avatar (widget
  // exportado con `ipsis widget export`): ahí están avatar.js y avatars/.
  var AVATAR_BASE = opcion("avatar-base", "avatarBase", null);

  // Ubicación: lo que declare el sitio (atributos del elemento o data-* del
  // <script>) manda; lo que no, llega de styles.yaml vía /config.
  var VALIDOS = {
    posicion: ["abajo-derecha", "abajo-izquierda", "arriba-derecha", "arriba-izquierda", "incrustado"],
    tamano: ["compacto", "normal", "amplio"],
    lanzador: ["burbuja", "pestana", "oculto"]
  };
  // Valores públicos (atributos y /config) → internos.
  var INTERNOS = {
    posicion: { "bottom-right": "abajo-derecha", "bottom-left": "abajo-izquierda", "top-right": "arriba-derecha",
                "top-left": "arriba-izquierda", "embedded": "incrustado" },
    tamano: { "compact": "compacto", "normal": "normal", "wide": "amplio" },
    lanzador: { "bubble": "burbuja", "tab": "pestana", "hidden": "oculto" }
  };
  function publico(clave, valor) {
    var mapa = INTERNOS[clave];
    for (var externo in mapa) if (mapa[externo] === valor) return externo;
    return valor;
  }
  function enLista(valor, clave) {
    var interno = INTERNOS[clave][valor];
    return interno && VALIDOS[clave].indexOf(interno) >= 0 ? interno : null;
  }
  function entero(valor, minimo, maximo) {
    var n = parseInt(valor, 10);
    return isNaN(n) ? null : Math.min(Math.max(n, minimo), maximo);
  }
  var DEL_SITIO = {
    posicion: enLista(host.getAttribute("mode") === "embedded" ? "embedded" : opcion("position", "position", null), "posicion"),
    tamano: enLista(opcion("size", "size", null), "tamano"),
    lanzador: enLista(opcion("launcher", "launcher", null), "lanzador"),
    desplazamiento_x: entero(opcion("offset-x", "offsetX", null), 0, 400),
    desplazamiento_y: entero(opcion("offset-y", "offsetY", null), 0, 400),
    z_index: entero(opcion("z-index", "zIndex", null), 0, 2147483647)
  };
  var UBICACION = {
    posicion: "abajo-derecha", tamano: "normal", lanzador: "burbuja",
    desplazamiento_x: 24, desplazamiento_y: 24, z_index: 2147483000
  };
  Object.keys(DEL_SITIO).forEach(function (clave) {
    if (DEL_SITIO[clave] !== null) UBICACION[clave] = DEL_SITIO[clave];
  });
  var INCRUSTADO = UBICACION.posicion === "incrustado";
  // Textos de la interfaz. Estos valores son el respaldo si /config no
  // responde; normalmente llegan en su campo `interface`.
  var TEXTOS = {
    waiting: "Buscando en el documento",
    rate_limit_error: "Demasiadas preguntas seguidas. Espera unos segundos e intenta de nuevo.",
    origin_error: "Este sitio no está autorizado para usar el asistente.",
    http_error: "El servicio no pudo responder (HTTP {status}).",
    network_error: "No se pudo contactar al asistente. Revisa tu conexión e intenta de nuevo.",
    service_error: "El asistente no está disponible en este momento. Intenta de nuevo más tarde.",
    citation_position: "caracteres {start}–{end}",
    source_code: "Código fuente",
    context_truncated: "El contexto mostrado está recortado.",
    search_exhausted: "No hay más resultados en esta búsqueda. Prueba reformulando la pregunta.",
    search_expired: "Esta búsqueda expiró. Vuelve a enviar tu pregunta.",
    search_send: "Buscar",
    search_subtitle: "Busca y revisa las fuentes",
    search_open: "Abrir buscador de {title}",
    search_close: "Cerrar buscador",
    search_question_label: "Escribe tu consulta",
    search_results_label: "Resultados de búsqueda",
    search_results_count: "{n} resultados para «{query}»",
    search_results_count_one: "1 resultado para «{query}»",
    search_read_document: "Leer contexto completo",
    result_matches: "Coincide en: {terms}",
    result_missing: "No menciona: {terms}",
    search_close_document: "Cerrar contexto",
    image_alt: "Imagen del documento",
    image_open: "Ampliar",
    image_close: "Cerrar imagen",
    image_error: "No se pudo cargar la imagen.",
    image_more: "Ver {n} imágenes más",
    image_more_one: "Ver 1 imagen más",
    result_distinguished: "Se distingue por",
    voice_count_phrase: "{n} resultados",
    voice_count_phrase_one: "1 resultado",
    clear_input: "Borrar búsqueda",
    source_original: "Ver texto original",
    source_table: "Tabla del documento",
    key_line_label: "Lo más cercano a tu pregunta",
    multi_heading: "{n} preguntas en tu mensaje",
    multi_jump_label: "Tus preguntas",
    multi_question_n: "Pregunta {n} de {total}",
    multi_group_empty: "No encontré fuentes para esta pregunta. Prueba reformulándola.",
    multi_group_exhausted: "No hay más resultados para esta pregunta.",
    multi_no_results_chip: "sin resultados",
    multi_unsearched: "Solo busqué las primeras {n} preguntas. Envía las demás por separado:",
    multi_added: "Se añadieron {n} resultados a la pregunta {question}.",
    voice_count_questions: "{n} preguntas",
    result_closest: "La más cercana",
    search_not_this: "Ninguna es la mía",
    search_previous: "Volver a las {n} anteriores",
    search_again: "Haz otra pregunta",
    inherited: "También busqué:",
    inherited_remove: "Buscar sin «{terms}»",
    conversation_new: "Nueva conversación",
    media_also_video: "También hay un video sobre esto",
    media_also_audio: "También hay un audio sobre esto",
    media_also_mixed: "También hay audio y video sobre esto",
    media_kind_video: "Video",
    media_kind_audio: "Audio",
    media_by_description_video: "Según la descripción del video",
    media_by_description_audio: "Según la descripción del audio",
    media_open_video: "Abrir el video",
    media_open_audio: "Abrir el audio",
    media_new_tab: "se abre en una pestaña nueva",
    media_chapter_at: "Desde {time}",
    media_duration: "Duración {time}",
    search_added: "Se añadieron {n} resultados.",
    search_start: "Escribe tu pregunta",
    search_instruction: "¿Qué necesitas saber?",
    voice_label: "Orientación de ipsis",
    voice_help: "Cómo buscar",
    voice_options: "Qué puedo hacer",
    voice_results: "Abre una fuente para comprobar su contexto.",
    voice_continuation: "Revisa las fuentes recién añadidas.",
    voice_no_results: "Prueba otras palabras clave o revisa la información cargada.",
    voice_about: "Sobre el asistente",
    voice_limits: "Alcance",
    voice_examples: "Ejemplos",
    suggestions_label: "Prueba una pregunta",
    result_number: "Fuente {n}",
    faq_title: "Preguntas frecuentes",
    faq_topic: "Tema",
    faq_all: "Todos los temas",
    faq_count: "{n} preguntas disponibles",
    voice_menu: "Ayuda",
  };
  // Variantes del tono activo (/config::microcopia). El widget rota entre ellas;
  // si /config no responde, usa el texto de TEXTOS.
  var MICROCOPIA = {};
  var giro = 0;
  function micro(situacion, variables) {
    var opciones = MICROCOPIA[situacion];
    if (!opciones || !opciones.length) return texto(situacion, variables);
    giro += 1;
    var valor = String(opciones[giro % opciones.length]);
    Object.keys(variables || {}).forEach(function (nombre) {
      valor = valor.split("{" + nombre + "}").join(String(variables[nombre]));
    });
    return valor;
  }
  function texto(clave, variables) {
    var valor = String(TEXTOS[clave] || "");
    Object.keys(variables || {}).forEach(function (nombre) {
      valor = valor.split("{" + nombre + "}").join(String(variables[nombre]));
    });
    return valor;
  }
  var PRESENTACION = {
    densidad: "comoda",
    alineacion: "justificada",
    diseno: "cards",
    mostrarNumeros: true,
    mostrarRuta: true,
    expandirContexto: false,
    mostrarSugerencias: true,
  };
  var CONTENIDO = {}, SUGERENCIAS = [], PREGUNTAS_FIJAS = [];
  function emitir(nombre, detalle) {
    host.dispatchEvent(new CustomEvent(nombre, { detail: detalle || {}, bubbles: true }));
  }

  // -------------------------------------------------------------------
  // 1. Identificador de sesión: uno nuevo en cada carga de página. La API lo
  //    exige en cada POST /ask y solo sirve para pedir más fuentes de una
  //    búsqueda. La memoria de la conversación es otra cosa (``charla``).
  // -------------------------------------------------------------------
  function generarIdSesion() {
    if (window.crypto && typeof window.crypto.randomUUID === "function") {
      return window.crypto.randomUUID();
    }
    // Repuesto sin crypto.randomUUID (navegadores más viejos): suficiente
    // para distinguir sesiones, no necesita ser criptográficamente fuerte.
    return "session-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
  }

  var ID_SESION = generarIdSesion();

  // -------------------------------------------------------------------
  // 2. Contenedor con Shadow DOM: aísla el CSS del widget del sitio
  //    anfitrión (y viceversa), sea cual sea el sitio donde se embeba.
  // -------------------------------------------------------------------
  var raiz = host.attachShadow({ mode: "open" });

  var estilos = document.createElement("style");
  // TODO el diseno sale de estas variables. Son los valores de repuesto,
  // los que se usan si el servicio no responde: `config/styles.yaml`
  // las redefine y el servicio las sirve en /styles.css, que se enlaza
  // DESPUES de este bloque (ver mas abajo) y por tanto gana.
  // Estructura por preset que las variables no alcanzan: @E editorial, @F forest, @I institucional, @A todas.
  var FAMILIAS = [
    "@E .rw-cabecera{border-bottom:3px double var(--rw-borde);}",
    "@E .rw-resultado-vista,@E .rw-documento{font-family:var(--rw-fuente-titulo);}",
    "@F .rw-resultado[data-abierta]{border-inline-start:4px solid var(--rw-acento);}",
    "@I[data-preset=ocean]{--rw-cab-fondo:var(--rw-acento);--rw-cab-texto:var(--rw-acento-texto);--rw-cab-linea:transparent;}",
    "@I[data-preset=midnight]{--rw-cab-fondo:var(--rw-superficie);--rw-cab-texto:var(--rw-texto);--rw-cab-linea:var(--rw-acento);}",
    "@media (prefers-color-scheme:dark){@I[data-preset=ocean]{--rw-cab-fondo:var(--rw-superficie);",
    "  --rw-cab-texto:var(--rw-texto);--rw-cab-linea:var(--rw-acento);}}",
    "@I .rw-cabecera{background:var(--rw-cab-fondo);color:var(--rw-cab-texto);border-bottom:2px solid var(--rw-cab-linea);}",
    "@I .rw-cabecera h2{color:var(--rw-cab-texto);}",
    "@I .rw-subtitulo,@I .rw-cabecera summary,@I .rw-cerrar{color:color-mix(in srgb,var(--rw-cab-texto) 80%,transparent);}",
    "@I .rw-cabecera summary:hover,@I .rw-cerrar:hover,@I .rw-cerrar:focus-visible{color:var(--rw-cab-texto);",
    "  background:color-mix(in srgb,var(--rw-cab-texto) 14%,transparent);}",
    "@I .rw-resultado{border-top:3px solid var(--rw-acento);}",
    "@A .rw-subtitulo{text-transform:uppercase;letter-spacing:.09em;font-size:10px;}",
    "@A .rw-sugerencias button{border-radius:var(--rw-radio-control);}",
    "@A[data-modo='busqueda'] .rw-form input,@A[data-modo='busqueda'] .rw-form .rw-enviar{border-radius:var(--rw-radio-control);}",
    "@A[data-modo='busqueda'] .rw-form .rw-enviar{box-shadow:none;}",
  ].join("\n")
    .replace(/@E/g, ".rw-panel:is([data-preset=editorial],[data-preset=forest])").replace(/@F/g, ".rw-panel[data-preset=forest]")
    .replace(/@I/g, ".rw-panel:is([data-preset=ocean],[data-preset=midnight])")
    .replace(/@A/g, ".rw-panel:is([data-preset=editorial],[data-preset=forest],[data-preset=ocean],[data-preset=midnight])");

  estilos.textContent = [
    ".rw-raiz{",
    "  --rw-acento:" + COLOR_ACENTO + ";",
    "  --rw-acento-texto:#ffffff;",
    "  --rw-superficie:#ffffff;",
    "  --rw-fondo:#f4f5f7;",
    "  --rw-texto:#15181d;",
    "  --rw-texto-suave:#5b6472;",
    "  --rw-borde:#e3e6ea;",
    "  --rw-vivo:#22c55e;",
    "  --rw-sombra-panel:0 12px 40px rgba(16,24,40,.18), 0 2px 8px rgba(16,24,40,.08);",
    "  --rw-sombra-boton:0 8px 24px rgba(16,24,40,.28);",
    "  --rw-fuente:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;",
    "  --rw-tamano-base:14px;",
    "  --rw-tamano-mensaje:13.5px;",
    "  --rw-tamano-cita:12px;",
    "  --rw-tamano-etiqueta:10.5px;",
    "  --rw-interlineado:1.55;",
    "  --rw-titulo:var(--rw-texto);--rw-seccion:var(--rw-texto-suave);",
    "  --rw-superficie-resultado:var(--rw-superficie);--rw-borde-resultado:var(--rw-borde);",
    "  --rw-fuente-titulo:var(--rw-fuente);--rw-tamano-titulo:17px;--rw-peso-titulo:650;--rw-tamano-seccion:12px;",
    "  --rw-radio-resultado:12px;--rw-separacion-resultado:16px;--rw-relleno-resultado:14px;",
    "  --rw-radio-panel:18px;",
    "  --rw-radio-control:12px;",
    "  --rw-ancho-panel:390px;",
    "  --rw-alto-panel:600px;",
    "  --rw-tamano-boton:58px;",
    "  --rw-tamano-icono:26px;",
    "  --rw-separacion:12px;",
    "  --rw-relleno:16px;",
    "  --rw-dur-panel:.34s;",
    "  --rw-dur-salida:.2s;",
    "  --rw-dur-control:.22s;",
    "  --rw-curva:cubic-bezier(.16,1,.3,1);",
    "  --rw-desplazamiento-entrada:16px;",
    "  --rw-escala-entrada:.92;",
    "  --rw-escala-hover:1.04;",
    "  --rw-margen-x:24px;--rw-margen-y:24px;",
    "  position:fixed;z-index:var(--rw-z,2147483000);font-family:var(--rw-fuente);",
    "  font-size:var(--rw-tamano-base);line-height:1.5;-webkit-font-smoothing:antialiased;}",
    // Ubicación: esquina por atributo; el panel sale hacia dentro de la pantalla.
    ".rw-raiz[data-posicion$='derecha']{right:var(--rw-margen-x);}",
    ".rw-raiz[data-posicion$='izquierda']{left:var(--rw-margen-x);}",
    ".rw-raiz[data-posicion^='abajo']{bottom:var(--rw-margen-y);}",
    ".rw-raiz[data-posicion^='arriba']{top:var(--rw-margen-y);}",
    ".rw-raiz[data-tamano='compacto']{--rw-ancho-panel:340px;--rw-alto-panel:520px;}",
    ".rw-raiz[data-tamano='amplio']{--rw-ancho-panel:440px;--rw-alto-panel:680px;}",
    "@media (prefers-color-scheme:dark){.rw-raiz{",
    "  --rw-superficie:#1b1f27;--rw-fondo:#12151b;--rw-texto:#eceff4;",
    "  --rw-texto-suave:#9aa4b2;--rw-borde:#2b323d;",
    "  --rw-sombra-panel:0 12px 40px rgba(0,0,0,.55), 0 2px 8px rgba(0,0,0,.35);",
    "  --rw-sombra-boton:0 8px 24px rgba(0,0,0,.5);}}",
    ":host, *{box-sizing:border-box;}",

    ".rw-boton{width:var(--rw-tamano-boton);height:var(--rw-tamano-boton);border-radius:50%;",
    "  border:none;cursor:pointer;background:var(--rw-acento);color:var(--rw-acento-texto);",
    "  padding:0;box-shadow:var(--rw-sombra-boton);display:flex;align-items:center;",
    "  justify-content:center;",
    "  transition:transform var(--rw-dur-control) ease, box-shadow var(--rw-dur-control) ease;}",
    ".rw-boton:hover{transform:translateY(-2px) scale(var(--rw-escala-hover));}",
    ".rw-boton:active{transform:translateY(0) scale(.97);}",
    ".rw-boton:focus-visible{outline:3px solid var(--rw-acento);outline-offset:3px;}",
    ".rw-boton svg{width:var(--rw-tamano-icono);height:var(--rw-tamano-icono);display:block;}",
    ".rw-boton .rw-icono-cerrar{display:none;}",
    // El papel del logo llena menos que un trazo: algo más grande que los otros íconos.
    ".rw-boton .rw-icono-chat{width:calc(var(--rw-tamano-icono) * 1.45);height:calc(var(--rw-tamano-icono) * 1.45);}",
    ".rw-boton[aria-expanded='true'] .rw-icono-chat{display:none;}",
    ".rw-boton[aria-expanded='true'] .rw-icono-cerrar{display:block;}",

    ".rw-panel{position:fixed;width:var(--rw-ancho-panel);",
    "  max-width:calc(100vw - var(--rw-margen-x) * 2);height:var(--rw-alto-panel);",
    "  max-height:calc(100dvh - var(--rw-tamano-boton) - var(--rw-margen-y) * 2 - 32px);",
    "  background:var(--rw-superficie);",
    "  border-radius:var(--rw-radio-panel);box-shadow:var(--rw-sombra-panel);display:flex;",
    "  flex-direction:column;overflow:hidden;border:1px solid var(--rw-borde);",
    "  animation:rw-entrar var(--rw-dur-panel) var(--rw-curva);}",
    // Con fuentes a la vista, el panel flotante de escritorio se ensancha. «compact» lo pidió pequeño: se queda así.
    "@media (min-width:900px) and (min-height:481px){.rw-raiz:not([data-tamano='compacto']):not([data-posicion='incrustado']) .rw-panel[data-ancho]{",
    "  width:max(var(--rw-ancho-panel),720px);}}",
    ".rw-raiz[data-posicion$='derecha'] .rw-panel{right:var(--rw-margen-x);}",
    ".rw-raiz[data-posicion$='izquierda'] .rw-panel{left:var(--rw-margen-x);}",
    ".rw-raiz[data-posicion^='abajo'] .rw-panel{bottom:calc(var(--rw-margen-y) + var(--rw-tamano-boton) + 16px);",
    "  transform-origin:bottom center;}",
    ".rw-raiz[data-posicion^='arriba'] .rw-panel{top:calc(var(--rw-margen-y) + var(--rw-tamano-boton) + 16px);",
    "  transform-origin:top center;}",
    // Crece desde la esquina del lanzador, no desde el centro.
    ".rw-raiz[data-posicion='abajo-derecha'] .rw-panel{transform-origin:bottom right;}",
    ".rw-raiz[data-posicion='abajo-izquierda'] .rw-panel{transform-origin:bottom left;}",
    ".rw-raiz[data-posicion='arriba-derecha'] .rw-panel{transform-origin:top right;}",
    ".rw-raiz[data-posicion='arriba-izquierda'] .rw-panel{transform-origin:top left;}",
    // Al cerrar se encoge hacia el lanzador; recién al terminar queda hidden.
    ".rw-panel.rw-saliendo{animation:rw-salir var(--rw-dur-salida) cubic-bezier(.4,0,1,1) forwards;",
    "  pointer-events:none;}",
    ".rw-raiz[data-lanzador='oculto'] .rw-panel{top:auto;bottom:var(--rw-margen-y);}",
    ".rw-raiz[data-lanzador='oculto'][data-posicion^='arriba'] .rw-panel{bottom:auto;top:var(--rw-margen-y);}",
    ".rw-panel[hidden]{display:none;}",
    // Incrustado: el widget vive dentro de un contenedor del sitio, siempre abierto.
    ".rw-raiz[data-posicion='incrustado']{position:relative;inset:auto;z-index:auto;width:100%;height:100%;}",
    ".rw-raiz[data-posicion='incrustado'] .rw-boton{display:none;}",
    ".rw-raiz[data-posicion='incrustado'] .rw-panel{position:relative;inset:auto;width:100%;max-width:100%;",
    "  height:100%;min-height:420px;max-height:none;animation:none;box-shadow:none;}",
    // Incrustado en un teléfono: de borde a borde, sin esquinas ni marco.
    "@media (max-width:480px){.rw-raiz[data-posicion='incrustado'] .rw-panel{border-radius:0;border-inline:0;}}",
    // Lanzador: burbuja (por defecto), pestaña con el nombre, u oculto.
    ".rw-raiz[data-lanzador='oculto'] .rw-boton{display:none;}",
    ".rw-raiz[data-lanzador='pestana'] .rw-boton{width:auto;height:44px;border-radius:var(--rw-radio-control);",
    "  padding:0 16px;gap:8px;font:600 var(--rw-tamano-base)/1 var(--rw-fuente);}",
    ".rw-raiz[data-lanzador='pestana'] .rw-boton svg{width:20px;height:20px;}",
    ".rw-boton-texto{display:none;white-space:nowrap;max-width:220px;overflow:hidden;text-overflow:ellipsis;}",
    ".rw-raiz[data-lanzador='pestana'] .rw-boton-texto{display:inline;}",
    "@keyframes rw-aparecer{from{opacity:0;}to{opacity:1;}}",
    "@keyframes rw-entrar{",
    "  from{opacity:0;transform:translateY(var(--rw-desplazamiento-entrada)) scale(var(--rw-escala-entrada));}",
    "  60%{opacity:1;}",
    "  to{opacity:1;transform:translateY(0) scale(1);}}",
    "@keyframes rw-salir{",
    "  to{opacity:0;transform:translateY(calc(var(--rw-desplazamiento-entrada) / 2)) scale(var(--rw-escala-entrada));}}",
    "@keyframes rw-subir{from{opacity:0;transform:translateY(24px);}to{opacity:1;transform:none;}}",

    // Lanzador (burbuja): el papel y la X se cruzan con un giro en vez de saltar.
    ".rw-raiz:not([data-lanzador='pestana']) .rw-boton{position:relative;}",
    ".rw-raiz:not([data-lanzador='pestana']) .rw-boton > svg{position:absolute;left:50%;top:50%;",
    "  transition:opacity var(--rw-dur-control) ease, transform var(--rw-dur-panel) var(--rw-curva);}",
    ".rw-raiz:not([data-lanzador='pestana']) .rw-boton .rw-icono-chat{transform:translate(-50%,-50%);}",
    ".rw-raiz:not([data-lanzador='pestana']) .rw-boton .rw-icono-cerrar{display:block;opacity:0;",
    "  transform:translate(-50%,-50%) rotate(-90deg) scale(.5);}",
    ".rw-raiz:not([data-lanzador='pestana']) .rw-boton[aria-expanded='true'] .rw-icono-chat{display:block;",
    "  opacity:0;transform:translate(-50%,-50%) rotate(90deg) scale(.5);}",
    ".rw-raiz:not([data-lanzador='pestana']) .rw-boton[aria-expanded='true'] .rw-icono-cerrar{opacity:1;",
    "  transform:translate(-50%,-50%);}",

    "@media (prefers-reduced-motion:reduce){",
    "  .rw-panel,.rw-enviando svg{animation:none;}",
    "  .rw-boton,.rw-enviar,.rw-boton > svg,.rw-form input{transition:none;}}",

    ".rw-cabecera{background:var(--rw-superficie);color:var(--rw-texto);",
    "  padding:14px var(--rw-relleno);display:flex;align-items:center;gap:11px;flex:none;",
    "  border-bottom:1px solid var(--rw-borde);}",
    ".rw-avatar{width:34px;height:34px;border-radius:50%;background:var(--rw-acento);",
    "  color:var(--rw-acento-texto);display:flex;align-items:center;justify-content:center;flex:none;}",
    ".rw-avatar svg{width:26px;height:26px;}",
    // Avatar animado (opcional): reemplaza al ícono solo cuando ya está montado.
    ".rw-avatar.rw-avatar-vivo{width:var(--rw-avatar-tamano,56px);height:var(--rw-avatar-tamano,56px);",
    "  background:transparent;border-radius:0;}",
    ".rw-avatar-lienzo{width:100%;height:100%;display:block;pointer-events:none;}",
    ".rw-avatar-lienzo svg{width:100%;height:100%;}",
    // El motor de Folio dibuja el logo completo y acepta --rw-folio-* del tema.
    ".rw-boton.rw-con-avatar[aria-expanded='false'] .rw-icono-chat{display:none;}",
    ".rw-boton .rw-avatar-lienzo{width:84%;height:84%;}",
    ".rw-boton[aria-expanded='true'] .rw-avatar-lienzo{display:none;}",
    ".rw-avatar-esquina{position:absolute;right:18px;z-index:1;width:var(--rw-avatar-tamano,56px);",
    "  height:var(--rw-avatar-tamano,56px);pointer-events:none;}",
    ".rw-avatar-esquina[data-esquina='esquina-superior']{top:calc(var(--rw-avatar-tamano,56px) / -2);}",
    ".rw-avatar-esquina[data-esquina='esquina-inferior']{bottom:72px;}",
    ".rw-cabecera-textos{flex:1;min-width:0;}",
    ".rw-cabecera h2{margin:0;font-family:var(--rw-fuente-titulo);color:var(--rw-titulo);font-size:calc(var(--rw-tamano-base) + .5px);font-weight:var(--rw-peso-titulo);",
    "  letter-spacing:-.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}",
    ".rw-subtitulo{margin:1px 0 0;font-size:11.5px;color:var(--rw-texto-suave);",
    "  display:flex;align-items:center;gap:5px;}",
    ".rw-punto-vivo{width:6px;height:6px;border-radius:50%;background:var(--rw-vivo);flex:none;}",
    ".rw-cerrar{background:transparent;border:none;color:var(--rw-texto-suave);cursor:pointer;",
    "  line-height:0;padding:7px;border-radius:9px;flex:none;",
    "  transition:background var(--rw-dur-control) ease;}",
    ".rw-cerrar svg{width:17px;height:17px;}",
    ".rw-cerrar:hover,.rw-cerrar:focus-visible{background:var(--rw-fondo);color:var(--rw-texto);}",

    ".rw-mensajes{flex:1 1 auto;overflow:hidden auto;padding:var(--rw-relleno);display:flex;",
    "  flex-direction:column;gap:var(--rw-separacion);background:var(--rw-fondo);",
    "  min-height:0;scrollbar-gutter:stable;}",
    ".rw-mensajes,.rw-tabla-scroll,.rw-faq-lista{scrollbar-width:thin;",
    "  scrollbar-color:color-mix(in srgb,var(--rw-texto-suave) 40%,transparent) transparent;}",
    ".rw-raiz ::-webkit-scrollbar{width:6px;height:6px;}",
    ".rw-raiz ::-webkit-scrollbar-track{background:transparent;}",
    ".rw-raiz ::-webkit-scrollbar-thumb{background:color-mix(in srgb,var(--rw-texto-suave) 40%,transparent);border-radius:99px;}",
    ".rw-raiz ::-webkit-scrollbar-thumb:hover{background:var(--rw-acento);}",
    ".rw-panel[data-densidad='compacta'] .rw-mensajes{padding:10px;gap:8px;}",
    // Resultados: cada fuente es una hoja con la esquina doblada, como Folio. La abierta va delante; las demás asoman detrás.
    ".rw-panel{--rw-hoja:var(--rw-superficie-resultado);--rw-hoja-atras:color-mix(in srgb,var(--rw-hoja),var(--rw-hoja-mezcla) 45%);",
    "  --rw-hoja-mezcla:var(--rw-borde-resultado);--rw-marca:color-mix(in srgb,var(--rw-acento) 26%,var(--rw-hoja));}",
    "@media (prefers-color-scheme:dark){.rw-panel{--rw-hoja-mezcla:var(--rw-fondo);}}",
    ".rw-panel[data-modo='busqueda'] :is(.rw-cabecera,.rw-form,.rw-fuente){background:var(--rw-fondo);border-color:transparent;}",
    ".rw-panel[data-modo='busqueda'] .rw-form{padding:8px var(--rw-relleno) 12px;}",
    ".rw-panel[data-modo='busqueda'] .rw-form input{border-radius:24px;background:var(--rw-superficie);}",
    ".rw-panel[data-modo='busqueda'] .rw-enviar{border-radius:50%;}",
    ".rw-panel[data-modo='busqueda'] .rw-mensajes{gap:0;padding-top:4px;}",
    ".rw-busqueda{width:100%;min-width:0;color:var(--rw-texto);line-height:var(--rw-interlineado);transition:opacity var(--rw-dur-control) ease;}",
    ".rw-buscando .rw-busqueda{opacity:.5;}",
    ".rw-resultados{list-style:none;margin:10px 0 0;padding:0;display:flex;flex-direction:column;gap:12px;}",
    ".rw-resultado{position:relative;z-index:calc(40 - var(--rw-p,0));order:-1;min-width:0;padding:calc(var(--rw-relleno-resultado) + 4px) calc(var(--rw-relleno-resultado) + 6px) 30px;border-radius:var(--rw-radio-resultado);",
    "  background:linear-gradient(225deg,transparent 25px,var(--rw-hoja) 26px);filter:drop-shadow(0 5px 9px rgba(30,40,70,.14));",
    "  animation:rw-resultados-entrar .55s var(--rw-curva) calc(var(--rw-i,0) * 110ms) both;}",
    ".rw-resultado::before{content:'';position:absolute;top:0;right:0;width:36px;height:36px;border-bottom-left-radius:10px;",
    "  background:linear-gradient(45deg,color-mix(in srgb,var(--rw-hoja),var(--rw-borde-resultado) 80%) 50%,transparent 50%);}",
    ".rw-resultado:not([data-abierta]){--rw-hoja:var(--rw-hoja-atras);order:0;margin:-26px calc(min(var(--rw-p),3) * 2%) 0;padding-block:14px 0;}",
    "@keyframes rw-resultados-entrar{from{opacity:0;transform:translate(-32%,-70px) scale(.15);}}",
    ".rw-resultado-encabezado{margin:0;}",
    ".rw-resultado-titulo{display:flex;align-items:center;gap:8px;width:100%;min-height:52px;padding:4px 20px 4px 0;border:0;background:none;text-align:start;",
    "  font:var(--rw-peso-titulo) var(--rw-tamano-titulo)/1.3 var(--rw-fuente-titulo);color:var(--rw-titulo);cursor:pointer;overflow-wrap:anywhere;}",
    "[data-abierta] .rw-resultado-titulo{min-height:0;}",
    ".rw-resultado:not([data-abierta]) .rw-resultado-titulo::after{content:'';position:absolute;inset:0;}",
    ".rw-resultado-nombre{min-width:0;}",
    ".rw-resultado-numero,.rw-resultado-cercana,.rw-resultado-detalle{font-weight:400;font-size:var(--rw-tamano-seccion);color:var(--rw-seccion);}",
    ".rw-resultado-cercana{white-space:nowrap;}.rw-resultado-cercana::before{content:' \\00b7  ';}",
    ".rw-resultado-detalle{display:none;}[data-detalle] .rw-resultado-detalle{display:block;}",
    ".rw-resultado-vista,.rw-resultado-contexto{overflow-wrap:anywhere;}",
    ".rw-panel .rw-resultado-vista{--rw-alto:180px;margin-top:8px;font-size:calc(var(--rw-tamano-mensaje) + 3px);line-height:1.56;}",
    ".rw-documento strong{font-weight:inherit;background:linear-gradient(transparent 58%,var(--rw-marca) 58% 94%,transparent 94%);}",
    ".rw-documento b{font-weight:750;color:var(--rw-titulo);}.rw-caso+.rw-caso{margin-top:14px;}",
    ".rw-documento mark strong{--rw-marca:color-mix(in srgb,var(--rw-acento) 42%,var(--rw-hoja));}",
    ".rw-resultado-contexto{font-size:calc(var(--rw-tamano-mensaje) + 1px);margin:10px 0;}",
    ".rw-figura{margin:12px 0;}.rw-figura button,.rw-visor button{border:0;background:none;font:inherit;color:inherit;cursor:zoom-in;}",
    ".rw-figura button{display:block;max-width:100%;padding:0;border-radius:6px;overflow:hidden;background:var(--rw-hoja-atras);}",
    ".rw-figura button:disabled{cursor:default;}.rw-figura img{display:block;max-width:100%;height:auto;}",
    ".rw-figura figcaption{margin-top:6px;font-size:var(--rw-tamano-cita);line-height:1.4;color:var(--rw-texto-suave);}",
    ".rw-mas-imagenes{display:block;min-height:36px;padding:4px 0;border:0;background:none;font:inherit;font-size:calc(var(--rw-tamano-cita) + 1.5px);color:var(--rw-acento);cursor:pointer;}",
    ".rw-visor{box-sizing:border-box;width:100vw;height:100vh;height:100dvh;max-width:none;max-height:none;margin:0;padding:12px;border:0;overflow:auto;background:rgba(12,16,24,.92);color:#fff;font:15px/1.5 var(--rw-fuente);text-align:center;}",
    ".rw-visor[open]{display:flex;flex-direction:column;align-items:safe center;}.rw-visor::backdrop{background:none;}",
    ".rw-visor button{position:fixed;top:12px;right:12px;width:44px;height:44px;font-size:20px;border-radius:50%;background:rgba(12,16,24,.8);cursor:pointer;}",
    ".rw-visor img{max-width:100%;max-height:calc(100% - 110px);margin:auto;object-fit:contain;background:#fff;cursor:zoom-in;}",
    ".rw-visor[data-real] img{max-width:none;max-height:none;flex:none;cursor:zoom-out;}.rw-visor[data-real]{align-items:flex-start;}",
    ".rw-visor p{margin:10px auto 0;max-width:70ch;}",
    ".rw-porque{display:flex;margin:2px 0 0;white-space:nowrap;font-size:var(--rw-tamano-cita);color:var(--rw-texto-suave);}",
    ".rw-porque span{overflow:hidden;text-overflow:ellipsis;}.rw-porque span+span{flex:none;max-width:60%;}.rw-porque span+span::before{content:'\\a0\\b7\\a0';}",
    ".rw-resultado-abrir{position:absolute;top:7px;inset-inline-end:7px;width:13px;height:13px;color:var(--rw-texto-suave);}",
    ".rw-resultado:not([data-abierta]) :is(.rw-resultado-abrir,.rw-resultado-leer){display:none;}",
    ".rw-resultado[data-abierta]:not([data-entera]){cursor:pointer;}",
    ".rw-resultado:hover .rw-resultado-abrir{color:var(--rw-acento);}",
    ".rw-resultado summary{cursor:pointer;font-size:var(--rw-tamano-cita);color:var(--rw-texto-suave);}",
    ".rw-seguir:hover{text-decoration:underline;}",
    ".rw-resultado-datos{margin:4px 0 10px;white-space:pre-line;overflow-wrap:anywhere;font-size:var(--rw-tamano-cita);color:var(--rw-texto-suave);}",
    ".rw-busqueda :focus-visible{outline:2px solid var(--rw-acento);outline-offset:3px;border-radius:4px;}",
    ".rw-seguir,.rw-anteriores{display:block;width:100%;min-height:44px;padding:4px 20px;border:0;background:none;font:inherit;color:var(--rw-texto-suave);cursor:pointer;}",
    ".rw-seguir:disabled{opacity:.45;cursor:default;}",
    ".rw-anteriores{width:88%;min-height:60px;margin:-14px auto 0;padding-top:16px;border-radius:0 0 var(--rw-radio-resultado) var(--rw-radio-resultado);",
    "  background:var(--rw-hoja-atras);filter:drop-shadow(0 5px 9px rgba(30,40,70,.14));color:var(--rw-texto);}",
    ".rw-busqueda-ayuda{margin:12px 4px;font-size:var(--rw-tamano-mensaje);color:var(--rw-texto-suave);text-align:center;}",
    // Con ancho de sobra (escritorio), las demás hojas asoman por el costado de la abierta: todas a la vista sin desplazarse.
    ".rw-mensajes{container-type:inline-size;}",
    "@container (min-width:580px){.rw-pila{position:relative;}[data-fase='fuentes'] .rw-voz-avatar{width:calc(var(--rw-avatar-tamano,56px)*1.2);height:calc(var(--rw-avatar-tamano,56px)*1.2);}",
    "  .rw-resultados:has(>:not([data-abierta]):not([hidden])):not(:has(>[data-abierta]~[data-abierta]:not([hidden]))){display:grid;gap:0;",
    "    grid-template:repeat(var(--rw-n),auto) minmax(calc(var(--rw-a)*60px),1fr)/minmax(0,1fr) 34%;min-height:250px;}",
    "  .rw-resultados:has(>:not([data-abierta]):not([hidden]))+.rw-busqueda-acciones{position:absolute;bottom:0;inset-inline-end:0;width:calc(34% - 14px);}",
    "  .rw-resultado[data-abierta]{grid-area:1/1/-1/2;padding-bottom:14px;}.rw-resultado:not([data-abierta]) .rw-resultado-titulo{padding-inline-end:40px;}",
    "  .rw-resultado:not([data-abierta]) .rw-resultado-cercana{display:block;}.rw-resultado:not([data-abierta]) .rw-resultado-cercana::before{content:none;}",
    "  .rw-panel .rw-resultado:not([data-abierta]){grid-area:var(--rw-p)/2;align-self:start;margin:14px 0 0 -14px;padding:4px 0 4px 32px;}}",
    // Diseños «lines» y «editorial»: hojas planas, sin doblez ni sombra.
    ".rw-panel:not([data-diseno='cards']) .rw-resultado{background:none;filter:none;border-radius:0;border-bottom:1px solid var(--rw-borde-resultado);",
    "  margin-inline:0;padding-inline:2px;}",
    ".rw-panel:not([data-diseno='cards']) .rw-resultado:not([data-abierta]){margin-top:-12px;padding-top:0;}",
    ".rw-panel:not([data-diseno='cards']) .rw-resultado::before{display:none;}",
    ".rw-panel[data-diseno='editorial'] .rw-resultado[data-abierta]{border-inline-start:3px solid var(--rw-acento);padding-inline-start:16px;}",
    ".rw-panel[data-preset='contrast']{--rw-hoja-mezcla:var(--rw-hoja);}",
    ".rw-panel[data-preset='contrast'] .rw-resultado{background:var(--rw-hoja);border:2px solid var(--rw-texto);}",
    ".rw-panel[data-preset='contrast'] .rw-resultado-abrir{color:var(--rw-hoja);}",
    ".rw-panel[data-preset='contrast'] :is(.rw-resultado summary,.rw-seguir){text-decoration:underline;color:var(--rw-texto);}",
    ".rw-panel[data-preset='contrast'] .rw-busqueda :focus-visible,",
    ".rw-panel[data-preset='contrast'] .rw-form input:focus{outline:2px solid var(--rw-texto);outline-offset:3px;}",
    ".rw-carga{height:3px;flex:none;overflow:hidden;background:var(--rw-fondo);}",
    ".rw-carga[hidden]{display:none;}",
    ".rw-carga::after{content:'';display:block;width:40%;height:100%;background:var(--rw-acento);",
    "  border-radius:99px;animation:rw-carga 1s ease-in-out infinite;}",
    "@keyframes rw-carga{from{transform:translateX(-100%);}to{transform:translateX(350%);}}",
    ".rw-panel[data-animaciones='false'] .rw-resultado{animation:none;}",
    ".rw-panel[data-animaciones='false'] .rw-carga::after{animation:none;}",
    "@media(prefers-reduced-motion:reduce){.rw-resultado,.rw-carga::after{animation:none;}}",
    ".rw-documento{white-space:normal;min-width:0;line-height:max(1.6,var(--rw-interlineado));}",
    ".rw-documento p{margin:0;white-space:pre-line;overflow-wrap:anywhere;}",
    ".rw-documento p + p{margin-top:.85em;}",
    ".rw-documento h5{margin:1.1em 0 .5em;padding-bottom:.4em;border-bottom:1px solid var(--rw-borde-resultado);",
    "  font-family:var(--rw-fuente-titulo);font-weight:var(--rw-peso-titulo);color:var(--rw-seccion);font-size:1.05em;line-height:1.4;text-align:start;}",
    ".rw-documento h5:first-child{margin-top:0;}",
    ".rw-tabla-scroll{max-width:100%;overflow-x:auto;overscroll-behavior-x:contain;margin:.9em 0;",
    "  border:1px solid var(--rw-borde);border-radius:8px;scrollbar-width:thin;}",
    ".rw-tabla-scroll:focus-visible{outline:2px solid var(--rw-acento);outline-offset:2px;}",
    ".rw-tabla{border-collapse:collapse;table-layout:auto;min-width:100%;font-size:.95em;}",
    ".rw-tabla td,.rw-tabla th{padding:10px 8px;min-width:120px;max-width:320px;",
    "  vertical-align:top;border-bottom:1px solid var(--rw-borde);border-right:1px solid var(--rw-borde);",
    "  text-align:start;white-space:pre-wrap;overflow-wrap:anywhere;}",
    ".rw-tabla th,.rw-tabla .rw-dato{min-width:0;}.rw-tabla .rw-dato{white-space:nowrap;}",
    ".rw-tabla tr:last-child>*{border-bottom:0;}.rw-tabla tr>*:last-child{border-right:0;}",
    ".rw-tabla th{font-weight:650;background:var(--rw-fondo);overflow-wrap:normal;hyphens:none;}",
    ".rw-tabla tbody tr:nth-child(even){background:color-mix(in srgb,var(--rw-fondo) 60%,transparent);}",
    ".rw-ficha{min-width:0;width:100%;}.rw-ficha td,.rw-ficha th{min-width:0;padding:7px 12px;}.rw-ficha th{width:38%;overflow-wrap:anywhere;}",
    ".rw-fila-clave>*{background:color-mix(in srgb,var(--rw-acento) 14%,transparent);font-weight:600;}",
    ".rw-fila-clave>*:first-child{box-shadow:inset 3px 0 0 var(--rw-acento);}",
    ".rw-linea-clave{margin:.6em 0 .2em;padding:.5em .75em;border-left:3px solid var(--rw-acento);",
    "background:color-mix(in srgb,var(--rw-acento) 8%,transparent);overflow-wrap:anywhere;}",
    ".rw-linea-clave::before{content:attr(data-e);display:block;font-size:.75em;color:var(--rw-texto-suave);}",
    ".rw-fuente-literal pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere;}",
    ".rw-busqueda-vacia{text-align:center;padding:4px 0 20px;color:var(--rw-texto-suave);}",
    ".rw-busqueda-vacia h3{color:var(--rw-texto);font-size:18px;margin:0 0 10px;}",
    ".rw-sugerencias{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin-top:16px;}",
    ".rw-sugerencias button{font:inherit;font-size:var(--rw-tamano-cita);text-align:start;max-width:100%;overflow-wrap:anywhere;",
    "  border:1px solid var(--rw-borde);border-radius:var(--rw-radio-control);background:var(--rw-superficie);color:var(--rw-texto);",
    "  padding:8px 10px;cursor:pointer;}.rw-sugerencias button:hover{border-color:var(--rw-acento);}",
    ".rw-sugerencias button:focus-visible{outline:2px solid var(--rw-acento);outline-offset:2px;}",
    ".rw-faq{margin:20px 0 0;text-align:start;border:1px solid var(--rw-borde);border-radius:var(--rw-radio-control);",
    "  background:var(--rw-superficie);padding:12px;color:var(--rw-texto);}",
    ".rw-faq summary{cursor:pointer;font-weight:600;color:var(--rw-titulo);}",
    ".rw-faq label{display:block;margin:12px 0 6px;font-size:var(--rw-tamano-cita);}",
    ".rw-faq select{width:100%;font:inherit;border:1px solid var(--rw-borde);border-radius:6px;padding:6px;",
    "  background:var(--rw-fondo);color:var(--rw-texto);}",
    ".rw-faq-lista{max-height:240px;overflow:auto;display:flex;flex-direction:column;gap:4px;}",
    ".rw-faq-lista button{font:inherit;font-size:var(--rw-tamano-cita);text-align:start;border:0;border-radius:4px;",
    "  padding:8px;background:var(--rw-fondo);color:var(--rw-texto);cursor:pointer;overflow-wrap:anywhere;}",
    ".rw-faq :focus-visible{outline:2px solid var(--rw-acento);outline-offset:2px;}",
    // Justificado opcional (presentation.text_align): solo el texto del
    // documento, con guiones para que no queden huecos en una hoja angosta.
    ".rw-panel[data-alineacion='justificada'] .rw-documento p{text-align:justify;",
    "  text-align-last:start;-webkit-hyphens:auto;hyphens:auto;}",
    ".rw-tramo{background:color-mix(in srgb, var(--rw-acento) 22%, transparent);color:inherit;",
    "  border-radius:3px;padding:0 1px;font-weight:600;}",

    ".rw-form{flex:none;display:flex;gap:8px;padding:var(--rw-separacion);align-items:center;",
    "  border-top:1px solid var(--rw-borde);background:var(--rw-superficie);}",
    ".rw-form input{flex:1;padding:11px 14px;border:1px solid var(--rw-borde);",
    "  border-radius:var(--rw-radio-control);font-size:var(--rw-tamano-mensaje);",
    "  font-family:inherit;background:var(--rw-fondo);color:var(--rw-texto);",
    "  transition:border-color var(--rw-dur-control) ease, box-shadow var(--rw-dur-control) ease;}",
    ".rw-form input::placeholder{color:var(--rw-texto-suave);}",
    ".rw-form input:focus{outline:none;border-color:var(--rw-acento);",
    "  box-shadow:0 0 0 3px color-mix(in srgb, var(--rw-acento) 18%, transparent);}",
    ".rw-form input:disabled{opacity:.6;}",
    ".rw-fuente{flex:none;display:block;text-align:center;font-size:var(--rw-tamano-etiqueta);",
    "  color:var(--rw-texto-suave);padding:0 0 6px;background:var(--rw-superficie);text-decoration:none;}",
    ".rw-fuente:hover,.rw-fuente:focus-visible{text-decoration:underline;color:var(--rw-texto);}",
    ".rw-enviar{background:var(--rw-acento);color:var(--rw-acento-texto);border:none;",
    "  border-radius:var(--rw-radio-control);width:42px;height:42px;flex:none;cursor:pointer;",
    "  display:flex;align-items:center;justify-content:center;",
    "  transition:opacity .15s ease, transform var(--rw-dur-control) ease;}",
    ".rw-enviar svg{width:18px;height:18px;}",
    ".rw-enviar:hover:not(:disabled){transform:scale(var(--rw-escala-hover));}",
    ".rw-enviar:disabled{opacity:.45;cursor:default;}",
    ".rw-enviar:active:not(:disabled){transform:scale(.92);}",
    // Al enviar, el avión sale por la esquina y vuelve a entrar.
    ".rw-enviando svg{animation:rw-despegar .5s var(--rw-curva);}",
    "@keyframes rw-despegar{0%{transform:none;opacity:1;}",
    "  40%{transform:translate(9px,-9px) scale(.7);opacity:0;}",
    "  41%{transform:translate(-9px,9px) scale(.7);opacity:0;}",
    "  100%{transform:none;opacity:1;}}",
    ".rw-enviar:focus-visible{outline:3px solid var(--rw-acento);outline-offset:2px;}",
    ".rw-sr-solo{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);}",
    // El asistente habla arriba, sin burbuja: su frase es el título de la pantalla.
    ".rw-voz{flex:none;display:flex;flex-wrap:wrap;align-items:center;gap:0 14px;color:var(--rw-texto);text-align:start;}",
    ".rw-voz[hidden]{display:none;}",
    ".rw-voz-pregunta{flex:0 0 100%;margin:0 0 4px;font-size:var(--rw-tamano-mensaje);color:var(--rw-texto-suave);overflow-wrap:anywhere;}",
    ".rw-voz-pregunta:empty,.rw-voz-avatar:empty,[data-fase='inicio'] :is(.rw-voz-pregunta,.rw-heredado,.rw-nueva),.rw-heredado:empty,.rw-nueva[hidden]{display:none;}",
    ".rw-heredado{flex:0 0 100%;display:flex;flex-wrap:wrap;align-items:center;gap:0 6px;margin:0 4px 4px;font-size:13px;color:var(--rw-texto-suave);overflow-wrap:anywhere;}",
    ".rw-voz>.rw-heredado{margin-inline:0;}",
    ".rw-heredado b{font-weight:600;color:var(--rw-texto);}",
    ":is(.rw-heredado button,.rw-nueva){display:inline-flex;align-items:center;justify-content:center;min-width:32px;min-height:32px;padding:0;border:0;background:none;font:inherit;color:inherit;cursor:pointer;}",
    ":is(.rw-heredado button,.rw-nueva):hover{color:var(--rw-texto);text-decoration:underline;}",
    ".rw-voz-pregunta:has(+.rw-nueva:not([hidden])){flex:1 1 40%;}",
    ":is(.rw-heredado button,.rw-nueva):not(:hover){color:var(--rw-texto-suave);}",
    ".rw-voz .rw-nueva{flex:none;margin-inline-start:auto;font-size:13px;}",
    ".rw-heredado svg{width:13px;height:13px;}",
    ".rw-voz-avatar{flex:none;width:calc(var(--rw-avatar-tamano,56px) * 1.5);height:calc(var(--rw-avatar-tamano,56px) * 1.5);}",
    ".rw-voz-texto{flex:1;min-width:0;margin:0;font:650 19px/1.28 var(--rw-fuente-titulo);letter-spacing:-.01em;overflow-wrap:anywhere;}",
    ".rw-voz-texto[data-larga]{font-size:calc(var(--rw-tamano-mensaje) + 1.5px);font-weight:500;line-height:1.45;}",
    "[data-fase='inicio'] .rw-voz{flex-direction:column;gap:22px;padding:min(4.5vh,64px) 10px 22px;text-align:center;}",
    "[data-fase='inicio'] .rw-voz-avatar{width:calc(var(--rw-avatar-tamano,56px) * 2.5);height:calc(var(--rw-avatar-tamano,56px) * 2.5);}",
    "[data-fase='inicio'] .rw-voz-texto{flex:none;max-width:100%;}",
    // El título es solo para lectores de pantalla; el menú de ayuda vive en el encabezado como un «?».
    ".rw-voz h3,.rw-busqueda-contador{position:absolute;width:1px;height:1px;margin:0;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;}",
    ".rw-voz-menu{position:relative;flex:none;}",
    ".rw-voz-menu summary{list-style:none;cursor:pointer;display:flex;align-items:center;justify-content:center;width:32px;height:32px;",
    "  border-radius:50%;color:var(--rw-texto-suave);transition:background var(--rw-dur-control) ease,color var(--rw-dur-control) ease;}",
    ".rw-voz-menu summary::-webkit-details-marker{display:none;}",
    ".rw-voz-menu summary svg{width:19px;height:19px;}",
    ".rw-voz-menu summary:hover,.rw-voz-menu[open] summary{background:var(--rw-fondo);color:var(--rw-texto);}",
    ".rw-voz-menu summary:focus-visible{outline:2px solid var(--rw-acento);outline-offset:1px;}",
    ".rw-voz-menu .rw-voz-acciones{position:absolute;inset-inline-end:0;top:calc(100% + 8px);z-index:6;",
    "  width:220px;max-width:calc(100vw - 32px);padding:6px;display:flex;flex-direction:column;gap:2px;",
    "  background:var(--rw-superficie);border:1px solid var(--rw-borde);border-radius:var(--rw-radio-control);box-shadow:var(--rw-sombra-panel);}",
    ".rw-voz-menu:not([open]) .rw-voz-acciones{display:none;}",
    ".rw-voz-menu .rw-voz-acciones button{display:block;width:100%;text-align:start;font:inherit;font-size:var(--rw-tamano-cita);",
    "  color:var(--rw-texto);background:transparent;border:0;border-radius:8px;padding:9px 10px;cursor:pointer;}",
    ".rw-voz-menu .rw-voz-acciones button:hover{background:var(--rw-fondo);}",
    ".rw-voz-menu .rw-voz-acciones button:focus-visible{outline:2px solid var(--rw-acento);outline-offset:-2px;}",

    // Pulido visual: campo y botón de búsqueda.
    ".rw-campo{position:relative;flex:1;min-width:0;display:flex;align-items:center;}",
    ".rw-campo input{width:100%;box-sizing:border-box;min-height:46px;padding:11px 44px 11px 16px;}",
    ".rw-limpiar{position:absolute;inset-inline-end:7px;top:50%;transform:translateY(-50%);width:32px;height:32px;padding:0;",
    "  display:flex;align-items:center;justify-content:center;border:0;border-radius:50%;background:transparent;",
    "  color:var(--rw-texto-suave);cursor:pointer;transition:background var(--rw-dur-control) ease,color var(--rw-dur-control) ease;}",
    ".rw-limpiar[hidden]{display:none;}",
    ".rw-limpiar svg{width:15px;height:15px;}",
    ".rw-limpiar:hover,.rw-limpiar:focus-visible{background:color-mix(in srgb,var(--rw-texto) 10%,transparent);color:var(--rw-texto);}",
    ".rw-limpiar:focus-visible{outline:2px solid var(--rw-acento);outline-offset:1px;}",
    ".rw-form .rw-enviar{width:46px;height:46px;box-shadow:0 4px 12px color-mix(in srgb,var(--rw-acento) 32%,transparent);}",
    ".rw-form .rw-enviar:hover:not(:disabled){box-shadow:0 6px 16px color-mix(in srgb,var(--rw-acento) 42%,transparent);}",
    ".rw-form .rw-enviar:disabled{box-shadow:none;}",
    // Sugerencias.
    ".rw-sugerencias button{min-height:40px;padding:9px 14px;border-radius:99px;}",
    ".rw-media{margin:18px 0 6px;padding-top:14px;border-top:1px solid var(--rw-borde-resultado);}",
    ".rw-media-titulo{margin:0 0 10px;font-size:calc(var(--rw-tamano-cita) + .5px);font-weight:650;color:var(--rw-texto);}",
    ".rw-media-tarjeta{padding:13px 14px;margin:0 0 10px;border:1px solid var(--rw-borde-resultado);border-radius:12px;background:var(--rw-superficie);}",
    ".rw-media-meta{display:flex;flex-wrap:wrap;align-items:center;gap:4px 10px;margin:0 0 6px;font-size:calc(var(--rw-tamano-cita) - .5px);color:var(--rw-texto-suave);}",
    ".rw-media-tipo{display:inline-flex;align-items:center;padding:1px 9px;border-radius:99px;font-weight:650;color:var(--rw-acento);",
    "  background:color-mix(in srgb,var(--rw-acento) 10%,var(--rw-superficie));border:1px solid color-mix(in srgb,var(--rw-acento) 30%,var(--rw-borde));}",
    ".rw-media-nombre{margin:0 0 4px;font-size:1.05em;font-weight:650;color:var(--rw-texto);overflow-wrap:anywhere;}",
    ".rw-media-capitulo{margin:0 0 4px;font-weight:600;color:var(--rw-seccion);overflow-wrap:anywhere;}",
    ".rw-media-descripcion{margin:0 0 4px;color:var(--rw-texto);overflow-wrap:anywhere;}",
    ".rw-media-origen{margin:0 0 10px;font-size:calc(var(--rw-tamano-cita) - .5px);color:var(--rw-texto-suave);}",
    ".rw-media-abrir{display:inline-block;padding:8px 14px;border-radius:99px;font-weight:650;text-decoration:none;color:var(--rw-acento);",
    "  background:color-mix(in srgb,var(--rw-acento) 10%,var(--rw-superficie));border:1px solid color-mix(in srgb,var(--rw-acento) 38%,var(--rw-borde));}",
    ".rw-media-abrir:hover{background:color-mix(in srgb,var(--rw-acento) 18%,var(--rw-superficie));}",
    ".rw-media-abrir:focus-visible{outline:2px solid var(--rw-acento);outline-offset:2px;}",
    ".rw-atajo{padding:6px 4px;border:0;background:none;font:inherit;color:var(--rw-acento);text-align:start;cursor:pointer;overflow-wrap:anywhere;}",
    ".rw-atajo:hover,.rw-atajo[aria-current='true']{text-decoration:underline;text-underline-offset:4px;}",
    ".rw-indice{position:sticky;top:-4px;z-index:50;display:flex;gap:14px;overflow-x:auto;scrollbar-width:none;margin:8px calc(var(--rw-relleno) * -1) 0;",
    "  padding:4px var(--rw-relleno);background:var(--rw-fondo);}",
    ".rw-indice .rw-atajo{flex:none;max-width:min(13em,64%);min-height:36px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}",
    ".rw-indice .rw-atajo[data-vacio]{color:var(--rw-texto-suave);}",
    ".rw-grupo{scroll-margin-top:52px;margin:calc(var(--rw-separacion-resultado) + 4px) 0 0;min-width:0;}",
    ".rw-grupo-pregunta{margin:0 4px;font:var(--rw-peso-titulo) calc(var(--rw-tamano-titulo) - 1px)/1.35 var(--rw-fuente-titulo);color:var(--rw-titulo);overflow-wrap:anywhere;}",
    ".rw-sin-buscar ul{list-style:none;margin:0;padding:0;}",
    FAMILIAS,

    // Teléfono (o apaisado bajo): hoja a pantalla completa. La altura sigue al
    // viewport visible, así el teclado virtual no tapa el campo de texto.
    "@media (max-width:480px), (max-height:480px) and (orientation:landscape){",
    "  .rw-raiz:not([data-posicion='incrustado']){--rw-margen-x:16px;--rw-margen-y:16px;}",
    "  .rw-raiz:not([data-posicion='incrustado']) .rw-panel{position:fixed;left:0;right:0;",
    "    top:var(--rw-vv-arriba,0px);bottom:auto;width:100%;max-width:100%;",
    "    height:var(--rw-vv-alto,100dvh);max-height:none;border-radius:0;border:none;",
    "    padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom)",
    "      env(safe-area-inset-left);animation:rw-subir var(--rw-dur-panel) var(--rw-curva);}",
    "  .rw-raiz{--rw-tamano-mensaje:14.5px;}.rw-avatar,.rw-avatar-esquina,.rw-boton{--rw-avatar-tamano:40px;}",
    "  .rw-avatar-esquina[data-esquina='esquina-superior']{top:8px;right:56px;}",
    "  .rw-raiz.rw-teclado .rw-avatar.rw-avatar-vivo,.rw-raiz.rw-teclado .rw-avatar-esquina,.rw-raiz.rw-teclado .rw-voz-avatar{display:none;}}",
    // Contraste alto del sistema (Windows): bordes visibles y el tramo marcado.
    "@media (forced-colors:active){",
    "  .rw-boton,.rw-enviar,.rw-cerrar{border:2px solid ButtonText;}",
    "  .rw-panel{border:1px solid CanvasText;}",
    "  .rw-tramo{forced-color-adjust:none;background:Mark;color:MarkText;}}",
  ].join("\n");
  raiz.appendChild(estilos);

  // Tema del despliegue: `config/styles.yaml`, servido en
  // /styles.css. Se enlaza DESPUES del bloque de arriba, asi que
  // redefine las variables que declare y deja el resto con su valor de
  // repuesto. Si el servicio no responde, el widget se ve igual que aqui
  // -- nunca queda sin estilos.
  var temaServidor = document.createElement("link");
  temaServidor.rel = "stylesheet";
  temaServidor.href = API_BASE + "/styles.css";
  raiz.appendChild(temaServidor);

  // Iconos en SVG en vez de emoji: un emoji se dibuja distinto en cada
  // sistema (y en Windows sale con su propio color), mientras que el SVG
  // hereda `currentColor` y se ve igual en todas partes. Se construyen con
  // createElementNS porque este archivo no usa innerHTML en ningun punto.
  var NS_SVG = "http://www.w3.org/2000/svg";
  var TRAZOS = {
    cerrar: "M18 6 6 18M6 6l12 12",
    abrir: "M14 4h6v6M20 4l-7 7M10 20H4v-6M4 20l7-7",
    buscar: "M21 21l-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0",
    ayuda: "M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20zM9.1 9a3 3 0 0 1 5.8 1c0 2-3 3-3 3M12 17h.01"
  };

  function icono(nombre, clase) {
    var svg = document.createElementNS(NS_SVG, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "none");
    svg.setAttribute("stroke", "currentColor");
    svg.setAttribute("stroke-width", "2");
    svg.setAttribute("stroke-linecap", "round");
    svg.setAttribute("stroke-linejoin", "round");
    svg.setAttribute("aria-hidden", "true");
    if (clase) svg.setAttribute("class", clase);
    var path = document.createElementNS(NS_SVG, "path");
    path.setAttribute("d", TRAZOS[nombre]);
    svg.appendChild(path);
    return svg;
  }

  // El ícono del asistente: el logo de ipsis en miniatura (docs/assets/logo.svg,
  // mismas coordenadas, recortado al papel). Los colores son variables para
  // que un tema los cambie; por defecto, los del logo.
  var FOLIO_ICONO = [
    ["path", { d: "M32 18h48l18 18v62a12 12 0 0 1-12 12H32a12 12 0 0 1-12-12V30a12 12 0 0 1 12-12z",
               "stroke-width": "2.5", "stroke-linejoin": "round" }, "papel", "borde"],
    ["path", { d: "M80 18v12a6 6 0 0 0 6 6h12z", "stroke-width": "2.5", "stroke-linejoin": "round" }, "pliegue", "borde"],
    ["rect", { x: "44", y: "44", width: "9", height: "20", rx: "4.5" }, "tinta"],
    ["rect", { x: "65", y: "44", width: "9", height: "20", rx: "4.5" }, "tinta"],
    ["rect", { x: "34", y: "78", width: "52", height: "5", rx: "2.5" }, "renglon"],
    ["rect", { x: "34", y: "89", width: "34", height: "9", rx: "4.5" }, "resalte"],
    ["rect", { x: "72", y: "91", width: "14", height: "5", rx: "2.5" }, "renglon"]
  ];
  var FOLIO_COLORES = { papel: "#f5f1e8", borde: "#d6cdb8", pliegue: "#e4dac4", tinta: "#1e293b",
                        renglon: "#cbd5e1", resalte: "#93c5fd" };

  function iconoFolio(clase) {
    var svg = document.createElementNS(NS_SVG, "svg");
    svg.setAttribute("viewBox", "14 12 100 104");
    svg.setAttribute("aria-hidden", "true");
    if (clase) svg.setAttribute("class", clase);
    var grupo = document.createElementNS(NS_SVG, "g");
    grupo.setAttribute("transform", "rotate(-5 64 64)");
    FOLIO_ICONO.forEach(function (pieza) {
      var el = document.createElementNS(NS_SVG, pieza[0]);
      Object.keys(pieza[1]).forEach(function (k) { el.setAttribute(k, pieza[1][k]); });
      el.style.fill = "var(--rw-folio-" + pieza[2] + "," + FOLIO_COLORES[pieza[2]] + ")";
      if (pieza[3]) el.style.stroke = "var(--rw-folio-" + pieza[3] + "," + FOLIO_COLORES[pieza[3]] + ")";
      grupo.appendChild(el);
    });
    svg.appendChild(grupo);
    return svg;
  }

  var contenedor = document.createElement("div");
  contenedor.className = "rw-raiz";
  raiz.appendChild(contenedor);

  function aplicarUbicacion() {
    contenedor.setAttribute("data-posicion", UBICACION.posicion);
    contenedor.setAttribute("data-tamano", UBICACION.tamano);
    contenedor.setAttribute("data-lanzador", UBICACION.lanzador);
    contenedor.style.setProperty("--rw-margen-x", UBICACION.desplazamiento_x + "px");
    contenedor.style.setProperty("--rw-margen-y", UBICACION.desplazamiento_y + "px");
    contenedor.style.setProperty("--rw-z", String(UBICACION.z_index));
  }
  aplicarUbicacion();

  // Región viva para lectores de pantalla: anuncia cuántas fuentes llegaron.
  var anunciador = document.createElement("div");
  anunciador.className = "rw-sr-solo";
  anunciador.setAttribute("role", "status");
  anunciador.setAttribute("aria-live", "polite");

  var boton = document.createElement("button");
  boton.className = "rw-boton";
  boton.type = "button";
  boton.setAttribute("aria-haspopup", "dialog");
  boton.setAttribute("aria-expanded", "false");
  boton.setAttribute("aria-label", texto("search_open", { title: TITULO_INICIAL }));
  // Dos iconos fijos: el CSS muestra uno u otro segun aria-expanded, asi
  // el mismo boton abre y cierra sin que nada dependa de la API.
  boton.appendChild(iconoFolio("rw-icono-chat"));
  boton.appendChild(icono("cerrar", "rw-icono-cerrar"));
  // Texto visible solo con el lanzador «pestana».
  var botonTexto = document.createElement("span");
  botonTexto.className = "rw-boton-texto";
  botonTexto.setAttribute("aria-hidden", "true");
  botonTexto.textContent = TITULO_INICIAL;
  boton.appendChild(botonTexto);
  contenedor.appendChild(boton);
  contenedor.appendChild(anunciador);

  var panel = document.createElement("div");
  panel.className = "rw-panel";
  panel.setAttribute("data-modo", "busqueda");
  panel.setAttribute("data-alineacion", PRESENTACION.alineacion);
  panel.setAttribute("data-diseno", PRESENTACION.diseno);
  // Incrustado: parte de la página, no un diálogo modal.
  panel.setAttribute("role", INCRUSTADO ? "region" : "dialog");
  if (!INCRUSTADO) panel.setAttribute("aria-modal", "true");
  panel.setAttribute("aria-label", TITULO_INICIAL);
  panel.hidden = !INCRUSTADO;
  contenedor.appendChild(panel);

  var cabecera = document.createElement("div");
  cabecera.className = "rw-cabecera";

  var avatar = document.createElement("div");
  avatar.className = "rw-avatar";
  avatar.appendChild(iconoFolio());

  var cabeceraTextos = document.createElement("div");
  cabeceraTextos.className = "rw-cabecera-textos";
  var tituloEl = document.createElement("h2");
  tituloEl.id = "rw-titulo";
  tituloEl.textContent = TITULO_INICIAL;
  // El sitio puede cambiarlo (styles.yaml::content.subtitle).
  var subtitulo = document.createElement("p");
  subtitulo.className = "rw-subtitulo";
  var puntoVivo = document.createElement("span");
  puntoVivo.className = "rw-punto-vivo";
  var subtituloTexto = document.createElement("span");
  subtitulo.appendChild(puntoVivo);
  subtitulo.appendChild(subtituloTexto);
  cabeceraTextos.appendChild(tituloEl);
  cabeceraTextos.appendChild(subtitulo);

  var botonCerrar = document.createElement("button");
  botonCerrar.type = "button";
  botonCerrar.className = "rw-cerrar";
  botonCerrar.setAttribute("aria-label", texto("search_close"));
  botonCerrar.appendChild(icono("cerrar"));

  cabecera.appendChild(avatar);
  cabecera.appendChild(cabeceraTextos);
  cabecera.appendChild(botonCerrar);
  panel.appendChild(cabecera);
  panel.setAttribute("aria-labelledby", "rw-titulo");

  var mensajes = document.createElement("div");
  mensajes.className = "rw-mensajes";
  mensajes.setAttribute("role", "region");
  panel.appendChild(mensajes);

  var form = document.createElement("form");
  form.className = "rw-form";
  var etiquetaInput = document.createElement("label");
  etiquetaInput.className = "rw-sr-solo";
  etiquetaInput.setAttribute("for", "rw-input");
  etiquetaInput.textContent = texto("search_question_label");
  var input = document.createElement("input");
  input.id = "rw-input";
  input.type = "text";
  input.autocomplete = "off";
  input.placeholder = texto("search_start");
  var botonEnviar = document.createElement("button");
  botonEnviar.type = "submit";
  botonEnviar.className = "rw-enviar";
  botonEnviar.setAttribute("aria-label", texto("search_send"));
  botonEnviar.appendChild(icono("buscar"));
  var campo = document.createElement("span");
  campo.className = "rw-campo";
  var botonLimpiar = document.createElement("button");
  botonLimpiar.type = "button";
  botonLimpiar.className = "rw-limpiar";
  botonLimpiar.hidden = true;
  botonLimpiar.setAttribute("aria-label", texto("clear_input"));
  botonLimpiar.appendChild(icono("cerrar"));
  function actualizarLimpiar() { botonLimpiar.hidden = !input.value || input.disabled; }
  botonLimpiar.addEventListener("click", function () {
    input.value = "";
    if (AVATAR.vida) AVATAR.vida.escribir("deleteContent", "");
    actualizarLimpiar();
    input.focus();
  });
  input.addEventListener("input", function (ev) {
    avatarAlTeclear();
    if (AVATAR.vida) AVATAR.vida.escribir(ev.inputType || "", input.value);
    actualizarLimpiar();
  });
  campo.appendChild(input);
  campo.appendChild(botonLimpiar);
  form.appendChild(etiquetaInput);
  form.appendChild(campo);
  form.appendChild(botonEnviar);
  panel.appendChild(form);
  // AGPL §13: quien usa el servicio por red puede obtener su código fuente.
  var enlaceFuente = document.createElement("a");
  enlaceFuente.className = "rw-fuente";
  enlaceFuente.href = API_BASE + "/source";
  enlaceFuente.target = "_blank";
  enlaceFuente.rel = "noopener noreferrer";
  enlaceFuente.textContent = texto("source_code");
  panel.appendChild(enlaceFuente);

  // -------------------------------------------------------------------
  // 3. Render de mensajes -- TODO texto que venga de la API se asigna con
  //    `textContent`, nunca `innerHTML`: un documento con una comilla
  //    angular no debe poder inyectar marcado en el sitio anfitrión.
  // -------------------------------------------------------------------
  function sinMovimiento() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  // Texto literal con el tramo dentro de un <mark> creado por DOM.
  function textoConTramo(elemento, textoCita, rango, formas) {
    if (!rango) {
      elemento.textContent = textoCita;
      return;
    }
    elemento.appendChild(document.createTextNode(textoCita.slice(0, rango[0])));
    var marca = document.createElement("mark");
    marca.className = "rw-tramo";
    textoDestacado(marca, textoCita.slice(rango[0], rango[1]), formas);
    elemento.appendChild(marca);
    elemento.appendChild(document.createTextNode(textoCita.slice(rango[1])));
  }

  // Respuesta pública de /ask → la forma interna que pinta el widget.
  var ESTADOS_INTERNOS = { ok: "ok", related: "relacionado", no_answer: "sin_respuesta",
                           conversational: "conversacional", degraded: "degradado", saturated: "saturado" };
  function fragmentoInterno(f) {
    return { chunk_id: f.chunk_id, doc_id: f.doc_id, doc_titulo: f.doc_title, seccion: f.section, texto: f.text,
             offset_inicio: f.offset_start, offset_fin: f.offset_end, version: f.version,
             rango: f.rank, coincidencia_inicio: f.match_start, coincidencia_fin: f.match_end, extracto: f.excerpt_start,
             truncado: f.truncated, archivo: f.source_name, alcance: f.scope, rasgos: f.distinctive_terms, bloques_fuente: f.source_blocks,
             imagenes: f.images || [], halladas: f.matched_terms, ausentes: f.missing_terms || [], casos: f.cases || [],
             linea_clave: f.key_line ? [f.key_line.offset_start, f.key_line.offset_end] : null };
  }
  function respuestaInterna(r) {
    r = r || {};
    return {
      estado: ESTADOS_INTERNOS[r.status] || "sin_respuesta",
      modo: r.response_mode,
      categoria: r.conversational_category,
      continuation: r.continuation,
      has_more: r.has_more,
      heredado: r.inherited,
      forma: r.result_shape,
      media: r.media || [],
      // Varias preguntas en un mensaje: un grupo por pregunta, cada uno con su propia continuación.
      grupos: (r.question_groups || []).map(function (g) {
        return { indice: g.index, pregunta: g.question, estado: ESTADOS_INTERNOS[g.status] || "sin_respuesta",
                 fragmentos: (g.fragments || []).map(fragmentoInterno), has_more: g.has_more,
                 continuation: g.continuation, heredado: g.inherited, forma: g.result_shape, media: g.media || [] };
      }),
      sin_buscar: r.unsearched_questions || [],
      respuesta: r.answer,
      fragmentos: (r.fragments || []).map(fragmentoInterno)
    };
  }

  function agregarMensajeAsistente(respuesta) {
    if (respuesta.estado === "conversacional") {
      hablar(respuesta.categoria ? voz(respuesta.categoria, respuesta.respuesta) : respuesta.respuesta,
             respuesta.categoria || "greeting");
      return;
    }
    if (respuesta.modo === "ranked_sources") {
      renderizarBusqueda(respuesta);
      return;
    }
    hablar(respuesta.respuesta, "message");
  }

  var paginaBusqueda = null;
  var indicadorBusqueda = document.createElement("div");
  indicadorBusqueda.className = "rw-carga";
  indicadorBusqueda.hidden = true;
  indicadorBusqueda.setAttribute("aria-hidden", "true");
  var BANCO_VOZ = {}, girosVoz = {}, animacionesVoz = true, cuadroVoz = null, textoVozCompleto = "";
  var espacioVoz = document.createElement("section");
  espacioVoz.className = "rw-voz";
  var tituloVoz = document.createElement("h3");
  tituloVoz.id = "rw-voz-titulo";
  espacioVoz.setAttribute("aria-labelledby", tituloVoz.id);
  var preguntaVoz = document.createElement("p");   // lo que se preguntó, sobre la frase del asistente
  preguntaVoz.className = "rw-voz-pregunta";
  var heredadoVoz = document.createElement("div");   // lo que se sumó de preguntas anteriores, con cómo quitarlo
  heredadoVoz.className = "rw-heredado";
  var nuevaVoz = document.createElement("button");   // solo cuando algo se heredó: antes no hay nada que olvidar
  nuevaVoz.type = "button";
  nuevaVoz.className = "rw-nueva";
  nuevaVoz.hidden = true;
  nuevaVoz.addEventListener("click", empezarDeNuevo);
  var textoVoz = document.createElement("p");
  textoVoz.className = "rw-voz-texto";
  textoVoz.setAttribute("aria-hidden", "true");
  // Se anuncia una vez el texto completo, nunca carácter por carácter.
  var anuncioVoz = document.createElement("span");
  anuncioVoz.className = "rw-sr-solo";
  anuncioVoz.setAttribute("role", "status");
  anuncioVoz.setAttribute("aria-live", "polite");
  anuncioVoz.setAttribute("aria-atomic", "true");
  var accionesVoz = document.createElement("div");
  accionesVoz.className = "rw-voz-acciones";
  var menuVoz = document.createElement("details"), resumenMenuVoz = document.createElement("summary");
  menuVoz.className = "rw-voz-menu";
  menuVoz.append(resumenMenuVoz, accionesVoz);
  accionesVoz.addEventListener("click", function (e) {
    if (e.target.closest("button")) { menuVoz.open = false; resumenMenuVoz.focus(); }
  });
  raiz.addEventListener("click", function (e) { if (!menuVoz.contains(e.target)) menuVoz.open = false; });
  var ayudaVoz = document.createElement("button"), opcionesVoz = document.createElement("button");
  ayudaVoz.type = opcionesVoz.type = "button";
  ayudaVoz.addEventListener("click", function () { hablar(voz("tips", texto("search_instruction")), "tips"); });
  opcionesVoz.addEventListener("click", function () { hablar(voz("capability", texto("search_instruction")), "capability"); });
  accionesVoz.append(ayudaVoz, opcionesVoz);
  var botonesVoz = {};
  ["about", "limits", "examples"].forEach(function (categoria) {
    var accion = document.createElement("button");
    accion.type = "button";
    accion.addEventListener("click", function () { hablar(voz(categoria), categoria); });
    botonesVoz[categoria] = accion;
    accionesVoz.appendChild(accion);
  });
  var lugarAvatarVoz = document.createElement("div");   // aquí vive el avatar con ubicación «mensaje»
  lugarAvatarVoz.className = "rw-voz-avatar";
  espacioVoz.append(tituloVoz, preguntaVoz, nuevaVoz, heredadoVoz, lugarAvatarVoz, textoVoz, anuncioVoz);

  // Cambia el orden o el tamaño de algo ya pintado y lo desliza desde donde estaba (nunca con movimiento reducido).
  function mover(elementos, cambio) {
    var antes = elementos.map(function (e) { return e.getBoundingClientRect(); });
    cambio();
    if (!animacionesVoz || sinMovimiento()) return;
    elementos.forEach(function (e, i) {
      var a = antes[i], d = e.getBoundingClientRect();
      if (!a.width || !d.width || !e.animate) return;
      e.animate([{ transformOrigin: "0 0", transform: "translate(" + (a.left - d.left) + "px," + (a.top - d.top) + "px)" +
        (e === lugarAvatarVoz ? " scale(" + a.width / d.width + ")" : "") }, { transformOrigin: "0 0", transform: "none" }],
        { duration: 500, easing: "cubic-bezier(.3,.9,.3,1)" });
    });
  }

  // Al inicio y mientras se busca, el asistente va al centro y en grande; con fuentes a la vista, arriba y junto a su frase.
  function ponerFase(fase) {
    if (panel.dataset.fase === fase) return;
    var antes = panel.getBoundingClientRect();
    mover([lugarAvatarVoz, textoVoz], function () {
      panel.dataset.fase = fase;
      if (fase === "fuentes") panel.dataset.ancho = "";   // y así se queda: no se encoge en cada búsqueda
    });
    var ahora = panel.getBoundingClientRect();
    if (antes.width && ahora.width > antes.width + 1 && animacionesVoz && !sinMovimiento() && panel.animate) {
      panel.animate([{ clipPath: "inset(0 " + (ahora.right - antes.right) + "px 0 " + (antes.left - ahora.left) + "px round 16px)" },
                     { clipPath: "inset(-60px -60px -60px -60px round 16px)" }], { duration: 450, easing: "cubic-bezier(.3,.9,.3,1)" });
    }
  }

  // Lo que hay bajo el asistente: la bienvenida o las fuentes.
  function pintar(nodo) {
    Array.from(mensajes.children).forEach(function (n) { if (n !== espacioVoz) n.remove(); });
    mensajes.appendChild(nodo);
    mensajes.scrollTop = 0;
  }

  function voz(categoria, repuesto) {
    var opciones = BANCO_VOZ[categoria];
    if (!opciones || !opciones.length) return repuesto || texto("search_instruction");
    if (girosVoz[categoria] === undefined) girosVoz[categoria] = Math.floor(Math.random() * opciones.length);
    var indice = girosVoz[categoria]++ % opciones.length;
    return String(opciones[indice]);
  }

  function finalizarVoz() {
    if (cuadroVoz !== null) window.cancelAnimationFrame(cuadroVoz);
    cuadroVoz = null;
    textoVoz.textContent = textoVozCompleto;
    espacioVoz.dataset.typing = "false";
  }

  function hablar(mensaje, categoria) {
    if (lector) lector.cerrar(true);   // lo que dice el asistente se lee junto a las fuentes
    finalizarVoz();
    textoVozCompleto = String(mensaje || "");
    textoVoz.toggleAttribute("data-larga", textoVozCompleto.length > 70);
    espacioVoz.dataset.category = categoria || "message";
    anuncioVoz.textContent = textoVozCompleto;
    if (!animacionesVoz || sinMovimiento() || !textoVozCompleto) { finalizarVoz(); return; }
    // Se reserva el alto final: lo de abajo no salta mientras se escribe.
    textoVoz.style.minHeight = "";
    textoVoz.textContent = textoVozCompleto;
    textoVoz.style.minHeight = textoVoz.offsetHeight + "px";
    var caracteres = window.Intl && Intl.Segmenter
      ? Array.from(new Intl.Segmenter(panel.lang || undefined, { granularity: "grapheme" }).segment(textoVozCompleto),
                   function (s) { return s.segment; }) : Array.from(textoVozCompleto);
    var inicio = performance.now();
    textoVoz.textContent = "";
    espacioVoz.dataset.typing = "true";
    function escribir(ahora) {
      if (!animacionesVoz || sinMovimiento()) { finalizarVoz(); return; }
      var n = Math.min(caracteres.length, Math.floor((ahora - inicio) / 18) + 1);
      textoVoz.textContent = caracteres.slice(0, n).join("");
      if (n >= caracteres.length) finalizarVoz();
      else cuadroVoz = window.requestAnimationFrame(escribir);
    }
    cuadroVoz = window.requestAnimationFrame(escribir);
  }
  if (window.matchMedia) {
    var movimientoVoz = window.matchMedia("(prefers-reduced-motion: reduce)");
    if (movimientoVoz.addEventListener) movimientoVoz.addEventListener("change", function (e) {
      if (e.matches) finalizarVoz();
    });
  }

  // Coloca al asistente y escribe los textos fijos: al arrancar y otra vez con los de /config.
  function prepararBusqueda() {
    boton.setAttribute("aria-label", texto("search_open", { title: tituloEl.textContent }));
    botonCerrar.setAttribute("aria-label", texto("search_close"));
    subtituloTexto.textContent = CONTENIDO.subtitle || texto("search_subtitle");
    mensajes.prepend(espacioVoz);
    panel.insertBefore(indicadorBusqueda, mensajes);
    if (AVATAR && AVATAR.lienzo) ubicarAvatar();
    tituloVoz.textContent = texto("voice_label");
    ayudaVoz.textContent = texto("voice_help");
    opcionesVoz.textContent = texto("voice_options");
    // Ayuda: un «?» en el encabezado (junto al nombre del asistente) que abre el menú de ayuda.
    resumenMenuVoz.replaceChildren(icono("ayuda"));
    resumenMenuVoz.setAttribute("aria-label", texto("voice_menu"));
    resumenMenuVoz.title = texto("voice_menu");
    cabecera.insertBefore(menuVoz, botonCerrar);
    Object.keys(botonesVoz).forEach(function (categoria) {
      botonesVoz[categoria].textContent = texto("voice_" + categoria);
      botonesVoz[categoria].hidden = !(BANCO_VOZ[categoria] && BANCO_VOZ[categoria].length);
    });
    mensajes.setAttribute("aria-label", texto("search_results_label"));
    etiquetaInput.textContent = texto("search_question_label");
    input.placeholder = texto("search_start");
    botonEnviar.setAttribute("aria-label", texto("search_send"));
  }

  function mostrarInicioBusqueda() {
    ponerFase("inicio");
    var inicio = document.createElement("div");
    inicio.className = "rw-busqueda-vacia";
    [["h3", CONTENIDO.welcome_title], ["p", CONTENIDO.welcome_text]].forEach(function (parte) {
      if (!parte[1]) return;
      var e = document.createElement(parte[0]);
      e.textContent = parte[1];
      inicio.appendChild(e);
    });
    if (PRESENTACION.mostrarSugerencias && SUGERENCIAS.length) {
      var sugerencias = document.createElement("div");
      sugerencias.className = "rw-sugerencias";
      sugerencias.setAttribute("role", "group");
      sugerencias.setAttribute("aria-label", texto("suggestions_label"));
      SUGERENCIAS.forEach(function (pregunta) {
        var sugerencia = document.createElement("button");
        sugerencia.type = "button";
        sugerencia.textContent = pregunta;
        sugerencia.addEventListener("click", function () {
          input.value = pregunta;
          actualizarLimpiar();
          input.focus();
        });
        sugerencias.appendChild(sugerencia);
      });
      inicio.appendChild(sugerencias);
    }
    if (PREGUNTAS_FIJAS.length) {
      var frecuentes = document.createElement("details");
      frecuentes.className = "rw-faq";
      var resumenFaq = document.createElement("summary");
      resumenFaq.textContent = texto("faq_title");
      var filtroLabel = document.createElement("label");
      filtroLabel.textContent = texto("faq_topic");
      var filtro = document.createElement("select");
      var todos = document.createElement("option");
      todos.value = "";
      todos.textContent = texto("faq_all");
      filtro.appendChild(todos);
      Array.from(new Set(PREGUNTAS_FIJAS.map(function (p) { return p.topic; }))).forEach(function (tema) {
        var opcion = document.createElement("option");
        opcion.value = opcion.textContent = tema;
        filtro.appendChild(opcion);
      });
      filtroLabel.appendChild(filtro);
      var cuentaFaq = document.createElement("p");
      cuentaFaq.setAttribute("role", "status");
      var listaFaq = document.createElement("div");
      listaFaq.className = "rw-faq-lista";
      function filtrarPreguntas() {
        listaFaq.replaceChildren();
        PREGUNTAS_FIJAS.filter(function (p) { return !filtro.value || p.topic === filtro.value; }).forEach(function (p) {
          var consulta = document.createElement("button");
          consulta.type = "button";
          consulta.textContent = p.question;
          consulta.addEventListener("click", function () { input.value = p.question; actualizarLimpiar(); input.focus(); });
          listaFaq.appendChild(consulta);
        });
        cuentaFaq.textContent = texto("faq_count", { n: listaFaq.children.length });
      }
      filtro.addEventListener("change", filtrarPreguntas);
      filtrarPreguntas();
      frecuentes.append(resumenFaq, filtroLabel, cuentaFaq, listaFaq);
      inicio.appendChild(frecuentes);
    }
    pintar(inicio);
  }

  // Subraya en el texto literal las palabras que coinciden, enteras y sin mirar tildes ni mayúsculas.
  function textoDestacado(elemento, contenido, formas) {
    function plana(p) { return p.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(); }
    var buscadas = new Set((formas || []).map(plana)), posicion = 0;
    contenido.replace(/[\p{L}\p{N}\p{M}_]+/gu, function (palabra, lugar) {
      if (!buscadas.has(plana(palabra))) return;
      elemento.append(contenido.slice(posicion, lugar));
      elemento.appendChild(document.createElement("strong")).textContent = palabra;
      posicion = lugar + palabra.length;
    });
    elemento.append(contenido.slice(posicion));
  }

  // La estructura procede del parser. Nunca se adivinan columnas separando «|».
  function bloquesVerificados(bloques, fuente, base) {
    if (!Array.isArray(bloques) || !bloques.length || bloques.length > 500 || !Number.isInteger(base)) return [];
    var caracteres = Array.from(fuente), anterior = base, totalCeldas = 0;
    function literal(c) {
      return c && typeof c.text === "string" && Number.isInteger(c.offset_start) && Number.isInteger(c.offset_end) && c.offset_start >= base &&
        c.offset_end >= c.offset_start && c.offset_end <= base + caracteres.length &&
        caracteres.slice(c.offset_start - base, c.offset_end - base).join("") === c.text;
    }
    for (var b of bloques) {
      if (!literal(b) || b.offset_start < anterior || !["paragraph", "heading", "table"].includes(b.kind)) return [];
      anterior = b.offset_end;
      if (b.kind !== "table") continue;
      if (!Number.isInteger(b.columns) || b.columns < 1 || b.columns > 100 ||
          !Array.isArray(b.rows) || !b.rows.length || b.rows.length > 200) return [];
      var ocupadas = [];
      for (var i = 0; i < b.rows.length; i++) {
        var fila = b.rows[i];
        if (!Array.isArray(fila.cells)) return [];
        for (var c of fila.cells) {
          if (++totalCeldas > 2000 || !literal(c) || c.offset_start < b.offset_start || c.offset_end > b.offset_end ||
              !Number.isInteger(c.column) || c.column < 0 || !Number.isInteger(c.column_span) || c.column_span < 1 ||
              !Number.isInteger(c.row_span) || c.row_span < 1 || c.column + c.column_span > b.columns ||
              i + c.row_span > b.rows.length) return [];
          for (var y = i; y < i + c.row_span; y++) for (var x = c.column; x < c.column + c.column_span; x++) {
            ocupadas[y] = ocupadas[y] || [];
            if (ocupadas[y][x]) return [];
            ocupadas[y][x] = true;
          }
        }
      }
    }
    return bloques;
  }

  // Imágenes del documento (ADR 0016). Se piden con la clave del widget al quedar a la vista, una sola vez cada una.
  var imagenesPedidas = {}, vigia = window.IntersectionObserver && new IntersectionObserver(function (vistas) {
    vistas.forEach(function (v) { if (v.isIntersecting) { vigia.unobserve(v.target); cargarImagen(v.target); } });
  });
  function cargarImagen(boton) {
    var id = boton.dataset.imagen;
    (imagenesPedidas[id] = imagenesPedidas[id] || fetch(API_BASE + "/document/image/" + encodeURIComponent(id), { headers: cabecerasComunes() })
      .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.blob(); })
      .then(function (b) {
        return new Promise(function (listo, fallo) {
          var lector = new FileReader();
          lector.onload = function () { listo(lector.result); };
          lector.onerror = fallo;
          lector.readAsDataURL(b);
        });
      })).then(function (url) { boton.firstChild.src = url; boton.disabled = false; }).catch(function () {
        delete imagenesPedidas[id];
        boton.replaceWith(texto("image_error") + " " + boton.value);
      });
  }

  // El pie es texto del documento o la descripción de su autor; no se repite si ya se lee en ``alLado``.
  function figura(imagen, alLado) {
    var f = document.createElement("figure"), b = document.createElement("button"), img = document.createElement("img");
    var pie = imagen.caption && alLado.includes(imagen.caption) ? "" : imagen.caption || imagen.alt;
    f.className = "rw-figura";
    b.type = "button";
    b.disabled = true;
    b.dataset.imagen = imagen.image_id;
    b.value = imagen.labels || "";
    img.alt = imagen.alt || b.value || texto("image_alt");
    b.setAttribute("aria-label", img.alt + ". " + texto("image_open"));
    img.style.aspectRatio = imagen.width + "/" + imagen.height;
    img.style.width = "min(" + imagen.width + "px,var(--rw-alto,320px)*" + imagen.width / imagen.height + ")";
    b.appendChild(img);
    b.addEventListener("click", function () { ampliar(img, imagen.caption || imagen.alt); });
    f.appendChild(b);
    if (pie) f.appendChild(document.createElement("figcaption")).textContent = pie;
    if (vigia) vigia.observe(b); else cargarImagen(b);
    return f;
  }

  function ampliar(img, pie) {
    var visor = document.createElement("dialog"), cerrar = document.createElement("button"), grande = img.cloneNode();
    visor.className = "rw-visor";
    visor.setAttribute("aria-label", img.alt);
    grande.removeAttribute("style");
    cerrar.type = "button";
    cerrar.textContent = "\u2715";
    cerrar.setAttribute("aria-label", texto("image_close"));
    visor.append(cerrar, grande);
    if (pie) visor.appendChild(document.createElement("p")).textContent = pie;
    // Tocar la imagen la muestra a su tamaño real; tocar fuera, o Escape, la cierra sin cerrar el panel.
    visor.addEventListener("click", function (ev) {
      if (ev.target === grande) visor.toggleAttribute("data-real"); else visor.close();
    });
    visor.addEventListener("close", function () { visor.remove(); });
    panel.appendChild(visor);
    visor.showModal();
  }

  function documentoVisual(contenedor, fuente, bloques, base, rango, formas, linea, imagenes, casos) {
    contenedor.classList.add("rw-documento");
    var caracteres = Array.from(fuente);
    function indice(offset) { return caracteres.slice(0, Math.max(0, offset - base)).join("").length; }
    function escribir(e, contenido, inicio) {
      if (rango) {
        var desde = Math.max(0, rango[0] - inicio), hasta = Math.min(contenido.length, rango[1] - inicio);
        textoConTramo(e, contenido, hasta > desde ? [desde, hasta] : null, formas);
      } else {
        var hecho = 0;
        (casos || []).forEach(function (c) {  // el nombre de cada caso, en negrita
          var a = indice(c.name_start) - inicio, z = indice(c.name_end) - inicio;
          if (c.name_start < base || a < hecho || a >= z || z > contenido.length) return;
          textoDestacado(e, contenido.slice(hecho, a), formas);
          textoDestacado(e.appendChild(document.createElement("b")), contenido.slice(a, hecho = z), formas);
        });
        textoDestacado(e, contenido.slice(hecho), formas);
      }
    }
    // Cada imagen va en su lugar del texto y reemplaza a su marca (Markdown) o a los rótulos que ya se leen en ella (PDF).
    var cubierto = 0, pendientes = (imagenes || []).map(function (i) { return [indice(i.offset_start), indice(i.offset_end), i]; });
    function cortado(padre, desde, hasta, limite, alEscribir) {
      var minimo = desde = Math.max(desde, cubierto);
      pendientes = pendientes.filter(function (m) {
        if (m[0] < minimo || m[0] >= limite) return true;
        alEscribir(fuente.slice(desde, m[0]), desde);
        padre.appendChild(figura(m[2], fuente));
        desde = minimo = cubierto = m[1];
        while (/\s/.test(fuente.charAt(desde))) desde++;
      });
      alEscribir(fuente.slice(desde, Math.max(desde, hasta)), desde);
    }
    function entre(desde, hasta) { cortado(contenedor, desde, hasta, hasta, parrafos); }
    function parrafos(textoFuente, inicio) {
      var partes = textoFuente.split(/(\n\s*\n)/), posicion = inicio;
      partes.forEach(function (parte) {
        if (!parte.trim()) contenedor.appendChild(document.createTextNode(parte));
        else {
          var p = document.createElement("p");
          escribir(p, parte, posicion);
          contenedor.appendChild(p);
        }
        posicion += parte.length;
      });
    }
    var validos = bloquesVerificados(bloques, fuente, base), posicion = 0;
    if (!validos.length) { cortado(contenedor, 0, fuente.length, Infinity, parrafos); return false; }
    validos.forEach(function (b) {
      var inicio = indice(b.offset_start), fin = indice(b.offset_end);
      entre(posicion, inicio);
      if (b.kind === "table") {
        var scroll = document.createElement("div");
        scroll.className = "rw-tabla-scroll";
        scroll.tabIndex = 0;
        scroll.setAttribute("role", "region");
        scroll.setAttribute("aria-label", texto("source_table"));
        var tabla = document.createElement("table"), cuerpo = document.createElement("tbody"), ocupadas = [];
        tabla.className = "rw-tabla";
        tabla.setAttribute("aria-label", texto("source_table"));
        // Un solo registro se lee hacia abajo, «campo | valor»: a lo ancho, el dato buscado queda fuera de la pantalla.
        var filas = b.rows, columnas = b.columns;
        if (filas.length === 2 && columnas > 2 && !pendientes.length &&
            filas.every(function (f) { return f.cells.length === columnas && f.cells.every(function (c, x) { return c.column === x; }); })) {
          tabla.classList.add("rw-ficha");
          columnas = 2;
          filas = filas[1].cells.map(function (c, x) {
            return { ficha: 1, cells: [filas[0].cells[x], Object.assign({}, c, { column: 1 })] };
          }).filter(function (f) { return f.cells[1].text || contenedor.className.indexOf("vista") < 0; });
          filas.forEach(function (f) { f.cells[0] = Object.assign({}, f.cells[0], { column: 0 }); });
        }
        filas.forEach(function (fila, y) {
          var tr = document.createElement("tr"), porColumna = {};
          fila.cells.forEach(function (c) { porColumna[c.column] = c; });
          if (linea && fila.cells.some(function (c) { return c.offset_start < linea[1] && c.offset_end > linea[0]; })) {
            tr.className = "rw-fila-clave";
          }
          for (var x = 0; x < columnas; x++) {
            if (ocupadas[y] && ocupadas[y][x]) continue;
            var c = porColumna[x], td = document.createElement(fila.header || fila.ficha && !x ? "th" : "td");
            if (!c) td.className = "rw-dato";
            else {
              td.colSpan = c.column_span; td.rowSpan = c.row_span;
              if (c.locator) td.title = c.locator;
              if (!fila.header && !fila.ficha && c.text.length < 13) td.className = "rw-dato";  // una cifra no ocupa lo que un texto
              if (fila.header) td.setAttribute("scope", c.column_span > 1 ? "colgroup" : "col");
              else if (fila.ficha && !x) td.setAttribute("scope", "row");
              var finCelda = indice(c.offset_end);
              cortado(td, indice(c.offset_start), finCelda, finCelda + 1, escribir.bind(null, td));
              for (var j = y; j < y + c.row_span; j++) for (var k = x; k < x + c.column_span; k++) {
                ocupadas[j] = ocupadas[j] || []; ocupadas[j][k] = true;
              }
            }
            tr.appendChild(td);
          }
          cuerpo.appendChild(tr);
        });
        tabla.appendChild(cuerpo); scroll.appendChild(tabla); contenedor.appendChild(scroll);
      } else {
        cortado(contenedor, inicio, fin, fin + 1, function (contenido, desde) {
          if (!contenido.trim()) return;
          var p = document.createElement(b.kind === "heading" ? "h5" : "p");
          escribir(p, contenido, desde); contenedor.appendChild(p);
        });
      }
      posicion = fin;
    });
    cortado(contenedor, posicion, fuente.length, Infinity, parrafos);
    return validos.some(function (b) { return b.kind === "table"; });
  }

  // Con ``document_reading``, tocar la hoja abierta la despliega para leer su documento y buscar en él (ADR 0015).
  // Vive en reader.js, que solo se pide aquí; si falla, se muestra entera la sección que ya llegó con la fuente.
  var lector = null, textosLector = {}, abriendoLector = false;
  function abrirLector(frag, item, desde, hasta, formas, respaldo) {
    if (abriendoLector || peticionPendiente) return;
    abriendoLector = true;
    import(urlDelServicio("/reader.js")).then(function (modulo) {
      return modulo.abrir({
        frag: frag, item: item, desde: desde, hasta: hasta, formas: formas, panel: panel, mensajes: mensajes, input: input,
        avatar: lugarAvatarVoz, textos: textosLector, documentoVisual: documentoVisual,
        animar: function () { return animacionesVoz && !sinMovimiento(); },
        anunciar: function (mensaje) { anunciador.textContent = mensaje; },
        escribir: function (valor) { input.value = valor; actualizarLimpiar(); },
        alCerrar: function () { lector = null; },
        pedir: function (ruta, cuerpo) {
          return fetch(API_BASE + ruta, { method: "POST", headers: cabecerasComunes(), body: JSON.stringify(cuerpo) })
            .then(function (r) { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); });
        }
      });
    }).then(function (abierto) { lector = abierto; avatarAlElegir(); })
      .catch(respaldo)
      .then(function () { abriendoLector = false; });
  }

  // Deja abierta una hoja y las demás detrás, en su orden. Con ``expandirContexto`` el sitio pidió verlas todas: abrir
  // una no cierra las otras.
  function colocar(hojas, item, abierta) {
    var detras = 0;
    hojas.forEach(function (hoja) {
      var si = hoja === item ? abierta : PRESENTACION.expandirContexto && hoja.hasAttribute("data-abierta");
      hoja.toggleAttribute("data-abierta", si);
      hoja.style.setProperty("--rw-p", si ? 0 : ++detras);
      hoja.querySelector(".rw-resultado-titulo").setAttribute("aria-expanded", String(si));
      hoja.querySelector(".rw-resultado-cuerpo").hidden = !si;
    });
    item.parentNode.style.setProperty("--rw-n", detras || 1);
  }

  function hojasVisibles(lista) {
    return Array.from(lista.children).filter(function (h) { return !h.hidden; });
  }

  // La hoja elegida pasa al frente: cambia cuál se lee, no el orden del ranking ni el foco.
  function abrirFuente(item) {
    var cerrar = item.hasAttribute("data-abierta");
    if (cerrar && !PRESENTACION.expandirContexto) return;
    var hojas = hojasVisibles(item.parentNode);
    mover(hojas, function () {
      colocar(hojas, item, !cerrar);
      var arriba = item.parentNode.getBoundingClientRect().top - mensajes.getBoundingClientRect().top - 8;
      if (arriba < 0) mensajes.scrollTop += arriba;
    });
    if (!cerrar) { fuenteAbierta = item.fuente; avatarAlElegir(); }
  }

  // Cada tanda de fuentes es una página de la pila: «Ninguna es la mía» pasa a la siguiente (o la pide) y una hoja al
  // final vuelve a la anterior, así que ninguna fuente publicada se pierde.
  function verPagina(vista, pagina, enfocar) {
    vista.pagina = pagina;
    Array.from(vista.lista.children).forEach(function (h) { h.hidden = +h.dataset.pagina !== pagina; });
    var hojas = hojasVisibles(vista.lista), abierta = hojas.find(function (h) { return h.hasAttribute("data-abierta"); });
    if (hojas.length) colocar(hojas, abierta || hojas[0], true);
    vista.acciones.replaceChildren();
    function accion(clase, contenido, alPulsar) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = clase;
      b.dataset.activo = "si";
      b.textContent = contenido;
      b.addEventListener("click", function () { alPulsar(b); });
      vista.acciones.appendChild(b);
      return b;
    }
    if (pagina) accion("rw-anteriores", texto("search_previous", { n: vista.lista.querySelectorAll("[data-pagina='" + (pagina - 1) + "']").length }),
      function () { verPagina(vista, pagina - 1, true); });
    if (pagina < vista.paginas || (vista.has_more && vista.continuation)) {
      var otra = accion("rw-seguir", texto("search_not_this"), function (b) {
        if (pagina < vista.paginas) verPagina(vista, pagina + 1, true);
        else enviarPregunta(vista.pregunta, vista.continuation, b, vista.indice);
      });
      if (vista.indice) otra.setAttribute("aria-label", otra.textContent + " (" + vista.pregunta + ")");
    } else if (pagina || !hojas.length) {
      var nota = document.createElement("p");
      nota.className = "rw-busqueda-ayuda";
      nota.textContent = texto(!hojas.length ? "multi_group_empty" : vista.indice ? "multi_group_exhausted" : "search_exhausted");
      vista.acciones.appendChild(nota);
    }
    vista.lista.style.setProperty("--rw-a", vista.acciones.children.length);
    if (enfocar && hojas.length) hojas[0].querySelector("button").focus({ preventScroll: true });
  }

  // Suma una tanda a la pila y la muestra. Devuelve cuántas fuentes nuevas trajo.
  function sumarPagina(vista, datos) {
    var antes = vista.lista.children.length;
    vista.has_more = datos.has_more;
    vista.continuation = datos.continuation;
    agregarResultados(vista, datos.fragmentos);
    var nuevas = vista.lista.children.length - antes;
    if (antes && nuevas) vista.paginas++;
    verPagina(vista, vista.paginas, antes && nuevas);
    return nuevas;
  }

  // Línea clave (ADR 0013): tramo literal de la fuente; "" si los offsets no calzan.
  function textoLineaClave(frag, l) {
    var c = Array.from(frag.texto || ""), b = frag.offset_inicio;
    return l && l[0] >= b && l[1] > l[0] && l[1] - b <= c.length ? c.slice(l[0] - b, l[1] - b).join("").trim() : "";
  }

  var contadorDocumentos = 0;
  function agregarResultados(vista, fragmentos) {
    var lista = vista.lista, pagina = lista.children.length ? vista.paginas + 1 : 0, nombres = {}, nuevas = [];
    var varios = vista.forma === "documents" || fragmentos.some(function (f) { return f.doc_id !== fragmentos[0].doc_id; });
    fragmentos.forEach(function (frag, indice) {
      // Una misma fuente no se repite en su pila; con varias preguntas, cada una tiene la suya.
      var clave = JSON.stringify([frag.doc_id, frag.chunk_id, frag.version, frag.offset_inicio, frag.offset_fin]);
      if (vista.vistos.has(clave)) return;
      vista.vistos.add(clave);
      var item = document.createElement("li");
      item.className = "rw-resultado";
      item.style.setProperty("--rw-i", String(Math.min(nuevas.length, 6)));
      item.value = frag.rango || indice + 1;
      item.dataset.pagina = pagina;
      item.fuente = frag.chunk_id;
      var secciones = (frag.seccion || "").split(/\s*>\s*/).filter(Boolean);
      if (bloquesVerificados(frag.bloques_fuente, frag.texto || "", frag.offset_inicio).some(function (b) {
        return b && b.kind === "table" && b.rows && b.rows[0] &&
          b.rows[0].cells.filter(function (c) { return c.text; }).map(function (c) { return c.text; })
            .join(" | ") === secciones[secciones.length - 1];
      })) {
        secciones.pop();  // ruta sintética del parser legacy, ya visible en la tabla
      }
      // El nombre de la hoja es su caso (el alcance que declara el documento) o su sección. El detalle solo se ve si hace
      // falta para distinguirla: varios documentos, o dos hojas con el mismo nombre.
      var nombreDoc = frag.doc_titulo || frag.archivo || "";
      var seccionPropia = secciones.pop() || nombreDoc, contenedora = secciones[secciones.length - 1] || "";
      var nombreHoja = frag.alcance || seccionPropia;
      nombres[nombreHoja] = (nombres[nombreHoja] || 0) + 1;
      item.dataset.nombre = nombreHoja;
      var encabezado = document.createElement("h4");
      encabezado.className = "rw-resultado-encabezado";
      var titulo = document.createElement("button");
      titulo.type = "button";
      titulo.className = "rw-resultado-titulo";
      function parte(padre, clase, contenido) {
        var e = document.createElement("span");
        e.className = "rw-resultado-" + clase;
        e.textContent = contenido;
        padre.appendChild(e);
        return e;
      }
      if (PRESENTACION.mostrarNumeros) {
        var numero = parte(titulo, "numero", String(frag.rango || lista.children.length + 1));
        numero.setAttribute("aria-label", texto("result_number", { n: numero.textContent }));
      }
      var nombre = parte(titulo, "nombre", "");
      parte(nombre, frag.alcance ? "alcance" : "seccion", nombreHoja);
      // Va delante por ser la primera del ranking: se dice «la más cercana», no que sea la respuesta (ADR 0010).
      if (!lista.children.length && fragmentos.length > 1) parte(nombre, "cercana", texto("result_closest"));
      var detalle = varios ? nombreDoc : frag.alcance ? seccionPropia : contenedora || nombreDoc;
      if (detalle !== nombreHoja) parte(nombre, "detalle", detalle);
      var leer = parte(titulo, "leer rw-sr-solo", "");
      titulo.appendChild(icono("abrir", "rw-resultado-abrir"));
      encabezado.appendChild(titulo);
      item.appendChild(encabezado);
      var cuerpo = document.createElement("div");
      cuerpo.className = "rw-resultado-cuerpo";
      cuerpo.id = "rw-fuente-" + (++contadorDocumentos);
      titulo.setAttribute("aria-controls", cuerpo.id);
      item.appendChild(cuerpo);
      // Por qué apareció, en un renglón: lo que coincide va subrayado en el pasaje. Que falte una palabra no dice que no
      // responda (ADR 0021). Sin esos datos, se subrayan las palabras de la pregunta.
      var formas = frag.halladas ? [].concat.apply([], frag.halladas.map(function (h) { return h.forms; }))
        : vista.pregunta.split(/[^\p{L}\p{N}]+/u).filter(function (p) { return p.length > 2; });
      var porque = document.createElement("p");
      porque.className = "rw-porque";
      [["result_matches", (frag.halladas || []).map(function (h) { return h.forms[0]; })], ["result_missing", frag.ausentes]]
        .forEach(function (p) {
          if (p[1].length) porque.appendChild(document.createElement("span")).textContent = texto(p[0], { terms: Array.from(new Set(p[1])).join(", ") });
        });
      porque.title = Array.from(porque.children, function (e) { return e.textContent; }).join(" \u00b7 ");
      if (porque.title) cuerpo.appendChild(porque);
      var completo = frag.texto || "";
      // La API cuenta caracteres Unicode; slice de JavaScript cuenta unidades UTF-16.
      var caracteres = Array.from(completo);
      var inicioFuente = Math.max(0, (frag.coincidencia_inicio == null ? frag.offset_inicio : frag.coincidencia_inicio) - frag.offset_inicio);
      var finFuente = Math.min(caracteres.length, (frag.coincidencia_fin == null ? frag.offset_fin : frag.coincidencia_fin) - frag.offset_inicio);
      if (!(inicioFuente < finFuente)) { inicioFuente = 0; finFuente = caracteres.length; }  // una fuente sin posición
      var inicio = caracteres.slice(0, inicioFuente).join("").length;
      var fin = caracteres.slice(0, finFuente).join("").length;
      var textoClave = textoLineaClave(frag, frag.linea_clave), lineaClave = textoClave ? frag.linea_clave : null;
      if (textoClave) {
        var clave = document.createElement("p");
        clave.className = "rw-linea-clave";
        clave.dataset.e = texto("key_line_label");
        clave.textContent = textoClave;
        cuerpo.appendChild(clave);
      }
      var pasaje = document.createElement("div");
      pasaje.className = "rw-resultado-vista";
      // Lo que se ve empieza en el trozo que hizo coincidir la búsqueda; si la coincidencia cabe entera, en su comienzo.
      var base = frag.offset_inicio || 0, mostradas = 0, recortada, desdeVista = base + inicioFuente, finVista = base + finFuente;
      var tablas = bloquesVerificados(frag.bloques_fuente, completo, base).filter(function (b) { return b.kind === "table"; });
      if (finVista - desdeVista > 500) {
        if (frag.extracto > desdeVista && frag.extracto < finVista) desdeVista = frag.extracto;
        finVista = Math.min(finVista, desdeVista + 500);
        // No deja una palabra a medias.
        for (var k = finVista; k > finVista - 40; k--) if (/\s/.test(caracteres[k - base] || " ")) { finVista = k; break; }
      }
      var trozo = desdeVista;
      tablas.forEach(function (b) {
        // Una tabla no se corta a lo ancho: si empieza en ella, se ve con sus columnas; si la alcanza, se ve hasta su final.
        if (b.offset_start <= trozo && trozo < b.offset_end) desdeVista = b.offset_start;
        if (b.offset_start < finVista && finVista < b.offset_end) finVista = b.offset_end;
      });
      tablas = tablas.filter(function (b) { return b.offset_start >= desdeVista && b.offset_end <= finVista; }).map(function (b) {
        if (b.offset_end - b.offset_start <= 1600) return b;
        // De una tabla larga, los nombres de sus columnas y las filas desde la que coincidió; el resto está en el contexto.
        var letras = 0, filas = b.rows.filter(function (f) {
          var ultima = f.cells[f.cells.length - 1];
          if (f.header) return true;
          if (!ultima || ultima.offset_end <= trozo || letras > 500) return false;
          return letras += ultima.offset_end - f.cells[0].offset_start + 1;
        });
        recortada = true;
        return Object.assign({}, b, { rows: filas.map(function (f, i) {
          return { header: f.header, cells: f.cells.map(function (c) {
            return Object.assign({}, c, { row_span: Math.min(c.row_span, filas.length - i) });
          }) };
        }) });
      });
      // Si la pregunta no dice su caso, cada uno va en su párrafo. Cuando no caben, el motor dice hasta dónde mostrar cada uno.
      var casos = frag.casos, reparte = casos[0] && casos[0].excerpt_end, partes = [[desdeVista, finVista]];
      if (reparte) {
        partes = casos.map(function (c) { return [c.offset_start, c.excerpt_end, c.offset_end]; });
        desdeVista = partes[0][0];
        finVista = partes[partes.length - 1][1];
      } else if (!tablas.length) casos.forEach(function (c) {
        var anterior = partes[partes.length - 1];
        if (c.offset_start <= anterior[0] || c.offset_start >= anterior[1]) return;
        partes.push([c.offset_start, anterior[1]]);
        anterior[1] = c.offset_start;
      });
      // Las imágenes que caen en lo que se muestra van en su lugar; si no cae ninguna, se agrega la más cercana.
      function lejos(i) { return Math.max(desdeVista - i.offset_end, i.offset_start - finVista); }
      var visibles = frag.imagenes.filter(function (i) { return i.offset_end >= desdeVista && i.offset_start <= finVista; });
      mostradas = visibles.length;
      var antes = desdeVista > base + inicioFuente && !(tablas[0] && tablas[0].offset_start === desdeVista);
      partes.forEach(function (p, i) {
        var lugar = pasaje, sigue = partes[i + 1], visto = caracteres.slice(p[0] - base, p[1] - base).join("");
        if (partes[1]) {
          lugar = pasaje.appendChild(document.createElement("div"));
          lugar.className = "rw-caso";
          lugar.tramo = p;
        }
        if (reparte ? p[1] < p[2] : !sigue && (recortada || finVista < base + finFuente)) visto += /\.$/.test(visto) ? " \u2026" : "\u2026";
        var puntos = antes && !i ? "\u2026 " : "";
        documentoVisual(lugar, puntos + visto, tablas, p[0] - puntos.length, null, formas, lineaClave, visibles.filter(function (v) {
          return (!i || v.offset_start >= p[0]) && (!sigue || v.offset_start < sigue[0]);
        }), casos);
      });
      if (!mostradas && frag.imagenes.length) {
        mostradas = 1;
        pasaje.appendChild(figura(frag.imagenes.slice().sort(function (a, b) { return lejos(a) - lejos(b); })[0], pasaje.textContent));
      }
      cuerpo.appendChild(pasaje);
      // La hoja es su propia referencia: tocarla abre el documento en este pasaje o, sin lectura del documento, muestra
      // entera la sección que ya llegó, con su procedencia.
      if (!PRESENTACION.mostrarRuta) secciones = [];
      var entera = document.createElement("div");
      entera.className = "rw-resultado-entera";
      function desplegar(si) {
        item.toggleAttribute("data-entera", si);
        entera.hidden = !si;
        pasaje.hidden = si;
        leer.textContent = ". " + texto(si ? "search_close_document" : "search_read_document");
      }
      function alternar(si) {
        var arriba = (si ? pasaje : titulo).getBoundingClientRect().top;
        desplegar(si);
        // El pasaje queda donde se estaba leyendo.
        mensajes.scrollTop += ((si && entera.querySelector("mark") || titulo).getBoundingClientRect().top - arriba);
      }
      function abrirHoja(tramo) {
        fuenteAbierta = frag.chunk_id;
        if (PRESENTACION.lectura && frag.doc_id && (PRESENTACION.expandirContexto || !item.hasAttribute("data-entera"))) {
          abrirLector(frag, item, tramo ? tramo[0] : desdeVista, tramo ? tramo[2] || tramo[1] : finVista, formas, alternar.bind(null, true));
        } else if (!PRESENTACION.expandirContexto) alternar(!item.hasAttribute("data-entera"));
      }
      titulo.addEventListener("click", function () {
        if (item.hasAttribute("data-abierta") && !PRESENTACION.expandirContexto) abrirHoja(); else abrirFuente(item);
      });
      // Un toque en cualquier parte de la hoja; arrastrar para seleccionar texto no es un toque.
      var toque = {};
      item.addEventListener("pointerdown", function (ev) { toque = ev; });
      cuerpo.addEventListener("click", function (ev) {
        var caso = ev.target.closest(".rw-caso");  // el documento se abre en el caso que se tocó
        if (!entera.contains(ev.target) && !ev.target.closest("button,a") && !(Math.hypot(ev.clientX - toque.clientX, ev.clientY - toque.clientY) > 8)) abrirHoja(caso && caso.tramo);
      });
      if (frag.imagenes.length > mostradas) {
        var masImagenes = document.createElement("button"), faltan = frag.imagenes.length - mostradas;
        masImagenes.type = "button";
        masImagenes.className = "rw-mas-imagenes";
        masImagenes.textContent = texto(faltan > 1 ? "image_more" : "image_more_one", { n: faltan });
        masImagenes.addEventListener("click", function () { abrirHoja(); });
        cuerpo.appendChild(masImagenes);
      }
      var posicion = document.createElement("p");
      posicion.className = "rw-resultado-datos";
      posicion.textContent = [[nombreDoc + (frag.version ? " \u00b7 v" + frag.version : "")].concat(secciones, PRESENTACION.mostrarRuta
        ? seccionPropia : []).join(" \u203a "), frag.archivo !== nombreDoc && frag.archivo,
        (frag.rasgos || []).length && texto("result_distinguished") + ": " + frag.rasgos.join(" \u00b7 "),
        texto("citation_position", { start: frag.offset_inicio, end: frag.offset_fin })].filter(Boolean).join("\n");
      entera.appendChild(posicion);
      var contexto = document.createElement("div");
      contexto.className = "rw-resultado-contexto";
      var conTabla = documentoVisual(contexto, completo, frag.bloques_fuente, frag.offset_inicio,
        fin > inicio && fin - inicio < completo.length ? [inicio, fin] : null, formas, lineaClave, frag.imagenes);
      entera.appendChild(contexto);
      if (conTabla) {
        var original = document.createElement("details"), etiquetaOriginal = document.createElement("summary");
        original.className = "rw-fuente-literal";
        etiquetaOriginal.textContent = texto("source_original");
        var literal = document.createElement("pre");
        literal.textContent = completo;
        original.appendChild(etiquetaOriginal); original.appendChild(literal); entera.appendChild(original);
      }
      if (frag.truncado) {
        var recorte = document.createElement("p");
        recorte.textContent = texto("context_truncated");
        entera.appendChild(recorte);
      }
      cuerpo.appendChild(entera);
      desplegar(PRESENTACION.expandirContexto);
      item.toggleAttribute("data-abierta", PRESENTACION.expandirContexto);
      cuerpo.hidden = !PRESENTACION.expandirContexto;
      lista.appendChild(item);
      nuevas.push(item);
    });
    nuevas.forEach(function (item) {
      item.toggleAttribute("data-detalle", varios || nombres[item.dataset.nombre] > 1);
    });
  }

  // Segundos → «14:32» o «1:02:05».
  function horaDeSegundos(total) {
    var h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), s = total % 60;
    var dos = function (n) { return (n < 10 ? "0" : "") + n; };
    return h ? h + ":" + dos(m) + ":" + dos(s) : m + ":" + dos(s);
  }

  // Solo enlaces http(s). Para YouTube y Vimeo se añade el minuto del capítulo; para el resto, el enlace tal cual.
  function enlaceDeMedia(url, segundos) {
    var u;
    try { u = new URL(url); } catch (e) { return null; }
    if (u.protocol !== "https:" && u.protocol !== "http:") return null;
    if (segundos > 0) {
      var host = u.hostname.replace(/^(www|m)\./, "");
      if (host === "youtube.com" || host === "youtu.be") u.searchParams.set("t", segundos + "s");
      else if (host === "vimeo.com" || host === "player.vimeo.com") u.hash = "t=" + segundos + "s";
    }
    return u.href;
  }

  // Carril aparte de multimedia: fichas de audio y video escritas por una persona. Texto literal de la ficha, sin
  // reproductor ni iframe; el botón abre el enlace en otra pestaña.
  function agregarMedia(seccion, fichas) {
    var validas = (fichas || []).filter(function (f) { return f && enlaceDeMedia(f.url, 0); });
    if (!validas.length) return null;
    var tipos = validas.map(function (f) { return f.kind === "audio" ? "audio" : "video"; });
    var mismo = tipos.every(function (t) { return t === tipos[0]; });
    var bloque = document.createElement("section");
    bloque.className = "rw-media";
    var encabezado = document.createElement("h4");
    encabezado.className = "rw-media-titulo";
    encabezado.textContent = texto(mismo ? "media_also_" + tipos[0] : "media_also_mixed");
    bloque.setAttribute("aria-label", encabezado.textContent);
    bloque.appendChild(encabezado);
    validas.forEach(function (ficha, i) {
      var tipo = tipos[i];
      var tarjeta = document.createElement("article");
      tarjeta.className = "rw-media-tarjeta";
      var meta = document.createElement("p");
      meta.className = "rw-media-meta";
      var etiqueta = document.createElement("span");
      etiqueta.className = "rw-media-tipo";
      etiqueta.textContent = texto("media_kind_" + tipo);
      meta.appendChild(etiqueta);
      if (ficha.duration > 0) {
        var duracion = document.createElement("span");
        duracion.textContent = texto("media_duration", { time: horaDeSegundos(ficha.duration) });
        meta.appendChild(duracion);
      }
      if (ficha.version) {
        var version = document.createElement("span");
        version.textContent = "v" + ficha.version;
        meta.appendChild(version);
      }
      tarjeta.appendChild(meta);
      var nombre = document.createElement("h5");
      nombre.className = "rw-media-nombre";
      nombre.textContent = ficha.title || "";
      tarjeta.appendChild(nombre);
      if (ficha.chapter_title) {
        var capitulo = document.createElement("p");
        capitulo.className = "rw-media-capitulo";
        capitulo.textContent = ficha.chapter_title + (ficha.start_seconds > 0
          ? " \u00b7 " + texto("media_chapter_at", { time: horaDeSegundos(ficha.start_seconds) }) : "");
        tarjeta.appendChild(capitulo);
      }
      var descripcion = document.createElement("p");
      descripcion.className = "rw-media-descripcion";
      descripcion.textContent = ficha.chapter_description || ficha.description || "";
      tarjeta.appendChild(descripcion);
      var origen = document.createElement("p");
      origen.className = "rw-media-origen";
      origen.textContent = texto("media_by_description_" + tipo);
      tarjeta.appendChild(origen);
      var abrir = document.createElement("a");
      abrir.className = "rw-media-abrir";
      abrir.href = enlaceDeMedia(ficha.url, ficha.start_seconds || 0);
      abrir.target = "_blank";
      abrir.rel = "noopener noreferrer";
      abrir.textContent = texto("media_open_" + tipo);
      abrir.setAttribute("aria-label", texto("media_open_" + tipo) + ": " + (ficha.title || "") + " (" + texto("media_new_tab") + ")");
      tarjeta.appendChild(abrir);
      bloque.appendChild(tarjeta);
    });
    seccion.appendChild(bloque);
    return bloque;
  }

  // Pila vacía de una pregunta: sus fuentes, sus páginas y su propia continuación.
  function crearVista(seccion, pregunta, forma, indice) {
    var lista = document.createElement("ol"), acciones = document.createElement("div"), pila = document.createElement("div");
    pila.className = "rw-pila";
    lista.className = "rw-resultados";
    lista.dataset.forma = forma || "neutral";
    acciones.className = "rw-busqueda-acciones";
    pila.append(lista, acciones);
    seccion.append(pila);
    return { seccion: seccion, lista: lista, acciones: acciones, pregunta: pregunta, forma: forma, indice: indice,
             vistos: new Set(), pagina: 0, paginas: 0 };
  }

  function crearSeccionBusqueda(clase, titulo) {
    contadorDocumentos = 0;
    if (paginaBusqueda && paginaBusqueda.observador) paginaBusqueda.observador.disconnect();
    var seccion = document.createElement("section"), contador = document.createElement("h3");
    seccion.className = clase;
    contador.className = "rw-busqueda-contador";
    contador.textContent = titulo;
    seccion.appendChild(contador);
    return seccion;
  }

  // Las plantillas del asistente pueden usar {count} («3 resultados», ya en singular o plural del idioma), {n}, {query},
  // {n_docs} (documentos distintos) y {questions} («2 preguntas»). El conteo completo lo oyen siempre los lectores de pantalla.
  function hablarDeResultados(banco, categoria, datos) {
    var disponible = BANCO_VOZ[banco] && BANCO_VOZ[banco].length;
    var variables = { count: contar(datos.n), n: datos.n, query: datos.query || "", n_docs: datos.docs || 1,
                      questions: texto("voice_count_questions", { n: datos.preguntas || 1 }) };
    hablar(voz(disponible ? banco : categoria, texto("voice_" + categoria)).replace(/\{(\w+)\}/g, function (marca, clave) {
      return clave in variables ? variables[clave] : marca;
    }), categoria);
  }
  function contar(n) { return texto(n === 1 ? "voice_count_phrase_one" : "voice_count_phrase", { n: n }); }

  // Memoria de la conversación (ADR 0019). El servidor la emite y aquí solo se devuelve; ``fuenteAbierta`` es la última
  // que la persona eligió o desplegó. Lo heredado siempre se ve, y se puede buscar la pregunta sola.
  var charla, fuenteAbierta, ultimoMensaje;
  function mostrarHeredado(linea, terminos) {
    linea.replaceChildren();
    if (!terminos) return;
    var cuales = document.createElement("b");
    cuales.textContent = terminos;   // palabras de la persona: nunca como HTML
    var quitar = document.createElement("button");
    quitar.type = "button";
    quitar.title = texto("inherited_remove", { terms: terminos });
    quitar.setAttribute("aria-label", quitar.title);
    quitar.appendChild(icono("cerrar"));
    quitar.addEventListener("click", function () { avatarAlEnviar(); enviarPregunta(ultimoMensaje, null, null, null, true); });
    linea.append(texto("inherited"), cuales, quitar);
    nuevaVoz.textContent = texto("conversation_new");
    nuevaVoz.hidden = false;
  }
  function empezarDeNuevo() {
    if (peticionPendiente) return;
    charla = fuenteAbierta = paginaBusqueda = null;
    nuevaVoz.hidden = true;
    preguntaVoz.textContent = "";
    mostrarHeredado(heredadoVoz);
    mostrarInicioBusqueda();
    ponerFase("inicio");
    if (!CONTENIDO.welcome_title) hablar(voz("welcome", SALUDO_INICIAL), "welcome");
    input.focus();
  }

  function renderizarBusqueda(respuesta) {
    if (!respuesta.continuando) nuevaVoz.hidden = true;
    if (respuesta.grupos && respuesta.grupos.length) { renderizarBusquedaMultiple(respuesta); return; }
    if (respuesta.continuando && paginaBusqueda) { continuarBusqueda(respuesta); return; }
    var n = respuesta.fragmentos.length;
    var seccion = crearSeccionBusqueda("rw-busqueda", texto(n === 1 ? "search_results_count_one" : "search_results_count",
      { n: n, query: respuesta.pregunta }));
    paginaBusqueda = { vistas: [crearVista(seccion, respuesta.pregunta, respuesta.forma)] };
    sumarPagina(paginaBusqueda.vistas[0], respuesta);
    agregarMedia(seccion, respuesta.media);
    pintar(seccion);
    preguntaVoz.textContent = respuesta.pregunta;
    mostrarHeredado(heredadoVoz, respuesta.heredado);
    anunciador.textContent = seccion.firstChild.textContent +
      (respuesta.heredado ? ". " + texto("inherited") + " " + respuesta.heredado : "");
    // Con la forma de la página (result_shape) hay un mensaje propio: «cambia según tu caso» si las primeras fuentes son
    // variantes de lo mismo, «en varios documentos» si vienen de documentos distintos. Describen la página y no dicen
    // cuál responde. Si el banco no lo tiene, o la forma es neutral, vale el mensaje de siempre.
    hablarDeResultados(n ? "results_" + respuesta.forma : "no_results", n ? "results" : "no_results",
      { n: n, query: respuesta.pregunta, docs: new Set(respuesta.fragmentos.map(function (f) { return f.doc_id || f.doc_titulo; })).size });
  }

  // «Ninguna es la mía»: la tanda siguiente de esa pregunta va a su pila; las anteriores quedan a un toque.
  function continuarBusqueda(respuesta) {
    var vista = paginaBusqueda.vistas[(respuesta.grupo || 1) - 1];
    var nuevas = sumarPagina(vista, respuesta);
    anunciador.textContent = vista.indice ? texto("multi_added", { n: nuevas, question: vista.indice }) : texto("search_added", { n: nuevas });
    if (vista.indice) vista.seccion.scrollIntoView({ block: "start" });
    hablarDeResultados("results_retry", "continuation", { n: vista.lista.children.length, query: vista.pregunta });
  }

  // Varias preguntas en un mensaje (ADR 0014): una sección por pregunta, con su título y su propia pila. Agrupar cambia
  // dónde se ve una fuente, nunca cuál ni en qué orden.
  function crearGrupo(datos, total) {
    var id = "rw-grupo-" + datos.indice;
    var seccion = document.createElement("section");
    seccion.className = "rw-grupo";
    seccion.id = id;
    seccion.setAttribute("aria-labelledby", id + "-t");
    var titulo = document.createElement("h4");
    titulo.className = "rw-grupo-pregunta";
    titulo.id = id + "-t";
    titulo.tabIndex = -1;
    var lector = document.createElement("span");
    lector.className = "rw-sr-solo";
    lector.textContent = texto("multi_question_n", { n: datos.indice, total: total }) + ": ";
    titulo.append(lector, document.createTextNode(datos.pregunta));  // texto del usuario: nunca como HTML
    seccion.appendChild(titulo);
    var linea = document.createElement("div");
    linea.className = "rw-heredado";
    mostrarHeredado(linea, datos.heredado);
    seccion.appendChild(linea);
    var vista = crearVista(seccion, datos.pregunta, datos.forma, datos.indice);
    vista.cabecera = titulo;
    sumarPagina(vista, datos);
    agregarMedia(seccion, datos.media);
    return vista;
  }

  // Índice fijo, desde tres preguntas: un botón por pregunta, con aria-current en la que se lee; sin fuentes se ve apagado.
  function crearIndiceDePreguntas(vistas) {
    var nav = document.createElement("nav");
    nav.className = "rw-indice";
    nav.setAttribute("aria-label", texto("multi_jump_label"));
    var botones = vistas.map(function (vista) {
      var boton = document.createElement("button");
      boton.type = "button";
      boton.className = "rw-atajo";
      boton.textContent = vista.pregunta;
      if (!vista.lista.children.length) {
        boton.dataset.vacio = "si";
        boton.title = vista.pregunta + " (" + texto("multi_no_results_chip") + ")";
        boton.setAttribute("aria-label", boton.title);
      }
      boton.addEventListener("click", function () {
        vista.seccion.scrollIntoView({ block: "start", behavior: sinMovimiento() ? "auto" : "smooth" });
        vista.cabecera.focus({ preventScroll: true });
      });
      nav.appendChild(boton);
      return boton;
    });
    botones[0].setAttribute("aria-current", "true");
    if (window.IntersectionObserver) {  // la activa es la que cruza la franja alta, bajo el índice
      paginaBusqueda.observador = new IntersectionObserver(function (entradas) {
        entradas.forEach(function (entrada) { entrada.target.enFranja = entrada.isIntersecting; });
        var activa = vistas.findIndex(function (vista) { return vista.seccion.enFranja; });  // si caben varias, la primera
        if (activa < 0) return;
        botones.forEach(function (boton, i) {
          if (i !== activa) return boton.removeAttribute("aria-current");
          boton.setAttribute("aria-current", "true");
          boton.scrollIntoView({ block: "nearest", inline: "nearest" });
        });
      }, { root: mensajes, rootMargin: "-64px 0px -60% 0px" });
      vistas.forEach(function (vista) { paginaBusqueda.observador.observe(vista.seccion); });
    }
    return nav;
  }

  function renderizarBusquedaMultiple(respuesta) {
    var grupos = respuesta.grupos;
    var seccion = crearSeccionBusqueda("rw-busqueda rw-multiple", texto("multi_heading", { n: grupos.length }));
    var vistas = grupos.map(function (datos) { return crearGrupo(datos, grupos.length); });
    paginaBusqueda = { vistas: vistas };
    if (vistas.length > 2) seccion.appendChild(crearIndiceDePreguntas(vistas));
    vistas.forEach(function (vista) { seccion.appendChild(vista.seccion); });
    if (respuesta.sin_buscar && respuesta.sin_buscar.length) {  // pasaron del tope: un botón cada una, que la busca sola
      var aviso = document.createElement("section"), nota = document.createElement("p"), lista = document.createElement("ul");
      aviso.className = "rw-sin-buscar";
      nota.className = "rw-busqueda-ayuda";
      nota.textContent = texto("multi_unsearched", { n: grupos.length });
      respuesta.sin_buscar.forEach(function (pregunta) {
        var item = document.createElement("li"), buscar = document.createElement("button");
        buscar.type = "button";
        buscar.className = "rw-atajo";
        buscar.textContent = pregunta;
        buscar.addEventListener("click", function () { enviarPregunta(pregunta); });
        item.appendChild(buscar);
        lista.appendChild(item);
      });
      aviso.append(nota, lista);
      seccion.appendChild(aviso);
    }
    pintar(seccion);
    preguntaVoz.textContent = "";
    mostrarHeredado(heredadoVoz);
    var total = vistas.reduce(function (suma, vista) { return suma + vista.lista.children.length; }, 0);
    anunciador.textContent = seccion.firstChild.textContent + ". " + contar(total);
    hablarDeResultados(total ? "results_multi" : "no_results", total ? "results" : "no_results", { n: total, preguntas: grupos.length });
  }

  var ocultos = [];   // lo que había bajo el asistente mientras vuela a buscar

  function mostrarBuscando(continuando) {
    mensajes.setAttribute("aria-busy", "true");
    mensajes.classList.add("rw-buscando");
    indicadorBusqueda.hidden = false;
    if (!continuando) {
      ocultos = Array.from(mensajes.children).filter(function (n) { return n !== espacioVoz; });
      ocultos.forEach(function (n) { n.hidden = true; });
      ponerFase("inicio");
    }
    hablar(voz("searching", micro("waiting")), "searching");
    mensajes.scrollTop = 0;
  }

  function ocultarBuscando() {
    mensajes.setAttribute("aria-busy", "false");
    mensajes.classList.remove("rw-buscando");
    indicadorBusqueda.hidden = true;
    ocultos.forEach(function (n) { n.hidden = false; });
    ocultos = [];
    ponerFase(paginaBusqueda ? "fuentes" : "inicio");
  }

  function agregarMensajeError(texto) {
    hablar(texto, "error");
    mensajes.scrollTop = 0;
  }

  // -------------------------------------------------------------------
  // 4. Llamadas a la API. Nunca se llama a ningún LLM externo desde aquí
  //    -- solo al propio servicio (`API_BASE`).
  // -------------------------------------------------------------------
  function cabecerasComunes() {
    var cab = { "Content-Type": "application/json" };
    if (CLAVE_WIDGET) cab[CABECERA_CLAVE_WIDGET] = CLAVE_WIDGET;
    return cab;
  }

  function aplicarInterfaz(interfaz) {
    if (!interfaz || typeof interfaz !== "object") return;
    Object.keys(TEXTOS).forEach(function (clave) {
      if (typeof interfaz[clave] === "string" && interfaz[clave]) TEXTOS[clave] = interfaz[clave];
    });
    enlaceFuente.textContent = texto("source_code");
  }

  function cargarConfigServidor() {
    fetch(API_BASE + "/config", { headers: cabecerasComunes() })
      .then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
      .then(function (cfg) {
        PRESENTACION.densidad = cfg.density === "compact" ? "compacta" : "comoda";
        PRESENTACION.alineacion = cfg.text_align === "start" ? "inicio" : "justificada";
        PRESENTACION.diseno = ["cards", "lines", "editorial"].indexOf(cfg.result_layout) >= 0 ? cfg.result_layout
          : cfg.preset === "editorial" ? "editorial"
          : ["minimal", "search", "search_compact"].indexOf(cfg.preset) >= 0 ? "lines" : "cards";
        PRESENTACION.mostrarNumeros = cfg.show_result_numbers !== false;
        PRESENTACION.mostrarRuta = cfg.show_section_path !== false;
        PRESENTACION.expandirContexto = cfg.expand_context === true;
        PRESENTACION.mostrarSugerencias = cfg.show_suggestions !== false;
        PRESENTACION.lectura = cfg.document_reading === true;
        textosLector = cfg.interface || {};
        CONTENIDO = cfg.widget_content || {};
        SUGERENCIAS = (Array.isArray(cfg.suggested_questions) ? cfg.suggested_questions : []).filter(function (s) {
          return typeof s === "string" && s.trim();
        }).slice(0, 6);
        PREGUNTAS_FIJAS = (Array.isArray(cfg.default_questions) ? cfg.default_questions : []).filter(function (p) {
          return p && typeof p.question === "string" && p.question.trim() && typeof p.topic === "string" && p.topic.trim();
        }).slice(0, 500);
        panel.setAttribute("data-diseno", PRESENTACION.diseno);
        panel.setAttribute("data-densidad", PRESENTACION.densidad);
        panel.setAttribute("data-alineacion", PRESENTACION.alineacion);
        // hyphens:auto parte las palabras con las reglas del idioma de lang.
        if (typeof cfg.language === "string" && /^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$/.test(cfg.language)) {
          panel.setAttribute("lang", cfg.language);
        }
        if (cfg.preset) panel.setAttribute("data-preset", cfg.preset);
        aplicarInterfaz(cfg.interface);
        if (cfg.microcopy && typeof cfg.microcopy === "object") MICROCOPIA = cfg.microcopy;
        if (cfg.assistant_messages && typeof cfg.assistant_messages === "object") BANCO_VOZ = cfg.assistant_messages;
        animacionesVoz = cfg.animations_enabled !== false;
        panel.setAttribute("data-animaciones", String(animacionesVoz));
        var p = cfg.placement || {};
        // styles.yaml::placement con los nombres públicos → los del widget.
        var u = { posicion: p.position, tamano: p.size, lanzador: p.launcher, desplazamiento_x: p.offset_x,
                  desplazamiento_y: p.offset_y, z_index: p.z_index };
        Object.keys(DEL_SITIO).forEach(function (clave) {
          if (DEL_SITIO[clave] !== null || u[clave] === undefined || clave === "posicion") return;
          var valor = VALIDOS[clave] ? enLista(u[clave], clave) : entero(u[clave], 0, 2147483647);
          if (valor !== null) UBICACION[clave] = valor;
        });
        // La posición incrustada la decide el sitio (el elemento vive en su página).
        if (DEL_SITIO.posicion === null && !INCRUSTADO && enLista(u.posicion, "posicion") &&
            u.posicion !== "embedded") {
          UBICACION.posicion = enLista(u.posicion, "posicion");
        }
        aplicarUbicacion();
        configurarAvatar(cfg.avatar);
        if (cfg.assistant_name) {
          var nombreVisible = CONTENIDO.title || cfg.assistant_name;
          tituloEl.textContent = nombreVisible;
          botonTexto.textContent = nombreVisible;
          panel.setAttribute("aria-label", nombreVisible);
        }
        prepararBusqueda();
        mostrarBienvenida(cfg.greeting);
      })
      .catch(function () {
        // /config puede fallar (servicio recién arrancando, red, etc.) --
        // el widget sigue funcionando con los atributos data-* de repuesto.
        mostrarBienvenida(SALUDO_INICIAL);
      });
  }

  // Una sola vez, y nunca sobre lo que la persona ya empezó a buscar.
  function mostrarBienvenida(saludo) {
    if (paginaBusqueda || peticionPendiente || textoVozCompleto) return;
    mostrarInicioBusqueda();
    SALUDO_INICIAL = saludo;
    if (!CONTENIDO.welcome_title) hablar(voz("welcome", saludo), "welcome");
  }

  var peticionPendiente = false;
  // ``grupo``: con varias preguntas en un mensaje, el número de la que se amplía (``cursor`` es el de ese grupo y
  // ``pregunta`` su texto: para el servicio es una continuación ordinaria de una sola pregunta). ``sola``: sin heredar.
  function enviarPregunta(pregunta, cursor, botonMas, grupo, sola) {
    if (peticionPendiente) return;
    peticionPendiente = true;
    var exito = false;
    if (!cursor) input.value = pregunta;
    mensajes.querySelectorAll(".rw-seguir").forEach(function (b) { b.disabled = true; });
    input.disabled = true;
    actualizarLimpiar();
    botonEnviar.disabled = true;
    mostrarBuscando(!!cursor);

    fetch(API_BASE + "/ask", {
      method: "POST",
      headers: cabecerasComunes(),
      body: JSON.stringify({ question: pregunta, session_id: ID_SESION, continuation: cursor || undefined,
        conversation: charla || undefined, inherit: sola ? false : undefined,
        context_source: charla && !cursor && !sola && fuenteAbierta || undefined }),
    })
      .then(function (r) {
        if (r.status === 429) {
          throw new Error(micro("rate_limit_error"));
        }
        if (r.status === 401 || r.status === 403) {
          throw new Error(texto("origin_error"));
        }
        if (r.status === 503) {
          throw new Error(micro("service_error"));
        }
        if (r.status === 409 && cursor) {
          if (botonMas) botonMas.dataset.activo = "no";
          throw new Error(texto("search_expired"));
        }
        if (!r.ok) {
          throw new Error(texto("http_error", { status: r.status }));
        }
        return r.json();
      })
      .then(function (publica) {
        var respuesta = respuestaInterna(publica);
        respuesta.pregunta = pregunta;
        respuesta.continuando = !!cursor;
        respuesta.grupo = grupo || null;
        if (botonMas) botonMas.dataset.activo = "no";
        charla = publica.conversation || charla;
        if (!cursor) { fuenteAbierta = null; ultimoMensaje = pregunta; }
        agregarMensajeAsistente(respuesta);
        exito = true;
        if (!cursor) {
          input.value = "";
          input.placeholder = texto("search_again");
        }
        emitir("ipsis:answer", { status: publica.status, answer: publica });
        avatarAlResponder(respuesta.estado);
      })
      .catch(function (err) {
        // Los navegadores describen los fallos de transporte con textos
        // distintos ("Failed to fetch", "Load failed", etc.). Los errores
        // HTTP creados arriba sí son deliberados y se conservan; un TypeError
        // de fetch recibe un mensaje estable para quien usa el widget.
        var mensajeError = err instanceof TypeError
          ? micro("network_error")
          : (err && err.message ? err.message : micro("network_error"));
        agregarMensajeError(mensajeError);
        emitir("ipsis:error", { message: mensajeError });
        avatarAlFallar();
      })
      .finally(function () {
        ocultarBuscando();
        peticionPendiente = false;
        mensajes.querySelectorAll(".rw-seguir").forEach(function (b) {
          b.disabled = b.dataset.activo !== "si";
        });
        input.disabled = false;
        actualizarLimpiar();
        botonEnviar.disabled = false;
        if (!cursor || !paginaBusqueda || !exito) input.focus();
      });
  }

  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var texto = input.value.trim();
    if (!texto || peticionPendiente) return;
    if (lector) { lector.buscar(texto); return; }
    emitir("ipsis:question", { question: texto });
    botonEnviar.classList.remove("rw-enviando");
    void botonEnviar.offsetWidth; // reinicia la animación si se envía otra vez enseguida
    botonEnviar.classList.add("rw-enviando");
    avatarAlEnviar();
    enviarPregunta(texto);
  });

  // -------------------------------------------------------------------
  // 5. Abrir/cerrar, foco atrapado y Escape -- accesibilidad del panel.
  // -------------------------------------------------------------------
  var elementoFocoPrevio = null;

  function elementosFocables() {
    var lista = panel.querySelectorAll("button, input, select, textarea, summary, [href], [tabindex]:not([tabindex='-1'])");
    return Array.prototype.filter.call(lista, function (el) {
      return !el.disabled && el.offsetParent !== null;
    });
  }

  // Viewport visible (descuenta el teclado virtual en móviles): la hoja a
  // pantalla completa usa su alto y su desplazamiento.
  function ajustarViewport() {
    var vv = window.visualViewport;
    if (!vv) return;
    contenedor.style.setProperty("--rw-vv-alto", vv.height + "px");
    contenedor.style.setProperty("--rw-vv-arriba", vv.offsetTop + "px");
    // Teléfono con el teclado abierto: el avatar cede su espacio al campo.
    contenedor.classList.toggle("rw-teclado", window.innerWidth <= 480 && vv.height < window.innerHeight * 0.75);
  }
  if (window.visualViewport) {
    window.visualViewport.addEventListener("resize", ajustarViewport);
    window.visualViewport.addEventListener("scroll", ajustarViewport);
  }

  function abrirPanel() {
    if (INCRUSTADO) {
      input.focus();
      return;
    }
    // Dentro de Shadow DOM, document.activeElement es el host; conservar el
    // elemento interno permite devolver el foco al botón que abrió el diálogo.
    elementoFocoPrevio = raiz.activeElement || document.activeElement;
    ajustarViewport();
    terminarSalida(false);
    panel.hidden = false;
    if (cuadroVoz === null) finalizarVoz();
    boton.setAttribute("aria-expanded", "true");
    input.focus();
    document.addEventListener("keydown", manejarTeclado, true);
    cargarAvatar();
    ubicarAvatar();
    if (AVATAR.controlador) avatarAlAbrir();
    emitir("ipsis:open");
  }

  // La salida se anima y recién al terminar el panel queda hidden. Sin
  // animación (prefers-reduced-motion o `animations.enabled: false`) se oculta al tiro.
  var temporizadorSalida = null;
  function terminarSalida(ocultar) {
    if (temporizadorSalida) clearTimeout(temporizadorSalida);
    temporizadorSalida = null;
    panel.classList.remove("rw-saliendo");
    panel.removeEventListener("animationend", alTerminarSalida);
    if (ocultar) panel.hidden = true;
  }
  function alTerminarSalida(ev) {
    if (ev.target === panel) terminarSalida(true);
  }
  function panelAbierto() {
    return !panel.hidden && !panel.classList.contains("rw-saliendo");
  }

  function cerrarPanel() {
    if (INCRUSTADO) return;
    panel.classList.add("rw-saliendo");
    var estilo = window.getComputedStyle(panel);
    if (sinMovimiento() || estilo.animationName === "none" || parseFloat(estilo.animationDuration) === 0) {
      terminarSalida(true);
    } else {
      panel.addEventListener("animationend", alTerminarSalida);
      temporizadorSalida = setTimeout(function () { terminarSalida(true); }, 600);  // por si no llega el evento
    }
    boton.setAttribute("aria-expanded", "false");
    document.removeEventListener("keydown", manejarTeclado, true);
    ubicarAvatar();
    if (AVATAR.controlador) avatarAlCerrar();
    if (elementoFocoPrevio && typeof elementoFocoPrevio.focus === "function") {
      elementoFocoPrevio.focus();
    } else {
      boton.focus();
    }
    emitir("ipsis:close");
  }

  function manejarTeclado(ev) {
    if (panel.querySelector(".rw-visor")) return;  // la imagen ampliada es un diálogo nativo: se cierra sola con Escape
    if (ev.key === "Escape") {
      ev.preventDefault();
      if (menuVoz.open) { menuVoz.open = false; resumenMenuVoz.focus(); return; }
      if (lector) { lector.cerrar(); return; }
      cerrarPanel();
      return;
    }
    if (ev.key !== "Tab") return;
    var focables = elementosFocables();
    if (!focables.length) return;
    var primero = focables[0];
    var ultimo = focables[focables.length - 1];
    // Foco atrapado dentro del panel: si Tab/Shift+Tab saldría del panel,
    // se lo rebota al otro extremo -- comparación contra shadowRoot.activeElement
    // (no document.activeElement, que dentro de un Shadow DOM abierto
    // apunta al host, no al elemento real con foco).
    var activo = raiz.activeElement;
    if (ev.shiftKey && activo === primero) {
      ev.preventDefault();
      ultimo.focus();
    } else if (!ev.shiftKey && activo === ultimo) {
      ev.preventDefault();
      primero.focus();
    }
  }

  boton.addEventListener("click", function () {
    if (!panelAbierto()) abrirPanel();
    else cerrarPanel();
  });
  botonCerrar.addEventListener("click", cerrarPanel);
  if (INCRUSTADO) botonCerrar.hidden = true;

  // La configuración se pide al cargar: la ubicación de styles.yaml aplica al
  // lanzador desde el principio, y el saludo ya está listo al abrir.
  // -------------------------------------------------------------------
  // 6. Avatar (opcional). El motor (/avatar.js, @bible-strong/avatar-web)
  //    se carga bajo demanda: al abrir el panel por primera vez o, si va en
  //    el lanzador, cuando el navegador está ocioso. Si algo falla (red,
  //    CSP sin 'unsafe-eval', definición inválida) queda el ícono y se emite
  //    ipsis:avatar con el error: el chat nunca se rompe.
  // -------------------------------------------------------------------
  var AVATAR = { config: null, promesa: null, controlador: null, definicion: null, lienzo: null,
                 analizarTexto: null, expresionTexto: null, sobre: false, ultimoContacto: -Infinity };

  function urlDelServicio(ruta) {
    if (/^https?:\/\//.test(ruta)) return ruta;
    if (AVATAR_BASE) return new URL(AVATAR_BASE.replace(/\/?$/, "/") + ruta.replace(/^\//, ""), window.location.href).href;
    return API_BASE + ruta;
  }

  // /config::avatar (nombres públicos) → los del widget.
  var UBICACIONES_AVATAR = { "header": "cabecera", "message": "mensaje", "top-corner": "esquina-superior", "bottom-corner": "esquina-inferior" };
  function avatarInterno(c) {
    if (!c || typeof c !== "object") return null;
    var g = c.gaze || {};
    return {
      activo: !!c.enabled, nombre: c.name, url_definicion: c.definition_url, url_motor: c.engine_url,
      ubicacion: UBICACIONES_AVATAR[c.placement] || "cabecera", tamano: c.size, en_lanzador: !!c.in_launcher,
      mirada: { activa: !!g.enabled, amplitud_ojos: g.eye_range, amplitud_cabeza: g.head_range, zona_muerta: g.dead_zone },
      inactividad_min: c.idle_minutes, eventos: c.events || {}, respaldos: c.fallbacks || {}
    };
  }

  function configurarAvatar(publico) {
    var cfg = avatarInterno(publico);
    if (!cfg || !cfg.activo || !cfg.url_motor || !cfg.url_definicion) return;
    AVATAR.config = cfg;
    var tamano = entero(cfg.tamano, 32, 160);
    if (tamano !== null) contenedor.style.setProperty("--rw-avatar-tamano", tamano + "px");
    if (INCRUSTADO || panelAbierto()) {
      cargarAvatar();
    } else if (cfg.en_lanzador) {
      var ocioso = window.requestIdleCallback || function (fn) { return setTimeout(fn, 1500); };
      ocioso(function () { cargarAvatar(); });
    }
  }

  function cargarAvatar() {
    var cfg = AVATAR.config;
    if (!cfg || AVATAR.promesa) return AVATAR.promesa;
    AVATAR.promesa = Promise.all([
      import(urlDelServicio(cfg.url_motor)),
      fetch(urlDelServicio(cfg.url_definicion), { headers: cabecerasComunes() }).then(function (r) {
        if (!r.ok) throw new Error("HTTP " + r.status);
        return r.json();
      })
    ]).then(function (r) {
      montarAvatar(r[0], r[1]);
    }).catch(function (error) {
      AVATAR.controlador = null;
      emitir("ipsis:avatar", { state: "error", message: String((error && error.message) || error) });
    });
    return AVATAR.promesa;
  }

  function montarAvatar(motor, definicion) {
    var lienzo = document.createElement("span");
    lienzo.className = "rw-avatar-lienzo";
    if (/^[a-z0-9-]+$/.test(String(AVATAR.config.nombre || ""))) lienzo.setAttribute("data-avatar", AVATAR.config.nombre);
    // Decorativo: los estados ya tienen texto y etiqueta propios.
    lienzo.setAttribute("aria-hidden", "true");
    var ajustes = AVATAR.config.mirada || {};
    if (ajustes.activa) {
      var agregarMirada = typeof motor.withPointerGaze === "function" ? motor.withPointerGaze : conMirada;
      definicion = agregarMirada(definicion, Number(ajustes.amplitud_ojos) || 0, Number(ajustes.amplitud_cabeza) || 0);
    }
    AVATAR.definicion = definicion;
    var opciones = {
      definition: definicion,
      size: "100%",
      ariaLabel: "",
      onError: function (e) { emitir("ipsis:avatar", { state: "error", message: e.message }); }
    };
    var inicial = claveDe("idle");
    if (definicion.animations && definicion.animations[inicial]) opciones.defaultAnimation = inicial;
    // createAvatar valida la definición (y lanza si no es válida): recién
    // con el avatar montado se reemplaza el ícono.
    AVATAR.controlador = motor.createAvatar(lienzo, opciones);
    AVATAR.analizarTexto = typeof motor.reactionForText === "function" ? motor.reactionForText : null;
    autonomiaAvatar(true);
    AVATAR.lienzo = lienzo;
    // Cuerpo vivo: sigue al puntero y reacciona al teclear y al borrar, solo en reposo, atento o escribiendo.
    AVATAR.vida = typeof motor.crearVida === "function" ? motor.crearVida(lienzo, {
      reaccionar: reaccionAvatar,
      puede: function () { return !maquina.transitorio && /^(idle|attentive|typing)$/.test(maquina.persistente); }
    }) : null;
    maquina.ultimoPersistente = inicial;
    ubicarAvatar();
    emitir("ipsis:avatar", { state: "ready", name: AVATAR.config.nombre });
    reiniciarInactividad(false);
    if (INCRUSTADO || panelAbierto()) avatarAlAbrir();
  }

  // Lleva el lienzo a donde corresponde: el lanzador con el panel cerrado
  // (si en_lanzador), y la cabecera o una esquina del panel con él abierto.
  var esquinaAvatar = null;
  function ubicarAvatar() {
    var lienzo = AVATAR.lienzo, cfg = AVATAR.config;
    if (!lienzo || !cfg) return;
    var abierto = INCRUSTADO || panelAbierto();
    var destino;
    if (!abierto) {
      if (!cfg.en_lanzador) return;
      destino = boton;
    } else if (cfg.ubicacion === "mensaje") {
      destino = lugarAvatarVoz;           // junto a la frase del asistente
    } else if (cfg.ubicacion === "esquina-superior" || cfg.ubicacion === "esquina-inferior") {
      if (!esquinaAvatar) {
        esquinaAvatar = document.createElement("div");
        esquinaAvatar.className = "rw-avatar-esquina";
        panel.appendChild(esquinaAvatar);
      }
      esquinaAvatar.setAttribute("data-esquina", cfg.ubicacion);
      destino = esquinaAvatar;
    } else {
      destino = avatar;
    }
    if (lienzo.parentNode === destino) return;
    destino.appendChild(lienzo);
    var enCabecera = destino === avatar;
    // Con el avatar junto al mensaje, el ícono fijo de la cabecera sobra:
    // el mismo personaje no debe verse dos veces en pantalla.
    avatar.style.display = destino === lugarAvatarVoz ? "none" : "";
    avatar.classList.toggle("rw-avatar-vivo", enCabecera);
    Array.prototype.forEach.call(avatar.children, function (hijo) {
      if (hijo !== lienzo) hijo.style.display = enCabecera ? "none" : "";
    });
    if (cfg.en_lanzador) boton.classList.add("rw-con-avatar");
  }

  // --- 6.1 Máquina de estados ------------------------------------------
  // Persistentes: inactivo, atento, escribiendo, pensando, pensando_largo y
  // somnoliento; se repiten (loop) mientras dure la situación. Transitorios:
  // el resto; suenan una vez (≥ 600 ms) y vuelven al persistente vigente.
  // Un transitorio de mayor prioridad interrumpe a otro; uno de menor
  // prioridad espera a que termine el actual o se descarta.
  var PRIORIDAD = {
    error: 6, answer_ok: 5, answer_related: 5, no_answer: 5, conversational: 5,
    sent: 4, wake_up: 3, greeting: 2, source_opened: 2, farewell: 2, launcher: 1
  };
  var PERSISTENTES = {
    idle: 1, attentive: 1, typing: 1, thinking: 1, thinking_long: 1, sleepy: 1
  };
  var DURACION_MINIMA_MS = 600, DESPEGUE_MS = 1100;
  var RETRASO_TECLEO_MS = 1200;
  var PENSANDO_LARGO_MS = 3000;
  var maquina = {
    persistente: "idle", transitorio: null, prioridad: 0, temporizador: null,
    tecleo: null, largo: null, inactividad: null, ultimoPersistente: null
  };

  function existe(clave) {
    var d = AVATAR.definicion;
    return !!(d && clave && ((d.animations && d.animations[clave]) || (d.expressions && d.expressions[clave])));
  }

  // Clave efectiva de un evento: la de /config; si el avatar no la tiene,
  // la del evento de respaldo en cadena, y al final la expresión neutral.
  function claveDe(evento) {
    var cfg = AVATAR.config || {}, eventos = cfg.eventos || {}, respaldos = cfg.respaldos || {};
    var vistos = {};
    while (evento && !vistos[evento]) {
      vistos[evento] = true;
      if (existe(eventos[evento])) return eventos[evento];
      evento = respaldos[evento];
    }
    return "neutral";
  }

  // Reproduce una clave: animación si existe como tal, si no expresión.
  function reproducir(clave) {
    var c = AVATAR.controlador, d = AVATAR.definicion;
    if (!c) return;
    if (d.animations && d.animations[clave]) c.play(clave);
    else c.setExpression(clave);
  }

  function duracionDe(clave) {
    var anim = AVATAR.definicion && AVATAR.definicion.animations && AVATAR.definicion.animations[clave];
    if (!anim || anim.playbackMode !== "once") return 1200;
    var total = 0;
    anim.steps.forEach(function (paso) { total += (paso.transitionMs || 0) + (paso.holdMs || 0); });
    return Math.max(DURACION_MINIMA_MS, total);
  }

  function aplicarPersistente() {
    if (maquina.transitorio) return;
    var clave = claveDe(maquina.persistente);
    if (clave === maquina.ultimoPersistente) {
      autonomiaAvatar(maquina.persistente === "idle" || maquina.persistente === "attentive");
      return;
    }
    maquina.ultimoPersistente = clave;
    reproducir(clave);
    autonomiaAvatar(maquina.persistente === "idle" || maquina.persistente === "attentive");
    emitir("ipsis:avatar", { state: "event", event: maquina.persistente, key: clave });
  }

  function persistir(estado) {
    maquina.persistente = estado;
    if (estado !== "idle" && estado !== "attentive") autonomiaAvatar(false);
    if (estado !== "thinking" && estado !== "thinking_long") {
      clearTimeout(maquina.largo);
      maquina.largo = null;
    }
    aplicarPersistente();
  }

  function transitar(evento) {
    var prioridad = PRIORIDAD[evento] || 1;
    if (maquina.transitorio && prioridad < maquina.prioridad) return;
    clearTimeout(maquina.temporizador);
    var clave = claveDe(evento);
    maquina.transitorio = evento;
    maquina.prioridad = prioridad;
    maquina.ultimoPersistente = null;
    autonomiaAvatar(false);
    reproducir(clave);
    emitir("ipsis:avatar", { state: "event", event: evento, key: clave });
    maquina.temporizador = setTimeout(function () {
      maquina.transitorio = null;
      maquina.prioridad = 0;
      aplicarPersistente();
    }, duracionDe(clave));
  }

  // Punto único de entrada: lo usan el widget, el panel /admin y los sitios.
  function autonomiaAvatar(activa) {
    var c = AVATAR.controlador;
    if (c && typeof c.setAutonomy === "function") c.setAutonomy(activa);
  }

  function reaccionAvatar(clave) {
    var c = AVATAR.controlador;
    if (c && typeof c.react === "function" && existe(clave) && !maquina.transitorio) c.react(clave);
  }

  function disparar(evento) {
    if (!AVATAR.controlador) return false;
    reiniciarInactividad(evento !== "sleepy");
    if (PERSISTENTES[evento]) persistir(evento);
    else transitar(evento);
    return true;
  }

  // --- 6.2 Inactividad y visibilidad ------------------------------------
  function reiniciarInactividad(despertar) {
    clearTimeout(maquina.inactividad);
    if (despertar && maquina.persistente === "sleepy") {
      maquina.persistente = (INCRUSTADO || panelAbierto()) ? "attentive" : "idle";
      transitar("wake_up");
    }
    var minutos = Number((AVATAR.config || {}).inactividad_min) || 2;
    maquina.inactividad = setTimeout(function () { persistir("sleepy"); }, minutos * 60000);
  }

  document.addEventListener("visibilitychange", function () {
    var c = AVATAR.controlador;
    if (!c) return;
    if (document.hidden) {
      c.pause();
    } else {
      maquina.ultimoPersistente = null;
      aplicarPersistente();
    }
  });

  // --- 6.3 Enlace con el chat -------------------------------------------
  function avatarAlAbrir() {
    // Cada apertura reproduce el gesto configurado (Folio despierta), también
    // al reabrir antes de que termine la despedida.
    maquina.persistente = "attentive";
    reiniciarInactividad(false);
    transitar("greeting");
  }
  function avatarAlCerrar() {
    maquina.persistente = "idle";
    transitar("farewell");
  }
  function avatarAlTeclear() {
    if (!AVATAR.controlador) return;
    reiniciarInactividad(true);
    var empieza = maquina.persistente !== "typing";
    if (maquina.persistente !== "thinking" && maquina.persistente !== "thinking_long") persistir("typing");
    if (maquina.persistente === "typing" && AVATAR.analizarTexto) {
      var expresion = AVATAR.analizarTexto(input.value);
      if (empieza || expresion !== AVATAR.expresionTexto) reaccionAvatar(expresion);
      AVATAR.expresionTexto = expresion;
    }
    clearTimeout(maquina.tecleo);
    maquina.tecleo = setTimeout(function () {
      if (maquina.persistente === "typing") {
        persistir("attentive");
        if (input.value.trim() && AVATAR.analizarTexto) reaccionAvatar(AVATAR.analizarTexto(input.value));
      }
    }, RETRASO_TECLEO_MS);
  }
  function avatarAlEnviar() {
    if (!AVATAR.controlador) return;
    clearTimeout(maquina.tecleo);
    AVATAR.expresionTexto = null;
    maquina.persistente = "thinking";
    transitar("sent");
    AVATAR.salida = performance.now();
    clearTimeout(maquina.largo);
    maquina.largo = setTimeout(function () {
      if (maquina.persistente === "thinking") persistir("thinking_long");
    }, PENSANDO_LARGO_MS);
  }
  var EVENTO_DE_ESTADO = {
    ok: "answer_ok", relacionado: "answer_related", sin_respuesta: "no_answer",
    conversacional: "conversational"
  };
  function avatarAlResponder(estado) {
    if (!AVATAR.controlador) return;
    maquina.persistente = "attentive";
    clearTimeout(maquina.largo);
    // Las fuentes ya están a la vista; solo el gesto espera a que la salida se alcance a ver.
    setTimeout(function () { transitar(EVENTO_DE_ESTADO[estado] || "answer_related"); },
               Math.max(0, DESPEGUE_MS - (performance.now() - (AVATAR.salida || -DESPEGUE_MS))));
  }
  function avatarAlElegir() {
    if (!AVATAR.controlador) return;
    reiniciarInactividad(true);
    transitar("source_opened");
  }
  function avatarAlFallar() {
    if (!AVATAR.controlador) return;
    maquina.persistente = "attentive";
    clearTimeout(maquina.largo);
    transitar("error");
  }

  // --- 6.4 Mirada: grilla de 5 × 3 expresiones derivadas de neutral -------
  // El widget sigue al puntero cambiando de expresión (la librería no trae
  // seguimiento). Zona muerta al centro, histéresis contra el temblor y
  // vuelta al centro tras 1,5 s quieto. Solo en reposo (inactivo o atento) y
  // nunca con prefers-reduced-motion.
  var COLUMNAS = 5, FILAS = 3, HISTERESIS_PX = 6, QUIETO_MS = 1500;
  function claveMirada(col, fila) { return "mirada-c" + col + "-f" + fila; }

  function conMirada(definicion, amplitudOjos, amplitudCabeza) {
    var neutral = definicion.expressions && definicion.expressions.neutral;
    var total = Object.keys(definicion.expressions || {}).length;
    if (!neutral || total + COLUMNAS * FILAS > 128) return definicion;
    var expresiones = {}, orden = (definicion.expressionOrder || []).slice();
    Object.keys(definicion.expressions).forEach(function (k) { expresiones[k] = definicion.expressions[k]; });
    for (var col = 0; col < COLUMNAS; col++) {
      for (var fila = 0; fila < FILAS; fila++) {
        var dx = (col - 2) / 2, dy = fila - 1, e = JSON.parse(JSON.stringify(neutral));
        ["left", "right"].forEach(function (lado) {
          e.eyes[lado].x = e.eyes[lado].x + dx * amplitudOjos * 2;
          e.eyes[lado].y = e.eyes[lado].y + dy * amplitudOjos * 1.5;
        });
        e.head.y = e.head.y + dx * amplitudCabeza * 2;
        e.head.x = e.head.x - dy * amplitudCabeza;
        expresiones[claveMirada(col, fila)] = e;
        orden.push(claveMirada(col, fila));
      }
    }
    var salida = {};
    Object.keys(definicion).forEach(function (k) { salida[k] = definicion[k]; });
    salida.expressions = expresiones;
    salida.expressionOrder = orden;
    return salida;
  }

  // Nivel (0, 1 o 2) de |d| con histéresis respecto del nivel actual.
  function nivel(d, actual, zona) {
    var limites = [zona, zona * 6], n = 0;
    for (var i = 0; i < limites.length; i++) {
      var limite = limites[i] + (actual > i ? -HISTERESIS_PX : HISTERESIS_PX);
      if (Math.abs(d) >= limite) n = i + 1;
    }
    return n;
  }

  var mirada = { col: 2, fila: 1, quieto: null, pendiente: null };
  function celdaPara(dx, dy, zona) {
    var nx = nivel(dx, Math.abs(mirada.col - 2), zona), ny = Math.min(1, nivel(dy, Math.abs(mirada.fila - 1), zona));
    return { col: 2 + (dx < 0 ? -nx : nx), fila: 1 + (dy < 0 ? -ny : ny) };
  }

  function puedeMirar() {
    var cfg = AVATAR.config;
    if (!AVATAR.controlador || !cfg || !cfg.mirada || !cfg.mirada.activa) return false;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
    if (maquina.transitorio) return false;
    return maquina.persistente === "idle" || maquina.persistente === "attentive";
  }

  function mirarHacia(x, y) {
    if (!puedeMirar() || !AVATAR.lienzo || !AVATAR.lienzo.isConnected) return;
    var caja = AVATAR.lienzo.getBoundingClientRect();
    if (!caja.width) return;
    var zona = Number(AVATAR.config.mirada.zona_muerta);
    if (!(zona >= 0)) zona = 24;
    var celda = celdaPara(x - (caja.left + caja.width / 2), y - (caja.top + caja.height / 2), zona);
    clearTimeout(mirada.quieto);
    mirada.quieto = setTimeout(volverAlCentro, QUIETO_MS);
    autonomiaAvatar(false);
    if (celda.col === mirada.col && celda.fila === mirada.fila) return;
    mirada.col = celda.col;
    mirada.fila = celda.fila;
    maquina.ultimoPersistente = null;
    AVATAR.controlador.setExpression(claveMirada(celda.col, celda.fila));
  }

  function volverAlCentro() {
    if (mirada.col === 2 && mirada.fila === 1) {
      if (puedeMirar()) autonomiaAvatar(true);
      return;
    }
    mirada.col = 2;
    mirada.fila = 1;
    if (puedeMirar()) {
      maquina.ultimoPersistente = null;
      aplicarPersistente();
    }
  }

  document.addEventListener("pointermove", function (ev) {
    if (mirada.pendiente) return;
    var x = ev.clientX, y = ev.clientY;
    mirada.pendiente = window.requestAnimationFrame(function () {
      mirada.pendiente = null;
      mirarHacia(x, y);
      if (AVATAR.vida) AVATAR.vida.apuntar(x, y);
      // El lienzo es decorativo (pointer-events:none): se detecta el contacto
      // por su caja, sin interceptar los clics del lanzador o del chat.
      if (!AVATAR.lienzo) return;
      var caja = AVATAR.lienzo.getBoundingClientRect();
      var dentro = caja.width > 0 && x >= caja.left && x <= caja.right && y >= caja.top && y <= caja.bottom;
      if (dentro && !AVATAR.sobre && puedeMirar() && performance.now() - AVATAR.ultimoContacto >= 2000) {
        AVATAR.ultimoContacto = performance.now();
        reiniciarInactividad(true);
        reaccionAvatar("kind");
      }
      AVATAR.sobre = dentro;
    });
  }, { passive: true });
  document.addEventListener("pointerleave", function () {
    AVATAR.sobre = false;
    volverAlCentro();
    if (AVATAR.vida) AVATAR.vida.soltar();
  });

  prepararBusqueda();
  cargarConfigServidor();

  // API del sitio (se supone un widget por página): abrir y cerrar desde un
  // botón propio (launcher «hidden») o consultar el estado.
  window.Ipsis = {
    open: abrirPanel,
    close: cerrarPanel,
    // Avatar: trigger(event) devuelve false si todavía no hay avatar montado.
    avatar: {
      trigger: disparar,
      state: function () {
        return { ready: !!AVATAR.controlador, persistent: maquina.persistente, transient: maquina.transitorio,
                 gaze: AVATAR.controlador ? claveMirada(mirada.col, mirada.fila) : null };
      }
    },
    state: function () {
      return {
        open: panelAbierto(),
        position: publico("posicion", UBICACION.posicion),
        size: publico("tamano", UBICACION.tamano),
        launcher: publico("lanzador", UBICACION.lanzador),
        session: ID_SESION
      };
    }
  };
})();
