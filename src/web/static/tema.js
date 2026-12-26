const DIC = {"La impresora no está parada": "The printer is not stopped", "La impresora está imprimiendo o no responde": "The printer is printing or not responding", "Inicio": "Home", "Visor": "Viewer", "Cola": "Queue", "Impresora 3D de la asociación": "Association 3D printer", "Información de la impresora": "Printer information", "Cama": "Bed", "Ver": "View", "Pulsa un botón.": "Press a button.", "Enviar una impresión": "Send a print", "Arrastra aquí tu archivo .gcode": "Drop your .gcode file here", "o haz clic para elegirlo": "or click to choose it", "Modo avanzado": "Advanced mode", "Tipo de filamento": "Filament type", "Color": "Colour", "Negro": "Black", "Blanco": "White", "Rojo": "Red", "Azul": "Blue", "Verde": "Green", "Amarillo": "Yellow", "Tiempo de impresión": "Print time", "Material estimado (gramos)": "Estimated material (grams)", "Tipo de soporte": "Support type", "Ninguno": "None", "Árbol": "Tree", "Orgánico": "Organic", "Urgencia": "Urgency", "Urgente": "Urgent", "Sin prisa": "No rush", "Tipo de relleno": "Infill pattern", "Cúbico": "Cubic", "Triángulos": "Triangles", "Panal": "Honeycomb", "Líneas": "Lines", "Porcentaje de relleno": "Infill percentage", "Cantidad de paredes": "Wall count", "Altura de capa (mm)": "Layer height (mm)", "Enviar": "Send", "Solo se admiten archivos .gcode": "Only .gcode files are allowed", "Falta el archivo .gcode": "The .gcode file is missing", "Pedido guardado. Ya aparece en el visor.": "Order saved. It is now in the viewer.", "Visor de pedidos": "Order viewer", "Información": "Information", "Elige un pedido.": "Choose an order.", "No hay pedidos pendientes.": "No pending orders.", "Capa": "Layer", "Ver solo esta capa": "Show only this layer", "Arrastra para girar y usa la rueda para acercar.": "Drag to rotate, scroll to zoom.", "✓ Aceptar pedido": "✓ Accept order", "Control de la impresora": "Printer control", "Pausa": "Pause", "Reanudar": "Resume", "Pared exterior": "Outer wall", "Pared interior": "Inner wall", "Soporte": "Support", "Techo/suelo": "Top/bottom", "Relleno sólido": "Solid infill", "Relleno": "Infill", "Borde/falda": "Brim/skirt", "Otros": "Other", "Tiempo": "Time", "Filamento": "Filament", "Velocidad media": "Average speed", "Velocidad máxima": "Max speed", "Capas": "Layers", "Cola de impresión": "Print queue", "Filamento cargado:": "Loaded filament:", "Guardar": "Save", "Confirmo que la impresora está libre": "I confirm the printer is free", "Marcar como ocupada": "Mark as busy", "🟢 Impresora libre": "🟢 Printer free", "🔴 Sin confirmar: no se puede imprimir": "🔴 Not confirmed: printing is blocked", "Sin hora: falta confirmar que la impresora está libre": "No time yet: confirm the printer is free", "Ya se cambió": "Already changed", "Todavía no": "Not yet", "Ya empezó a imprimirse": "It has started printing", "¿Abortar la impresión?": "Abort the print?", "¿Parar del todo la impresora?": "Stop the printer completely?", "¿Reiniciar el firmware?": "Restart the firmware?"};
const PATRONES = [[/^Empieza: (.*) · Termina: (.*)$/, 'Starts: $1 · Ends: $2'],
  [/^Hay que cambiar el filamento a (.*)$/, 'Change the filament to $1'],
  [/^⚠ Antes hay que cambiar a (.*)$/, '⚠ First change to $1'],
  [/^Cola de (día|noche) · (Urgente|Normal|Sin prisa) · (\w+) (\w+) · (.*) · (\d+) puntos$/,
    (_, c, u, m, col, g, n) => `${c === 'día' ? 'Day' : 'Night'} queue · ${DIC[u] || u} · ${m} ${DIC[col] || col} · ${g} · ${n} points`]];
