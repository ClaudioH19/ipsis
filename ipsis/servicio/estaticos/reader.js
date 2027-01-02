// Lectura del documento dentro del widget (ADR 0015). widget.js lo pide con import() la primera vez que alguien toca
// una hoja abierta: se despliega alrededor del pasaje, sigue por las secciones vecinas al desplazarse y el campo de
// abajo busca en ese documento. Todo es texto literal del servicio y entra al DOM con textContent, nunca como HTML.
const RESPALDO = {
  reader_back: "Volver a las respuestas", reader_search: "Buscar en este documento", reader_previous: "Anterior: {title}",
  reader_next: "Siguiente: {title}", reader_match: "«{query}»: {n} de {total}", reader_none: "«{query}» no aparece en este documento.",
  reader_start: "Comienzo del documento", reader_end: "Fin del documento", reader_error: "No se pudo abrir el documento. Inténtalo de nuevo.",
};

const CSS = `
.rw-lector{position:relative;width:100%;min-width:0;color:var(--rw-texto);line-height:var(--rw-interlineado);}
.rw-mensajes:has(.rw-lector){overflow-anchor:none;}
.rw-lector-cab{position:sticky;top:-4px;z-index:50;display:grid;grid-template-columns:auto 1fr;gap:0 12px;align-items:center;
  margin:0 calc(var(--rw-relleno) * -1);padding:4px var(--rw-relleno) 8px;background:var(--rw-fondo);}
.rw-lector-volver{grid-column:1/-1;justify-self:start;min-height:36px;padding:4px 0;border:0;background:none;font:inherit;
  font-size:var(--rw-tamano-mensaje);color:var(--rw-acento);cursor:pointer;}
.rw-lector-volver::before{content:'\\2039  ';}
.rw-lector-cab .rw-voz-avatar{width:44px;height:44px;}
.rw-lector-donde{grid-column:2;min-width:0;}
.rw-lector-donde *{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}
.rw-lector-donde strong{font:var(--rw-peso-titulo) var(--rw-tamano-titulo)/1.3 var(--rw-fuente-titulo);color:var(--rw-titulo);}
.rw-lector-donde span,.rw-lector-aviso{font-size:var(--rw-tamano-cita);color:var(--rw-texto-suave);}
.rw-lector-aviso{grid-column:1/-1;margin:6px 0 0;}
.rw-lector-aviso:empty{display:none;}
.rw-lector-aviso[data-hallado]{color:var(--rw-texto);font-weight:600;}
.rw-lector-hoja{position:relative;margin:6px 0 10px;padding:calc(var(--rw-relleno-resultado) + 4px) calc(var(--rw-relleno-resultado) + 6px);
  border-radius:var(--rw-radio-resultado);background:linear-gradient(225deg,transparent 25px,var(--rw-hoja) 26px);
  filter:drop-shadow(0 5px 9px rgba(30,40,70,.14));font-size:calc(var(--rw-tamano-mensaje) + 2px);overflow-wrap:anywhere;}
.rw-lector-hoja::before{content:'';position:absolute;top:0;right:0;width:36px;height:36px;border-bottom-left-radius:10px;
  background:linear-gradient(45deg,color-mix(in srgb,var(--rw-hoja),var(--rw-borde-resultado) 80%) 50%,transparent 50%);}
.rw-panel[data-preset='contrast'] .rw-lector-hoja{background:var(--rw-hoja);border:2px solid var(--rw-texto);}
.rw-lector-seccion+.rw-lector-seccion{margin-top:18px;padding-top:18px;border-top:1px dashed var(--rw-borde-resultado);}
.rw-lector-vecina{display:block;width:100%;min-height:44px;padding:8px 24px 8px 0;border:0;background:none;text-align:start;
  font:inherit;font-size:var(--rw-tamano-mensaje);color:var(--rw-acento);cursor:pointer;overflow-wrap:anywhere;}
.rw-lector-vecina[disabled]{color:var(--rw-texto-suave);cursor:default;}
.rw-lector :is(button,h4):focus-visible{outline:2px solid var(--rw-acento);outline-offset:2px;border-radius:4px;}
.rw-lector mark{background:color-mix(in srgb,var(--rw-acento) 15%,transparent);color:inherit;font-weight:inherit;border-radius:3px;
  -webkit-box-decoration-break:clone;box-decoration-break:clone;padding:1px 0;}
.rw-lector mark.rw-lector-hallado{background:var(--rw-acento);color:var(--rw-acento-texto);}
@media print{.rw-lector-cab{position:static;}}`;

