const $ = id => document.getElementById(id);
const TIPOS = [
  ['Pared exterior', '#ff8c1a', /external perimeter|outer wall/i],
  ['Pared interior', '#ffe14d', /perimeter|inner wall|wall/i],
  ['Soporte', '#3ddc55', /support/i],
  ['Techo/suelo', '#ff4d4d', /top|bottom/i],
  ['Relleno sólido', '#b366ff', /solid/i],
  ['Relleno', '#c0504d', /infill/i],
  ['Borde/falda', '#33cccc', /skirt|brim/i],
  ['Otros', '#aaaaaa', /./]
];
let actual = null, velMax = 0, mm = 0, seg_ = 0, centro = [150, 150], alto = 0;
let capas = [], giro = -0.6, incl = 0.6, zoom = 1;
let esAdmin = false;

function leer(texto) {
  const porZ = new Map();
  let x = 0, y = 0, z = 0, e = 0, relE = false, rel = false, tipo = 7, f = 0;
  velMax = mm = seg_ = 0;
  for (const linea of texto.split('\n')) {
    if (linea.startsWith(';TYPE:')) { tipo = TIPOS.findIndex(t => t[2].test(linea.slice(6).trim())); continue; }
    const p = linea.split(';')[0].trim().split(/\s+/);
    const v = {};
    for (const t of p.slice(1)) v[t[0]] = parseFloat(t.slice(1));
    const c = p[0];
    if (c === 'M82') relE = false;
    else if (c === 'M83') relE = true;
    else if (c === 'G90') rel = false;
    else if (c === 'G91') rel = true;
    else if (c === 'G92') { if ('E' in v) e = v.E; }
    else if (/^G[0-3]$/.test(c)) {
      const nx = 'X' in v ? (rel ? x + v.X : v.X) : x;
      const ny = 'Y' in v ? (rel ? y + v.Y : v.Y) : y;
      if ('Z' in v) z = rel ? z + v.Z : v.Z;
      if ('F' in v) f = v.F / 60;
      let de = 0;
      if ('E' in v) { de = relE ? v.E : v.E - e; e = relE ? e + v.E : v.E; }
      const arco = c === 'G2' || c === 'G3';
      if (de > 0 && (arco || nx !== x || ny !== y)) {
        const largo = Math.hypot(nx - x, ny - y);
        if (f) { velMax = Math.max(velMax, f); mm += largo; seg_ += largo / f; }
        const k = z.toFixed(3);
        if (!porZ.has(k)) porZ.set(k, { z, seg: TIPOS.map(() => []) });
        const seg = porZ.get(k).seg[tipo];
        if (arco) {
          const cx = x + (v.I || 0), cy = y + (v.J || 0), r = Math.hypot(x - cx, y - cy);
          const a = Math.atan2(y - cy, x - cx);
          let d = Math.atan2(ny - cy, nx - cx) - a;
          if (c === 'G2' && d >= 0) d -= 2 * Math.PI;
          if (c === 'G3' && d <= 0) d += 2 * Math.PI;
          const n = Math.ceil(Math.abs(d) * 8);
          let ax = x, ay = y;
          for (let i = 1; i <= n; i++) {
            const bx = cx + r * Math.cos(a + d * i / n), by = cy + r * Math.sin(a + d * i / n);
            seg.push(ax, ay, bx, by); ax = bx; ay = by;
          }
        } else seg.push(x, y, nx, ny);
      }
      x = nx; y = ny;
    }
  }
  return [...porZ.values()].sort((a, b) => a.z - b.z);
}

