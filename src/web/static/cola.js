const $ = id => document.getElementById(id);
const crear = (etiqueta, texto = '', clase = '') => {
  const el = document.createElement(etiqueta);
  if (clase) el.className = clase;
  if (texto) el.textContent = texto;
  return el;
};
const fecha = f => new Date(f).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB' : 'es-ES', {
  weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit'
});

async function guardar(filamento) {
  await fetch('/api/filamento', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filamento })
  });
  cargar();
}

async function cargar() {
  const d = await (await fetch('/api/cola')).json();
  [$('material').value, $('color').value] = d.cargado.split(' ');
  $('aviso').replaceChildren();

  const estado = crear('div', '', 'estado-card');
  const badge = crear('span', '', `status-badge ${d.libre ? 'is-ok' : 'is-danger'}`);
  const dot = crear('i', '', 'status-dot');
  dot.setAttribute('aria-hidden', 'true');
  badge.append(dot, crear('span', d.libre ? 'Impresora libre' : 'Sin confirmar: no se puede imprimir'));

  const boton = crear('button', d.libre ? 'Marcar como ocupada' : 'Confirmo que la impresora está libre');
  boton.type = 'button';
  if (!d.libre) boton.className = 'principal';
  boton.onclick = async () => {
    const r = await fetch(`/api/libre/${!d.libre}`, { method: 'POST' });
    await cargar();
    if (!r.ok) $('libre').firstChild.append(crear('p', 'La impresora no está parada', 'estado-note'));
  };
  boton.disabled = !d.libre && !d.parada;
  estado.append(badge, boton);
  if (!d.parada) estado.append(crear('p', 'La impresora está imprimiendo o no responde', 'estado-note'));
  $('libre').replaceChildren(estado);

  const primero = d.plan[0];
  if (primero && primero.cambio) {
    const caja = crear('div', '', 'aviso-card');
    const avisoTxt = crear('span', '', 'aviso-text');
    const wdot = crear('i', '', 'status-dot is-warn');
    wdot.setAttribute('aria-hidden', 'true');
    avisoTxt.append(wdot, crear('span', `Hay que cambiar el filamento a ${primero.filamento}`));

    const acciones = crear('div', '', 'aviso-actions');
    const si = crear('button', 'Ya se cambió', 'principal');
    const no = crear('button', 'Todavía no');
    si.type = no.type = 'button';
    si.onclick = () => guardar(primero.filamento);
    no.onclick = () => {
      if (!caja.querySelector('.aviso-note')) {
        caja.append(crear('p', 'Ese trabajo no arranca hasta que se cambie.', 'aviso-note'));
      }
    };
    acciones.append(si, no);
    caja.append(avisoTxt, acciones);
    $('aviso').append(caja);
  }

  if (!d.plan.length) {
    $('cola').replaceChildren(crear('li', 'No hay pedidos aceptados con tiempo en el gcode.', 'cola-empty'));
  } else {
    $('cola').replaceChildren(...d.plan.map((j, idx) => {
      const li = crear('li');
      const top = crear('div', '', 'cola-item-top');
      const title = crear('div', '', 'cola-item-title');
      title.append(
        crear('span', String(idx + 1).padStart(2, '0'), 'cola-index'),
        crear('strong', j.archivo)
      );
      top.append(title);

      li.append(
        top,
        crear('div', d.libre ? `Empieza: ${fecha(j.inicio)} · Termina: ${fecha(j.fin)}` : 'Sin hora: falta confirmar que la impresora está libre', 'cola-schedule'),
        crear('small', [
          `Cola de ${j.cola.toLowerCase()}`,
          j.urgencia,
          j.filamento,
          j.gramos ? `${j.gramos} g` : 'peso desconocido',
          `${j.puntos} puntos`
        ].join(' · '))
      );

      if (j.cambio) {
        const warn = crear('div', '', 'queue-warn');
        const wdot = crear('i', '', 'status-dot is-warn');
        wdot.setAttribute('aria-hidden', 'true');
        warn.append(wdot, crear('span', `Antes hay que cambiar a ${j.filamento}`));
        li.append(warn);
      }

      // Solo el primero, y solo si ya le toca y tiene su filamento
      if (d.libre && j === d.plan[0] && !j.cambio && new Date(j.inicio) - Date.now() < 60000) {
        const acciones = crear('div', '', 'cola-item-actions');
        const empezar = crear('button', 'Ya empezó a imprimirse', 'principal');
        empezar.type = 'button';
        empezar.onclick = async () => {
          await fetch(`/api/cola/${j.id}/empezado`, { method: 'POST' });
          cargar();
        };
        acciones.append(empezar);
        li.append(acciones);
      }
      return li;
    }));
  }

  $('sin').textContent = d.sin_tiempo.length ? `Sin tiempo en el gcode (fuera de la cola): ${d.sin_tiempo.join(', ')}` : '';
}

$('guardar').onclick = () => guardar(`${$('material').value} ${$('color').value}`);
cargar();
setInterval(cargar, 60000);
document.addEventListener('idioma', cargar);