// Igual que en el servicio: minúsculas sin tildes, un carácter por carácter.
function plegar(texto) {
  return Array.from(texto).map((c) => {
    const base = Array.from(c.normalize("NFD"))[0].toLowerCase();
    return base.length === c.length ? base : c;
  }).join("");
}

function nodo(etiqueta, clase, texto) {
  const e = document.createElement(etiqueta);
  if (clase) e.className = clase;
  if (texto != null) e.textContent = texto;
  return e;
}

export async function abrir(ctx) {
  const { frag, panel, mensajes, input } = ctx;
  const texto = (clave, datos = {}) => (ctx.textos[clave] || RESPALDO[clave]).replace(/\{(\w+)\}/g, (m, k) => (k in datos ? datos[k] : m));
  const documento = { doc_id: frag.doc_id, version: frag.version };
  const leer = (offset) => ctx.pedir("/document/read", { ...documento, offset });
  const primera = await leer(ctx.desde);   // si falla, el widget abre el contexto dentro de la misma hoja

  if (!panel.querySelector(".rw-lector-css")) {
    panel.prepend(nodo("style", "rw-lector-css", CSS));
  }
  const antes = { alto: mensajes.scrollTop, rotulo: input.placeholder, valor: input.value, etiqueta: input.getAttribute("aria-label") };
  const origen = ctx.item.querySelector(".rw-resultado-vista").getBoundingClientRect();
  const caja = ctx.item.getBoundingClientRect();
  const ocultos = Array.from(mensajes.children).filter((n) => !n.hidden);
  const lugarAvatar = ctx.avatar.parentNode, trasAvatar = ctx.avatar.nextSibling;

  const lector = nodo("section", "rw-lector"), cab = nodo("div", "rw-lector-cab");
  const volver = nodo("button", "rw-lector-volver", texto("reader_back")), donde = nodo("div", "rw-lector-donde");
  const nombre = nodo("strong"), aviso = nodo("p", "rw-lector-aviso"), hoja = nodo("div", "rw-lector-hoja");
  volver.type = "button";
  lector.setAttribute("aria-label", frag.doc_titulo);
  donde.append(nombre, nodo("span", "", frag.doc_titulo));
  cab.append(volver, ctx.avatar, donde, aviso);
  const arriba = nodo("button", "rw-lector-vecina"), cuerpo = nodo("div"), abajo = nodo("button", "rw-lector-vecina");
  arriba.type = abajo.type = "button";
  hoja.append(arriba, cuerpo, abajo);
  lector.append(cab, hoja);

  let secciones = [];          // las que están a la vista, en el orden del documento
  let ultima = null;           // {consulta, terms, matches, total, i}
  let cerrado = false, ocupado = false;

  function decir(mensaje, hallado) {
    aviso.textContent = mensaje;
    aviso.toggleAttribute("data-hallado", !!hallado);
    ctx.anunciar(mensaje);
  }

  // Una sección con su pasaje marcado, si le toca. Los offsets del servicio cuentan caracteres; los del DOM, UTF-16.
  function pintar(datos) {
    const e = nodo("div", "rw-lector-seccion"), letras = Array.from(datos.text);
    const u16 = (offset) => letras.slice(0, Math.max(0, offset - datos.offset_start)).join("").length;
    const toca = ctx.desde < datos.offset_end && datos.offset_start < ctx.hasta;
    ctx.documentoVisual(e, datos.text, datos.source_blocks, datos.offset_start, toca ? [u16(ctx.desde), u16(ctx.hasta)] : null,
      ctx.formas, undefined, datos.images);
    return { datos, e };
  }

  function rotular() {
    const p = secciones[0].datos.previous, s = secciones[secciones.length - 1].datos.next;
    for (const [boton, vecina, clave, borde, flecha] of [[arriba, p, "reader_previous", "reader_start", "↑ "], [abajo, s, "reader_next", "reader_end", "↓ "]]) {
      boton.disabled = !vecina;
      boton.textContent = vecina ? flecha + vecina.section : texto(borde);
      if (vecina) boton.setAttribute("aria-label", texto(clave, { title: vecina.section }));
      else boton.removeAttribute("aria-label");
    }
    ubicar();
  }

  // El encabezado dice qué sección se está leyendo: la última que empezó por encima del primer tercio.
  function ubicar() {
    const linea = cab.getBoundingClientRect().bottom + 60;
    const actual = secciones.filter((s) => s.e.getBoundingClientRect().top <= linea).pop() || secciones[0];
    if (actual && nombre.textContent !== actual.datos.section) nombre.textContent = actual.datos.section;
  }

  async function sumar(haciaArriba, sola) {
    if (ocupado) return;
    ocupado = true;
    try {
      const borde = haciaArriba ? secciones[0].datos.previous : secciones[secciones.length - 1].datos.next;
      const nueva = pintar(await leer(borde.offset_start));
      if (cerrado) return;
      const alto = cuerpo.offsetHeight;
      if (haciaArriba) {
        cuerpo.prepend(nueva.e);
        secciones.unshift(nueva);
        mensajes.scrollTop += cuerpo.offsetHeight - alto;   // lo que se leía no se mueve
      } else {
        cuerpo.append(nueva.e);
        secciones.push(nueva);
      }
      if (ctx.animar()) nueva.e.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 350 });
      rotular();
      if (!sola) ctx.anunciar(nueva.datos.section);
      seguida = true;
    } catch (e) { seguida = false; if (!sola) decir(texto("reader_error")); } finally { ocupado = false; }
  }

  // El documento entero se lee desplazándose: al acercarse a un borde se suma la sección que sigue. Los botones quedan
  // para el teclado, y para reintentar si una no llegó.
  let seguida = true, alto = 0;
  function seguir() {
    ubicar();
    if (mensajes.scrollTop === alto) return;
    const sube = mensajes.scrollTop < alto;
    alto = mensajes.scrollTop;
    if (!seguida) return;
    if (sube && alto < 240 && !arriba.disabled) sumar(true, true);
    else if (!sube && mensajes.scrollHeight - alto - mensajes.clientHeight < 400 && !abajo.disabled) sumar(false, true);
  }
  arriba.addEventListener("click", () => sumar(true));
  abajo.addEventListener("click", () => sumar(false));

  // Marca la aparición número ``k`` de los términos dentro de una sección, aunque cruce varios nodos.
  function marcar(seccion, k) {
    // El pie de una figura no es texto de la sección: ya está en ella, o es la descripción de su autor.
    const partes = [], paseo = document.createTreeWalker(seccion.e, NodeFilter.SHOW_TEXT,
      (n) => (n.parentNode.closest(".rw-figura") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT));
    let todo = "";
    while (paseo.nextNode()) { partes.push([paseo.currentNode, todo.length]); todo += paseo.currentNode.data; }
    const terminos = ultima.terms.map((t) => t.split(" ").map((p) => p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[^\\p{L}\\p{N}_]+"));
    const hallados = Array.from(plegar(todo).matchAll(new RegExp("(^|[^\\p{L}\\p{N}_])(" + terminos.join("|") + ")", "gu")));
    const m = hallados[Math.min(k, hallados.length - 1)];
    if (!m) return null;
    const desde = m.index + m[1].length, hasta = desde + m[2].length;
    let primero = null;
    for (const [n, base] of partes) {
      const a = Math.max(0, desde - base), b = Math.min(n.data.length, hasta - base);
      if (a >= b) continue;
      const rango = document.createRange(), marca = nodo("mark", "rw-lector-hallado");
      rango.setStart(n, a);
      rango.setEnd(n, b);
      rango.surroundContents(marca);
      primero = primero || marca;
    }
    return primero;
  }

  function desmarcar() {
    cuerpo.querySelectorAll(".rw-lector-hallado").forEach((m) => {
      const padre = m.parentNode;
      m.replaceWith(...m.childNodes);
      padre.normalize();
    });
  }

  async function irA(i) {
    ultima.i = i;
    const lugar = ultima.matches[i];
    const contiene = (d) => d.offset_start <= lugar.offset_start && lugar.offset_start < d.offset_end;
    let seccion = secciones.find((s) => contiene(s.datos));
    if (!seccion) {
      const datos = await leer(lugar.offset_start);
      if (cerrado) return;
      seccion = pintar(datos);
      const extremo = secciones[secciones.length - 1].datos.next, inicio = secciones[0].datos.previous;
      if (extremo && extremo.offset_start === datos.offset_start) { secciones.push(seccion); cuerpo.append(seccion.e); }
      else if (inicio && inicio.offset_start === datos.offset_start) { secciones.unshift(seccion); cuerpo.prepend(seccion.e); }
      else { secciones = [seccion]; cuerpo.replaceChildren(seccion.e); }
      rotular();
    }
    desmarcar();
    // Una imagen de Markdown reemplaza a su marca: lo que se halló en ella se señala con la figura.
    const figura = (m) => (seccion.datos.images || []).findIndex((x) => x.offset_start <= m.offset_start && m.offset_start < x.offset_end);
    const previos = ultima.matches.filter((m, j) => j < i && m.offset_start >= seccion.datos.offset_start && figura(m) < 0).length;
    const marca = figura(lugar) < 0 ? marcar(seccion, previos) : seccion.e.querySelectorAll(".rw-figura")[figura(lugar)];
    decir(texto("reader_match", { query: ultima.consulta, n: i + 1, total: ultima.total }), true);
    const libre = mensajes.clientHeight - cab.offsetHeight;
    const y = (marca || seccion.e).getBoundingClientRect().top - mensajes.getBoundingClientRect().top - cab.offsetHeight - libre / 3;
    mensajes.scrollBy({ top: y, behavior: ctx.animar() ? "smooth" : "auto" });
    ubicar();
  }

  // Cada envío de la misma búsqueda pasa a la siguiente aparición y, al final, vuelve a la primera.
  async function buscar(consulta) {
    if (ocupado) return;
    ocupado = true;
    try {
      if (ultima && ultima.consulta === consulta) {
        if (ultima.matches.length) await irA((ultima.i + 1) % ultima.matches.length);
        return;
      }
      const hallado = await ctx.pedir("/document/find", { ...documento, query: consulta });
      if (cerrado) return;
      ultima = { ...hallado, consulta, i: -1 };
      desmarcar();
      if (!hallado.total) { decir(texto("reader_none", { query: consulta })); return; }
      // Empieza por la primera a partir de lo que se está leyendo.
      const desde = secciones[0].datos.offset_start;
      await irA(Math.max(0, hallado.matches.findIndex((m) => m.offset_start >= desde)));
    } catch (e) { decir(texto("reader_error")); } finally { ocupado = false; }
  }

  function cerrar(sinFoco) {
    if (cerrado) return;
    cerrado = true;
    mensajes.removeEventListener("scroll", seguir);
    lugarAvatar.insertBefore(ctx.avatar, trasAvatar);
    lector.remove();
    ocultos.forEach((n) => { n.hidden = false; });
    mensajes.scrollTop = antes.alto;
    input.placeholder = antes.rotulo;
    if (antes.etiqueta === null) input.removeAttribute("aria-label"); else input.setAttribute("aria-label", antes.etiqueta);
    ctx.escribir(antes.valor);
    ctx.alCerrar();
    if (ctx.animar()) ctx.item.parentNode.animate([{ opacity: 0, transform: "translateY(12px)" }, { opacity: 1, transform: "none" }], { duration: 320, easing: "ease-out" });
    if (!sinFoco) ctx.item.querySelector("button").focus({ preventScroll: true });
  }
  volver.addEventListener("click", () => cerrar());

  // Las otras hojas se apartan; la abierta se despliega desde donde estaba, con el pasaje en su sitio.
  if (ctx.animar()) {
    await Promise.all(Array.from(ctx.item.parentNode.children).filter((h) => h !== ctx.item && !h.hidden).map((h) =>
      h.animate([{ opacity: 1 }, { opacity: 0, transform: "translateY(90px)" }], { duration: 220, easing: "ease-in" }).finished.catch(() => {})));
  }
  secciones = [pintar(primera)];
  cuerpo.append(secciones[0].e);
  ocultos.forEach((n) => { n.hidden = true; });
  mensajes.append(lector);
  mensajes.scrollTop = 0;
  rotular();
  const pasaje = cuerpo.querySelector("mark");
  if (pasaje) mensajes.scrollTop = pasaje.getBoundingClientRect().top - Math.max(origen.top, cab.getBoundingClientRect().bottom + 12);
  ubicar();
  alto = mensajes.scrollTop;
  mensajes.addEventListener("scroll", seguir, { passive: true });
  if (ctx.animar()) {
    const h = hoja.getBoundingClientRect();
    hoja.animate([{ clipPath: `inset(${Math.max(0, caja.top - h.top)}px 0 ${Math.max(0, h.bottom - caja.bottom)}px 0 round 12px)` },
                  { clipPath: "inset(-20px -20px -20px -20px)" }], { duration: 480, easing: "cubic-bezier(.3,.9,.3,1)" });
  }
  ctx.escribir("");
  input.placeholder = texto("reader_search");
  input.setAttribute("aria-label", texto("reader_search"));
  volver.focus({ preventScroll: true });
  ctx.anunciar(primera.section + ". " + frag.doc_titulo);
  return { buscar, cerrar };
}