function dibujar() {
  const lienzo = $('vista');
  const w = lienzo.clientWidth, h = lienzo.clientHeight;
  if (!w || !h) return;
  const dpr = window.devicePixelRatio || 1;
  if (lienzo.width !== Math.round(w * dpr) || lienzo.height !== Math.round(h * dpr)) {
    lienzo.width = Math.round(w * dpr);
    lienzo.height = Math.round(h * dpr);
  }
  const g = lienzo.getContext('2d');
  g.setTransform(dpr, 0, 0, dpr, 0, 0);
  g.clearRect(0, 0, w, h);

  const s = Math.min(w, h) / 380 * zoom;
  const cos = Math.cos(giro), sin = Math.sin(giro);
  const punto = (x, y, z) => {
    const dx = x - centro[0], dy = y - centro[1];
    return [w / 2 + (dx * cos - dy * sin) * s,
            h / 2 - ((dx * sin + dy * cos) * Math.sin(incl) + (z - alto / 2) * Math.cos(incl)) * s];
  };
  const linea = (a, b) => { g.moveTo(...a); g.lineTo(...b); };

  g.globalAlpha = 1;
  g.lineWidth = 1;
  g.strokeStyle = 'rgba(95, 176, 48, 0.22)';
  g.beginPath();
  for (let i = 0; i <= 300; i += 50) {
    linea(punto(i, 0, 0), punto(i, 300, 0));
    linea(punto(0, i, 0), punto(300, i, 0));
  }
  g.stroke();

  g.strokeStyle = 'rgba(95, 176, 48, 0.5)';
  g.beginPath();
  linea(punto(0, 0, 0), punto(300, 0, 0));
  linea(punto(0, 0, 0), punto(0, 300, 0));
  g.stroke();

  const n = +$('capas').value;
  $('num').textContent = capas.length ? `${n} / ${capas.length} (Z = ${capas[n - 1].z.toFixed(2)} mm)` : '0';
  g.lineWidth = Math.max(1.1, s * 0.4);
  for (const [i0, capa] of capas.slice($('sola').checked ? n - 1 : 0, n).entries()) {
    g.globalAlpha = i0 % 2 ? 0.78 : 1;
    capa.seg.forEach((seg, t) => {
      if (!seg.length) return;
      g.strokeStyle = TIPOS[t][1];
      g.beginPath();
      for (let i = 0; i < seg.length; i += 4)
        linea(punto(seg[i], seg[i + 1], capa.z), punto(seg[i + 2], seg[i + 3], capa.z));
      g.stroke();
    });
  }
  g.globalAlpha = 1;
}

function centrar() {
  let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity;
  for (const c of capas) c.seg.forEach((s, t) => {
    if (t > 5) return;
    for (let i = 0; i < s.length; i += 2) {
      x0 = Math.min(x0, s[i]); x1 = Math.max(x1, s[i]);
      y0 = Math.min(y0, s[i + 1]); y1 = Math.max(y1, s[i + 1]);
    }
  });
  centro = x0 < x1 ? [(x0 + x1) / 2, (y0 + y1) / 2] : [150, 150];
  alto = capas.length ? capas[capas.length - 1].z : 0;
  zoom = Math.min(3, Math.max(1, 220 / Math.max(x1 - x0, y1 - y0, alto, 1)));
}

function crear(etiqueta, texto, clase = '') {
  const el = document.createElement(etiqueta);
  if (clase) el.className = clase;
  el.textContent = texto;
  return el;
}

function pintarGcode(texto, datos, mensaje) {
  capas = leer(texto);
  centrar();
  $('capas').max = capas.length || 1;
  $('capas').value = capas.length || 1;
  const dato = re => (texto.match(re) || [])[1];
  const metros = dato(/; (?:total )?filament used \[mm\] *[=:] *([\d.]+)/);
  const gramos = dato(/; (?:total )?filament used \[g\] *[=:] *([\d.]+)/);
  const tiempo = dato(/; (?:estimated printing time \(normal mode\) =|.*total estimated time:) *([^\n;]+)/);
  const tarjetas = [
    ['Tiempo', tiempo],
    ['Filamento', [gramos && `${gramos} g`, metros && `${(metros / 1000).toFixed(1)} m`].filter(Boolean).join(' · ')],
    ['Velocidad media', seg_ && `${Math.round(mm / seg_)} mm/s`],
    ['Velocidad máxima', velMax && `${Math.round(velMax)} mm/s`],
    ['Capas', capas.length]
  ];
  $('resumen').replaceChildren(...tarjetas.filter(t => t[1]).map(([k, v]) => {
    const d = crear('div', '');
    d.append(crear('small', k), crear('strong', v));
    return d;
  }));
  const ocultos = new Set(['autor_id', 'moonraker_filename']);
  $('detalle').replaceChildren(...Object.entries(datos)
    .filter(([k]) => !ocultos.has(k))
    .flatMap(([k, v]) => [crear('dt', k + (k === 'tiempo' || k === 'gramos' ? ' (indicado)' : '')), crear('dd', String(v))]));
  $('info').textContent = mensaje;
  dibujar();
}