let idioma = 'es', temaGuardado = null;
try { idioma = localStorage.getItem('idioma') || 'es'; temaGuardado = localStorage.getItem('modo'); } catch {}
const guardarPref = (k, v) => { try { localStorage.setItem(k, v); } catch {} };

window.t = texto => {
  if (idioma === 'es') return texto;
  const limpio = texto.trim();
  if (DIC[limpio]) return texto.replace(limpio, DIC[limpio]);
  for (const [re, por] of PATRONES) if (re.test(limpio)) return limpio.replace(re, por);
  return texto;
};

document.body.insertAdjacentHTML('afterbegin', `<header>
  <a class="logo" href="/" aria-label="CoreDumped">
    <svg viewBox="84 60 243 197"><path fill="currentColor" d="M198.83,137.09v10.67a12.87,12.87,0,0,1-5.51,10.42L91.11,218.66c-2.63,1.89-6.44.14-6.45-3l0-9.2a15.59,15.59,0,0,1,6.69-12.68L169.64,148a7.18,7.18,0,0,0,.08-11.6L91.12,86.11a15.56,15.56,0,0,1-6.48-12.52l0-5.45c0-3.12,3.87-4.86,6.5-2.92l102.33,61.54A12.85,12.85,0,0,1,198.83,137.09Z"/><rect class="parpadeo" x="212" y="236" width="115" height="20" rx="3"/></svg>
    <span class="nombre">CoreDumped</span></a>
  <nav><a href="/">Inicio</a><a href="/visor">Visor</a><a href="/cola">Cola</a>
    <span class="idiomas"><button data-idioma="es">ES</button><button data-idioma="en">EN</button></span>
    <button id="modo" aria-label="Modo claro u oscuro">☼</button></nav></header>`);
document.querySelector(`nav a[href="${location.pathname}"]`)?.classList.add('activa');

// El valor enviado al servidor sigue en español aunque se traduzca lo visible
document.querySelectorAll('option').forEach(o => o.value = o.value);
document.querySelectorAll('option').forEach(o => o.setAttribute('value', o.value));

const originales = new WeakMap();
function traducir(nodo) {
  if (nodo.nodeType === 3) {
    const r = originales.get(nodo);
    const es = r && r.puesto === nodo.nodeValue ? r.es : nodo.nodeValue;
    const puesto = window.t(es);
    originales.set(nodo, { es, puesto });
    if (nodo.nodeValue !== puesto) nodo.nodeValue = puesto;
  } else if (!['SCRIPT'].includes(nodo.nodeName)) nodo.childNodes.forEach(traducir);
}
function ponerIdioma(nuevo) {
  idioma = document.documentElement.lang = nuevo;
  guardarPref('idioma', nuevo);
  document.querySelectorAll('[data-idioma]').forEach(b => b.classList.toggle('activa', b.dataset.idioma === nuevo));
  traducir(document.body);
  document.dispatchEvent(new Event('idioma'));
}
document.querySelectorAll('[data-idioma]').forEach(b => b.onclick = () => ponerIdioma(b.dataset.idioma));
if (temaGuardado) document.documentElement.dataset.modo = temaGuardado;
document.getElementById('modo').onclick = () => {
  const raiz = document.documentElement;
  const oscuro = raiz.dataset.modo ? raiz.dataset.modo === 'oscuro' : matchMedia('(prefers-color-scheme:dark)').matches;
  raiz.dataset.modo = oscuro ? 'claro' : 'oscuro';
  guardarPref('modo', raiz.dataset.modo);
};
new MutationObserver(cambios => cambios.forEach(c =>
  c.type === 'characterData' ? traducir(c.target) : c.addedNodes.forEach(traducir)
)).observe(document.body, { childList: true, subtree: true, characterData: true });
ponerIdioma(idioma);
