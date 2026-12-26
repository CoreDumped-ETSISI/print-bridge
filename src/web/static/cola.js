const $ = id => document.getElementById(id);
const crear = (etiqueta, texto) => Object.assign(document.createElement(etiqueta), { textContent: texto });
const fecha = f => new Date(f).toLocaleString(document.documentElement.lang === 'en' ? 'en-GB' : 'es-ES', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' });

async function guardar(filamento) {
  await fetch('/api/filamento', { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                  body: JSON.stringify({ filamento }) });
  cargar();
}

async function cargar() {
  const d = await (await fetch('/api/cola')).json();
  [$('material').value, $('color').value] = d.cargado.split(' ');
  $('aviso').replaceChildren();
  const estado = crear('div', '');
  const boton = crear('button', d.libre ? 'Marcar como ocupada' : 'Confirmo que la impresora está libre');
  boton.onclick = async () => { const r = await fetch(`/api/libre/${!d.libre}`, { method: 'POST' });
    await cargar();
    if (!r.ok) $('libre').firstChild.append(crear('p', 'La impresora no está parada'));
  };
  boton.disabled = !d.libre && !d.parada;
  estado.append(crear('strong', d.libre ? '🟢 Impresora libre' : '🔴 Sin confirmar: no se puede imprimir'), boton);
  if (!d.parada) estado.append(crear('p', 'La impresora está imprimiendo o no responde'));
  $('libre').replaceChildren(estado);
  const primero = d.plan[0];
  if (primero && primero.cambio) {
    const caja = crear('div', '');
    const si = crear('button', 'Ya se cambió'), no = crear('button', 'Todavía no');
    si.onclick = () => guardar(primero.filamento);
    no.onclick = () => caja.append(crear('p', 'Ese trabajo no arranca hasta que se cambie.'));
    caja.append(crear('strong', `Hay que cambiar el filamento a ${primero.filamento}`), si, ' ', no);
    $('aviso').append(caja);
  }
  $('cola').replaceChildren(...d.plan.map(j => {
    const li = crear('li', '');
    li.append(crear('strong', j.archivo),
      crear('div', d.libre ? `Empieza: ${fecha(j.inicio)} · Termina: ${fecha(j.fin)}` : 'Sin hora: falta confirmar que la impresora está libre'),
      crear('small', [`Cola de ${j.cola.toLowerCase()}`, j.urgencia, j.filamento,
        j.gramos ? `${j.gramos} g` : 'peso desconocido', `${j.puntos} puntos`].join(' · ')));
    if (j.cambio) li.append(crear('div', `⚠ Antes hay que cambiar a ${j.filamento}`));
    // Solo el primero, y solo si ya le toca y tiene su filamento
    if (d.libre && j === d.plan[0] && !j.cambio && new Date(j.inicio) - Date.now() < 60000) {
      const empezar = crear('button', 'Ya empezó a imprimirse');
      empezar.onclick = async () => { await fetch(`/api/cola/${j.id}/empezado`, { method: 'POST' }); cargar(); };
      li.append(crear('div', ''), empezar);
    }
    return li;
  }));
  if (!d.plan.length) $('cola').textContent = 'No hay pedidos aceptados con tiempo en el gcode.';
  $('sin').textContent = d.sin_tiempo.length ? `Sin tiempo en el gcode (fuera de la cola): ${d.sin_tiempo.join(', ')}` : '';
}
$('guardar').onclick = () => guardar(`${$('material').value} ${$('color').value}`);
cargar();
setInterval(cargar, 60000);
document.addEventListener('idioma', cargar);