async function abrirPendiente(pedido, boton) {
  actual = null;
  $('aceptar').disabled = true;
  $('rechazar').disabled = true;
  $('visor-badge-activo').hidden = true;
  $('admin-acciones').hidden = !esAdmin;
  document.querySelectorAll('#lista button').forEach(b => b.classList.toggle('is-active', b === boton));
  $('info').textContent = 'Cargando pieza…';
  const r = await window.apiFetch(`api/pedidos/${pedido.id}/gcode`);
  if (!r.ok) { $('info').textContent = 'No se pudo abrir el pedido.'; return; }
  const texto = await r.text();
  pintarGcode(texto, pedido.datos, 'Arriba, lo calculado a partir del archivo; debajo, lo que indicó quien lo envió.');
  actual = pedido;
  $('aceptar').disabled = false;
  $('rechazar').disabled = false;
}

async function abrirActivo(boton) {
  actual = null;
  $('aceptar').disabled = true;
  $('rechazar').disabled = true;
  $('admin-acciones').hidden = true;
  $('visor-badge-activo').hidden = false;
  if (boton) document.querySelectorAll('#lista button').forEach(b => b.classList.toggle('is-active', b === boton));
  $('info').textContent = 'Cargando pieza…';
  const rMeta = await window.apiFetch('api/visor/activo');
  if (!rMeta.ok) { $('info').textContent = 'No se pudo abrir el pedido.'; return; }
  const meta = await rMeta.json();
  const rGcode = await window.apiFetch('api/visor/activo/gcode');
  if (!rGcode.ok) { $('info').textContent = 'No se pudo abrir el pedido.'; return; }
  const texto = await rGcode.text();
  const msg = esAdmin
    ? `Impresión en curso (${meta.estado} · ${meta.progreso}%).`
    : 'Tu pieza se está imprimiendo en este momento. Puedes pausar, reanudar o cancelar si detectas algún problema.';
  pintarGcode(texto, meta.datos, msg);
}

async function iniciar(sesion) {
  esAdmin = Boolean(sesion?.usuario?.es_admin);
  const esAutorActivo = Boolean(sesion?.impresion_activa?.es_autor);
  const tieneAcceso = esAdmin || esAutorActivo;

  $('visor-inicio-btn').href = window.APP_BASE;
  $('visor-cola-btn').href = `${window.APP_BASE}cola`;
  $('visor-login-btn').href = sesion?.login_url || '/login?redirect=/impresora/';
  $('visor-login-btn').hidden = Boolean(sesion?.autenticado);

  $('visor-restringido').hidden = tieneAcceso;
  $('visor-layout').hidden = !tieneAcceso;
  $('panel-control').hidden = !tieneAcceso;

  if (!tieneAcceso) return;

  document.querySelectorAll('.solo-admin').forEach(el => { el.hidden = !esAdmin; });
  $('panel-pedidos').hidden = !esAdmin;
  $('visor-layout').classList.toggle('visor-layout--single', !esAdmin);
  $('admin-acciones').hidden = !esAdmin;

  if (!esAdmin) {
    await abrirActivo(null);
    return;
  }

  $('lista').replaceChildren();
  let hayAlgo = false;
  if (sesion?.impresion_activa?.en_curso) {
    hayAlgo = true;
    const bAct = document.createElement('button');
    bAct.type = 'button';
    bAct.className = 'order-active-btn';
    bAct.append(
      crear('span', sesion.impresion_activa.archivo || 'Impresión en curso', 'order-title'),
      crear('span', `En curso · ${sesion.impresion_activa.estado} · ${sesion.impresion_activa.progreso ?? 0}%`, 'order-meta')
    );
    bAct.onclick = () => abrirActivo(bAct);
    $('lista').append(bAct);
  }

  const r = await window.apiFetch('api/pedidos');
  const pedidos = r.ok ? await r.json() : [];
  for (const p of pedidos) {
    hayAlgo = true;
    const b = document.createElement('button');
    b.type = 'button';
    const autor = p.datos.autor_nombre ? ` · ${p.datos.autor_nombre}` : '';
    b.append(
      crear('span', p.datos.archivo, 'order-title'),
      crear('span', `${p.datos.fecha} · ${p.datos.urgencia}${autor}`, 'order-meta')
    );
    b.onclick = () => abrirPendiente(p, b);
    $('lista').append(b);
  }

  if (!hayAlgo) {
    $('lista').textContent = 'No hay pedidos pendientes.';
  }
  dibujar();
}

