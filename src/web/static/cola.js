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

function describirEvento(ev) {
  const d = ev.detalle || {};
  switch (ev.accion) {
    case 'impresora_libre': return 'Confirmó que la impresora está libre';
    case 'impresora_ocupada': return 'Marcó la impresora como ocupada';
    case 'filamento_cambiado': return `Cambió filamento: ${d.anterior || '?'} → ${d.nuevo || '?'}`;
    case 'pedido_enviado': return `Envió el pedido ${d.archivo || ''}`.trim();
    case 'pedido_aceptado': return `Aceptó el pedido ${d.archivo || ''}${d.autor ? ` (${d.autor})` : ''}`.trim();
    case 'pedido_rechazado': return `Rechazó el pedido ${d.archivo || ''}${d.autor ? ` (${d.autor})` : ''}`.trim();
    case 'impresion_iniciada': return `Inició la impresión de ${d.archivo || ''}${d.autor ? ` (${d.autor})` : ''}`.trim();
    case 'impresion_pausada': return `Pausó la impresión ${d.archivo || ''}`.trim();
    case 'impresion_reanudada': return `Reanudó la impresión ${d.archivo || ''}`.trim();
    case 'impresion_cancelada': return `Canceló la impresión ${d.archivo || ''}`.trim();
    case 'impresora_stop': return 'Ejecutó parada de emergencia (stop)';
    case 'impresora_restart': return 'Reinició el firmware de la impresora';
    case 'impresion_finalizada': return `Impresión finalizada (${d.estado || 'complete'}): ${d.archivo || ''}`;
    default: return ev.accion;
  }
}

async function guardar(filamento) {
  const r = await window.apiFetch('api/filamento', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ filamento })
  });
  if (r.ok) cargar();
}

async function cargarHistorial() {
  const esAdmin = Boolean(window.pbSesion?.usuario?.es_admin);
  $('panel-historial').hidden = !esAdmin;
  if (!esAdmin) return;

  const r = await window.apiFetch('api/cola/historial?limit=50');
  if (!r.ok) {
    $('panel-historial').hidden = true;
    return;
  }
  const { eventos = [] } = await r.json();
  if (!eventos.length) {
    $('historial').replaceChildren(crear('li', 'Sin eventos registrados todavía.', 'audit-empty'));
    return;
  }
  $('historial').replaceChildren(...eventos.map(ev => {
    const li = crear('li', '', 'audit-item');
    li.append(
      crear('span', fecha(ev.fecha), 'audit-time'),
      crear('span', ev.usuario_nombre || 'sistema', 'audit-user'),
      crear('span', describirEvento(ev), 'audit-msg')
    );
    return li;
  }));
}

async function cargar() {
  const esAdmin = Boolean(window.pbSesion?.usuario?.es_admin);
  const r = await window.apiFetch('api/cola');
  if (!r.ok) return;
  const d = await r.json();

  [$('material').value, $('color').value] = d.cargado.split(' ');
  $('filamento-lectura').textContent = d.cargado;
  $('filamento-lectura').hidden = esAdmin;
  document.querySelectorAll('#filamento-wrap .solo-admin').forEach(el => { el.hidden = !esAdmin; });
  $('aviso').replaceChildren();

  const estado = crear('div', '', 'estado-card');
  const enCurso = Boolean(d.imprimiendo);
  const badgeClase = enCurso ? 'is-ok' : (d.libre ? 'is-ok' : 'is-danger');
  const badgeTexto = enCurso ? 'Imprimiendo ahora' : (d.libre ? 'Impresora libre' : 'Sin confirmar: no se puede imprimir');
  const badge = crear('span', '', `status-badge ${badgeClase}`);
  const dot = crear('i', '', 'status-dot');
  dot.setAttribute('aria-hidden', 'true');
  badge.append(dot, crear('span', badgeTexto));
  estado.append(badge);

  if (d.imprimiendo?.es_autor) {
    const enlace = crear('a', 'Abrir visor y controles', 'btn-principal-link btn-compact');
    enlace.href = `${window.APP_BASE}visor`;
    estado.append(enlace);
  }

  if (esAdmin) {
    const boton = crear('button', d.libre ? 'Marcar como ocupada' : 'Confirmo que la impresora está libre');
    boton.type = 'button';
    if (!d.libre) boton.className = 'principal';
    boton.onclick = async () => {
      const resp = await window.apiFetch(`api/libre/${!d.libre}`, { method: 'POST' });
      await cargar();
      if (!resp.ok) $('libre').firstChild.append(crear('p', 'La impresora no está parada', 'estado-note'));
    };
    boton.disabled = !d.libre && !d.parada;
    estado.append(boton);
  }

  if (!d.parada && !enCurso) estado.append(crear('p', 'La impresora está imprimiendo o no responde', 'estado-note'));
  $('libre').replaceChildren(estado);

  const primero = d.plan[0];
  if (primero && primero.cambio) {
    const caja = crear('div', '', 'aviso-card');
    const avisoTxt = crear('span', '', 'aviso-text');
    const wdot = crear('i', '', 'status-dot is-warn');
    wdot.setAttribute('aria-hidden', 'true');
    avisoTxt.append(wdot, crear('span', `Hay que cambiar el filamento a ${primero.filamento}`));
    caja.append(avisoTxt);

    if (esAdmin) {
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
      caja.append(acciones);
    }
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
      if (j.autor) title.append(crear('span', j.autor, 'cola-author'));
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

      if (esAdmin && d.libre && j === d.plan[0] && !j.cambio && new Date(j.inicio) - Date.now() < 60000) {
        const acciones = crear('div', '', 'cola-item-actions');
        const empezar = crear('button', 'Iniciar impresión', 'principal');
        empezar.type = 'button';
        empezar.onclick = async () => {
          const resp = await window.apiFetch(`api/cola/${j.id}/empezado`, { method: 'POST' });
          if (!resp.ok) {
            const err = await resp.json().catch(() => ({}));
            alert(err.detail || `Error ${resp.status}`);
            return;
          }
          await window.pbRefrescarSesion();
          cargar();
        };
        acciones.append(empezar);
        li.append(acciones);
      }
      return li;
    }));
  }

  $('sin').textContent = d.sin_tiempo.length ? `Sin tiempo en el gcode (fuera de la cola): ${d.sin_tiempo.join(', ')}` : '';
  await cargarHistorial();
}

$('guardar').onclick = () => guardar(`${$('material').value} ${$('color').value}`);
window.pbReady.then(cargar);
setInterval(cargar, 60000);
document.addEventListener('idioma', cargar);
document.addEventListener('sesion', cargar);