$('aceptar').onclick = async () => {
  if (!actual) return;
  $('aceptar').disabled = true;
  $('rechazar').disabled = true;
  $('info').textContent = 'Aceptando y subiendo el archivo…';
  const r = await window.apiFetch(`api/pedidos/${actual.id}/aceptar`, { method: 'POST' });
  const res = await r.json().catch(() => ({}));
  if (!r.ok) {
    $('info').textContent = res.detail || 'No se pudo aceptar el pedido.';
    $('aceptar').disabled = false;
    $('rechazar').disabled = false;
    return;
  }
  actual = null; capas = [];
  centrar();
  $('resumen').replaceChildren();
  $('detalle').replaceChildren();
  $('info').textContent = res.ok ? 'Pedido aceptado y archivo subido.' : 'Pedido aceptado, pero NO se pudo subir el archivo (mira abajo).';
  $('salida').textContent = res.salida || '';
  await iniciar(await window.pbRefrescarSesion());
};

$('rechazar').onclick = async () => {
  if (!actual || !confirm(t('¿Rechazar y eliminar este pedido pendiente?'))) return;
  $('aceptar').disabled = true;
  $('rechazar').disabled = true;
  const r = await window.apiFetch(`api/pedidos/${actual.id}`, { method: 'DELETE' });
  if (!r.ok) {
    $('info').textContent = 'No se pudo abrir el pedido.';
    $('aceptar').disabled = false;
    $('rechazar').disabled = false;
    return;
  }
  actual = null; capas = [];
  centrar();
  $('resumen').replaceChildren();
  $('detalle').replaceChildren();
  $('info').textContent = 'Pedido rechazado y eliminado.';
  await iniciar(await window.pbRefrescarSesion());
};

$('leyenda').innerHTML = TIPOS.map(t =>
  `<span class="legend-item"><i class="legend-dot" style="background:${t[1]}" aria-hidden="true"></i><span>${t[0]}</span></span>`
).join('');

$('capas').oninput = $('sola').onchange = dibujar;
let antes = null;
$('vista').onpointerdown = e => { antes = e; $('vista').setPointerCapture(e.pointerId); };
$('vista').onpointerup = () => antes = null;
$('vista').onpointermove = e => {
  if (!antes) return;
  giro += (e.clientX - antes.clientX) / 150;
  incl = Math.min(1.57, Math.max(0, incl + (e.clientY - antes.clientY) / 150));
  antes = e;
  requestAnimationFrame(dibujar);
};
$('vista').onwheel = e => { e.preventDefault(); zoom *= e.deltaY < 0 ? 1.15 : 0.87; dibujar(); };
if (typeof ResizeObserver !== 'undefined') new ResizeObserver(dibujar).observe($('vista'));

window.pbReady.then(iniciar);
document.addEventListener('sesion', e => iniciar(e.detail));
document.addEventListener('impresora-cambio', async () => {
  const ses = await window.pbRefrescarSesion();
  await iniciar(ses);
});
